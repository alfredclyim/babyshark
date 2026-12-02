"""Y01-B1-R1 driver: repaint mouth indices 1, 2, 5 and 6.

The B1 project is copied and relinked. Expressions, hold keys, body and fins
stay as they are. Commands: prepare, build, verify-stills, render-demo,
render-comparison, relocation-test, promote, gate, assemble, tests.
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
import yellow_mouth_shapes_r1 as refined


ROOT = Path(__file__).resolve().parents[2]
FRONT_B1 = ROOT / "assets" / "prepared" / "yellow" / "front-b1"
FRONT_R1 = ROOT / "assets" / "prepared" / "yellow" / "front-b1-r1"
FRONT_WORK = ROOT / "assets" / "prepared" / "yellow" / "front-b1-r1.work"
OUTPUT_WORK = ROOT / "output" / "Y01-B1-R1.work"
OUTPUT_FINAL = ROOT / "output" / "Y01-B1-R1"
B1_DIR = ROOT / "output" / "Y01-B1"
B1_AEP = B1_DIR / "YellowBabyShark_MouthRig.aep"
R2_DIR = ROOT / "output" / "Y01-A-R2"
R2_AEP = R2_DIR / "YellowBabyShark_FrontRig_R2.aep"
AEP_NAME = "YellowBabyShark_MouthRig_R1.aep"
# The neutral and demo comps show the working canvas 1:1 from this origin.
HD_ORIGIN = (72, 156)
REVIEW_BG = (217, 217, 217)
REVISED = (1, 2, 5, 6)
PRESERVED = (0, 3, 4)


def _out_dir():
    if (OUTPUT_FINAL / AEP_NAME).is_file():
        return OUTPUT_FINAL
    return OUTPUT_WORK


def _hashes(paths_in):
    return {str(path): r1.sha256(path) for path in paths_in if Path(path).is_file()}


def _protected():
    files = [R2_AEP, B1_AEP]
    files.extend(sorted((FRONT_B1 / "working").glob("*.png")))
    files.extend(sorted((ROOT / "assets" / "prepared" / "yellow" / "front-r2" / "working").glob("*.png")))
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
    """prefix is an absolute directory. Relink and gate both take absolute frame paths."""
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


def _load(path):
    return np.array(Image.open(path))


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


def _roi_from_layers(indices, folders):
    mask = np.zeros((mouths.CANVAS[0], mouths.CANVAS[1]), np.uint8)
    for folder in folders:
        for index in indices:
            path = Path(folder) / ("mouth_%02d.png" % index)
            layer = np.array(Image.open(path).convert("RGBA"))
            mask[layer[:, :, 3] > 0] = 255
    kernel = np.ones((13, 13), np.uint8)
    return cv2.dilate(mask, kernel) > 0


def _hd_mask(mask):
    ox, oy = HD_ORIGIN
    frame = np.zeros((1080, 1920), np.bool_)
    src = mask[oy:oy + 1080, ox:ox + 1920]
    frame[: src.shape[0], : src.shape[1]] = src
    return frame


def _outside(left, right, roi):
    delta = np.abs(left.astype(np.int16) - right.astype(np.int16))
    changed = np.any(delta > 0, axis=-1)
    outside = changed & ~roi
    return {
        "max": int(delta[~roi].max()) if np.any(~roi) else 0,
        "changed_pixels": int(outside.sum()),
    }


def prepare():
    if FRONT_R1.exists():
        raise SystemExit("front-b1-r1 already exists; refusing to replace it")
    if not B1_AEP.is_file():
        raise SystemExit("missing B1 project")
    if not (FRONT_B1 / "working" / "mouth_06.png").is_file():
        raise SystemExit("missing B1 mouth layers")
    if paths.temporary_reason(FRONT_B1 / "working"):
        raise SystemExit("B1 footage path looks temporary")
    r1.verify_snapshot()
    sources = prep.verify_sources(prep.source_dir())
    b1_mapping = json.loads((FRONT_B1 / "mouth_mapping.json").read_text(encoding="utf-8"))
    if b1_mapping.get("source_hashes") != sources:
        raise SystemExit("source package does not match the B1 manifest")
    kept = _hashes(_protected())
    if FRONT_WORK.exists():
        shutil.rmtree(FRONT_WORK)
    try:
        _prepare_body(sources, b1_mapping, kept)
    except BaseException:
        if FRONT_WORK.exists() and not FRONT_R1.exists():
            shutil.rmtree(FRONT_WORK)
        raise
    _assert_same(kept)
    r1.verify_snapshot()
    print("prepared %s" % FRONT_R1)


def _prepare_body(sources, b1_mapping, kept):
    working = FRONT_WORK / "working"
    reports = FRONT_WORK / "reports"
    working.mkdir(parents=True)
    reports.mkdir(parents=True)
    for src in sorted((FRONT_B1 / "working").glob("*.png")):
        shutil.copy2(src, working / src.name)
    body = np.array(Image.open(working / "body.png").convert("RGBA"))
    painted, paint_report = refined.paint_revised(body)
    b1_aperture = {}
    for index in REVISED:
        before = np.array(Image.open(FRONT_B1 / "working" / ("mouth_%02d.png" % index)).convert("RGBA"))
        b1_aperture[str(index)] = refined.measure_aperture(before)
        image = painted[index]
        row = paint_report[index]
        if row["outside_core"] or row["outside_belly"]:
            raise SystemExit("mouth %s left the belly %s" % (index, row))
        if row["pale"]:
            raise SystemExit("mouth %s has a pale fringe" % index)
        if row["opaque"] < 2000:
            raise SystemExit("mouth %s is too small" % index)
        if row["aperture"]["area"] < 4000:
            raise SystemExit("mouth %s aperture is still too small" % index)
        Image.fromarray(image).save(working / ("mouth_%02d.png" % index))
        if r1.sha256(working / ("mouth_%02d.png" % index)) == r1.sha256(FRONT_B1 / "working" / ("mouth_%02d.png" % index)):
            raise SystemExit("mouth %s did not change" % index)
    for index in PRESERVED:
        name = "mouth_%02d.png" % index
        if r1.sha256(working / name) != r1.sha256(FRONT_B1 / "working" / name):
            raise SystemExit("%s is not a byte copy" % name)
    for src in sorted((FRONT_B1 / "working").glob("*.png")):
        if src.name.startswith("mouth_0") and int(src.name[6:8]) in REVISED:
            continue
        if r1.sha256(working / src.name) != r1.sha256(src):
            raise SystemExit("non-mouth or preserved layer changed: %s" % src.name)
    rest = np.array(Image.open(working / "mouth_00.png").convert("RGBA"))
    mapping_mouths = []
    for row in mouths.MOUTH_CLASSES:
        item = dict(row)
        if row["index"] in refined.REFINED_EVIDENCE:
            item["evidence"] = refined.REFINED_EVIDENCE[row["index"]]
            item["revision"] = "Y01-B1-R1 authored repaint"
        else:
            item["revision"] = "unchanged Y01-B1 bytes"
        image = np.array(Image.open(working / row["file"]).convert("RGBA"))
        item["opaque_pixels"] = int(mouths.mask_of(image).sum())
        item["bbox"] = mouths.bbox_of(mouths.mask_of(image))
        item["sha256"] = r1.sha256(working / row["file"])
        if row["index"] in REVISED:
            item["aperture"] = paint_report[row["index"]]["aperture"]
            item["b1_aperture"] = b1_aperture[str(row["index"])]
            item["shading"] = paint_report[row["index"]]["shading"]
            item["upper_rise"] = paint_report[row["index"]]["upper_rise"]
        mapping_mouths.append(item)
    mapping = {
        "character": "yellow_baby_shark",
        "view": "front",
        "stage": "Y01-B1-R1",
        "working_canvas": [2064, 1392],
        "revised_indices": [1, 2, 5, 6],
        "preserved_indices": [0, 3, 4],
        "rest_pose": "mouth_00.png is a byte copy of the Y01-B1 rest smile, which is the R2 mouth_rest layer.",
        "authored_note": (
            "Indices 1, 2, 5 and 6 are authored. The source clips have no open mouth. "
            "No teeth or tongue are drawn. Shading is a top-lit lip and a darker recess, not a flat ring."
        ),
        "source_inventory": b1_mapping.get("source_inventory"),
        "source_hashes": sources,
        "invalid_index_policy": mouths.INVALID_INDEX_POLICY,
        "phoneme_note": "Coverage labels describe the drawing. They are not a verified phoneme set and they are not Baby's verse.",
        "paint_report": {str(key): _jsonable(value) for key, value in paint_report.items()},
        "b1_aperture": b1_aperture,
        "mouths": mapping_mouths,
        "controls_note": "MOUTH_INDEX and MOUTH_VISIBLE expressions are the Y01-B1 expressions. This revision does not edit them.",
        "controls": json.loads((FRONT_B1 / "layer_manifest.json").read_text(encoding="utf-8")).get("controls"),
    }
    refined.validate_mapping(mapping)
    _write_json(FRONT_WORK / "mouth_mapping.json", mapping)
    _write_json(FRONT_WORK / "layer_manifest.json", _manifest(mapping, rest, body))
    _write_json(FRONT_WORK / "rig_build.json", _rig_build())
    _assert_same(kept)
    if prep.verify_sources(prep.source_dir()) != sources:
        raise SystemExit("source package changed during prepare")
    FRONT_WORK.rename(FRONT_R1)


def _jsonable(value):
    if isinstance(value, dict):
        return {str(key): _jsonable(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_jsonable(item) for item in value]
    if isinstance(value, (np.integer,)):
        return int(value)
    if isinstance(value, (np.floating,)):
        return float(value)
    return value


def _manifest(mapping, rest, body):
    b1_manifest = json.loads((FRONT_B1 / "layer_manifest.json").read_text(encoding="utf-8"))
    layers = []
    revised = {row["index"]: row for row in mapping["mouths"]}
    for record in b1_manifest["layers"]:
        copied = dict(record)
        name = copied.get("name", "")
        if name.startswith("mouth_0") and name[6:8].isdigit() and int(name[6:8]) in REVISED:
            row = revised[int(name[6:8])]
            copied["role"] = row["semantic"]
            copied["bounds_working"] = row["bbox"]
            copied["authored_pixels"] = row["opaque_pixels"]
            copied["source"] = "Y01-B1-R1 authored repaint"
        else:
            copied["source"] = "Y01-B1 byte copy"
        layers.append(copied)
    return {
        "character": "yellow_baby_shark",
        "view": "front",
        "stage": "Y01-B1-R1",
        "native_canvas": b1_manifest.get("native_canvas"),
        "working_scale": b1_manifest.get("working_scale"),
        "working_canvas": [2064, 1392],
        "body_and_fins": "Byte copies of the Y01-B1 working layers, which are the Y01-A-R2 layers. Geometry was not rebuilt.",
        "layers": layers,
        "mouths": mapping["mouths"],
        "revised_indices": [1, 2, 5, 6],
        "invalid_index_policy": mouths.INVALID_INDEX_POLICY,
        "controls": b1_manifest.get("controls"),
        "placeholders": b1_manifest.get("placeholders"),
        "source_resolution_limit": "The supplied master is 688x464. Revised mouths are smooth raster curves. They do not add detail to the body.",
        "body_opaque_pixels": int((body[:, :, 3] > 0).sum()),
        "rest_opaque_pixels": int((rest[:, :, 3] > 0).sum()),
    }


def _rig_build():
    timeline = mouths.demo_timeline()
    return {
        "fps": timeline["fps"],
        "demo_frames": timeline["demo_frames"],
        "diagnostic_end_frame": timeline["diagnostic_end_frame"],
        "footage_dir": str(FRONT_R1 / "working"),
        "project_name": AEP_NAME,
        "b1_project": str(B1_AEP),
        "demo_keys": timeline["keys"],
        "invalid_index_policy": mouths.INVALID_INDEX_POLICY,
        "note": "Build relinks a copy of the B1 project. It does not rewrite expressions or keys.",
    }


def build():
    if not (FRONT_R1 / "working" / "mouth_06.png").is_file():
        raise SystemExit("prepare front-b1-r1 first")
    if paths.temporary_reason(FRONT_R1 / "working"):
        raise SystemExit("refusing temporary footage")
    if OUTPUT_FINAL.exists():
        raise SystemExit("refusing to rebuild over %s" % OUTPUT_FINAL)
    r1.verify_snapshot()
    kept = _hashes(_protected())
    if OUTPUT_WORK.exists():
        shutil.rmtree(OUTPUT_WORK)
    renders = OUTPUT_WORK / "renders"
    renders.mkdir(parents=True)
    project = OUTPUT_WORK / AEP_NAME
    scratch_input = Path("/tmp/y01b1r1-build-input.aep")
    if scratch_input.exists():
        scratch_input.unlink()
    shutil.copy2(B1_AEP, scratch_input)
    log_path = OUTPUT_WORK / "build.log"
    try:
        spec = {
            "action": "relink",
            "input_project": str(scratch_input),
            "output_project": str(project),
            "footage_dir": str(FRONT_R1 / "working"),
            "protected_outputs": [str(R2_AEP), str(B1_AEP)],
            "production_roots": [str(ROOT / "output"), str(ROOT / "assets" / "prepared")],
            "relocation_test": False,
            "log": str(log_path),
            "frames": proof_stills(renders),
        }
        paths.validate_relink_spec(spec)
        r1.write_job(spec)
        r1.run_ae("scripts/after_effects/relink_yellow_front_rig.jsx", 3600)
        r1.assert_ae_log(log_path)
    finally:
        if scratch_input.exists():
            scratch_input.unlink()
    if not project.is_file():
        raise SystemExit("R1 project was not written")
    text = log_path.read_text(encoding="utf-8", errors="replace")
    if "mouth_01.png" not in text or "mouth_06.png" not in text:
        raise SystemExit("build log did not record revised mouth footage")
    _assert_same(kept)
    if r1.sha256(B1_AEP) != kept[str(B1_AEP)]:
        raise SystemExit("B1 project changed during build")
    r1.verify_snapshot()
    print("built %s" % project)


def verify_stills():
    out = _out_dir()
    art = out / "renders" / "art"
    hd = out / "renders" / "hd"
    b1_art = B1_DIR / "renders" / "art"
    b1_hd = B1_DIR / "gate" / "b1" / "hd"
    if not (b1_hd / "index_0.png").is_file():
        b1_hd = B1_DIR / "renders" / "hd"
    if not (art / "index_0.png").is_file():
        raise SystemExit("missing build stills")
    report = {}
    report["art_rest_vs_r2"] = _diff(_load(art / "index_0.png"), _load(R2_DIR / "renders" / "neutral_working.png"))
    report["art_off_vs_r2"] = _diff(_load(art / "mouth_off.png"), _load(R2_DIR / "renders" / "art" / "mouth_off.png"))
    report["art_rest_vs_b1"] = _diff(_load(art / "index_0.png"), _load(b1_art / "index_0.png"))
    report["art_off_vs_b1"] = _diff(_load(art / "mouth_off.png"), _load(b1_art / "mouth_off.png"))
    report["hd_rest_vs_b1"] = _diff(_load(hd / "index_0.png"), _load(b1_hd / "index_0.png"))
    report["hd_off_vs_b1"] = _diff(_load(hd / "mouth_off.png"), _load(b1_hd / "mouth_off.png"))
    report["hd_rest_vs_r2"] = _diff(_load(hd / "index_0.png"), _load(R2_DIR / "renders" / "neutral_hd.png"))
    r2_hd_off = R2_DIR / "gate" / "r2" / "mouth_off.png"
    if not r2_hd_off.is_file():
        r2_hd_off = R2_DIR / "renders" / "poses" / "mouth_off.png"
    report["hd_off_vs_r2"] = _diff(_load(hd / "mouth_off.png"), _load(r2_hd_off))
    off = _load(art / "mouth_off.png")
    report["invalid_7_vs_off"] = _diff(_load(art / "invalid_7.png"), off)
    report["invalid_neg1_vs_off"] = _diff(_load(art / "invalid_neg1.png"), off)
    report["fractional_2_5_vs_index_3"] = _diff(_load(art / "fractional_2_5.png"), _load(art / "index_3.png"))
    preserved = {}
    for index in PRESERVED:
        preserved[str(index)] = _diff(_load(art / ("index_%d.png" % index)), _load(b1_art / ("index_%d.png" % index)))
        preserved["hd_%d" % index] = _diff(_load(hd / ("index_%d.png" % index)), _load(b1_hd / ("index_%d.png" % index)))
    report["preserved_vs_b1"] = preserved
    union = _roi_from_layers(REVISED, [FRONT_B1 / "working", FRONT_R1 / "working"])
    outside_rows = {}
    revised_rows = {}
    for index in range(7):
        layer_roi = _roi_from_layers([index], [FRONT_R1 / "working"])
        outside_rows[str(index)] = _outside(_load(art / ("index_%d.png" % index)), off, layer_roi)
    for index in REVISED:
        pair_roi = _roi_from_layers([index], [FRONT_B1 / "working", FRONT_R1 / "working"])
        revised_rows[str(index)] = {
            "art_vs_b1": _outside(_load(art / ("index_%d.png" % index)), _load(b1_art / ("index_%d.png" % index)), pair_roi),
            "hd_vs_b1": _outside(_load(hd / ("index_%d.png" % index)), _load(b1_hd / ("index_%d.png" % index)), _hd_mask(pair_roi)),
            "changed_vs_b1": _diff(_load(art / ("index_%d.png" % index)), _load(b1_art / ("index_%d.png" % index)))["changed_pixels"],
        }
    report["outside_mouth_roi"] = outside_rows
    report["revised_inside_union_roi"] = revised_rows
    report["union_roi_pixels"] = int(union.sum())
    pose_off = _load(hd / "pose_L16_mouth_off.png")
    b1_pose_off = _load(b1_hd / "pose_L16_mouth_off.png")
    report["pose_off_vs_b1"] = _diff(pose_off, b1_pose_off)
    report["pose_on_differs"] = _diff(_load(hd / "pose_L16_mouth1.png"), pose_off)["changed_pixels"] > 0
    report["aperture_art"] = {}
    for index in REVISED:
        # Measure the mouth layer, which is the artwork the comp shows.
        layer = np.array(Image.open(FRONT_R1 / "working" / ("mouth_%02d.png" % index)).convert("RGBA"))
        report["aperture_art"][str(index)] = refined.measure_aperture(layer)
    _write_json(out / "reports" / "still_diff.json", report)
    problems = []
    exact_keys = (
        "art_rest_vs_r2", "art_off_vs_r2", "art_rest_vs_b1", "art_off_vs_b1",
        "hd_rest_vs_b1", "hd_off_vs_b1", "hd_rest_vs_r2", "hd_off_vs_r2",
        "invalid_7_vs_off", "invalid_neg1_vs_off", "fractional_2_5_vs_index_3",
        "pose_off_vs_b1",
    )
    for key in exact_keys:
        if report[key]["max"] > 0:
            problems.append("%s max %s" % (key, report[key]["max"]))
    for key, row in preserved.items():
        if row["max"] > 0:
            problems.append("preserved %s max %s" % (key, row["max"]))
    for index, row in outside_rows.items():
        if row["changed_pixels"] > 0:
            problems.append("outside roi %s %s" % (index, row["changed_pixels"]))
    for index, row in revised_rows.items():
        if row["art_vs_b1"]["changed_pixels"] > 0 or row["hd_vs_b1"]["changed_pixels"] > 0:
            problems.append("revised %s leaked %s" % (index, row))
        if row["changed_vs_b1"] < 100:
            problems.append("revised %s did not change the render" % index)
    if not report["pose_on_differs"]:
        problems.append("fin pose did not show the mouth")
    if problems:
        raise SystemExit("still verification failed: " + "; ".join(problems))
    print("stills match B1 outside the revised mouth art")


def _demo_keys():
    timeline = mouths.demo_timeline()
    found = {}
    for row in timeline["keys"]:
        found[(row["layer"], row["slider"])] = row["keys"]
    return found


def _hold(keys, frame, default):
    value = default
    for key_frame, key_value in keys:
        if key_frame <= frame:
            value = key_value
        else:
            break
    return value


def render_demo():
    out = _out_dir()
    project = out / AEP_NAME
    if not project.is_file():
        raise SystemExit("build the project before the demo")
    r1.verify_snapshot()
    kept = _hashes(_protected() + [project])
    frames = out / "renders" / "demo_frames"
    if frames.exists():
        shutil.rmtree(frames)
    frames.mkdir(parents=True)
    log_path = out / "ae" / "render_demo.log"
    log_path.parent.mkdir(parents=True, exist_ok=True)
    r1.write_job({
        "action": "render",
        "log": str(log_path),
        "footage_dir": str(FRONT_R1 / "working"),
        "protected_outputs": [str(R2_AEP), str(B1_AEP), str(project)],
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
    _encode_demo(frames, out / "MOUTH_RIG_DEMO_R1.mp4", out)
    _assert_same(kept)
    r1.verify_snapshot()
    print("R1 demo encoded")


def _encode_demo(frames, dest, out):
    proof = out / "renders" / "demo_proof"
    proof.mkdir(parents=True, exist_ok=True)
    for frame in (15, 29, 30, 45, 75, 105, 135, 165, 195, 222, 240, 300, 340, 400, 436, 446):
        src = frames / ("frame_%04d.png" % frame)
        if not src.is_file():
            raise SystemExit("missing demo frame %s" % frame)
        shutil.copy2(src, proof / src.name)
    proc = subprocess.run([
        "ffmpeg", "-y", "-v", "error", "-framerate", "30",
        "-i", str(frames / "frame_%04d.png"),
        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "18",
        str(dest),
    ])
    if proc.returncode != 0 or not dest.is_file():
        raise SystemExit("ffmpeg failed")
    stream = _probe(dest)
    if int(stream["width"]) != 1920 or int(stream["height"]) != 1080:
        raise SystemExit("demo size %s" % stream)
    if stream["r_frame_rate"] != "30/1" or int(stream["nb_frames"]) != mouths.DEMO_FRAMES:
        raise SystemExit("demo timing %s" % stream)
    _write_json(out / "reports" / "demo_probe.json", stream)


def _probe(path):
    probe = json.loads(subprocess.check_output([
        "ffprobe", "-v", "error", "-select_streams", "v:0",
        "-show_entries", "stream=width,height,nb_frames,r_frame_rate,duration",
        "-of", "json", str(path),
    ], text=True))
    return probe["streams"][0]


def _caption(image, text):
    rgb = image[:, :, :3] if image.ndim == 3 and image.shape[2] == 4 else image
    canvas = Image.fromarray(np.ascontiguousarray(rgb))
    draw = ImageDraw.Draw(canvas)
    draw.rectangle((0, 0, min(canvas.width, 12 + 11 * len(text)), 28), fill=(255, 255, 255))
    draw.text((8, 6), text, fill=(20, 20, 20))
    return np.array(canvas.convert("RGB"))


def _rgb(image):
    if image.ndim == 3 and image.shape[2] == 4:
        return image[:, :, :3]
    return image


def _comparison_frame(left, right, label):
    """Same full-frame scale and the same enlarged mouth crop for B1 and R1.

    The review frame is 1920x1080. A 1:1 face crop plus a magnified mouth does
    not fit, and the tall opening reaches about y=914. Each side is the full
    HD frame scaled to 944x531, with a 2x nearest-neighbor mouth crop under it.
    The crop is x=780..1160 and y=720..950, which covers the wide smile and the
    tall A with margin.
    """
    canvas = np.full((1080, 1920, 3), REVIEW_BG, np.uint8)
    face_w, face_h = 944, 531
    mouth = (780, 720, 1160, 950)
    mouth_box = ((mouth[2] - mouth[0]) * 2, (mouth[3] - mouth[1]) * 2)

    def place(image, origin_x):
        rgb = _rgb(image)
        face = np.array(Image.fromarray(rgb).resize((face_w, face_h), Image.Resampling.LANCZOS))
        canvas[36:36 + face_h, origin_x:origin_x + face_w] = face
        crop = rgb[mouth[1]:mouth[3], mouth[0]:mouth[2]]
        enlarged = np.array(Image.fromarray(crop).resize(mouth_box, Image.Resampling.NEAREST))
        top = 36 + face_h + 8
        left_x = origin_x + (face_w - mouth_box[0]) // 2
        canvas[top:top + mouth_box[1], left_x:left_x + mouth_box[0]] = enlarged

    place(left, 12)
    place(right, 964)
    return _caption(canvas, label)


def render_comparison():
    out = _out_dir()
    r1_frames = out / "renders" / "demo_frames"
    if not (r1_frames / "frame_0000.png").is_file():
        raise SystemExit("render the R1 demo before the comparison")
    if not (out / "MOUTH_RIG_DEMO_R1.mp4").is_file():
        raise SystemExit("R1 demo mp4 is missing")
    r1.verify_snapshot()
    project = out / AEP_NAME
    kept = _hashes(_protected() + [project, B1_AEP])
    b1_frames = out / "renders" / "b1_demo_frames"
    if b1_frames.exists():
        shutil.rmtree(b1_frames)
    b1_frames.mkdir(parents=True)
    log_path = out / "ae" / "render_b1_demo.log"
    r1.write_job({
        "action": "render",
        "log": str(log_path),
        "footage_dir": str(FRONT_B1 / "working"),
        "protected_outputs": [str(R2_AEP), str(B1_AEP), str(project)],
        "production_roots": [str(ROOT / "output"), str(ROOT / "assets" / "prepared")],
        "projects": [{
            "path": str(B1_AEP),
            "frame_range": {
                "comp": "YB_FRONT_DEMO",
                "dir": str(b1_frames),
                "prefix": "frame_",
                "start": 0,
                "end": mouths.DEMO_FRAMES,
            },
        }],
    })
    r1.run_ae("scripts/after_effects/relink_yellow_front_rig.jsx", 7200)
    r1.assert_ae_log(log_path)
    comp_frames = out / "renders" / "comparison_frames"
    if comp_frames.exists():
        shutil.rmtree(comp_frames)
    comp_frames.mkdir(parents=True)
    keys = _demo_keys()
    names = ["0 REST", "1 WIDE", "2 O", "3 SLIT", "4 CONSONANT", "5 SMILE", "6 TALL A"]
    for frame in range(mouths.DEMO_FRAMES):
        left = _load(b1_frames / ("frame_%04d.png" % frame))
        right = _load(r1_frames / ("frame_%04d.png" % frame))
        visible = _hold(keys[("FACIAL_CONTROL", "MOUTH_VISIBLE")], frame, 100)
        index = _hold(keys[("FACIAL_CONTROL", "MOUTH_INDEX")], frame, 0)
        if visible < 50:
            shown = "MOUTH OFF"
        else:
            rounded = int(mouths.js_round(index))
            shown = names[rounded] if 0 <= rounded <= 6 else ("INVALID %s" % index)
        phase = "DIAGNOSTIC" if frame < 250 else "RHYTHM"
        label = "B1 | R1   %s   %s   synthetic cues, not lip-sync" % (phase, shown)
        Image.fromarray(_comparison_frame(left, right, label)).save(comp_frames / ("frame_%04d.png" % frame))
        if frame % 50 == 0:
            print("comparison frame %s" % frame)
    dest = out / "B1_B1R1_COMPARISON.mp4"
    proc = subprocess.run([
        "ffmpeg", "-y", "-v", "error", "-framerate", "30",
        "-i", str(comp_frames / "frame_%04d.png"),
        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "18",
        str(dest),
    ])
    if proc.returncode != 0 or not dest.is_file():
        raise SystemExit("comparison ffmpeg failed")
    stream = _probe(dest)
    if int(stream["width"]) != 1920 or int(stream["height"]) != 1080 or int(stream["nb_frames"]) != 450:
        raise SystemExit("comparison probe %s" % stream)
    if stream["r_frame_rate"] != "30/1":
        raise SystemExit("comparison fps %s" % stream)
    _write_json(out / "reports" / "comparison_probe.json", stream)
    reclaimed = _directory_bytes(r1_frames) + _directory_bytes(b1_frames) + _directory_bytes(comp_frames)
    shutil.rmtree(r1_frames)
    shutil.rmtree(b1_frames)
    shutil.rmtree(comp_frames)
    _write_json(out / "reports" / "scratch_reclaimed.json", {"demo_and_comparison_frames_bytes": reclaimed})
    _assert_same(kept)
    r1.verify_snapshot()
    print("comparison encoded, reclaimed %s bytes" % reclaimed)


def _directory_bytes(folder):
    total = 0
    if not Path(folder).exists():
        return 0
    for path in Path(folder).rglob("*"):
        if path.is_file():
            total += path.stat().st_size
    return total


def relocation_test():
    project = _out_dir() / AEP_NAME
    if not project.is_file():
        raise SystemExit("missing project for relocation")
    r1.verify_snapshot()
    kept = _hashes(_protected() + [project])
    isolated = Path("/tmp/y01b1r1-isolated-reloc").resolve()
    if isolated.exists():
        shutil.rmtree(isolated)
    footage = isolated / "footage"
    footage.mkdir(parents=True)
    for src in sorted((FRONT_R1 / "working").glob("*.png")):
        shutil.copy2(src, footage / src.name)
    shutil.copy2(project, isolated / "input.aep")
    refused = _out_dir() / "must_not_save.aep"
    if refused.exists():
        refused.unlink()
    log_path = isolated / "refuse.log"
    r1.write_job({
        "action": "relink",
        "input_project": str(isolated / "input.aep"),
        "output_project": str(refused),
        "footage_dir": str(footage),
        "protected_outputs": [str(R2_AEP), str(B1_AEP), str(project)],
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
        "protected_outputs": [str(R2_AEP), str(B1_AEP), str(project)],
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
    note.write_text("refusal_contains_ERROR=1\nisolated_output_removed=1\n", encoding="utf-8")
    shutil.rmtree(isolated)
    if isolated.exists():
        raise SystemExit("isolated relocation scratch was not removed")
    _assert_same(kept)
    r1.verify_snapshot()
    print("relocation test passed and scratch removed")


def promote():
    if OUTPUT_FINAL.exists():
        raise SystemExit("refusing to replace %s" % OUTPUT_FINAL)
    if not (OUTPUT_WORK / AEP_NAME).is_file():
        raise SystemExit("nothing to promote")
    if not (OUTPUT_WORK / "MOUTH_RIG_DEMO_R1.mp4").is_file():
        raise SystemExit("R1 demo is missing; not promoting")
    if not (OUTPUT_WORK / "B1_B1R1_COMPARISON.mp4").is_file():
        raise SystemExit("comparison is missing; not promoting")
    OUTPUT_WORK.rename(OUTPUT_FINAL)
    print("promoted %s" % OUTPUT_FINAL)


def gate():
    project = OUTPUT_FINAL / AEP_NAME
    if not project.is_file():
        raise SystemExit("missing promoted project")
    r1.verify_snapshot()
    kept = _hashes(_protected() + [project])
    before = r1.sha256(project)
    gate_dir = OUTPUT_FINAL / "gate" / "b1r1"
    if gate_dir.exists():
        shutil.rmtree(gate_dir)
    gate_dir.mkdir(parents=True)
    log_path = OUTPUT_FINAL / "gate" / "reopen.log"
    if log_path.exists():
        log_path.unlink()
    frames = list(proof_stills(gate_dir))
    for frame in (15, 45, 75, 105, 135, 165, 195, 222, 240, 300, 436, 446):
        frames.append({"comp": "YB_FRONT_DEMO", "file": str(gate_dir / ("demo_%04d.png" % frame)), "frame": frame})
    r1.write_job({
        "action": "gate",
        "log": str(log_path),
        "footage_dir": str(FRONT_R1 / "working"),
        "protected_outputs": [str(R2_AEP), str(B1_AEP), str(project)],
        "production_roots": [str(ROOT / "output"), str(ROOT / "assets" / "prepared")],
        "projects": [{"path": str(project), "frames": frames}],
    })
    r1.run_ae("scripts/after_effects/relink_yellow_front_rig.jsx", 3600)
    text = r1.assert_ae_log(log_path)
    if "missing=1" in text or "temporary footage" in text.lower() or "/tmp/" in text or "/var/folders/" in text or ".work/" in text:
        raise SystemExit("gate found missing or temporary footage")
    if "missing=0" not in text:
        raise SystemExit("gate did not report missing=0")
    if r1.sha256(project) != before:
        raise SystemExit("gate changed the R1 project")
    _assert_same(kept)
    r1.verify_snapshot()
    print("gate passed")


def _hstack(images):
    height = max(image.shape[0] for image in images)
    width = sum(image.shape[1] for image in images)
    canvas = np.full((height, width, 3), REVIEW_BG, np.uint8)
    x = 0
    for image in images:
        rgb = image[:, :, :3] if image.ndim == 3 and image.shape[2] == 4 else image
        canvas[: rgb.shape[0], x:x + rgb.shape[1]] = rgb
        x += rgb.shape[1]
    return canvas


def _fit_row(images, width):
    row = _hstack(images)
    if row.shape[1] == width:
        return row
    height = max(1, int(round(row.shape[0] * width / float(row.shape[1]))))
    return np.array(Image.fromarray(row).resize((width, height), Image.Resampling.LANCZOS))


def assemble():
    out = OUTPUT_FINAL if OUTPUT_FINAL.is_dir() else OUTPUT_WORK
    gate = out / "gate" / "b1r1" / "hd"
    b1_hd = B1_DIR / "gate" / "b1" / "hd"
    if not (gate / "index_0.png").is_file():
        raise SystemExit("gate stills are missing")
    if not (b1_hd / "index_0.png").is_file():
        raise SystemExit("B1 gate stills are missing")
    mapping = json.loads((FRONT_R1 / "mouth_mapping.json").read_text(encoding="utf-8"))
    panels = []
    crops = []
    for index in range(7):
        image = _load(gate / ("index_%d.png" % index))
        label = "%d %s" % (index, mapping["mouths"][index]["semantic"])
        panels.append(_caption(image, label))
        crops.append(_caption(image[720:980, 760:1160], label))
    off = _load(gate / "mouth_off.png")
    panels.append(_caption(off, "mouth off"))
    crops.append(_caption(off[720:980, 760:1160], "mouth off"))
    sheet_top = _hstack(panels[:4])
    sheet_bot = _hstack(panels[4:])
    if sheet_bot.shape[1] < sheet_top.shape[1]:
        pad = np.full((sheet_bot.shape[0], sheet_top.shape[1] - sheet_bot.shape[1], 3), REVIEW_BG, np.uint8)
        sheet_bot = np.concatenate([sheet_bot, pad], axis=1)
    close = _fit_row(crops, sheet_top.shape[1])
    contact = np.concatenate([sheet_top, sheet_bot, close], axis=0)
    Image.fromarray(contact).save(out / "MOUTH_CONTACT_SHEET.png")
    Image.fromarray(_hstack(crops)).save(out / "MOUTH_CLOSEUP_SHEET.png")
    pairs = []
    close_pairs = []
    order = [1, 2, 5, 6, 0, 3, 4]
    for index in order:
        before = _load(b1_hd / ("index_%d.png" % index))
        after = _load(gate / ("index_%d.png" % index))
        pairs.append(_hstack([
            _caption(before, "B1 %d" % index),
            _caption(after, "R1 %d" % index),
        ]))
        close_pairs.append(_hstack([
            _caption(before[720:980, 760:1160], "B1 %d" % index),
            _caption(after[720:980, 760:1160], "R1 %d" % index),
        ]))
    before_off = _load(b1_hd / "mouth_off.png")
    pairs.append(_hstack([_caption(before_off, "B1 off"), _caption(off, "R1 off")]))
    close_pairs.append(_hstack([
        _caption(before_off[720:980, 760:1160], "B1 off"),
        _caption(off[720:980, 760:1160], "R1 off"),
    ]))
    Image.fromarray(np.concatenate(pairs, axis=0)).save(out / "B1_R1_FULL_COMPARE.png")
    Image.fromarray(np.concatenate(close_pairs, axis=0)).save(out / "B1_R1_CLOSEUP_COMPARE.png")
    r2_hd = _load(R2_DIR / "renders" / "neutral_hd.png")
    Image.fromarray(_hstack([
        _caption(r2_hd, "R2 rest"),
        _caption(_load(b1_hd / "index_0.png"), "B1 rest"),
        _caption(_load(gate / "index_0.png"), "R1 rest"),
    ])).save(out / "REST_COMPARE.png")
    r2_off = _load(R2_DIR / "gate" / "r2" / "mouth_off.png")
    Image.fromarray(_hstack([
        _caption(r2_off, "R2 mouth off"),
        _caption(before_off, "B1 mouth off"),
        _caption(off, "R1 mouth off"),
    ])).save(out / "MOUTH_OFF_COMPARE.png")
    _write_reports(out, mapping)
    _checksums(out)
    print("assembled %s" % out)


def _write_reports(out, mapping):
    diff = json.loads((out / "reports" / "still_diff.json").read_text(encoding="utf-8"))
    probe = json.loads((out / "reports" / "demo_probe.json").read_text(encoding="utf-8"))
    comparison = json.loads((out / "reports" / "comparison_probe.json").read_text(encoding="utf-8"))
    gate_text = (out / "gate" / "reopen.log").read_text(encoding="utf-8", errors="replace")
    scratch = json.loads((out / "reports" / "scratch_reclaimed.json").read_text(encoding="utf-8"))
    lines = [
        "# Y01-B1-R1 QA",
        "",
        "Candidate. Indices 1, 2, 5 and 6 were repainted. Indices 0, 3 and 4 are the Y01-B1 bytes. This is not an artistic approval and it is not a phoneme transcription.",
        "",
        "The source clips contain no open mouth. Teeth and tongue were not drawn and were not proposed as a separate design. The source does not show them.",
        "",
        "## Mouths",
        "",
    ]
    for row in mapping["mouths"]:
        extra = ""
        if "aperture" in row:
            extra = " Aperture %sx%s area %s. B1 aperture %s." % (
                row["aperture"]["width"], row["aperture"]["height"], row["aperture"]["area"],
                row.get("b1_aperture"),
            )
        lines.append("%s. %s — %s. %s%s" % (row["index"], row["semantic"], row["revision"], row["evidence"], extra))
    lines.extend([
        "",
        "Invalid index policy: %s" % mapping["invalid_index_policy"],
        "",
        "Aperture width, height and area count pixels with alpha above 200, red below 156 and green below 68. That is the dark recess. The Y01-B1 fills are nearly the same pink as the lip, so the same measure reports a very small B1 area. The R1 areas are the openings that read as holes.",
        "",
        "The on-screen demo label still says Y01-B1. The label expression was not edited. The comparison video adds its own B1 | R1 label.",
        "",
        "## Pixels",
        "",
        "Rest, mouth-off, indices 0, 3 and 4, and the moved mouth-off fin pose match the earlier renders with max difference 0. Revised renders differ only inside the dilated union of the B1 and R1 mouth alphas.",
        "",
        "```",
        json.dumps(diff, indent=2),
        "```",
        "",
        "## Demo",
        "",
        "MOUTH_RIG_DEMO_R1.mp4 is 1920x1080, 30 fps, 450 frames. Probe: `%s`." % json.dumps(probe),
        "B1_B1R1_COMPARISON.mp4 uses the same cue keys, body and fin poses, and framing. Probe: `%s`." % json.dumps(comparison),
        "Both are synthetic holds. They are not lip-sync and they are not Baby's verse.",
        "Frame files removed after encode. Bytes reclaimed: %s." % scratch.get("demo_and_comparison_frames_bytes"),
        "",
        "Relocation: a copy was opened against footage outside the production tree. The production relink refused it. An isolated relink wrote only inside that disposable tree, which was then deleted.",
        "",
        "## Limits",
        "",
        "The master is 688x464, so the body cannot gain detail. The revised mouths are smooth authored curves. They are darker inside than the flat B1 fills, and they are still drawings, not observed poses. Index 2 is round. Index 6 is taller than index 2. Index 5 follows the upturned smile more than index 1. Index 1 is the wide opening.",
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
        lines.append(tests_path.read_text(encoding="utf-8")[-5000:])
        lines.append("```")
    else:
        lines.append("Test log was not written.")
    lines.append("")
    (out / "QA_REPORT.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    repro = [
        "# Y01-B1-R1 reproducibility",
        "",
        "Python 3, Pillow, OpenCV, NumPy, After Effects 2026, ffmpeg. Sources stay in assets/source/yellow-video or YELLOW_SOURCE_DIR. B1 layers stay in assets/prepared/yellow/front-b1. R2 layers stay in assets/prepared/yellow/front-r2.",
        "",
        "The work directory is output/Y01-B1-R1.work. The shared relink script treats a path named .staging as temporary, so this revision does not use that suffix. promote renames the work directory onto output/Y01-B1-R1.",
        "",
        "```",
        "python3 scripts/qa/test_yellow_front.py",
        "python3 scripts/qa/test_yellow_front_r1.py",
        "python3 scripts/qa/test_yellow_front_r2.py",
        "python3 scripts/qa/test_yellow_mouth_b1.py",
        "python3 scripts/qa/test_yellow_mouth_b1_r1.py",
        "python3 scripts/qa/yellow_front_b1_r1.py prepare",
        "python3 scripts/qa/yellow_front_b1_r1.py build",
        "python3 scripts/qa/yellow_front_b1_r1.py verify-stills",
        "python3 scripts/qa/yellow_front_b1_r1.py render-demo",
        "python3 scripts/qa/yellow_front_b1_r1.py render-comparison",
        "python3 scripts/qa/yellow_front_b1_r1.py relocation-test",
        "python3 scripts/qa/yellow_front_b1_r1.py promote",
        "python3 scripts/qa/yellow_front_b1_r1.py gate",
        "python3 scripts/qa/yellow_front_b1_r1.py assemble",
        "```",
        "",
        "prepare writes assets/prepared/yellow/front-b1-r1. build saves a relinked copy of the B1 project. It does not save the B1 project.",
        "",
    ]
    (out / "REPRODUCIBILITY.md").write_text("\n".join(repro), encoding="utf-8")
    shutil.copy2(FRONT_R1 / "mouth_mapping.json", out / "mouth_mapping.json")
    shutil.copy2(FRONT_R1 / "layer_manifest.json", out / "reports" / "layer_manifest.json")


def _checksums(out):
    names = [
        "MOUTH_RIG_DEMO_R1.mp4",
        "B1_B1R1_COMPARISON.mp4",
        "MOUTH_CONTACT_SHEET.png",
        "MOUTH_CLOSEUP_SHEET.png",
        "B1_R1_FULL_COMPARE.png",
        "B1_R1_CLOSEUP_COMPARE.png",
        "REST_COMPARE.png",
        "MOUTH_OFF_COMPARE.png",
        "QA_REPORT.md",
        "REPRODUCIBILITY.md",
        "mouth_mapping.json",
        "reports/layer_manifest.json",
        "reports/still_diff.json",
        "reports/demo_probe.json",
        "reports/comparison_probe.json",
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
        "scripts/qa/test_yellow_mouth_b1_r1.py",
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
        "render-comparison": render_comparison,
        "relocation-test": relocation_test,
        "promote": promote,
        "gate": gate,
        "assemble": assemble,
        "tests": tests,
    }
    if len(argv) != 2 or argv[1] not in commands:
        print("usage: yellow_front_b1_r1.py {%s}" % "|".join(commands))
        return 2
    commands[argv[1]]()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
