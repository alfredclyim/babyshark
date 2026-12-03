"""Y01-B2 driver: gaze and blink on the Y01-B1-R1 mouth rig.

The B1-R1 project is copied. Mouths, fins, and the body pivot stay as they
are. Commands: prepare, build, verify-stills, render-demo, relocation-test,
promote, gate, tests, assemble, package.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parent))
import yellow_eye_shapes as eyes
import yellow_front_paths as paths
import yellow_front_r1 as r1


ROOT = Path(__file__).resolve().parents[2]
FRONT_R1 = ROOT / "assets" / "prepared" / "yellow" / "front-b1-r1"
FRONT_B2 = ROOT / "assets" / "prepared" / "yellow" / "front-b2"
FRONT_WORK = ROOT / "assets" / "prepared" / "yellow" / "front-b2.work"
OUTPUT_WORK = ROOT / "output" / "Y01-B2.work"
OUTPUT_FINAL = ROOT / "output" / "Y01-B2"
R1_DIR = ROOT / "output" / "Y01-B1-R1"
R1_AEP = R1_DIR / "YellowBabyShark_MouthRig_R1.aep"
B1_AEP = ROOT / "output" / "Y01-B1" / "YellowBabyShark_MouthRig.aep"
R2_AEP = ROOT / "output" / "Y01-A-R2" / "YellowBabyShark_FrontRig_R2.aep"
AEP_NAME = "YellowBabyShark_EyeRig.aep"
HD_ORIGIN = (72, 156)
REVIEW_BG = (217, 217, 217)
GAZE = (
    ("gaze_L", -1, 0, 100),
    ("gaze_R", 1, 0, 100),
    ("gaze_U", 0, -1, 100),
    ("gaze_D", 0, 1, 100),
    ("gaze_UL", -1, -1, 100),
    ("gaze_UR", 1, -1, 100),
    ("gaze_DL", -1, 1, 100),
    ("gaze_DR", 1, 1, 100),
)
ART_GAZE = ("gaze_L", "gaze_R", "gaze_U", "gaze_D")
BLINKS = (
    ("blink_both", {"both": 100}),
    ("blink_left", {"left": 100}),
    ("blink_right", {"right": 100}),
    ("blink_half", {"both": 50}),
)
DEMO_PROOF_FRAMES = (8, 24, 40, 56, 72, 88, 104, 120, 136, 160, 190, 220, 250, 300, 340, 400)
ZIP_NAME = "babyshark-y01-b2-review.zip"


def _out_dir():
    if (OUTPUT_FINAL / AEP_NAME).is_file():
        return OUTPUT_FINAL
    return OUTPUT_WORK


def _hashes(paths_in):
    return {str(path): r1.sha256(path) for path in paths_in if Path(path).is_file()}


def _protected():
    files = [R2_AEP, B1_AEP, R1_AEP]
    for folder in (
        FRONT_R1 / "working",
        ROOT / "assets" / "prepared" / "yellow" / "front-b1" / "working",
        ROOT / "assets" / "prepared" / "yellow" / "front-r2" / "working",
    ):
        files.extend(sorted(folder.glob("*.png")))
    return files


def _assert_same(before):
    for path, digest in before.items():
        if r1.sha256(path) != digest:
            raise SystemExit("protected file changed: %s" % path)


def _write_json(path, payload):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")


def _load(path):
    return np.array(Image.open(path))


def _channels(left, right):
    if left.shape[:2] != right.shape[:2]:
        raise SystemExit("shape %s vs %s" % (left.shape, right.shape))
    if left.ndim == 2:
        return left, right
    count = min(left.shape[-1], right.shape[-1])
    return left[:, :, :count], right[:, :, :count]


def _diff(left, right):
    a, b = _channels(left, right)
    delta = np.abs(a.astype(np.int16) - b.astype(np.int16))
    changed = np.any(delta > 0, axis=-1) if delta.ndim == 3 else delta > 0
    return {
        "max": int(delta.max()),
        "mean": round(float(delta.mean()), 6),
        "changed_pixels": int(changed.sum()),
    }


def _outside(left, right, roi):
    a, b = _channels(left, right)
    delta = np.abs(a.astype(np.int16) - b.astype(np.int16))
    changed = np.any(delta > 0, axis=-1) if delta.ndim == 3 else delta > 0
    outside = changed & ~roi
    hidden = ~roi
    return {
        "max": int(delta[hidden].max()) if np.any(hidden) else 0,
        "changed_pixels": int(outside.sum()),
    }


def _sliders(mouth_index=None, visible=None, fins=None, body=None, eyes=None):
    eyes = eyes or {}
    facial = {
        "EYE_LOOK_X": eyes.get("x", 0),
        "EYE_LOOK_Y": eyes.get("y", 0),
        "EYE_LOOK_AMOUNT": eyes.get("amount", 0),
        "BLINK_BOTH": eyes.get("both", 0),
        "BLINK_LEFT": eyes.get("left", 0),
        "BLINK_RIGHT": eyes.get("right", 0),
    }
    if mouth_index is not None:
        facial["MOUTH_INDEX"] = mouth_index
    if visible is not None:
        facial["MOUTH_VISIBLE"] = visible
    sliders = []
    for name, value in facial.items():
        sliders.append({"comp": "YB_ART_MASTER", "control": "FACIAL_CONTROL", "name": name, "value": value})
    for name, value in (fins or {}).items():
        sliders.append({"comp": "YB_ART_MASTER", "control": "FIN_CONTROL", "name": name, "value": value})
    for name, value in (body or {}).items():
        sliders.append({"comp": "YB_ART_MASTER", "control": "BODY_CONTROL", "name": name, "value": value})
    return sliders


def proof_requests(prefix):
    """prefix is a directory. Build passes a relative directory. Gate passes an absolute one."""
    rows = []

    def add(comp, name, **kwargs):
        rows.append({
            "comp": comp,
            "file": str(Path(prefix) / name),
            "frame": 0,
            "sliders": _sliders(**kwargs),
        })

    add("YB_ART_MASTER", "art/index_0.png", mouth_index=0, visible=100)
    add("YB_ART_MASTER", "art/mouth_off.png", mouth_index=0, visible=0)
    for name, x_value, y_value, amount in GAZE:
        if name in ART_GAZE:
            add("YB_ART_MASTER", "art/%s.png" % name, mouth_index=0, visible=100, eyes={"x": x_value, "y": y_value, "amount": amount})
    for name, blink in BLINKS:
        add("YB_ART_MASTER", "art/%s.png" % name, mouth_index=0, visible=100, eyes=blink)
    for index in range(7):
        add("YB_FRONT_NEUTRAL", "hd/index_%d.png" % index, mouth_index=index, visible=100)
    add("YB_FRONT_NEUTRAL", "hd/mouth_off.png", mouth_index=0, visible=0)
    add("YB_FRONT_NEUTRAL", "hd/invalid_7.png", mouth_index=7, visible=100)
    add("YB_FRONT_NEUTRAL", "hd/pose_L16_mouth1.png", mouth_index=1, visible=100, fins={"FIN_L_ANGLE": 16})
    for name, x_value, y_value, amount in GAZE:
        add(
            "YB_FRONT_NEUTRAL",
            "hd/%s.png" % name,
            mouth_index=0,
            visible=100,
            eyes={"x": x_value, "y": y_value, "amount": amount},
        )
    for name, blink in BLINKS:
        add("YB_FRONT_NEUTRAL", "hd/%s.png" % name, mouth_index=0, visible=100, eyes=blink)
    add(
        "YB_FRONT_NEUTRAL",
        "hd/combo.png",
        mouth_index=1,
        visible=100,
        eyes={"x": -1, "amount": 100},
        fins={"FIN_L_ANGLE": 12, "FIN_R_ANGLE": -8, "DORSAL_SWAY": 6},
        body={"BODY_Y": -16, "BODY_X": 12, "BODY_ROTATION": 4},
    )
    return rows


def _bbox(image):
    ys, xs = np.where(image[:, :, 3] > 0)
    if len(xs) == 0:
        raise SystemExit("eye layer is empty")
    return [int(xs.min()), int(ys.min()), int(xs.max() - xs.min() + 1), int(ys.max() - ys.min() + 1)]


def _layer_record(name, filename, image, role):
    return {
        "name": name,
        "file_working": filename,
        "parent": "BODY_PIVOT",
        "role": role,
        "source": "Y01-B2, split from the painted eyes on the Y01-B1-R1 body",
        "bounds_working": _bbox(image),
        "opaque_pixels": int(np.count_nonzero(image[:, :, 3] > 0)),
    }


def prepare():
    if FRONT_B2.exists():
        raise SystemExit("front-b2 already exists; refusing to replace it")
    if not R1_AEP.is_file():
        raise SystemExit("missing B1-R1 project")
    if not (FRONT_R1 / "working" / "body.png").is_file():
        raise SystemExit("missing B1-R1 body")
    if paths.temporary_reason(FRONT_R1 / "working"):
        raise SystemExit("B1-R1 footage path looks temporary")
    r1.verify_snapshot()
    kept = _hashes(_protected())
    if FRONT_WORK.exists():
        shutil.rmtree(FRONT_WORK)
    try:
        _prepare_body()
    except BaseException:
        if FRONT_WORK.exists() and not FRONT_B2.exists():
            shutil.rmtree(FRONT_WORK)
        raise
    _assert_same(kept)
    r1.verify_snapshot()
    print("prepared %s" % FRONT_B2)


def _prepare_body():
    working = FRONT_WORK / "working"
    working.mkdir(parents=True)
    for src in sorted((FRONT_R1 / "working").glob("*.png")):
        shutil.copy2(src, working / src.name)
    original = np.array(Image.open(FRONT_R1 / "working" / "body.png").convert("RGBA"))
    prepared = eyes.prepare_eyes(original)
    if len(prepared["masks"]) != 2:
        raise SystemExit("expected two pupils, found %s" % len(prepared["masks"]))
    rest = eyes.composite_iris(prepared["socket"], prepared["iris"], 0, 0)
    rest_delta = int(np.abs(rest.astype(np.int16) - original.astype(np.int16)).max())
    if rest_delta != 0:
        raise SystemExit("rest iris does not reconstruct the body")
    Image.fromarray(prepared["socket"]).save(working / "body.png")
    Image.fromarray(prepared["iris"]).save(working / "iris.png")
    Image.fromarray(prepared["lids"][0]).save(working / "eyelid_left.png")
    Image.fromarray(prepared["lids"][1]).save(working / "eyelid_right.png")
    for src in sorted((FRONT_R1 / "working").glob("*.png")):
        if src.name == "body.png":
            if r1.sha256(working / src.name) == r1.sha256(src):
                raise SystemExit("socket body is identical to the B1-R1 body")
            continue
        if r1.sha256(working / src.name) != r1.sha256(src):
            raise SystemExit("non-body layer changed: %s" % src.name)
    metrics = {
        "pupil_count": 2,
        "areas": prepared["areas"],
        "limits": prepared["limits"],
        "boxes": {"left": prepared["boxes"][0], "right": prepared["boxes"][1]},
        "travels": {"left": prepared["travels"][0], "right": prepared["travels"][1]},
        "fill_colors": prepared["fill_colors"],
        "lid_colors": prepared["lid_colors"],
        "rest_max_diff": rest_delta,
        "side_order": ["image-left", "image-right"],
        "blink_sliders": ["BLINK_LEFT", "BLINK_RIGHT"],
        "gaze": "integer pixel shift of the opaque iris",
        "blink": "top-down wipe of a skin-colored cover; blink 0 adds no pixels",
        "sha256": {
            "body.png": r1.sha256(working / "body.png"),
            "iris.png": r1.sha256(working / "iris.png"),
            "eyelid_left.png": r1.sha256(working / "eyelid_left.png"),
            "eyelid_right.png": r1.sha256(working / "eyelid_right.png"),
        },
    }
    _write_json(FRONT_WORK / "eye_metrics.json", metrics)
    manifest = json.loads((FRONT_R1 / "layer_manifest.json").read_text(encoding="utf-8"))
    manifest["stage"] = "Y01-B2"
    manifest["body_and_fins"] = (
        "Non-body layers are byte copies of Y01-B1-R1. body.png is the eye socket. "
        "iris.png and the eyelids are split from the painted eyes."
    )
    for layer in manifest["layers"]:
        if layer.get("name") == "body":
            layer["role"] = "body, belly, nostrils, eye sockets"
            layer["source"] = "Y01-B2 socket over the Y01-B1-R1 body"
    manifest["layers"].extend([
        _layer_record("iris", "iris.png", prepared["iris"], "both pupils and highlights, shifted for gaze"),
        _layer_record("eyelid_left", "eyelid_left.png", prepared["lids"][0], "image-left blink cover"),
        _layer_record("eyelid_right", "eyelid_right.png", prepared["lids"][1], "image-right blink cover"),
    ])
    _write_json(FRONT_WORK / "layer_manifest.json", manifest)
    shutil.copy2(FRONT_R1 / "mouth_mapping.json", FRONT_WORK / "mouth_mapping.json")
    FRONT_WORK.rename(FRONT_B2)


def _metrics():
    return json.loads((FRONT_B2 / "eye_metrics.json").read_text(encoding="utf-8"))


def _job_eyes():
    metrics = _metrics()
    timeline = eyes.demo_timeline()
    return metrics, timeline


def build():
    if not (FRONT_B2 / "working" / "iris.png").is_file():
        raise SystemExit("prepare front-b2 first")
    if paths.temporary_reason(FRONT_B2 / "working"):
        raise SystemExit("refusing temporary footage")
    if OUTPUT_FINAL.exists():
        raise SystemExit("refusing to rebuild over %s" % OUTPUT_FINAL)
    r1.verify_snapshot()
    kept = _hashes(_protected())
    if OUTPUT_WORK.exists():
        shutil.rmtree(OUTPUT_WORK)
    (OUTPUT_WORK / "renders").mkdir(parents=True)
    project = OUTPUT_WORK / AEP_NAME
    scratch_input = Path("/tmp/y01b2-build-input.aep")
    if scratch_input.exists():
        scratch_input.unlink()
    shutil.copy2(R1_AEP, scratch_input)
    log_path = OUTPUT_WORK / "build.log"
    metrics, timeline = _job_eyes()
    try:
        r1.write_job({
            "action": "build_eyes",
            "input_project": str(scratch_input),
            "output_project": str(project),
            "footage_dir": str(FRONT_B2 / "working"),
            "protected_outputs": [str(R2_AEP), str(B1_AEP), str(R1_AEP)],
            "canvas": [2064, 1392],
            "fps": timeline["fps"],
            "duration_frames": timeline["demo_frames"],
            "gaze_end_frame": timeline["gaze_end_frame"],
            "blink_end_frame": timeline["blink_end_frame"],
            "limits": metrics["limits"],
            "boxes": metrics["boxes"],
            "demo_keys": timeline["keys"],
            "log": str(log_path),
            "stills": proof_requests("renders"),
        })
        r1.run_ae("scripts/after_effects/build_yellow_eye_rig.jsx", 3600)
        text = r1.assert_ae_log(log_path)
    finally:
        if scratch_input.exists():
            scratch_input.unlink()
    if not project.is_file():
        raise SystemExit("eye project was not written")
    if "iris.png" not in text or "eyelid_left.png" not in text or "FOOTAGE_COUNT missing=0" not in text:
        raise SystemExit("build log did not record the eye footage")
    _assert_same(kept)
    r1.verify_snapshot()
    print("built %s" % project)


def _box_roi(shape, boxes, pad):
    mask = np.zeros(shape[:2], np.bool_)
    height, width = shape[:2]
    for box in boxes:
        x, y, w, h = [int(value) for value in box]
        x0 = max(0, x - pad)
        y0 = max(0, y - pad)
        x1 = min(width, x + w + pad)
        y1 = min(height, y + h + pad)
        mask[y0:y1, x0:x1] = True
    return mask


def _dark_count(image, box):
    x, y, w, h = [int(value) for value in box]
    crop = image[y:y + h, x:x + w, :3]
    return int((crop.max(axis=2) < 45).sum())


def _box_max(left, right, box):
    x, y, w, h = [int(value) for value in box]
    a, b = _channels(left[y:y + h, x:x + w], right[y:y + h, x:x + w])
    return int(np.abs(a.astype(np.int16) - b.astype(np.int16)).max())


def _upper_fraction(before, after, box):
    x, y, w, h = [int(value) for value in box]
    a, b = _channels(before[y:y + h, x:x + w], after[y:y + h, x:x + w])
    changed = np.any(np.abs(a.astype(np.int16) - b.astype(np.int16)) > 0, axis=-1)
    total = int(changed.sum())
    if total < 20:
        return 0.0, total
    rows = np.where(changed)[0]
    upper = int((rows < int(round(h * 0.62))).sum())
    return upper / float(total), total


def _hd_box(box):
    return [box[0] - HD_ORIGIN[0], box[1] - HD_ORIGIN[1], box[2], box[3]]


def _accept(still_root):
    art = Path(still_root) / "art"
    hd = Path(still_root) / "hd"
    b1_art = R1_DIR / "renders" / "art"
    b1_hd = R1_DIR / "renders" / "hd"
    metrics = _metrics()
    boxes = [metrics["boxes"]["left"], metrics["boxes"]["right"]]
    limits = metrics["limits"]
    pad = max(int(limits["max_x"]), int(limits["max_up"]), int(limits["max_down"])) + 20
    report = {"limits": limits, "boxes": metrics["boxes"], "exact": {}, "gaze": {}, "blink": {}}
    problems = []
    exact_names = ["index_%d" % index for index in range(7)] + ["mouth_off", "pose_L16_mouth1"]
    for name in exact_names:
        path = hd / ("%s.png" % name)
        baseline = b1_hd / ("%s.png" % name)
        if name == "mouth_off" and not baseline.is_file():
            baseline = b1_hd / "mouth_off.png"
        report["exact"]["hd_" + name] = _diff(_load(path), _load(baseline))
    report["exact"]["art_index_0"] = _diff(_load(art / "index_0.png"), _load(b1_art / "index_0.png"))
    report["exact"]["art_mouth_off"] = _diff(_load(art / "mouth_off.png"), _load(b1_art / "mouth_off.png"))
    report["exact"]["hd_invalid_vs_off"] = _diff(_load(hd / "invalid_7.png"), _load(hd / "mouth_off.png"))
    for key, row in report["exact"].items():
        if row["max"] > 0:
            problems.append("%s max %s" % (key, row["max"]))

    art_neutral = _load(art / "index_0.png")
    hd_neutral = _load(hd / "index_0.png")
    art_roi = _box_roi(art_neutral.shape, boxes, pad)
    hd_roi = _box_roi(hd_neutral.shape, [_hd_box(box) for box in boxes], pad)
    for name, _x, _y, _amount in GAZE:
        image = _load(hd / ("%s.png" % name))
        report["gaze"]["hd_" + name] = {
            "outside": _outside(hd_neutral, image, hd_roi),
            "changed_pixels": _diff(hd_neutral, image)["changed_pixels"],
        }
        if name in ART_GAZE:
            art_image = _load(art / ("%s.png" % name))
            report["gaze"]["art_" + name] = {
                "outside": _outside(art_neutral, art_image, art_roi),
                "changed_pixels": _diff(art_neutral, art_image)["changed_pixels"],
            }
    for key, row in report["gaze"].items():
        if row["outside"]["changed_pixels"] > 0:
            problems.append("%s left the eye roi %s" % (key, row["outside"]["changed_pixels"]))
        if row["changed_pixels"] < 50:
            problems.append("%s did not move the eyes" % key)

    hd_boxes = [_hd_box(box) for box in boxes]
    neutral_dark = [_dark_count(hd_neutral, box) for box in hd_boxes]
    report["blink"]["neutral_dark"] = neutral_dark
    both = _load(hd / "blink_both.png")
    left = _load(hd / "blink_left.png")
    right = _load(hd / "blink_right.png")
    half = _load(hd / "blink_half.png")
    both_dark = [_dark_count(both, box) for box in hd_boxes]
    report["blink"]["both_dark"] = both_dark
    report["blink"]["left_right_max"] = _box_max(hd_neutral, left, hd_boxes[1])
    report["blink"]["right_left_max"] = _box_max(hd_neutral, right, hd_boxes[0])
    report["blink"]["left_dark"] = _dark_count(left, hd_boxes[0])
    report["blink"]["right_dark"] = _dark_count(right, hd_boxes[1])
    half_rows = []
    for box in hd_boxes:
        fraction, total = _upper_fraction(hd_neutral, half, box)
        half_rows.append({"upper_fraction": round(fraction, 4), "changed_pixels": total})
    report["blink"]["half"] = half_rows
    report["blink"]["art_both_outside"] = _outside(art_neutral, _load(art / "blink_both.png"), art_roi)
    for index, count in enumerate(both_dark):
        if neutral_dark[index] < 30:
            problems.append("neutral eye %s has too few dark pixels" % index)
        elif count > neutral_dark[index] * 0.25:
            problems.append("blink both left dark pixels in eye %s (%s of %s)" % (index, count, neutral_dark[index]))
    if report["blink"]["left_right_max"] > 0:
        problems.append("left blink changed the image-right eye")
    if report["blink"]["right_left_max"] > 0:
        problems.append("right blink changed the image-left eye")
    if report["blink"]["left_dark"] > neutral_dark[0] * 0.25:
        problems.append("left blink did not cover the image-left pupil")
    if report["blink"]["right_dark"] > neutral_dark[1] * 0.25:
        problems.append("right blink did not cover the image-right pupil")
    for index, row in enumerate(half_rows):
        if row["upper_fraction"] < 0.8:
            problems.append("half blink on eye %s is not a top wipe (%s)" % (index, row))
    if report["blink"]["art_both_outside"]["changed_pixels"] > 0:
        problems.append("blink left the art eye roi")
    report["combo_changed"] = _diff(hd_neutral, _load(hd / "combo.png"))["changed_pixels"]
    if report["combo_changed"] < 50:
        problems.append("combo still did not change")
    return report, problems


def verify_stills():
    out = _out_dir()
    if not (out / "renders" / "hd" / "index_0.png").is_file():
        raise SystemExit("missing build stills")
    report, problems = _accept(out / "renders")
    _write_json(out / "reports" / "still_diff.json", report)
    if problems:
        raise SystemExit("still verification failed: " + "; ".join(problems))
    print("stills match B1-R1 at rest; gaze and blink stay in the eyes")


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
        "footage_dir": str(FRONT_B2 / "working"),
        "protected_outputs": [str(R2_AEP), str(B1_AEP), str(R1_AEP), str(project)],
        "production_roots": [str(ROOT / "output"), str(ROOT / "assets" / "prepared")],
        "comp_names": ["YB_ART_MASTER", "YB_DEMO_RIG", "YB_FRONT_NEUTRAL", "YB_FRONT_DEMO", "YB_EYE_DEMO_RIG", "YB_EYE_DEMO"],
        "projects": [{
            "path": str(project),
            "frame_range": {
                "comp": "YB_EYE_DEMO",
                "dir": str(frames),
                "prefix": "frame_",
                "start": 0,
                "end": eyes.DEMO_FRAMES,
            },
        }],
    })
    r1.run_ae("scripts/after_effects/relink_yellow_front_rig.jsx", 7200)
    r1.assert_ae_log(log_path)
    _encode_demo(frames, out / "EYE_RIG_DEMO.mp4", out)
    _assert_same(kept)
    r1.verify_snapshot()
    print("eye demo encoded")


def _encode_demo(frames, dest, out):
    proof = out / "renders" / "demo_proof"
    proof.mkdir(parents=True, exist_ok=True)
    for frame in DEMO_PROOF_FRAMES:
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
    if stream["r_frame_rate"] != "30/1" or int(stream["nb_frames"]) != eyes.DEMO_FRAMES:
        raise SystemExit("demo timing %s" % stream)
    _write_json(out / "reports" / "demo_probe.json", stream)
    reclaimed = _directory_bytes(frames)
    shutil.rmtree(frames)
    _write_json(out / "reports" / "scratch_reclaimed.json", {"demo_frames_bytes": reclaimed})


def _probe(path):
    probe = json.loads(subprocess.check_output([
        "ffprobe", "-v", "error", "-select_streams", "v:0",
        "-show_entries", "stream=width,height,nb_frames,r_frame_rate,duration",
        "-of", "json", str(path),
    ], text=True))
    return probe["streams"][0]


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
    isolated = Path("/tmp/y01b2-isolated-reloc").resolve()
    if isolated.exists():
        shutil.rmtree(isolated)
    footage = isolated / "footage"
    footage.mkdir(parents=True)
    for src in sorted((FRONT_B2 / "working").glob("*.png")):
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
        "protected_outputs": [str(R2_AEP), str(B1_AEP), str(R1_AEP), str(project)],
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
        "protected_outputs": [str(R2_AEP), str(B1_AEP), str(R1_AEP), str(project)],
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
    if not (OUTPUT_WORK / "EYE_RIG_DEMO.mp4").is_file():
        raise SystemExit("eye demo is missing; not promoting")
    OUTPUT_WORK.rename(OUTPUT_FINAL)
    print("promoted %s" % OUTPUT_FINAL)


def gate():
    project = OUTPUT_FINAL / AEP_NAME
    if not project.is_file():
        raise SystemExit("missing promoted project")
    if Path("/tmp/y01b2-isolated-reloc").exists() or Path("/tmp/y01b2-build-input.aep").exists():
        raise SystemExit("temporary build files are still present")
    r1.verify_snapshot()
    kept = _hashes(_protected() + [project])
    before = r1.sha256(project)
    gate_dir = OUTPUT_FINAL / "gate" / "b2"
    if gate_dir.exists():
        shutil.rmtree(gate_dir)
    gate_dir.mkdir(parents=True)
    log_path = OUTPUT_FINAL / "gate" / "reopen.log"
    if log_path.exists():
        log_path.unlink()
    frames = list(proof_requests(gate_dir))
    for frame in DEMO_PROOF_FRAMES:
        frames.append({"comp": "YB_EYE_DEMO", "file": str(gate_dir / ("demo_%04d.png" % frame)), "frame": frame})
    r1.write_job({
        "action": "gate",
        "log": str(log_path),
        "footage_dir": str(FRONT_B2 / "working"),
        "protected_outputs": [str(R2_AEP), str(B1_AEP), str(R1_AEP), str(project)],
        "production_roots": [str(ROOT / "output"), str(ROOT / "assets" / "prepared")],
        "comp_names": ["YB_ART_MASTER", "YB_DEMO_RIG", "YB_FRONT_NEUTRAL", "YB_FRONT_DEMO", "YB_EYE_DEMO_RIG", "YB_EYE_DEMO"],
        "projects": [{"path": str(project), "frames": frames}],
    })
    r1.run_ae("scripts/after_effects/relink_yellow_front_rig.jsx", 3600)
    text = r1.assert_ae_log(log_path)
    if "FOOTAGE_COUNT missing=0" not in text:
        raise SystemExit("gate did not report missing=0")
    if "missing=1" in text or "temporary footage" in text.lower() or "/tmp/" in text or "/var/folders/" in text or ".work/" in text:
        raise SystemExit("gate found missing or temporary footage")
    for line in text.splitlines():
        if "path=" not in line or not line.startswith("FOOTAGE "):
            continue
        footage = line.split("path=", 1)[1].strip()
        if paths.temporary_reason(footage):
            raise SystemExit("temporary footage dependency: %s" % footage)
    if r1.sha256(project) != before:
        raise SystemExit("gate changed the eye project")
    report, problems = _accept(gate_dir)
    _write_json(OUTPUT_FINAL / "reports" / "gate_still_diff.json", report)
    if problems:
        raise SystemExit("gate stills failed: " + "; ".join(problems))
    _assert_same(kept)
    r1.verify_snapshot()
    print("gate passed")


def _caption(image, text):
    rgb = image[:, :, :3] if image.ndim == 3 and image.shape[2] >= 3 else image
    canvas = Image.fromarray(np.ascontiguousarray(rgb[:, :, :3] if rgb.ndim == 3 else rgb))
    draw = ImageDraw.Draw(canvas)
    draw.rectangle((0, 0, min(canvas.width, 12 + 11 * len(text)), 28), fill=(255, 255, 255))
    draw.text((8, 6), text, fill=(20, 20, 20))
    return np.array(canvas.convert("RGB"))


def _fit(image, size):
    rgb = image[:, :, :3] if image.ndim == 3 else image
    return np.array(Image.fromarray(np.ascontiguousarray(rgb[:, :, :3])).resize(size, Image.Resampling.LANCZOS))


def _hstack(images):
    height = max(image.shape[0] for image in images)
    width = sum(image.shape[1] for image in images)
    canvas = np.full((height, width, 3), REVIEW_BG, np.uint8)
    x = 0
    for image in images:
        rgb = image[:, :, :3]
        canvas[:rgb.shape[0], x:x + rgb.shape[1]] = rgb
        x += rgb.shape[1]
    return canvas


def _sheet(images, columns):
    rows = []
    for start in range(0, len(images), columns):
        row = images[start:start + columns]
        while len(row) < columns:
            row.append(np.full_like(images[0], REVIEW_BG))
        rows.append(_hstack(row))
    width = max(row.shape[1] for row in rows)
    padded = []
    for row in rows:
        if row.shape[1] == width:
            padded.append(row)
        else:
            pad = np.full((row.shape[0], width - row.shape[1], 3), REVIEW_BG, np.uint8)
            padded.append(np.concatenate([row, pad], axis=1))
    return np.concatenate(padded, axis=0)


def assemble():
    out = OUTPUT_FINAL if OUTPUT_FINAL.is_dir() else OUTPUT_WORK
    gate = out / "gate" / "b2"
    if not (gate / "hd" / "index_0.png").is_file():
        raise SystemExit("gate stills are missing")
    if not (out / "EYE_RIG_DEMO.mp4").is_file():
        raise SystemExit("demo mp4 is missing")
    review = out / "review"
    if review.exists():
        shutil.rmtree(review)
    review.mkdir(parents=True)
    names = (
        ["hd/index_%d.png" % index for index in range(7)]
        + ["hd/mouth_off.png", "hd/pose_L16_mouth1.png", "hd/combo.png"]
        + ["hd/%s.png" % name for name, _x, _y, _amount in GAZE]
        + ["hd/%s.png" % name for name, _blink in BLINKS]
    )
    for name in names:
        shutil.copy2(gate / name, review / Path(name).name)
    for frame in (24, 40, 56, 72, 160, 190, 220, 250, 300, 340):
        shutil.copy2(gate / ("demo_%04d.png" % frame), review / ("demo_%04d.png" % frame))

    tile = (640, 360)
    gaze_tiles = []
    for name, _x, _y, _amount in GAZE:
        gaze_tiles.append(_caption(_fit(_load(gate / "hd" / ("%s.png" % name)), tile), name))
    Image.fromarray(_sheet(gaze_tiles, 3)).save(out / "GAZE_CONTACT_SHEET.png")
    blink_tiles = [_caption(_fit(_load(gate / "hd" / "index_0.png"), tile), "neutral")]
    for name, _blink in BLINKS:
        blink_tiles.append(_caption(_fit(_load(gate / "hd" / ("%s.png" % name)), tile), name))
    Image.fromarray(_sheet(blink_tiles, 3)).save(out / "BLINK_CONTACT_SHEET.png")
    combined = []
    for frame, label in ((24, "gaze left"), (160, "blink both"), (250, "blink half"), (300, "mouth gaze blink"), (340, "fins")):
        combined.append(_caption(_fit(_load(gate / ("demo_%04d.png" % frame)), tile), label))
    combined.append(_caption(_fit(_load(gate / "hd" / "combo.png"), tile), "still combo"))
    Image.fromarray(_sheet(combined, 3)).save(out / "COMBINED_CONTACT_SHEET.png")
    before = _load(R1_DIR / "renders" / "hd" / "index_0.png")
    after = _load(gate / "hd" / "index_0.png")
    neutral = _hstack([
        _caption(_fit(before, (960, 540)), "B1-R1 rest"),
        _caption(_fit(after, (960, 540)), "B2 rest"),
    ])
    Image.fromarray(neutral).save(out / "NEUTRAL_COMPARE.png")
    crop = (400, 620, 640, 1320)
    close = _hstack([
        _caption(before[crop[0]:crop[2], crop[1]:crop[3]], "B1-R1 eyes"),
        _caption(after[crop[0]:crop[2], crop[1]:crop[3]], "B2 eyes"),
        _caption(_load(gate / "hd" / "gaze_L.png")[crop[0]:crop[2], crop[1]:crop[3]], "look left"),
        _caption(_load(gate / "hd" / "blink_both.png")[crop[0]:crop[2], crop[1]:crop[3]], "blink"),
        _caption(_load(gate / "hd" / "blink_half.png")[crop[0]:crop[2], crop[1]:crop[3]], "half"),
    ])
    Image.fromarray(close).save(out / "EYE_CLOSEUP_SHEET.png")
    shutil.copy2(FRONT_B2 / "eye_metrics.json", out / "eye_metrics.json")
    shutil.copy2(FRONT_B2 / "layer_manifest.json", out / "reports" / "layer_manifest.json")
    _write_reports(out)
    _checksums(out)
    print("assembled %s" % out)


def _write_reports(out):
    diff = json.loads((out / "reports" / "still_diff.json").read_text(encoding="utf-8"))
    gate_diff = json.loads((out / "reports" / "gate_still_diff.json").read_text(encoding="utf-8"))
    probe = json.loads((out / "reports" / "demo_probe.json").read_text(encoding="utf-8"))
    metrics = json.loads((out / "eye_metrics.json").read_text(encoding="utf-8"))
    gate_text = (out / "gate" / "reopen.log").read_text(encoding="utf-8", errors="replace")
    scratch = json.loads((out / "reports" / "scratch_reclaimed.json").read_text(encoding="utf-8"))
    lines = [
        "# Y01-B2 QA",
        "",
        "Candidate. Gaze and blink were added on a copy of the Y01-B1-R1 mouth rig. The mouth drawings, fins, and body outline were not rebuilt. This is not an artistic approval.",
        "",
        "The pupils are painted into the body. This pass extracts them into iris.png and covers each eye with an authored skin-colored lid. The source clips do not show a blink.",
        "",
        "## Measured travel",
        "",
        "Shared full-gaze travel, in working pixels: horizontal %s, up %s, down %s." % (
            metrics["limits"]["max_x"], metrics["limits"]["max_up"], metrics["limits"]["max_down"],
        ),
        "Per eye: `%s`." % json.dumps(metrics["limits"].get("per_eye")),
        "Eye boxes, image-left then image-right: `%s`." % json.dumps(metrics["boxes"]),
        "Lid colors: `%s`." % json.dumps(metrics["lid_colors"]),
        "",
        "BLINK_LEFT drives the image-left eye. BLINK_RIGHT drives the image-right eye. The effective value is the larger of BLINK_BOTH and that side.",
        "",
        "## Pixels",
        "",
        "With gaze and blink at 0, the mouth stills and the raised-fin still match the Y01-B1-R1 renders. Gaze and blink changes stay inside the dilated eye boxes. A closed eye has less than a quarter of its neutral dark pixels. A half blink changes the upper part of each eye.",
        "",
        "Build stills:",
        "",
        "```",
        json.dumps(diff, indent=2),
        "```",
        "",
        "Reopened project stills:",
        "",
        "```",
        json.dumps(gate_diff, indent=2),
        "```",
        "",
        "## Demo",
        "",
        "EYE_RIG_DEMO.mp4 is 1920x1080, 30 fps, %s frames. Probe: `%s`." % (eyes.DEMO_FRAMES, json.dumps(probe)),
        "The cues are synthetic holds and eases. They are not lip-sync and they are not a verse.",
        "Frame files removed after encode. Bytes reclaimed: %s." % scratch.get("demo_frames_bytes"),
        "",
        "Relocation: a copy was opened against footage outside the production tree. The production relink refused it. An isolated relink wrote only inside that disposable tree, which was then deleted. The production project was reopened after that cleanup.",
        "",
        "## Limits",
        "",
        "The closed lid is a soft yellow patch with a faint seam, not a drawn eyelid from the source. A partial blink is a straight horizontal wipe. The pupils travel only as far as the measured limits, so the gaze reads as a small shift inside the white of the eye.",
        "",
        "## Gate",
        "",
        "```",
        gate_text[-8000:],
        "```",
        "",
        "## Tests",
        "",
    ]
    tests_path = out / "reports" / "tests.log"
    if tests_path.is_file():
        lines.append("```")
        lines.append(tests_path.read_text(encoding="utf-8")[-6000:])
        lines.append("```")
    else:
        lines.append("Test log was not written.")
    lines.append("")
    (out / "QA_REPORT.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    repro = [
        "# Y01-B2 reproducibility",
        "",
        "Python 3, Pillow, OpenCV, NumPy, After Effects 2026, ffmpeg. B1-R1 layers stay in assets/prepared/yellow/front-b1-r1. The eye layers are assets/prepared/yellow/front-b2.",
        "",
        "The work directory is output/Y01-B2.work. The shared relink script treats a path named .staging as temporary, so this pass does not use that suffix. promote renames the work directory onto output/Y01-B2. gate reopens that project after the temporary relocation directory has been removed.",
        "",
        "```",
        "python3 scripts/qa/test_yellow_eye_b2.py",
        "python3 scripts/qa/yellow_front_b2.py prepare",
        "python3 scripts/qa/yellow_front_b2.py build",
        "python3 scripts/qa/yellow_front_b2.py verify-stills",
        "python3 scripts/qa/yellow_front_b2.py render-demo",
        "python3 scripts/qa/yellow_front_b2.py relocation-test",
        "python3 scripts/qa/yellow_front_b2.py promote",
        "python3 scripts/qa/yellow_front_b2.py gate",
        "python3 scripts/qa/yellow_front_b2.py tests",
        "python3 scripts/qa/yellow_front_b2.py assemble",
        "python3 scripts/qa/yellow_front_b2.py package",
        "```",
        "",
        "prepare writes assets/prepared/yellow/front-b2. build saves a new project from a copy of the B1-R1 project. It does not save the B1-R1 project.",
        "",
    ]
    (out / "REPRODUCIBILITY.md").write_text("\n".join(repro), encoding="utf-8")


def _checksums(out):
    names = [
        "EYE_RIG_DEMO.mp4",
        "GAZE_CONTACT_SHEET.png",
        "BLINK_CONTACT_SHEET.png",
        "COMBINED_CONTACT_SHEET.png",
        "NEUTRAL_COMPARE.png",
        "EYE_CLOSEUP_SHEET.png",
        "QA_REPORT.md",
        "REPRODUCIBILITY.md",
        "eye_metrics.json",
        "reports/layer_manifest.json",
        "reports/still_diff.json",
        "reports/gate_still_diff.json",
        "reports/demo_probe.json",
        "reports/scratch_reclaimed.json",
        "reports/tests.log",
        "gate/reopen.log",
        "ae/relocation_test.txt",
    ]
    review = out / "review"
    if review.is_dir():
        names.extend(sorted("review/%s" % path.name for path in review.iterdir() if path.is_file()))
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
        "scripts/qa/test_yellow_eye_b2.py",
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


def _zip_names():
    return [
        "EYE_RIG_DEMO.mp4",
        "GAZE_CONTACT_SHEET.png",
        "BLINK_CONTACT_SHEET.png",
        "COMBINED_CONTACT_SHEET.png",
        "NEUTRAL_COMPARE.png",
        "EYE_CLOSEUP_SHEET.png",
        "QA_REPORT.md",
        "REPRODUCIBILITY.md",
        "eye_metrics.json",
        "SHA256SUMS.txt",
        "reports/layer_manifest.json",
        "reports/still_diff.json",
        "reports/gate_still_diff.json",
        "reports/demo_probe.json",
        "reports/scratch_reclaimed.json",
        "reports/tests.log",
        "gate/reopen.log",
        "ae/relocation_test.txt",
    ]


def package():
    out = OUTPUT_FINAL
    if not (out / AEP_NAME).is_file():
        raise SystemExit("promote the project before packaging")
    dest = Path.home() / "Desktop" / ZIP_NAME
    names = list(_zip_names())
    review = out / "review"
    if review.is_dir():
        names.extend(sorted("review/%s" % path.name for path in review.iterdir() if path.is_file()))
    missing = [name for name in names if not (out / name).is_file()]
    if missing:
        raise SystemExit("missing package files: %s" % ", ".join(missing))
    for name in names:
        if name.endswith(".aep") or "/working/" in name:
            raise SystemExit("refusing to package %s" % name)
    if dest.exists():
        dest.unlink()
    with zipfile.ZipFile(dest, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for name in names:
            archive.write(out / name, arcname=name)
    proc = subprocess.run(["unzip", "-t", str(dest)], text=True, capture_output=True)
    print(proc.stdout)
    if proc.stderr:
        print(proc.stderr)
    if proc.returncode != 0:
        raise SystemExit("unzip -t failed")
    listed = subprocess.check_output(["ls", "-lh", str(dest)], text=True)
    print(listed.strip())
    print("packaged %s" % dest)


def main(argv):
    commands = {
        "prepare": prepare,
        "build": build,
        "verify-stills": verify_stills,
        "render-demo": render_demo,
        "relocation-test": relocation_test,
        "promote": promote,
        "gate": gate,
        "tests": tests,
        "assemble": assemble,
        "package": package,
    }
    if len(argv) != 2 or argv[1] not in commands:
        print("usage: yellow_front_b2.py {%s}" % "|".join(commands))
        return 2
    commands[argv[1]]()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
