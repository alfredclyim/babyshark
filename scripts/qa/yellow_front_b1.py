"""Y01-B1 driver: seven Yellow mouth layers on the unchanged R2 rig.

Commands: prepare, build, verify-stills, render-demo, relocation-test, promote, gate, assemble, tests.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parent))
import prepare_yellow_front as prep
import yellow_front_paths as paths
import yellow_front_r1 as r1
import yellow_mouth_shapes as mouths


ROOT = Path(__file__).resolve().parents[2]
FRONT_R2 = ROOT / "assets" / "prepared" / "yellow" / "front-r2"
FRONT_B1 = ROOT / "assets" / "prepared" / "yellow" / "front-b1"
FRONT_B1_STAGING = ROOT / "assets" / "prepared" / "yellow" / "front-b1.staging"
OUTPUT_STAGING = ROOT / "output" / "Y01-B1.staging"
OUTPUT_FINAL = ROOT / "output" / "Y01-B1"
R2_DIR = ROOT / "output" / "Y01-A-R2"
R2_AEP = R2_DIR / "YellowBabyShark_FrontRig_R2.aep"
AEP_NAME = "YellowBabyShark_MouthRig.aep"
R2_FILES = (
    "mouth_rest.png",
    "body.png",
    "dorsal_front.png",
    "dorsal_root.png",
    "dorsal_under.png",
    "pectoral_left_front.png",
    "pectoral_left_root.png",
    "pectoral_left_under.png",
    "pectoral_right_front.png",
    "pectoral_right_root.png",
    "pectoral_right_under.png",
)


def _out_dir():
    if (OUTPUT_FINAL / AEP_NAME).is_file():
        return OUTPUT_FINAL
    return OUTPUT_STAGING


def _hashes(paths_in):
    return {str(path): r1.sha256(path) for path in paths_in if Path(path).is_file()}


def _r2_protected():
    files = [R2_AEP]
    files.extend(FRONT_R2 / "working" / name for name in R2_FILES)
    return files


def _assert_same(before):
    for path, digest in before.items():
        if r1.sha256(path) != digest:
            raise SystemExit("protected file changed: %s" % path)


def _write_json(path, payload):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")


def _still_sliders(mouth_index=None, visible=None, fins=None, body=None):
    sliders = []
    if mouth_index is not None:
        sliders.append({"comp": "YB_ART_MASTER", "control": "FACIAL_CONTROL", "name": "MOUTH_INDEX", "value": mouth_index})
    if visible is not None:
        sliders.append({"comp": "YB_ART_MASTER", "control": "FACIAL_CONTROL", "name": "MOUTH_VISIBLE", "value": visible})
    for name, value in (fins or {}).items():
        sliders.append({"comp": "YB_ART_MASTER", "control": "FIN_CONTROL", "name": name, "value": value})
    for name, value in (body or {}).items():
        sliders.append({"comp": "YB_ART_MASTER", "control": "BODY_CONTROL", "name": name, "value": value})
    return sliders


def proof_stills(prefix):
    """Slider stills. prefix is a relative directory for the build, or an absolute directory for the gate."""
    rows = []

    def add(comp, name, **kwargs):
        rows.append({
            "comp": comp,
            "file": str(Path(prefix) / name),
            "frame": 0,
            "sliders": _still_sliders(**kwargs),
        })

    for index in range(7):
        add("YB_ART_MASTER", "art/index_%d.png" % index, mouth_index=index, visible=100)
        add("YB_FRONT_NEUTRAL", "hd/index_%d.png" % index, mouth_index=index, visible=100)
    add("YB_ART_MASTER", "art/mouth_off.png", visible=0)
    add("YB_FRONT_NEUTRAL", "hd/mouth_off.png", visible=0)
    add("YB_ART_MASTER", "art/invalid_7.png", mouth_index=7, visible=100)
    add("YB_ART_MASTER", "art/invalid_neg1.png", mouth_index=-1, visible=100)
    add("YB_ART_MASTER", "art/fractional_2_5.png", mouth_index=2.5, visible=100)
    add("YB_FRONT_NEUTRAL", "hd/pose_L16_mouth1.png", mouth_index=1, visible=100, fins={"FIN_L_ANGLE": 16})
    add("YB_FRONT_NEUTRAL", "hd/pose_R16_mouth6.png", mouth_index=6, visible=100, fins={"FIN_R_ANGLE": 16})
    add("YB_FRONT_NEUTRAL", "hd/pose_D10_mouth2.png", mouth_index=2, visible=100, fins={"DORSAL_SWAY": 10})
    add("YB_FRONT_NEUTRAL", "hd/pose_Dn10_mouth5.png", mouth_index=5, visible=100, fins={"DORSAL_SWAY": -10})
    add(
        "YB_FRONT_NEUTRAL",
        "hd/pose_combo_mouth1.png",
        mouth_index=1,
        visible=100,
        fins={"FIN_L_ANGLE": 12, "FIN_R_ANGLE": -8, "DORSAL_SWAY": 6},
        body={"BODY_Y": -20, "BODY_X": 16, "BODY_ROTATION": 4},
    )
    add("YB_FRONT_NEUTRAL", "hd/pose_L16_mouth_off.png", mouth_index=1, visible=0, fins={"FIN_L_ANGLE": 16})
    return rows


def _pink_measure(rgb):
    crop = rgb[290:390, 270:450]
    red = crop[:, :, 0].astype(np.int16)
    green = crop[:, :, 1].astype(np.int16)
    blue = crop[:, :, 2].astype(np.int16)
    pink = (red > green + 30) & (red > 140) & (green < 180) & (blue < 210)
    ys, xs = np.where(pink)
    if len(xs) == 0:
        return {"pink": 0, "width": 0, "height": 0}
    return {
        "pink": int(pink.sum()),
        "width": int(xs.max() - xs.min() + 1),
        "height": int(ys.max() - ys.min() + 1),
    }


def _inventory_sources(folder):
    """Measure the registered front-swim mouth. Other clips leave that window."""
    report = {"clips": [], "open_mouth_found": False}
    front_name = "yellow front-view swimming loop.mp4"
    picks = [0, 24, 48, 72, 96, 120, 144]
    for name in prep.EXPECTED:
        if not name.endswith(".mp4"):
            continue
        probe = prep.probe_video(folder / name)
        entry = {"file": name, "frames": probe["frames"], "size": [probe["width"], probe["height"]]}
        if name == front_name:
            measures = []
            dest = FRONT_B1_STAGING / "reports" / "_src_frames"
            dest.mkdir(parents=True, exist_ok=True)
            select = "+".join("eq(n\\,%d)" % frame for frame in picks)
            subprocess.check_call([
                "ffmpeg", "-y", "-v", "error", "-i", str(folder / name),
                "-vf", "select='%s'" % select, "-fps_mode", "vfr", str(dest / "f%03d.png"),
            ])
            for path in sorted(dest.glob("f*.png")):
                measures.append(_pink_measure(np.array(Image.open(path).convert("RGB"))))
            shutil.rmtree(dest)
            heights = [row["height"] for row in measures]
            pinks = [row["pink"] for row in measures]
            entry["mouth_window"] = measures
            entry["pink_span"] = int(max(pinks) - min(pinks))
            entry["height_span"] = int(max(heights) - min(heights))
            if entry["height_span"] > 8 or entry["pink_span"] > 120:
                report["open_mouth_found"] = True
        report["clips"].append(entry)
    report["note"] = (
        "The front swim loop keeps one closed pink smile. Happy-reaction clips are side rolls. "
        "Turn clips pass through the same closed smile. No source frame supplied an open mouth, teeth, or a tongue. "
        "Indices 1-6 are hand-authored. Index 0 is the R2 rest smile."
    )
    return report


def prepare():
    if FRONT_B1.exists():
        raise SystemExit("front-b1 already exists; refusing to replace it")
    if FRONT_B1_STAGING.exists():
        shutil.rmtree(FRONT_B1_STAGING)
    if not R2_AEP.is_file():
        raise SystemExit("missing R2 project")
    if paths.temporary_reason(FRONT_R2 / "working"):
        raise SystemExit("R2 footage path looks temporary")
    r1.verify_snapshot()
    folder = prep.source_dir()
    sources = prep.verify_sources(folder)
    kept = _hashes(_r2_protected())
    try:
        _prepare_body(folder, sources, kept)
    except BaseException:
        if FRONT_B1_STAGING.exists() and not FRONT_B1.exists():
            shutil.rmtree(FRONT_B1_STAGING)
        raise
    _assert_same(kept)
    r1.verify_snapshot()
    print("prepared %s" % FRONT_B1)


def _prepare_body(folder, sources, kept):
    working = FRONT_B1_STAGING / "working"
    reports = FRONT_B1_STAGING / "reports"
    working.mkdir(parents=True)
    reports.mkdir(parents=True)
    for name in R2_FILES:
        shutil.copy2(FRONT_R2 / "working" / name, working / name)
    rest_src = FRONT_R2 / "working" / "mouth_rest.png"
    shutil.copy2(rest_src, working / "mouth_00.png")
    if r1.sha256(working / "mouth_00.png") != r1.sha256(rest_src):
        raise SystemExit("index 0 copy does not match R2 mouth_rest")
    body = np.array(Image.open(working / "body.png").convert("RGBA"))
    rest = np.array(Image.open(working / "mouth_00.png").convert("RGBA"))
    painted, paint_report = mouths.paint_authored(body)
    for index, image in painted.items():
        if paint_report[index]["outside_core"] or paint_report[index]["outside_belly"]:
            raise SystemExit("mouth %s left the belly %s" % (index, paint_report[index]))
        if paint_report[index]["pale"]:
            raise SystemExit("mouth %s has a pale fringe" % index)
        if paint_report[index]["opaque"] < 500:
            raise SystemExit("mouth %s is too small" % index)
        Image.fromarray(image).save(working / ("mouth_%02d.png" % index))
    masks = [mouths.mask_of(rest)] + [mouths.mask_of(painted[index]) for index in range(1, 7)]
    pairs = {}
    for i in range(7):
        for j in range(i + 1, 7):
            pairs["%d-%d" % (i, j)] = round(mouths.iou(masks[i], masks[j]), 4)
            if pairs["%d-%d" % (i, j)] > 0.9:
                raise SystemExit("mouths %s and %s are not distinct" % (i, j))
    inventory = _inventory_sources(folder)
    if inventory["open_mouth_found"]:
        raise SystemExit("front swim mouth changed size; do not author over a real open mouth")
    pale = mouths.pale_count(rest)
    mapping_mouths = []
    for row in mouths.MOUTH_CLASSES:
        item = dict(row)
        image = rest if row["index"] == 0 else painted[row["index"]]
        item["opaque_pixels"] = int(mouths.mask_of(image).sum())
        item["bbox"] = mouths.bbox_of(mouths.mask_of(image))
        item["sha256"] = r1.sha256(working / row["file"])
        mapping_mouths.append(item)
    mapping = {
        "character": "yellow_baby_shark",
        "view": "front",
        "stage": "Y01-B1",
        "working_canvas": [2064, 1392],
        "rest_pose": "mouth_00.png is a byte copy of front-r2/working/mouth_rest.png. It is the rig index 0. No cleanup candidate replaced it.",
        "cleanup_candidate": {
            "applied": False,
            "pale_opaque_pixels": pale,
            "reason": "The R2 rest mouth has no pale opaque fringe, so no local cleanup was painted.",
        },
        "source_inventory": inventory,
        "source_hashes": sources,
        "invalid_index_policy": mouths.INVALID_INDEX_POLICY,
        "phoneme_note": "Coverage labels describe the drawing. They are not a verified phoneme set and they are not Baby's verse.",
        "paint_report": {str(key): value for key, value in paint_report.items()},
        "mask_iou": pairs,
        "mouths": mapping_mouths,
    }
    mouths.validate_mapping(mapping)
    _write_json(FRONT_B1_STAGING / "mouth_mapping.json", mapping)
    manifest = _manifest(mapping, rest, body)
    _write_json(FRONT_B1_STAGING / "layer_manifest.json", manifest)
    _write_json(FRONT_B1_STAGING / "rig_build.json", _rig_build())
    _assert_same(kept)
    if prep.verify_sources(folder) != sources:
        raise SystemExit("source package changed during prepare")
    FRONT_B1_STAGING.rename(FRONT_B1)


def _manifest(mapping, rest, body):
    r2_manifest = json.loads((FRONT_R2 / "layer_manifest.json").read_text(encoding="utf-8"))
    controls = json.loads(json.dumps(r2_manifest["controls"]))
    controls["FACIAL_CONTROL"]["MOUTH_INDEX"]["status"] = "authored"
    controls["FACIAL_CONTROL"]["MOUTH_INDEX"]["notes"] = mouths.INVALID_INDEX_POLICY
    controls["FACIAL_CONTROL"]["MOUTH_VISIBLE"]["notes"] = "Below 50 hides every mouth. 50 or above shows the rounded MOUTH_INDEX."
    layers = []
    for record in r2_manifest["layers"]:
        if record["name"] == "mouth_rest":
            continue
        copied = dict(record)
        copied["source"] = "Y01-A-R2 byte copy"
        layers.append(copied)
    for row in mapping["mouths"]:
        layers.append({
            "name": "mouth_%02d" % row["index"],
            "role": row["semantic"],
            "origin": row["origin"],
            "draw_order": row["index"],
            "parent": "BODY_PIVOT",
            "file_working": row["file"],
            "pivot_working": [1031, 747],
            "bounds_working": row["bbox"],
            "observed_pixels": row["opaque_pixels"] if row["origin"] == "observed" else 0,
            "authored_pixels": row["opaque_pixels"] if row["origin"] == "authored" else 0,
            "rotates": False,
        })
    return {
        "character": "yellow_baby_shark",
        "view": "front",
        "stage": "Y01-B1",
        "native_canvas": r2_manifest["native_canvas"],
        "working_scale": r2_manifest["working_scale"],
        "working_canvas": [2064, 1392],
        "body_and_fins": "Byte copies of Y01-A-R2 working layers. Geometry was not rebuilt.",
        "layers": layers,
        "mouths": mapping["mouths"],
        "invalid_index_policy": mouths.INVALID_INDEX_POLICY,
        "controls": controls,
        "placeholders": ["EYE_LOOK_X", "EYE_LOOK_Y", "EYE_LOOK_AMOUNT", "BLINK_BOTH", "BLINK_LEFT", "BLINK_RIGHT"],
        "source_resolution_limit": "The supplied master is 688x464. New mouths are smooth raster curves. They do not add detail to the body.",
        "body_opaque_pixels": int((body[:, :, 3] > 0).sum()),
        "rest_opaque_pixels": int((rest[:, :, 3] > 0).sum()),
    }


def _rig_build():
    timeline = mouths.demo_timeline()
    return {
        "fps": timeline["fps"],
        "demo_frames": timeline["demo_frames"],
        "diagnostic_end_frame": timeline["diagnostic_end_frame"],
        "footage_dir": str(FRONT_B1 / "working"),
        "project_name": AEP_NAME,
        "r2_project": str(R2_AEP),
        "demo_keys": timeline["keys"],
        "invalid_index_policy": mouths.INVALID_INDEX_POLICY,
    }


def build():
    if not (FRONT_B1 / "working" / "mouth_06.png").is_file():
        raise SystemExit("prepare front-b1 first")
    if paths.temporary_reason(FRONT_B1 / "working"):
        raise SystemExit("refusing temporary footage")
    if OUTPUT_FINAL.exists():
        raise SystemExit("refusing to rebuild over %s" % OUTPUT_FINAL)
    r1.verify_snapshot()
    kept = _hashes(_r2_protected())
    if OUTPUT_STAGING.exists():
        shutil.rmtree(OUTPUT_STAGING)
    OUTPUT_STAGING.mkdir(parents=True)
    project = OUTPUT_STAGING / AEP_NAME
    shutil.copy2(R2_AEP, project)
    log_path = OUTPUT_STAGING / "build.log"
    stills = proof_stills("renders")
    r1.write_job({
        "action": "build_mouths",
        "input_project": str(project),
        "output_project": str(project),
        "footage_dir": str(FRONT_B1 / "working"),
        "r2_project": str(R2_AEP),
        "duration_frames": mouths.DEMO_FRAMES,
        "fps": mouths.FPS,
        "diagnostic_end_frame": mouths.demo_timeline()["diagnostic_end_frame"],
        "demo_keys": mouths.demo_timeline()["keys"],
        "stills": stills,
        "log": str(log_path),
    })
    r1.run_ae("scripts/after_effects/build_yellow_mouth_rig.jsx", 3600)
    r1.assert_ae_log(log_path)
    if not project.is_file():
        raise SystemExit("B1 project was not written")
    text = log_path.read_text(encoding="utf-8", errors="replace")
    if "mouth_00.png" not in text:
        raise SystemExit("build log did not record mouth_00 footage")
    _assert_same(kept)
    r1.verify_snapshot()
    print("built %s" % project)


def _load(path):
    image = Image.open(path)
    return np.array(image)


def _diff(left, right):
    if left.shape != right.shape:
        raise SystemExit("shape %s vs %s" % (left.shape, right.shape))
    delta = np.abs(left.astype(np.int16) - right.astype(np.int16))
    changed = np.any(delta > 0, axis=-1) if delta.ndim == 3 else delta > 0
    return {
        "max": int(delta.max()),
        "mean": round(float(delta.mean()), 6),
        "changed_pixels": int(changed.sum()),
    }


def _outside(left, right, roi):
    delta = np.abs(left.astype(np.int16) - right.astype(np.int16))
    changed = np.any(delta > 0, axis=-1)
    outside = changed & ~roi
    return {
        "max": int(delta[~roi].max()) if np.any(~roi) else 0,
        "changed_pixels": int(outside.sum()),
    }


def verify_stills():
    out = _out_dir()
    art = out / "renders" / "art"
    hd = out / "renders" / "hd"
    if not (art / "index_0.png").is_file():
        raise SystemExit("missing build stills")
    report = {}
    rest = _load(art / "index_0.png")
    r2_rest = _load(R2_DIR / "renders" / "neutral_working.png")
    report["art_rest_vs_r2"] = _diff(rest, r2_rest)
    off = _load(art / "mouth_off.png")
    r2_off = _load(R2_DIR / "renders" / "art" / "mouth_off.png")
    report["art_off_vs_r2"] = _diff(off, r2_off)
    hd_rest = _load(hd / "index_0.png")
    r2_hd = _load(R2_DIR / "renders" / "neutral_hd.png")
    report["hd_rest_vs_r2"] = _diff(hd_rest, r2_hd)
    hd_off = _load(hd / "mouth_off.png")
    r2_hd_off = _load(R2_DIR / "gate" / "r2" / "mouth_off.png")
    if r2_hd_off.shape != hd_off.shape:
        r2_hd_off = _load(R2_DIR / "renders" / "poses" / "mouth_off.png")
    report["hd_off_vs_r2"] = _diff(hd_off, r2_hd_off)
    invalid = _load(art / "invalid_7.png")
    invalid_neg = _load(art / "invalid_neg1.png")
    report["invalid_7_vs_off"] = _diff(invalid, off)
    report["invalid_neg1_vs_off"] = _diff(invalid_neg, off)
    fractional = _load(art / "fractional_2_5.png")
    index3 = _load(art / "index_3.png")
    report["fractional_2_5_vs_index_3"] = _diff(fractional, index3)
    roi_rows = {}
    for index in range(7):
        layer = np.array(Image.open(FRONT_B1 / "working" / ("mouth_%02d.png" % index)).convert("RGBA"))
        roi = cv2.dilate((layer[:, :, 3] > 0).astype(np.uint8), np.ones((3, 3), np.uint8)) > 0
        rendered = _load(art / ("index_%d.png" % index))
        roi_rows[str(index)] = _outside(rendered, off, roi)
    report["outside_mouth_roi"] = roi_rows
    pose_off = _load(hd / "pose_L16_mouth_off.png")
    pose_on = _load(hd / "pose_L16_mouth1.png")
    report["fin_pose_files"] = {
        "L16_off": int(pose_off.shape[0] == 1080),
        "L16_on_differs": _diff(pose_on, pose_off)["changed_pixels"] > 0,
    }
    _write_json(out / "reports" / "still_diff.json", report)
    problems = []
    for key in ("art_rest_vs_r2", "art_off_vs_r2", "hd_rest_vs_r2", "hd_off_vs_r2", "invalid_7_vs_off", "invalid_neg1_vs_off", "fractional_2_5_vs_index_3"):
        if report[key]["max"] > 0:
            problems.append("%s max %s" % (key, report[key]["max"]))
    for index, row in roi_rows.items():
        if row["changed_pixels"] > 0:
            problems.append("outside roi %s %s" % (index, row["changed_pixels"]))
    if problems:
        raise SystemExit("still verification failed: " + "; ".join(problems))
    print("stills match R2 outside the mouth art")


def render_demo():
    out = _out_dir()
    project = out / AEP_NAME
    if not project.is_file():
        raise SystemExit("build the project before the demo")
    r1.verify_snapshot()
    kept = _hashes(_r2_protected())
    frames = out / "renders" / "demo_frames"
    if frames.exists():
        shutil.rmtree(frames)
    frames.mkdir(parents=True)
    log_path = out / "ae" / "render_demo.log"
    log_path.parent.mkdir(parents=True, exist_ok=True)
    r1.write_job({
        "action": "render",
        "log": str(log_path),
        "input_project": str(project),
        "output_project": str(project),
        "footage_dir": str(FRONT_B1 / "working"),
        "protected_outputs": [str(R2_AEP), str(project)],
        "production_roots": [str(ROOT / "output"), str(ROOT / "assets" / "prepared")],
        "projects": [{
            "path": str(project),
            "frame_range": {
                "comp": "YB_FRONT_DEMO",
                "dir": str(frames),
                "prefix": "frame_",
                "start": 0,
                "end": mouths.DEMO_FRAMES,
            },
        }],
    })
    r1.run_ae("scripts/after_effects/relink_yellow_front_rig.jsx", 7200)
    r1.assert_ae_log(log_path)
    proof = out / "renders" / "demo_proof"
    proof.mkdir(parents=True, exist_ok=True)
    for frame in (15, 29, 30, 45, 75, 105, 135, 165, 195, 222, 240, 300, 340, 400, 436, 446):
        src = frames / ("frame_%04d.png" % frame)
        if not src.is_file():
            raise SystemExit("missing demo frame %s" % frame)
        shutil.copy2(src, proof / src.name)
    dest = out / "MOUTH_RIG_DEMO.mp4"
    proc = subprocess.run([
        "ffmpeg", "-y", "-v", "error", "-framerate", "30",
        "-i", str(frames / "frame_%04d.png"),
        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "18",
        str(dest),
    ])
    if proc.returncode != 0 or not dest.is_file():
        raise SystemExit("ffmpeg failed")
    probe = json.loads(subprocess.check_output([
        "ffprobe", "-v", "error", "-select_streams", "v:0",
        "-show_entries", "stream=width,height,nb_frames,r_frame_rate,duration",
        "-of", "json", str(dest),
    ], text=True))
    stream = probe["streams"][0]
    if int(stream["width"]) != 1920 or int(stream["height"]) != 1080:
        raise SystemExit("demo size %s" % stream)
    if stream["r_frame_rate"] != "30/1":
        raise SystemExit("demo fps %s" % stream)
    if int(stream["nb_frames"]) != mouths.DEMO_FRAMES:
        raise SystemExit("demo frames %s" % stream["nb_frames"])
    _write_json(out / "reports" / "demo_probe.json", stream)
    reclaimed = _directory_bytes(frames)
    shutil.rmtree(frames)
    _write_json(out / "reports" / "scratch_reclaimed.json", {"demo_frames_bytes": reclaimed})
    _assert_same(kept)
    r1.verify_snapshot()
    print("demo encoded, reclaimed %s bytes of frames" % reclaimed)


def _directory_bytes(folder):
    total = 0
    for path in Path(folder).rglob("*"):
        if path.is_file():
            total += path.stat().st_size
    return total


def relocation_test():
    project = _out_dir() / AEP_NAME
    if not project.is_file():
        raise SystemExit("missing project for relocation")
    r1.verify_snapshot()
    kept = _hashes(_r2_protected() + [project])
    isolated = Path("/tmp/y01b1-isolated-reloc").resolve()
    if isolated.exists():
        shutil.rmtree(isolated)
    footage = isolated / "footage"
    footage.mkdir(parents=True)
    for name in list(R2_FILES) + ["mouth_%02d.png" % index for index in range(7)]:
        src = FRONT_B1 / "working" / name
        if name == "mouth_rest.png":
            continue
        if src.is_file():
            shutil.copy2(src, footage / src.name)
    shutil.copy2(project, isolated / "input.aep")
    refused = OUTPUT_STAGING / "must_not_save.aep" if not OUTPUT_FINAL.exists() else OUTPUT_FINAL / "must_not_save.aep"
    if refused.exists():
        refused.unlink()
    log_path = isolated / "refuse.log"
    r1.write_job({
        "action": "relink",
        "input_project": str(isolated / "input.aep"),
        "output_project": str(refused),
        "footage_dir": str(footage),
        "protected_outputs": [str(R2_AEP), str(project)],
        "production_roots": [str(ROOT / "output"), str(ROOT / "assets" / "prepared")],
        "relocation_test": False,
        "log": str(log_path),
    })
    r1.run_ae("scripts/after_effects/relink_yellow_front_rig.jsx", 600)
    refuse_text = log_path.read_text(encoding="utf-8", errors="replace") if log_path.is_file() else ""
    if "ERROR" not in refuse_text:
        raise SystemExit("temporary footage was not refused")
    if refused.exists():
        refused.unlink()
        raise SystemExit("refused relink still wrote an AEP")
    allowed_log = isolated / "allowed.log"
    allowed_out = isolated / "relocated.aep"
    r1.write_job({
        "action": "relink",
        "input_project": str(isolated / "input.aep"),
        "output_project": str(allowed_out),
        "footage_dir": str(footage),
        "protected_outputs": [str(R2_AEP), str(project)],
        "production_roots": [str(ROOT / "output"), str(ROOT / "assets" / "prepared")],
        "relocation_test": True,
        "isolated_test_root": str(isolated),
        "log": str(allowed_log),
    })
    r1.run_ae("scripts/after_effects/relink_yellow_front_rig.jsx", 900)
    r1.assert_ae_log(allowed_log)
    if not allowed_out.is_file():
        raise SystemExit("isolated relocation did not write its own AEP")
    note = _out_dir() / "ae" / "relocation_test.txt"
    note.parent.mkdir(parents=True, exist_ok=True)
    note.write_text("refusal_contains_ERROR=1\nisolated_output=%s\n" % allowed_out, encoding="utf-8")
    shutil.rmtree(isolated)
    _assert_same(kept)
    r1.verify_snapshot()
    print("relocation test passed and scratch removed")


def promote():
    if OUTPUT_FINAL.exists():
        raise SystemExit("refusing to replace %s" % OUTPUT_FINAL)
    if not (OUTPUT_STAGING / AEP_NAME).is_file():
        raise SystemExit("nothing to promote")
    if not (OUTPUT_STAGING / "MOUTH_RIG_DEMO.mp4").is_file():
        raise SystemExit("demo is missing; not promoting")
    OUTPUT_STAGING.rename(OUTPUT_FINAL)
    print("promoted %s" % OUTPUT_FINAL)


def gate():
    project = OUTPUT_FINAL / AEP_NAME
    if not project.is_file():
        raise SystemExit("missing promoted project")
    r1.verify_snapshot()
    kept = _hashes(_r2_protected() + [project])
    before = r1.sha256(project)
    gate_dir = OUTPUT_FINAL / "gate" / "b1"
    if gate_dir.exists():
        shutil.rmtree(gate_dir)
    gate_dir.mkdir(parents=True)
    log_path = OUTPUT_FINAL / "gate" / "reopen.log"
    if log_path.exists():
        log_path.unlink()
    frames = []
    for row in proof_stills(gate_dir):
        frames.append(row)
    for frame in (15, 45, 75, 105, 135, 165, 195, 222, 240, 300, 436, 446):
        frames.append({"comp": "YB_FRONT_DEMO", "file": str(gate_dir / ("demo_%04d.png" % frame)), "frame": frame})
    r1.write_job({
        "action": "gate",
        "log": str(log_path),
        "footage_dir": str(FRONT_B1 / "working"),
        "protected_outputs": [str(R2_AEP), str(project)],
        "production_roots": [str(ROOT / "output"), str(ROOT / "assets" / "prepared")],
        "projects": [{"path": str(project), "frames": frames}],
    })
    r1.run_ae("scripts/after_effects/relink_yellow_front_rig.jsx", 3600)
    text = r1.assert_ae_log(log_path)
    if "missing=1" in text or "temporary footage" in text:
        raise SystemExit("gate found missing or temporary footage")
    if r1.sha256(project) != before:
        raise SystemExit("gate changed the B1 project")
    _assert_same(kept)
    r1.verify_snapshot()
    print("gate passed")


def _caption(image, text):
    rgb = image[:, :, :3] if image.shape[2] == 4 else image
    canvas = Image.fromarray(rgb)
    draw = ImageDraw.Draw(canvas)
    draw.rectangle((0, 0, min(canvas.width, 18 + 11 * len(text)), 28), fill=(255, 255, 255))
    draw.text((8, 6), text, fill=(0, 0, 0))
    return np.array(canvas.convert("RGB"))


def _hstack(images):
    height = max(image.shape[0] for image in images)
    width = sum(image.shape[1] for image in images)
    canvas = np.full((height, width, 3), 236, np.uint8)
    x = 0
    for image in images:
        canvas[: image.shape[0], x:x + image.shape[1]] = image[:, :, :3] if image.ndim == 3 and image.shape[2] == 4 else image
        x += image.shape[1]
    return canvas


def assemble():
    out = OUTPUT_FINAL if OUTPUT_FINAL.is_dir() else OUTPUT_STAGING
    gate = out / "gate" / "b1" / "hd"
    if not (gate / "index_0.png").is_file():
        raise SystemExit("gate stills are missing")
    mapping = json.loads((FRONT_B1 / "mouth_mapping.json").read_text(encoding="utf-8"))
    panels = []
    crops = []
    for index in range(7):
        image = _load(gate / ("index_%d.png" % index))
        label = "%d %s" % (index, mapping["mouths"][index]["semantic"])
        panels.append(_caption(image, label))
        crops.append(_caption(image[700:980, 760:1160], label))
    off = _load(gate / "mouth_off.png")
    panels.append(_caption(off, "mouth off"))
    crops.append(_caption(off[700:980, 760:1160], "mouth off"))
    reference = np.array(Image.open(prep.source_dir() / prep.FRONT_PNG).convert("RGB"))
    ref_crop = reference[250:430, 220:480]
    ref_panel = np.array(Image.fromarray(ref_crop).resize((520, 360), Image.Resampling.NEAREST))
    sheet_top = _hstack(panels[:4])
    sheet_bot = _hstack(panels[4:])
    if sheet_bot.shape[1] < sheet_top.shape[1]:
        pad = np.full((sheet_bot.shape[0], sheet_top.shape[1] - sheet_bot.shape[1], 3), 236, np.uint8)
        sheet_bot = np.concatenate([sheet_bot, pad], axis=1)
    close = _hstack(crops)
    if close.shape[1] != sheet_top.shape[1]:
        close = np.array(Image.fromarray(close).resize((sheet_top.shape[1], int(close.shape[0] * sheet_top.shape[1] / close.shape[1])), Image.Resampling.LANCZOS))
    ref_row = _hstack([_caption(ref_panel, "source reference"), _caption(off[700:980, 760:1160], "mouth-off composite")])
    if ref_row.shape[1] != sheet_top.shape[1]:
        ref_row = np.array(Image.fromarray(ref_row).resize((sheet_top.shape[1], int(ref_row.shape[0] * sheet_top.shape[1] / max(1, ref_row.shape[1]))), Image.Resampling.LANCZOS))
    contact = np.concatenate([ref_row, sheet_top, sheet_bot, close], axis=0)
    Image.fromarray(contact).save(out / "MOUTH_CONTACT_SHEET.png")
    Image.fromarray(_hstack(crops)).save(out / "MOUTH_CLOSEUP_SHEET.png")
    r2_hd = _load(R2_DIR / "renders" / "neutral_hd.png")
    b1_hd = _load(gate / "index_0.png")
    Image.fromarray(_hstack([_caption(r2_hd, "R2 rest"), _caption(b1_hd, "B1 rest")])).save(out / "REST_COMPARE.png")
    r2_off = _load(R2_DIR / "gate" / "r2" / "mouth_off.png")
    b1_off = _load(gate / "mouth_off.png")
    Image.fromarray(_hstack([_caption(r2_off, "R2 mouth off"), _caption(b1_off, "B1 mouth off")])).save(out / "MOUTH_OFF_COMPARE.png")
    diff = np.abs(r2_hd.astype(np.int16) - b1_hd.astype(np.int16)).max(axis=2)
    heat = np.clip(diff * 8, 0, 255).astype(np.uint8)
    Image.fromarray(heat).save(out / "REST_DIFF.png")
    _write_reports(out, mapping)
    _checksums(out)
    print("assembled %s" % out)


def _write_reports(out, mapping):
    diff_path = out / "reports" / "still_diff.json"
    diff = json.loads(diff_path.read_text(encoding="utf-8")) if diff_path.is_file() else {}
    probe_path = out / "reports" / "demo_probe.json"
    probe = json.loads(probe_path.read_text(encoding="utf-8")) if probe_path.is_file() else {}
    gate_text = (out / "gate" / "reopen.log").read_text(encoding="utf-8", errors="replace") if (out / "gate" / "reopen.log").is_file() else "(gate not run)"
    scratch = {}
    scratch_path = out / "reports" / "scratch_reclaimed.json"
    if scratch_path.is_file():
        scratch = json.loads(scratch_path.read_text(encoding="utf-8"))
    lines = [
        "# Y01-B1 QA",
        "",
        "Candidate. The master is 688x464. These mouths do not invent body detail, and they are not an artistic approval or a phoneme transcription.",
        "",
        "## Mouths",
        "",
    ]
    for row in mapping["mouths"]:
        lines.append("%s. %s — %s. %s" % (row["index"], row["semantic"], row["origin"], row["evidence"]))
    lines.extend([
        "",
        "Teeth and tongue are not drawn. The source clips do not show them.",
        "",
        "Invalid index policy: %s" % mapping["invalid_index_policy"],
        "",
        "Cleanup candidate was not applied. Pale opaque pixels on the rest mouth: %s." % mapping["cleanup_candidate"]["pale_opaque_pixels"],
        "",
        "## Pixels",
        "",
        "```",
        json.dumps(diff, indent=2),
        "```",
        "",
        "## Demo",
        "",
        "1920x1080, 30 fps, %s frames. Probe: `%s`." % (mouths.DEMO_FRAMES, json.dumps(probe)),
        "The first 8.3 seconds label each expression, then mouth-off and a restore. The rest is a synthetic hold rhythm with the existing body and fin ranges. It is not lip-sync and it is not Baby's verse.",
        "Demo frame files removed after encode. Bytes reclaimed: %s." % scratch.get("demo_frames_bytes", "not recorded"),
        "",
        "Relocation: a copy of the project was opened against footage outside the production tree. The production relink refused that temporary footage and did not write a project. A second relink, marked as an isolated test, wrote only inside that disposable tree. The tree was then deleted. The production project hash did not change.",
        "",
        "## Gate",
        "",
        "```",
        gate_text[-8000:],
        "```",
        "",
        "## Tests",
        "",
    ])
    tests_path = out / "reports" / "tests.log"
    if tests_path.is_file():
        lines.append("```")
        lines.append(tests_path.read_text(encoding="utf-8")[-4000:])
        lines.append("```")
    else:
        lines.append("Test log was not written.")
    lines.append("")
    (out / "QA_REPORT.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    repro = [
        "# Y01-B1 reproducibility",
        "",
        "Python 3, Pillow, OpenCV, NumPy, After Effects 2026, ffmpeg. Sources stay in assets/source/yellow-video or YELLOW_SOURCE_DIR. R2 layers stay in assets/prepared/yellow/front-r2.",
        "",
        "```",
        "python3 scripts/qa/test_yellow_front.py",
        "python3 scripts/qa/test_yellow_front_r1.py",
        "python3 scripts/qa/test_yellow_front_r2.py",
        "python3 scripts/qa/test_yellow_mouth_b1.py",
        "python3 scripts/qa/yellow_front_b1.py prepare",
        "python3 scripts/qa/yellow_front_b1.py build",
        "python3 scripts/qa/yellow_front_b1.py verify-stills",
        "python3 scripts/qa/yellow_front_b1.py render-demo",
        "python3 scripts/qa/yellow_front_b1.py relocation-test",
        "python3 scripts/qa/yellow_front_b1.py promote",
        "python3 scripts/qa/yellow_front_b1.py gate",
        "python3 scripts/qa/yellow_front_b1.py assemble",
        "```",
        "",
        "prepare writes assets/prepared/yellow/front-b1. build saves a copy of the R2 project under output/Y01-B1.staging and does not open the R2 file. promote renames that directory. gate reopens the promoted project.",
        "",
    ]
    (out / "REPRODUCIBILITY.md").write_text("\n".join(repro), encoding="utf-8")
    shutil.copy2(FRONT_B1 / "mouth_mapping.json", out / "mouth_mapping.json")
    shutil.copy2(FRONT_B1 / "layer_manifest.json", out / "reports" / "layer_manifest.json")


def _checksums(out):
    names = [
        "MOUTH_RIG_DEMO.mp4",
        "MOUTH_CONTACT_SHEET.png",
        "MOUTH_CLOSEUP_SHEET.png",
        "REST_COMPARE.png",
        "MOUTH_OFF_COMPARE.png",
        "REST_DIFF.png",
        "QA_REPORT.md",
        "REPRODUCIBILITY.md",
        "mouth_mapping.json",
        "reports/layer_manifest.json",
        "reports/still_diff.json",
        "reports/demo_probe.json",
        "reports/tests.log",
        "gate/reopen.log",
    ]
    lines = []
    for name in names:
        path = out / name
        if path.is_file():
            lines.append("%s  %s" % (r1.sha256(path), name))
    (out / "SHA256SUMS.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")


def tests():
    report = _out_dir() / "reports"
    report.mkdir(parents=True, exist_ok=True)
    chunks = []
    failed = False
    scripts = (
        "scripts/qa/test_yellow_front.py",
        "scripts/qa/test_yellow_front_r1.py",
        "scripts/qa/test_yellow_front_r2.py",
        "scripts/qa/test_yellow_mouth_b1.py",
    )
    for script in scripts:
        proc = subprocess.run([sys.executable, str(ROOT / script)], cwd=str(ROOT), text=True, capture_output=True)
        chunks.append("$ python3 %s\n%s%s\nexit %s\n" % (script, proc.stdout, proc.stderr, proc.returncode))
        if proc.returncode != 0:
            failed = True
    (report / "tests.log").write_text("".join(chunks), encoding="utf-8")
    print("".join(chunks))
    if failed:
        raise SystemExit("tests failed")


def main(argv):
    commands = {
        "prepare": prepare,
        "build": build,
        "verify-stills": verify_stills,
        "render-demo": render_demo,
        "relocation-test": relocation_test,
        "promote": promote,
        "gate": gate,
        "assemble": assemble,
        "tests": tests,
    }
    if len(argv) != 2 or argv[1] not in commands:
        print("usage: yellow_front_b1.py {%s}" % "|".join(commands))
        return 2
    commands[argv[1]]()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
