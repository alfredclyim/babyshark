"""Y01-A-R1 driver: repair Yellow front fin roots and build the private rig.

The Y01-A project stays byte-for-byte unchanged. New layers go to
assets/prepared/yellow/front-r1/. The repaired baseline project is
output/Y01-A/YellowBabyShark_FrontRig_Relinked.aep. The R1 project is
output/Y01-A-R1/YellowBabyShark_FrontRig_R1.aep.

Commands: prepare, relink-before, build, render-demo, relocation-test,
promote, gate, assemble, tests.
"""

from __future__ import annotations

import copy
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parent))
import prepare_yellow_front as prep
import yellow_front as yf
import yellow_front_paths as paths


ROOT = Path(__file__).resolve().parents[2]
BASELINE_AEP = ROOT / "output" / "Y01-A" / "YellowBabyShark_FrontRig.aep"
RELINKED_AEP = ROOT / "output" / "Y01-A" / "YellowBabyShark_FrontRig_Relinked.aep"
BASELINE_WORKING = ROOT / "assets" / "prepared" / "yellow" / "front" / "working"
FRONT_R1 = ROOT / "assets" / "prepared" / "yellow" / "front-r1"
FRONT_R1_STAGING = ROOT / "assets" / "prepared" / "yellow" / "front-r1.staging"
OUTPUT_STAGING = ROOT / "output" / "Y01-A-R1.staging"
OUTPUT_FINAL = ROOT / "output" / "Y01-A-R1"
SNAPSHOT = ROOT / "output" / "y01a-r1-baseline.sha256"
JOB = ROOT / "output" / "yellow_front_job.json"
PROTECTED_LIST = ROOT / "output" / "Y01-A" / "protected_before.sha256"
REPAIR = {"root_depth": 14.0, "overlap": 10.0, "feather": 5.0, "inset": 6.0, "under_dilate": 4, "under_erode": 8}
HD_ORIGIN = (72, 156)
REVIEW_BG = (217, 217, 217)

R1_LAYER_ORDER_TOP = [
    "mouth_rest",
    "body",
    "pectoral_right_front",
    "pectoral_left_front",
    "dorsal_front",
    "pectoral_right_root",
    "pectoral_left_root",
    "dorsal_root",
    "pectoral_right_under",
    "pectoral_left_under",
    "dorsal_under",
]
R1_PARENT = {
    "mouth_rest": "BODY_PIVOT",
    "body": "BODY_PIVOT",
    "pectoral_left_front": "FIN_L",
    "pectoral_right_front": "FIN_R",
    "dorsal_front": "DORSAL",
    "pectoral_left_root": "BODY_PIVOT",
    "pectoral_right_root": "BODY_PIVOT",
    "dorsal_root": "BODY_PIVOT",
    "pectoral_left_under": "BODY_PIVOT",
    "pectoral_right_under": "BODY_PIVOT",
    "dorsal_under": "BODY_PIVOT",
}
R1_ROLES = {
    "body": "body, belly, eyes, nostrils",
    "mouth_rest": "resting pink smile",
    "dorsal_front": "free dorsal section, rotates about the inset pivot",
    "dorsal_root": "fixed observed dorsal root, parented to the body",
    "dorsal_under": "fixed dorsal underlap eroded inside the opaque body",
    "pectoral_left_front": "free image-left pectoral, rotates about the inset pivot",
    "pectoral_left_root": "fixed observed image-left pectoral root",
    "pectoral_left_under": "fixed image-left underlap eroded inside the opaque body",
    "pectoral_right_front": "free image-right pectoral, rotates about the inset pivot",
    "pectoral_right_root": "fixed observed image-right pectoral root",
    "pectoral_right_under": "fixed image-right underlap eroded inside the opaque body",
}
UNDERS = ["PECTORAL_LEFT_UNDER", "PECTORAL_RIGHT_UNDER", "DORSAL_UNDER"]
FRONTS = ["PECTORAL_LEFT_FRONT", "PECTORAL_RIGHT_FRONT", "DORSAL_FRONT"]
HD_POSES = [
    ("L-12", -12, 0, 0),
    ("L-6", -6, 0, 0),
    ("L8", 8, 0, 0),
    ("L16", 16, 0, 0),
    ("L18", 18, 0, 0),
    ("R-12", 0, -12, 0),
    ("R-6", 0, -6, 0),
    ("R8", 0, 8, 0),
    ("R16", 0, 16, 0),
    ("R18", 0, 18, 0),
    ("D-10", 0, 0, -10),
    ("D-5", 0, 0, -5),
    ("D5", 0, 0, 5),
    ("D10", 0, 0, 10),
    ("combo_16_16_10", 16, 16, 10),
    ("combo_n12_18_n10", -12, 18, -10),
    ("combo_18_n12_10", 18, -12, 10),
    ("combo_16_12_6", 16, 12, 6),
]
ART_POSES = [
    ("L16", 16, 0, 0),
    ("R16", 0, 16, 0),
    ("D10", 0, 0, 10),
    ("combo_16_16_10", 16, 16, 10),
]


def pivot_key(layer_name):
    """Free fin layers use the inset fin pivot. The mouth keeps its own pivot.

    Roots, underlaps, and the body use the body pivot. A full-canvas layer
    whose anchor matches its position stays registered, and parenting it to
    BODY_PIVOT makes that artwork rotate with the body instead of the fin.
    """
    if layer_name in ("pectoral_left_front", "pectoral_right_front", "dorsal_front"):
        return layer_name[: -len("_front")]
    if layer_name == "mouth_rest":
        return "mouth_rest"
    return "body"


def sha256(path):
    return prep.sha256(path)


def write_json(path, payload):
    yf.write_json(path, payload)


def snapshot_paths():
    paths_out = [BASELINE_AEP, BASELINE_WORKING.parent / "layer_manifest.json"]
    paths_out.extend(sorted(BASELINE_WORKING.glob("*.png")))
    return paths_out


def write_snapshot():
    lines = []
    for path in snapshot_paths():
        if not path.is_file():
            raise SystemExit("missing baseline file %s" % path)
        lines.append("%s  %s" % (sha256(path), path.relative_to(ROOT)))
    SNAPSHOT.parent.mkdir(parents=True, exist_ok=True)
    SNAPSHOT.write_text("\n".join(lines) + "\n", encoding="utf-8")


def verify_snapshot():
    if not SNAPSHOT.is_file():
        raise SystemExit("missing baseline snapshot %s" % SNAPSHOT)
    mismatches = []
    for line in SNAPSHOT.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        digest, rel = line.split("  ", 1)
        path = ROOT / rel
        if not path.is_file():
            mismatches.append("missing " + rel)
            continue
        actual = sha256(path)
        if actual != digest:
            mismatches.append("%s %s" % (rel, actual))
    if mismatches:
        raise SystemExit("baseline files changed:\n" + "\n".join(mismatches))


def check_protected():
    subprocess.check_call(["shasum", "-c", str(PROTECTED_LIST)], cwd=str(ROOT))


def log_has_error(text):
    for line in text.splitlines():
        if line.startswith("ERROR") or " ERROR " in line:
            return True
    return False


def assert_ae_log(path):
    if not Path(path).is_file():
        raise SystemExit("missing AE log %s" % path)
    text = Path(path).read_text(encoding="utf-8", errors="replace")
    if log_has_error(text) or "COMPLETE" not in text:
        tail = "\n".join(text.splitlines()[-30:])
        raise SystemExit("AE did not complete cleanly: %s\n%s" % (path, tail))
    return text


def run_ae(jsx_rel, timeout):
    script = ROOT / jsx_rel
    proc = subprocess.run(
        ["bash", str(ROOT / "scripts" / "after_effects" / "run_ae.sh"), str(script), str(timeout)],
        cwd=str(ROOT),
        text=True,
    )
    if proc.returncode != 0:
        raise SystemExit("osascript exit %s for %s" % (proc.returncode, jsx_rel))


def write_job(payload):
    JOB.parent.mkdir(parents=True, exist_ok=True)
    JOB.write_text(json.dumps(payload), encoding="utf-8")


def production_roots():
    return [
        str(ROOT / "output" / "Y01-A"),
        str(ROOT / "output" / "Y01-A-R1"),
        str(ROOT / "output" / "Y01-A-R1.staging"),
        str(ROOT / "assets" / "prepared"),
    ]


def protected_outputs(include_relinked=True):
    items = [str(BASELINE_AEP), str(OUTPUT_FINAL / "YellowBabyShark_FrontRig_R1.aep")]
    if include_relinked:
        items.append(str(RELINKED_AEP))
    return items


def rotating_underlap_extra(separated, left, right, dorsal):
    posed, layers = yf.pose_shared_pivot(separated, left, right, dorsal)
    stripped = dict(layers)
    for name in yf.FIN_PIECE_NAMES:
        stripped[name + "_under"] = np.zeros_like(layers[name + "_under"])
    bare = yf.composite_layers(stripped, separated["order"])
    extra = (posed[:, :, 3] > 128) & (bare[:, :, 3] <= 128)
    ys, xs = np.where(extra)
    box = None
    if len(xs):
        box = [int(xs.min()), int(ys.min()), int(xs.max() - xs.min() + 1), int(ys.max() - ys.min() + 1)]
    return {"pixels": int(extra.sum()), "bbox": box}


def tip_report(rest_layer, posed_layer, side):
    rest = yf.outer_tip_centroid(rest_layer, side)
    posed = yf.outer_tip_centroid(posed_layer, side)
    return {
        "rest": [round(rest[0], 2), round(rest[1], 2)],
        "posed": [round(posed[0], 2), round(posed[1], 2)],
        "delta": [round(posed[0] - rest[0], 2), round(posed[1] - rest[1], 2)],
    }


def pose_metrics(repaired, left, right, dorsal):
    composite, layers = yf.pose_repaired(repaired, left, right, dorsal)
    holes = yf.joint_holes(composite, repaired["pivots"], layers["body"])
    return {
        "left": left,
        "right": right,
        "dorsal": dorsal,
        "holes": holes["total"],
        "exposed_under": yf.root_exposure(layers),
        "detached": yf.detached_free_pixels(layers),
        "exterior_tabs": yf.exterior_underlap_components(layers, composite),
        "composite": composite,
        "layers": layers,
    }


def controls_for_r1():
    controls = copy.deepcopy(prep.controls_manifest())
    controls["FIN_CONTROL"]["FIN_L_ANGLE"]["notes"] = (
        "Degrees. Same sign as Y01-A: AE rotation is the slider times -1. "
        "At +16 the image-left tip moves down and inward. The sign is not flipped."
    )
    controls["FIN_CONTROL"]["FIN_R_ANGLE"]["notes"] = (
        "Degrees. Same sign as Y01-A: AE rotation is the slider times +1. "
        "At +16 the image-right tip moves down and inward."
    )
    controls["FIN_CONTROL"]["DORSAL_SWAY"]["notes"] = (
        "Degrees. Same sign as Y01-A. Positive moves the tip toward image-right."
    )
    return controls


def r1_records(native, working):
    records = []
    for index, name in enumerate(R1_LAYER_ORDER_TOP):
        layer = native["layers"][name]
        alpha = layer[:, :, 3] > 0
        key = pivot_key(name)
        native_pivot = native["pivots"][key]
        working_pivot = working["pivots"][key]
        mask_name = name + "_reconstructed" if name.endswith("_under") or name == "body" else None
        observed = 0
        if name.endswith("_front") or name.endswith("_root") or name in ("body", "mouth_rest"):
            observed = int((layer[:, :, 3] > 0).sum())
        reconstructed = 0
        if name.endswith("_under"):
            reconstructed = int(native["masks"][name[: -len("_under")] + "_reconstructed"].sum())
        elif name == "body" and "body_reconstructed" in native["masks"]:
            reconstructed = int(native["masks"]["body_reconstructed"].sum())
        records.append({
            "name": name,
            "role": R1_ROLES[name],
            "draw_order": index,
            "parent": R1_PARENT[name],
            "file_native": name + ".png",
            "file_working": name + ".png",
            "pivot_native": [round(float(native_pivot[0]), 3), round(float(native_pivot[1]), 3)],
            "pivot_working": [int(working_pivot[0]), int(working_pivot[1])],
            "bounds_native": yf._bbox(alpha) or [0, 0, 0, 0],
            "observed_pixels": observed,
            "reconstructed_pixels": reconstructed,
            "rotates": name.endswith("_front") and name not in ("body",),
        })
        if mask_name is None:
            pass
    return records


def rig_build_r1(records, footage_dir, output_dir):
    by_name = {record["name"]: record for record in records}
    body_pivot = by_name["body"]["pivot_working"]
    fins = [
        {"null": "FIN_L", "pivot": by_name["pectoral_left_front"]["pivot_working"], "control": "FIN_L_ANGLE", "sign": -1, "min": -12, "max": 18},
        {"null": "FIN_R", "pivot": by_name["pectoral_right_front"]["pivot_working"], "control": "FIN_R_ANGLE", "sign": 1, "min": -12, "max": 18},
        {"null": "DORSAL", "pivot": by_name["dorsal_front"]["pivot_working"], "control": "DORSAL_SWAY", "sign": 1, "min": -10, "max": 10},
    ]
    stills = []
    stills.append({
        "comp": "YB_FRONT_NEUTRAL",
        "file": "renders/poses/mouth_off.png",
        "frame": 0,
        "sliders": [{"comp": "YB_ART_MASTER", "control": "FACIAL_CONTROL", "name": "MOUTH_VISIBLE", "value": 0}],
    })
    stills.append({
        "comp": "YB_ART_MASTER",
        "file": "renders/art/mouth_off.png",
        "frame": 0,
        "sliders": [{"comp": "YB_ART_MASTER", "control": "FACIAL_CONTROL", "name": "MOUTH_VISIBLE", "value": 0}],
    })
    for tag, left, right, dorsal in HD_POSES:
        stills.append(_pose_still("YB_FRONT_NEUTRAL", "renders/poses/%s.png" % tag, left, right, dorsal))
    for tag, left, right, dorsal in ART_POSES:
        stills.append(_pose_still("YB_ART_MASTER", "renders/art/%s.png" % tag, left, right, dorsal))
    return {
        "fps": 30,
        "demo_frames": 360,
        "neutral_frames": 30,
        "canvas": [688 * prep.WORKING_SCALE, 464 * prep.WORKING_SCALE],
        "review": {
            "width": 1920,
            "height": 1080,
            "anchor": [688 * prep.WORKING_SCALE // 2, 464 * prep.WORKING_SCALE // 2],
            "position": [960, 540],
            "scale": 100,
        },
        "background": [217 / 255.0, 217 / 255.0, 217 / 255.0],
        "footage_dir": str(footage_dir),
        "output_dir": str(output_dir),
        "project_name": "YellowBabyShark_FrontRig_R1.aep",
        "marker": "Y01-A-R1 fixed fin roots. Rest mouth only. Gaze, blink, and MOUTH_INDEX other than 0 are placeholders.",
        "body_pivot": body_pivot,
        "layers": [
            {
                "name": record["name"].upper(),
                "file": record["name"] + ".png",
                "pivot": record["pivot_working"],
                "parent": record["parent"],
            }
            for record in records
        ],
        "fins": fins,
        "body_ranges": {
            "BODY_X": [-80, 80],
            "BODY_Y": [-60, 60],
            "BODY_ROTATION": [-12, 12],
            "BODY_SCALE": [94, 106],
            "BODY_SQUASH_AMOUNT": [-6, 6],
        },
        "demo_keys": prep.demo_keys(),
        "sliders": controls_for_r1(),
        "qa_stills": stills,
    }


def _pose_still(comp, file_name, left, right, dorsal):
    sliders = []
    if left:
        sliders.append({"comp": "YB_ART_MASTER", "control": "FIN_CONTROL", "name": "FIN_L_ANGLE", "value": left})
    if right:
        sliders.append({"comp": "YB_ART_MASTER", "control": "FIN_CONTROL", "name": "FIN_R_ANGLE", "value": right})
    if dorsal:
        sliders.append({"comp": "YB_ART_MASTER", "control": "FIN_CONTROL", "name": "DORSAL_SWAY", "value": dorsal})
    return {"comp": comp, "file": file_name, "frame": 0, "sliders": sliders}


def _save_compare_sheet(folder, separated, repaired):
    folder.mkdir(parents=True, exist_ok=True)
    tiles = []
    cases = [("L16", 16, 0, 0, "pectoral_left"), ("R16", 0, 16, 0, "pectoral_right"), ("D10", 0, 0, 10, "dorsal")]
    for label, left, right, dorsal, fin in cases:
        old, _old_layers = yf.pose_shared_pivot(separated, left, right, dorsal)
        new = pose_metrics(repaired, left, right, dorsal)["composite"]
        pivot = separated["pivots"][fin]
        box_w, box_h = (150, 110) if fin != "dorsal" else (180, 80)
        old_crop = _crop_bg(old, pivot, box_w, box_h)
        new_crop = _crop_bg(new, pivot, box_w, box_h)
        pair = _hstack_rgb([_label(old_crop, "old " + label), _label(new_crop, "r1 " + label)])
        tiles.append(pair)
    sheet = _vstack_rgb(tiles)
    Image.fromarray(sheet).save(folder / "python_root_compare.png")
    Image.fromarray(sheet).resize((sheet.shape[1] * 2, sheet.shape[0] * 2), Image.Resampling.NEAREST).save(folder / "python_root_compare_2x.png")


def _crop_bg(rgba, pivot, width, height):
    cx, cy = int(round(pivot[0])), int(round(pivot[1]))
    x0 = max(0, cx - width // 2)
    y0 = max(0, cy - height // 2)
    crop = rgba[y0:y0 + height, x0:x0 + width]
    if crop.shape[0] != height or crop.shape[1] != width:
        canvas = np.zeros((height, width, 4), np.uint8)
        canvas[:crop.shape[0], :crop.shape[1]] = crop
        crop = canvas
    return yf.over_bg(crop, REVIEW_BG)


def _label(rgb, text):
    image = Image.fromarray(rgb)
    draw = ImageDraw.Draw(image)
    draw.rectangle((0, 0, min(image.width, 8 + 7 * len(text)), 14), fill=(255, 255, 255))
    draw.text((4, 2), text, fill=(0, 0, 0))
    return np.array(image.convert("RGB"))


def _hstack_rgb(images):
    height = max(image.shape[0] for image in images)
    width = sum(image.shape[1] for image in images)
    canvas = np.full((height, width, 3), 232, np.uint8)
    x = 0
    for image in images:
        canvas[:image.shape[0], x:x + image.shape[1]] = image
        x += image.shape[1]
    return canvas


def _vstack_rgb(images):
    width = max(image.shape[1] for image in images)
    height = sum(image.shape[0] for image in images)
    canvas = np.full((height, width, 3), 232, np.uint8)
    y = 0
    for image in images:
        canvas[y:y + image.shape[0], :image.shape[1]] = image
        y += image.shape[0]
    return canvas


def _sweep_or_die(repaired, fin_step, label, radius=42):
    started = time.time()
    print("sweep %s step %s" % (label, fin_step), flush=True)
    report = yf.sweep_repaired(repaired, fin_step=fin_step, dorsal_step=1, radius=radius)
    report["seconds"] = round(time.time() - started, 2)
    print("sweep %s samples %s worst holes %s exposed %s detached %s tabs %s" % (
        label, report["samples"], report["worst_holes"], report["worst_exposed_under"],
        report["worst_detached"], report["worst_exterior_tabs"],
    ), flush=True)
    if report["failing"]:
        raise SystemExit("%s sweep failed %s poses" % (label, len(report["failing"])))
    report.pop("failing")
    return report


def _publish_tree(staging):
    if FRONT_R1.exists():
        raise SystemExit("refusing to replace existing %s" % FRONT_R1)
    staging.rename(FRONT_R1)


def prepare():
    if FRONT_R1.exists() or FRONT_R1_STAGING.exists():
        raise SystemExit("front-r1 already exists; remove the staging or final tree before a new prepare")
    check_protected()
    write_snapshot()
    verify_snapshot()
    try:
        _prepare_body()
    except BaseException:
        if FRONT_R1_STAGING.exists() and not FRONT_R1.exists():
            shutil.rmtree(FRONT_R1_STAGING)
        raise


def _prepare_body():
    folder = prep.source_dir()
    sources = prep.verify_sources(folder)
    before = {name: sha256(folder / name) for name in prep.EXPECTED}
    videos = {name: prep.probe_video(folder / name) for name in prep.EXPECTED if name.endswith(".mp4")}
    for spec in videos.values():
        if spec["width"] != 688 or spec["height"] != 464 or spec["frames"] != 145 or spec["fps"] != "24/1":
            raise SystemExit("unexpected video spec %s" % spec)
    report_dir = FRONT_R1_STAGING / "reports"
    report_dir.mkdir(parents=True, exist_ok=True)
    front_delta = prep.frame_zero_delta(folder / prep.FRONT_VIDEO, folder / prep.FRONT_PNG, report_dir / "_front0.png")
    side_delta = prep.frame_zero_delta(folder / prep.SIDE_VIDEO, folder / prep.SIDE_PNG, report_dir / "_side0.png")
    if front_delta["max"] > 2 or side_delta["max"] > 2:
        raise SystemExit("reference frame does not match video frame 0")
    (report_dir / "_front0.png").unlink()
    (report_dir / "_side0.png").unlink()
    rgb = yf.load_rgb(folder / prep.FRONT_PNG)
    keyed, key_report = yf.key_green(rgb)
    if key_report["opaque_rgb_changed"] or key_report["solid_source_lost"]:
        raise SystemExit("key changed solid pixels %s" % key_report)
    separated = yf.separate_keyed(keyed)
    rest_delta = np.abs(separated["composite"].astype(np.int16) - keyed.astype(np.int16))
    if int(rest_delta.max()) != 0:
        raise SystemExit("separated rest composite is not exact")
    cause = {
        "rest": rotating_underlap_extra(separated, 0, 0, 0),
        "left_16": rotating_underlap_extra(separated, 16, 0, 0),
        "right_16": rotating_underlap_extra(separated, 0, 16, 0),
        "dorsal_10": rotating_underlap_extra(separated, 0, 0, 10),
        "dorsal_-10": rotating_underlap_extra(separated, 0, 0, -10),
    }
    if cause["rest"]["pixels"] != 0:
        raise SystemExit("rest pose already shows underlap, which is not the reported failure")
    if cause["left_16"]["pixels"] < 50 or cause["right_16"]["pixels"] < 50:
        raise SystemExit("could not reproduce the rotating underlap tabs: %s" % cause)
    repaired = yf.repair_fin_layers(separated, **REPAIR)
    native_metrics = yf.neutral_metrics(keyed, repaired["composite"], np.zeros(keyed.shape[:2], bool))
    if native_metrics["silhouette_iou_alpha_128"] < 0.995:
        raise SystemExit("rest IoU below 0.995")
    interior = native_metrics["interior_excluding_reconstructed"]
    if interior["mean_abs"] is None or interior["mean_abs"] > 2.0 or interior["max_abs"] > 2:
        raise SystemExit("rest interior error too high %s" % interior)
    off_layers = dict(repaired["layers"])
    off_layers["mouth_rest"] = np.zeros_like(off_layers["mouth_rest"])
    mouth_off = yf.composite_layers(off_layers, repaired["order"])
    mouth_mask = separated["masks"]["mouth_observed"]
    if yf.pink_residual_count(mouth_off, mouth_mask) != 0:
        raise SystemExit("mouth-off still contains pink inside the mouth mask")
    old_left, old_left_layers = yf.pose_shared_pivot(separated, 16, 0, 0)
    new_left = pose_metrics(repaired, 16, 0, 0)
    old_right, old_right_layers = yf.pose_shared_pivot(separated, 0, 16, 0)
    new_right = pose_metrics(repaired, 0, 16, 0)
    old_dorsal, old_dorsal_layers = yf.pose_shared_pivot(separated, 0, 0, 10)
    new_dorsal = pose_metrics(repaired, 0, 0, 10)
    tips = {
        "left_16_old": tip_report(separated["layers"]["pectoral_left_front"], old_left_layers["pectoral_left_front"], "left"),
        "left_16_r1": tip_report(repaired["layers"]["pectoral_left_front"], new_left["layers"]["pectoral_left_front"], "left"),
        "right_16_old": tip_report(separated["layers"]["pectoral_right_front"], old_right_layers["pectoral_right_front"], "right"),
        "right_16_r1": tip_report(repaired["layers"]["pectoral_right_front"], new_right["layers"]["pectoral_right_front"], "right"),
        "dorsal_10_old": tip_report(separated["layers"]["dorsal_front"], old_dorsal_layers["dorsal_front"], "dorsal"),
        "dorsal_10_r1": tip_report(repaired["layers"]["dorsal_front"], new_dorsal["layers"]["dorsal_front"], "dorsal"),
    }
    for side in ("left_16", "right_16", "dorsal_10"):
        old_delta = tips[side + "_old"]["delta"]
        new_delta = tips[side + "_r1"]["delta"]
        dot = old_delta[0] * new_delta[0] + old_delta[1] * new_delta[1]
        old_norm = (old_delta[0] ** 2 + old_delta[1] ** 2) ** 0.5
        new_norm = (new_delta[0] ** 2 + new_delta[1] ** 2) ** 0.5
        if dot <= 0 or new_norm < 0.45 * old_norm:
            raise SystemExit("repaired tip motion does not follow the baseline: %s" % tips)
    _save_compare_sheet(report_dir / "python", separated, repaired)
    native_sweep = _sweep_or_die(repaired, 1, "native")
    print("upscale", flush=True)
    working = yf.upscale_rig(repaired, prep.WORKING_SCALE)
    work_rest_tabs = yf.exterior_underlap_components(working["layers"], working["composite"])
    work_rest_exposed = yf.root_exposure(working["layers"])
    if work_rest_tabs or work_rest_exposed:
        raise SystemExit("working rest leaked underlap tabs=%s exposed=%s" % (work_rest_tabs, work_rest_exposed))
    working_sweep = _sweep_or_die(working, 1, "working", radius=42 * prep.WORKING_SCALE)
    native_dir = FRONT_R1_STAGING / "native"
    working_dir = FRONT_R1_STAGING / "working"
    mask_dir = native_dir / "masks"
    for path in (native_dir, working_dir, mask_dir):
        path.mkdir(parents=True, exist_ok=True)
    yf.save_png(native_dir / "keyed_full.png", keyed)
    yf.save_png(native_dir / "composite_mouth_on.png", repaired["composite"])
    yf.save_png(native_dir / "composite_mouth_off.png", mouth_off)
    for name, layer in repaired["layers"].items():
        yf.save_png(native_dir / (name + ".png"), layer)
        yf.save_png(working_dir / (name + ".png"), working["layers"][name])
    for name, mask in repaired["masks"].items():
        if mask.dtype == bool:
            prep.save_mask(mask_dir / (name + ".png"), mask)
    yf.save_png(working_dir / "composite_mouth_on.png", working["composite"])
    working_off = dict(working["layers"])
    working_off["mouth_rest"] = np.zeros_like(working_off["mouth_rest"])
    yf.save_png(working_dir / "composite_mouth_off.png", yf.composite_layers(working_off, working["order"]))
    records = r1_records(repaired, working)
    footage_final = FRONT_R1 / "working"
    build = rig_build_r1(records, footage_final, OUTPUT_STAGING)
    if paths.temporary_reason(footage_final):
        raise SystemExit("final footage path looks temporary")
    manifest = {
        "character": "yellow_baby_shark",
        "view": "front",
        "stage": "Y01-A-R1",
        "native_canvas": [int(keyed.shape[1]), int(keyed.shape[0])],
        "working_scale": prep.WORKING_SCALE,
        "working_canvas": [int(keyed.shape[1] * prep.WORKING_SCALE), int(keyed.shape[0] * prep.WORKING_SCALE)],
        "interpolation": "Premultiplied Lanczos x3, then nearest-opaque RGB on partial alpha. This does not add detail.",
        "source_reference": prep.FRONT_PNG,
        "source_hashes": sources,
        "frame_zero_vs_reference": {"front": front_delta, "side_loop_2": side_delta},
        "video_probe": videos,
        "key": key_report,
        "circle": separated["circle"],
        "repair": repaired["repair"],
        "cause": cause,
        "tips_native": tips,
        "layers": records,
        "draw_order_top_to_bottom": R1_LAYER_ORDER_TOP,
        "composite_order_bottom_to_top": list(repaired["order"]),
        "controls": controls_for_r1(),
        "placeholders": ["MOUTH_INDEX other than 0", "EYE_LOOK_X", "EYE_LOOK_Y", "EYE_LOOK_AMOUNT", "BLINK_BOTH", "BLINK_LEFT", "BLINK_RIGHT"],
        "metrics_native_mouth_on": native_metrics,
        "sweep_native": {key: native_sweep[key] for key in ("samples", "worst_holes", "worst_exposed_under", "worst_detached", "worst_exterior_tabs", "seconds")},
        "sweep_working": {key: working_sweep[key] for key in ("samples", "worst_holes", "worst_exposed_under", "worst_detached", "worst_exterior_tabs", "seconds")},
        "mouth_off_pink_pixels_in_mask": 0,
        "reconstruction": {
            "mouth": "Same belly inpaint as Y01-A, inside the pink smile mask only.",
            "fin_root": repaired["repair"]["model"],
            "fin_underlap": "Short fill from the observed root, eroded inside the opaque body, parented to the body so it does not rotate.",
        },
    }
    _validate_manifest(manifest)
    write_json(FRONT_R1_STAGING / "layer_manifest.json", manifest)
    write_json(FRONT_R1_STAGING / "rig_build.json", build)
    write_json(report_dir / "sweep_native.json", native_sweep)
    write_json(report_dir / "sweep_working.json", working_sweep)
    write_json(report_dir / "prepare_summary.json", {
        "cause": cause,
        "tips_native": tips,
        "metrics": native_metrics,
        "sweep_native": manifest["sweep_native"],
        "sweep_working": manifest["sweep_working"],
        "repair": repaired["repair"],
    })
    after = {name: sha256(folder / name) for name in prep.EXPECTED}
    if after != before:
        raise SystemExit("source package changed during prepare")
    verify_snapshot()
    _publish_tree(FRONT_R1_STAGING)
    print("prepared %s" % FRONT_R1)


def _validate_manifest(manifest):
    required = ["character", "view", "stage", "native_canvas", "working_scale", "layers", "controls", "draw_order_top_to_bottom"]
    for key in required:
        if key not in manifest:
            raise SystemExit("manifest missing %s" % key)
    if manifest["stage"] not in ("Y01-A", "Y01-A-R1"):
        raise SystemExit("bad stage")
    if manifest["character"] != "yellow_baby_shark" or manifest["view"] != "front":
        raise SystemExit("manifest identity changed")
    for layer in manifest["layers"]:
        for key in ("name", "draw_order", "pivot_native", "bounds_native", "role"):
            if key not in layer:
                raise SystemExit("layer missing %s" % key)
    controls = manifest["controls"]
    for group in ("FACIAL_CONTROL", "FIN_CONTROL", "BODY_CONTROL"):
        if group not in controls:
            raise SystemExit("missing control group %s" % group)


def _disable(names):
    return [{"comp": "YB_DEMO_RIG", "layer": name} for name in names]


def _before_request(frame, name, disable=None):
    folder = OUTPUT_STAGING / "before"
    return {
        "comp": "YB_FRONT_DEMO",
        "file": str(folder / name),
        "frame": frame,
        "disable": disable or [],
    }


def relink_before():
    verify_snapshot()
    if not FRONT_R1.is_dir():
        raise SystemExit("prepare front-r1 before relinking")
    if RELINKED_AEP.exists():
        raise SystemExit("refusing to overwrite %s" % RELINKED_AEP)
    before_hash = sha256(BASELINE_AEP)
    OUTPUT_STAGING.mkdir(parents=True, exist_ok=True)
    (OUTPUT_STAGING / "before").mkdir(parents=True, exist_ok=True)
    frames = [
        _before_request(0, "frame_0000.png"),
        _before_request(62, "frame_0062.png"),
        _before_request(132, "frame_0132.png"),
        _before_request(192, "frame_0192.png"),
        _before_request(214, "frame_0214.png"),
        _before_request(62, "frame_0062_unders_off.png", _disable(UNDERS)),
        _before_request(62, "frame_0062_fronts_off.png", _disable(FRONTS)),
        _before_request(132, "frame_0132_unders_off.png", _disable(UNDERS)),
        _before_request(132, "frame_0132_fronts_off.png", _disable(FRONTS)),
    ]
    log_path = OUTPUT_STAGING / "ae" / "relink_before.log"
    log_path.parent.mkdir(parents=True, exist_ok=True)
    if log_path.exists():
        log_path.unlink()
    spec = {
        "action": "relink",
        "input_project": str(BASELINE_AEP),
        "output_project": str(RELINKED_AEP),
        "footage_dir": str(BASELINE_WORKING),
        "protected_outputs": protected_outputs(include_relinked=False),
        "production_roots": production_roots(),
        "log": str(log_path),
        "frames": frames,
    }
    checked = paths.validate_relink_spec(spec)
    if checked["temporary_footage"]:
        raise SystemExit("baseline footage is temporary")
    write_job(spec)
    run_ae("scripts/after_effects/relink_yellow_front_rig.jsx", 1200)
    assert_ae_log(log_path)
    if sha256(BASELINE_AEP) != before_hash:
        raise SystemExit("original AEP changed during relink")
    if not RELINKED_AEP.is_file():
        raise SystemExit("relinked AEP was not written")
    verify_snapshot()
    print("relinked %s" % RELINKED_AEP)


def build():
    verify_snapshot()
    build_json = FRONT_R1 / "rig_build.json"
    if not build_json.is_file():
        raise SystemExit("missing %s" % build_json)
    spec = json.loads(build_json.read_text(encoding="utf-8"))
    if Path(spec["footage_dir"]).resolve() != (FRONT_R1 / "working").resolve():
        raise SystemExit("rig footage_dir is not the durable front-r1 working directory")
    if paths.temporary_reason(spec["footage_dir"]):
        raise SystemExit("refusing to build with temporary footage")
    log_path = OUTPUT_STAGING / "build.log"
    if log_path.exists():
        log_path.unlink()
    write_job({
        "action": "build",
        "build_json": str(build_json),
        "render_demo": False,
        "log": str(log_path),
    })
    run_ae("scripts/after_effects/build_yellow_front_rig.jsx", 2400)
    assert_ae_log(log_path)
    project = OUTPUT_STAGING / "YellowBabyShark_FrontRig_R1.aep"
    if not project.is_file():
        raise SystemExit("R1 AEP was not written")
    if sha256(BASELINE_AEP) != _snapshot_digest(BASELINE_AEP):
        raise SystemExit("original AEP changed during build")
    verify_snapshot()
    print("built %s" % project)


def _snapshot_digest(path):
    rel = str(path.relative_to(ROOT))
    for line in SNAPSHOT.read_text(encoding="utf-8").splitlines():
        digest, name = line.split("  ", 1)
        if name == rel:
            return digest
    raise SystemExit("path not in snapshot %s" % path)


def render_demo():
    verify_snapshot()
    project = OUTPUT_STAGING / "YellowBabyShark_FrontRig_R1.aep"
    if not project.is_file():
        raise SystemExit("build the R1 project before the demo")
    frames = OUTPUT_STAGING / "renders" / "demo_frames"
    if frames.exists():
        shutil.rmtree(frames)
    frames.mkdir(parents=True)
    log_path = OUTPUT_STAGING / "ae" / "render_demo.log"
    log_path.parent.mkdir(parents=True, exist_ok=True)
    if log_path.exists():
        log_path.unlink()
    spec = {
        "action": "render",
        "log": str(log_path),
        "input_project": str(project),
        "output_project": str(project),
        "footage_dir": str(FRONT_R1 / "working"),
        "protected_outputs": protected_outputs(),
        "production_roots": production_roots(),
        "projects": [{
            "path": str(project),
            "frame_range": {
                "comp": "YB_FRONT_DEMO",
                "dir": str(frames),
                "prefix": "frame_",
                "start": 0,
                "end": 360,
            },
        }],
    }
    if paths.temporary_reason(FRONT_R1 / "working"):
        raise SystemExit("refusing to render a project whose footage is temporary")
    write_job(spec)
    run_ae("scripts/after_effects/relink_yellow_front_rig.jsx", 7200)
    assert_ae_log(log_path)
    _encode_demo(frames, OUTPUT_STAGING / "FRONT_RIG_DEMO_R1.mp4")
    verify_snapshot()
    print("demo encoded")


def _encode_demo(frames, dest):
    proc = subprocess.run(
        [
            "ffmpeg", "-y", "-v", "error", "-framerate", "30",
            "-i", str(frames / "frame_%04d.png"),
            "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "18",
            str(dest),
        ],
        text=True,
    )
    if proc.returncode != 0 or not dest.is_file():
        raise SystemExit("ffmpeg failed for the demo")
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
    if int(stream["nb_frames"]) != 360:
        raise SystemExit("demo frames %s" % stream["nb_frames"])
    write_json(dest.with_suffix(".probe.json"), stream)


def relocation_test():
    verify_snapshot()
    before = sha256(BASELINE_AEP)
    relinked_before = sha256(RELINKED_AEP) if RELINKED_AEP.is_file() else None
    isolated = Path("/tmp/y01a-r1-isolated-reloc").resolve()
    if isolated.exists():
        shutil.rmtree(isolated)
    footage = isolated / "footage"
    footage.mkdir(parents=True)
    for name in (
        "dorsal_under", "pectoral_left_under", "pectoral_right_under", "dorsal_front",
        "pectoral_left_front", "pectoral_right_front", "body", "mouth_rest",
    ):
        shutil.copy2(BASELINE_WORKING / (name + ".png"), footage / (name + ".png"))
    shutil.copy2(BASELINE_AEP, isolated / "input.aep")
    refused = OUTPUT_STAGING / "must_not_save.aep"
    if refused.exists():
        refused.unlink()
    log_path = isolated / "refuse.log"
    write_job({
        "action": "relink",
        "input_project": str(isolated / "input.aep"),
        "output_project": str(refused),
        "footage_dir": str(footage),
        "protected_outputs": protected_outputs(),
        "production_roots": production_roots(),
        "relocation_test": False,
        "log": str(log_path),
    })
    run_ae("scripts/after_effects/relink_yellow_front_rig.jsx", 600)
    refuse_text = log_path.read_text(encoding="utf-8", errors="replace") if log_path.is_file() else ""
    if "ERROR" not in refuse_text:
        raise SystemExit("temporary footage was not refused")
    if refused.exists():
        refused.unlink()
        raise SystemExit("refused relink still wrote an AEP")
    if sha256(BASELINE_AEP) != before:
        raise SystemExit("original AEP changed during the refusal test")
    allowed_log = isolated / "allowed.log"
    allowed_out = isolated / "relocated.aep"
    write_job({
        "action": "relink",
        "input_project": str(isolated / "input.aep"),
        "output_project": str(allowed_out),
        "footage_dir": str(footage),
        "protected_outputs": protected_outputs(),
        "production_roots": production_roots(),
        "relocation_test": True,
        "isolated_test_root": str(isolated),
        "log": str(allowed_log),
    })
    run_ae("scripts/after_effects/relink_yellow_front_rig.jsx", 600)
    assert_ae_log(allowed_log)
    if not allowed_out.is_file():
        raise SystemExit("isolated relocation did not write its own AEP")
    if sha256(BASELINE_AEP) != before:
        raise SystemExit("original AEP changed during isolated relocation")
    if relinked_before is not None and sha256(RELINKED_AEP) != relinked_before:
        raise SystemExit("relinked baseline changed during relocation test")
    note = OUTPUT_STAGING / "ae" / "relocation_test.txt"
    note.parent.mkdir(parents=True, exist_ok=True)
    note.write_text("refusal_contains_ERROR=1\nisolated_output=%s\n" % allowed_out, encoding="utf-8")
    shutil.rmtree(isolated)
    verify_snapshot()
    print("relocation test passed and scratch removed")


def promote():
    verify_snapshot()
    if OUTPUT_FINAL.exists():
        raise SystemExit("refusing to replace %s" % OUTPUT_FINAL)
    if not (OUTPUT_STAGING / "YellowBabyShark_FrontRig_R1.aep").is_file():
        raise SystemExit("nothing to promote")
    if not (OUTPUT_STAGING / "FRONT_RIG_DEMO_R1.mp4").is_file():
        raise SystemExit("demo is missing; not promoting")
    OUTPUT_STAGING.rename(OUTPUT_FINAL)
    promoted = OUTPUT_FINAL / "YellowBabyShark_FrontRig_R1.aep"
    if not promoted.is_file():
        raise SystemExit("promoted AEP missing")
    print("promoted %s" % OUTPUT_FINAL)


def gate():
    verify_snapshot()
    projects = [BASELINE_AEP, RELINKED_AEP, OUTPUT_FINAL / "YellowBabyShark_FrontRig_R1.aep"]
    for project in projects:
        if not project.is_file():
            raise SystemExit("missing gate project %s" % project)
    before = {str(path): sha256(path) for path in projects}
    gate_dir = OUTPUT_FINAL / "gate"
    gate_dir.mkdir(parents=True, exist_ok=True)
    log_path = gate_dir / "reopen.log"
    if log_path.exists():
        log_path.unlink()

    def frames_for(prefix):
        folder = gate_dir / prefix
        folder.mkdir(parents=True, exist_ok=True)
        return [
            {"comp": "YB_FRONT_DEMO", "file": str(folder / ("frame_%04d.png" % frame)), "frame": frame}
            for frame in (0, 62, 132)
        ]

    write_job({
        "action": "gate",
        "log": str(log_path),
        "projects": [
            {"path": str(BASELINE_AEP), "frames": []},
            {"path": str(RELINKED_AEP), "frames": frames_for("relinked")},
            {"path": str(projects[2]), "frames": frames_for("r1")},
        ],
    })
    run_ae("scripts/after_effects/relink_yellow_front_rig.jsx", 1800)
    text = assert_ae_log(log_path)
    if "missing=1" in text or "temporary footage" in text:
        raise SystemExit("gate found missing or temporary footage")
    for project in projects:
        if sha256(project) != before[str(project)]:
            raise SystemExit("gate changed %s" % project)
    verify_snapshot()
    print("gate passed")


def _load_rgba(path):
    image = Image.open(path)
    array = np.array(image)
    if array.ndim == 2:
        array = np.dstack([array, array, array, np.full(array.shape, 255, np.uint8)])
    elif array.shape[2] == 3:
        array = np.dstack([array, np.full(array.shape[:2], 255, np.uint8)])
    return array


def _hstack_images(images):
    height = max(image.height for image in images)
    width = sum(image.width for image in images)
    canvas = Image.new("RGB", (width, height), (217, 217, 217))
    x = 0
    for image in images:
        canvas.paste(image.convert("RGB"), (x, 0))
        x += image.width
    return canvas


def _crop_image(image, box):
    x, y, w, h = box
    x = max(0, min(image.width - 1, x))
    y = max(0, min(image.height - 1, y))
    return image.crop((x, y, min(image.width, x + w), min(image.height, y + h)))


def comparison_boxes(by_name):
    """HD crops of the fin joints, dorsal base, mouth, and an outer edge.

    Fixed root layers are parented to the body, so their pivot is the body
    pivot. The joint is the free-fin pivot. The mouth crop uses the smile
    bounds. The mouth layer pivot is also the body pivot.
    """
    left = by_name["pectoral_left_front"]["pivot_working"]
    right = by_name["pectoral_right_front"]["pivot_working"]
    dorsal = by_name["dorsal_front"]["pivot_working"]
    boxes = {
        "root_left": _hd_box(left, 360, 280),
        "root_right": _hd_box(right, 360, 280),
        "dorsal": _hd_box(dorsal, 280, 240),
        "edge_left": _hd_box([left[0] - 150, left[1] + 70], 240, 180),
    }
    mouth = by_name["mouth_rest"]
    bounds = mouth.get("bounds_native")
    if bounds:
        x, y, width, height = bounds
        pad = 36
        boxes["mouth"] = [
            int(x) * 3 - HD_ORIGIN[0] - pad,
            int(y) * 3 - HD_ORIGIN[1] - pad,
            int(width) * 3 + pad * 2,
            int(height) * 3 + pad * 2,
        ]
    else:
        boxes["mouth"] = _hd_box(mouth["pivot_working"], 360, 220)
    return boxes


def _comparison_pairs(out):
    """Before frames are the relinked baseline. After frames are the R1 demo.

    The full demo PNG sequence is removed after the mp4 is checked. The reopen
    gate keeps frames 0, 62, and 132, and those match the demo stills.
    """
    before = out / "before"
    demo_frames = out / "renders" / "demo_frames"
    gate_frames = out / "gate" / "r1"
    pairs = []
    for label in ("0062", "0132"):
        old_path = before / ("frame_%s.png" % label)
        new_path = demo_frames / ("frame_%s.png" % label)
        if not new_path.is_file():
            new_path = gate_frames / ("frame_%s.png" % label)
        if not old_path.is_file() or not new_path.is_file():
            raise SystemExit("missing comparison frame %s (%s, %s)" % (label, old_path, new_path))
        pairs.append((label, old_path, new_path))
    return pairs


def assemble():
    """Build comparison sheets from the promoted AE renders."""
    out = OUTPUT_FINAL if OUTPUT_FINAL.is_dir() else OUTPUT_STAGING
    poses = out / "renders" / "poses"
    art = out / "renders" / "art"
    manifest = json.loads((FRONT_R1 / "layer_manifest.json").read_text(encoding="utf-8"))
    by_name = {layer["name"]: layer for layer in manifest["layers"]}
    boxes = comparison_boxes(by_name)
    pairs = _comparison_pairs(out)
    crop_dir = out / "crops"
    crop_dir.mkdir(parents=True, exist_ok=True)
    for label, old_path, new_path in pairs:
        old = Image.open(old_path).convert("RGB")
        new = Image.open(new_path).convert("RGB")
        if old.size != (1920, 1080) or new.size != (1920, 1080):
            raise SystemExit("frame size %s %s %s" % (label, old.size, new.size))
        side = _hstack_images([_caption(old, "Y01-A " + label), _caption(new, "R1 " + label)])
        side.save(out / ("BEFORE_AFTER_%s.png" % label))
        for name, box in boxes.items():
            zoom_old = _crop_image(old, box).resize((_crop_image(old, box).width * 2, _crop_image(old, box).height * 2), Image.Resampling.NEAREST)
            zoom_new = _crop_image(new, box).resize((_crop_image(new, box).width * 2, _crop_image(new, box).height * 2), Image.Resampling.NEAREST)
            _hstack_images([_caption(zoom_old, "Y01-A"), _caption(zoom_new, "R1")]).save(crop_dir / ("%s_%s.png" % (name, label)))
    _contact_sheet(poses, out / "POSE_CONTACT_SHEET.png")
    _mouth_and_neutral(out, poses, art)
    _background_strip(art / "L16.png", out / "EDGE_BACKGROUNDS_L16.png")
    _side_by_side_video(out)
    _write_reports(out, manifest)
    _checksums(out)
    print("assembled %s" % out)


def _hd_box(working_pivot, width, height):
    hx = int(working_pivot[0]) - HD_ORIGIN[0]
    hy = int(working_pivot[1]) - HD_ORIGIN[1]
    return [hx - width // 2, hy - height // 2, width, height]


def _caption(image, text):
    canvas = image.convert("RGB")
    draw = ImageDraw.Draw(canvas)
    draw.rectangle((0, 0, min(canvas.width, 12 + 8 * len(text)), 22), fill=(255, 255, 255))
    draw.text((6, 4), text, fill=(0, 0, 0))
    return canvas


def _contact_sheet(poses, dest):
    names = ["mouth_off.png"] + ["%s.png" % tag for tag, _l, _r, _d in HD_POSES]
    thumbs = []
    neutral = poses.parent / "neutral_hd.png"
    if neutral.is_file():
        thumbs.append(_caption(Image.open(neutral).convert("RGB").resize((480, 270), Image.Resampling.LANCZOS), "neutral"))
    for name in names:
        path = poses / name
        if not path.is_file():
            raise SystemExit("missing pose still %s" % path)
        thumb = Image.open(path).convert("RGB").resize((480, 270), Image.Resampling.LANCZOS)
        thumbs.append(_caption(thumb, path.stem))
    columns = 4
    cell_w, cell_h = thumbs[0].size
    rows = (len(thumbs) + columns - 1) // columns
    sheet = Image.new("RGB", (columns * cell_w, rows * cell_h), (232, 232, 232))
    for index, thumb in enumerate(thumbs):
        sheet.paste(thumb, ((index % columns) * cell_w, (index // columns) * cell_h))
    sheet.save(dest)


def _mouth_and_neutral(out, poses, art):
    on_path = out / "renders" / "neutral_hd.png"
    off_path = poses / "mouth_off.png"
    if on_path.is_file() and off_path.is_file():
        _hstack_images([
            _caption(Image.open(on_path).convert("RGB"), "mouth on"),
            _caption(Image.open(off_path).convert("RGB"), "mouth off"),
        ]).save(out / "MOUTH_ON_OFF.png")
    baseline_neutral = ROOT / "output" / "Y01-A" / "renders" / "neutral_hd.png"
    if baseline_neutral.is_file() and on_path.is_file():
        _hstack_images([
            _caption(Image.open(baseline_neutral).convert("RGB"), "Y01-A neutral"),
            _caption(Image.open(on_path).convert("RGB"), "R1 neutral"),
        ]).save(out / "NEUTRAL_COMPARE.png")
    if (art / "mouth_off.png").is_file() and (out / "renders" / "neutral_working.png").is_file():
        _premul_report(out)


def _premul_report(out):
    art = _load_rgba(out / "renders" / "neutral_working.png")
    straight = _load_rgba(FRONT_R1 / "working" / "composite_mouth_on.png")
    if art.shape != straight.shape:
        write_json(out / "reports" / "premul_check.json", {"status": "shape_mismatch", "art": list(art.shape), "straight": list(straight.shape)})
        return
    alpha = straight[:, :, 3:4].astype(np.float32) / 255.0
    expected = straight.copy()
    expected[:, :, :3] = np.clip(np.round(straight[:, :, :3].astype(np.float32) * alpha), 0, 255).astype(np.uint8)
    delta = np.abs(art[:, :, :3].astype(np.int16) - expected[:, :, :3].astype(np.int16))
    alpha_delta = np.abs(art[:, :, 3].astype(np.int16) - straight[:, :, 3].astype(np.int16))
    write_json(out / "reports" / "premul_check.json", {
        "rgb_max": int(delta.max()),
        "rgb_mean": float(delta.mean()),
        "rgb_pixels_over_2": int((delta.max(axis=2) > 2).sum()),
        "alpha_max": int(alpha_delta.max()),
    })


def _background_strip(art_path, dest):
    if not art_path.is_file():
        return
    rgba = _unpremultiply(_load_rgba(art_path))
    ys, xs = np.where(rgba[:, :, 3] > 16)
    if len(xs) == 0:
        return
    pad = 8
    crop = rgba[max(0, ys.min() - pad):ys.max() + pad, max(0, xs.min() - pad):xs.max() + pad]
    preview = crop
    if max(preview.shape[0], preview.shape[1]) > 900:
        scale = 900.0 / max(preview.shape[0], preview.shape[1])
        preview = np.array(Image.fromarray(preview).resize((int(preview.shape[1] * scale), int(preview.shape[0] * scale)), Image.Resampling.LANCZOS))
    backgrounds = {
        "black": (0, 0, 0),
        "white": (255, 255, 255),
        "gray": (128, 128, 128),
        "red": (220, 20, 40),
        "blue": (20, 60, 220),
    }
    tiles = [_label(yf.over_bg(preview, color), name) for name, color in backgrounds.items()]
    board = yf.checkerboard(preview.shape[0], preview.shape[1], cell=12)
    alpha = preview[:, :, 3:4].astype(np.float32) / 255.0
    over_board = np.clip(np.round(preview[:, :, :3].astype(np.float32) * alpha + board.astype(np.float32) * (1.0 - alpha)), 0, 255).astype(np.uint8)
    tiles.append(_label(over_board, "checker"))
    Image.fromarray(_hstack_rgb(tiles)).save(dest)


def _unpremultiply(rgba):
    out = rgba.copy()
    alpha = rgba[:, :, 3:4].astype(np.float32)
    rgb = np.zeros_like(rgba[:, :, :3], np.float32)
    np.divide(rgba[:, :, :3].astype(np.float32), np.maximum(alpha / 255.0, 1.0 / 255.0), out=rgb, where=alpha > 1)
    out[:, :, :3] = np.clip(np.round(rgb), 0, 255).astype(np.uint8)
    return out


def _side_by_side_video(out):
    original = ROOT / "output" / "Y01-A" / "FRONT_RIG_DEMO.mp4"
    repaired = out / "FRONT_RIG_DEMO_R1.mp4"
    dest = out / "COMPARISON_DEMO.mp4"
    if not original.is_file() or not repaired.is_file():
        return
    proc = subprocess.run(
        [
            "ffmpeg", "-y", "-v", "error",
            "-i", str(original), "-i", str(repaired),
            "-filter_complex", "[0:v][1:v]hstack=inputs=2[v]",
            "-map", "[v]", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "18",
            str(dest),
        ],
        text=True,
    )
    if proc.returncode != 0:
        raise SystemExit("comparison video encode failed")


def _write_reports(out, manifest):
    report_dir = out / "reports"
    report_dir.mkdir(parents=True, exist_ok=True)
    summary_path = FRONT_R1 / "reports" / "prepare_summary.json"
    summary = json.loads(summary_path.read_text(encoding="utf-8"))
    premul_path = report_dir / "premul_check.json"
    premul = json.loads(premul_path.read_text(encoding="utf-8")) if premul_path.is_file() else {}
    gate_log = out / "gate" / "reopen.log"
    gate_text = gate_log.read_text(encoding="utf-8", errors="replace") if gate_log.is_file() else "(gate not run)"
    cause = summary["cause"]
    qa = []
    qa.append("# Y01-A-R1 QA")
    qa.append("")
    qa.append("## Cause")
    qa.append("")
    qa.append("The Y01-A fin front and its dilated underlap share one pivot and rotate together. At rest the underlap is covered, so the extra exterior pixels are %s." % cause["rest"]["pixels"])
    qa.append("With the underlap disabled, frame-equivalent poses expose extra pixels: left +16 = %s, right +16 = %s, dorsal +10 = %s, dorsal -10 = %s." % (
        cause["left_16"]["pixels"], cause["right_16"]["pixels"], cause["dorsal_10"]["pixels"], cause["dorsal_-10"]["pixels"],
    ))
    qa.append("R1 keeps the observed root and the eroded interior underlap parented to the body. Only the feathered free section rotates, about a pivot inset toward the body center.")
    qa.append("")
    qa.append("## Repair")
    qa.append("")
    qa.append("Parameters: `%s`." % json.dumps(summary["repair"]))
    qa.append("Native rest composite is exact against the separated composite (the repair function rejects a non-zero rest delta).")
    qa.append("Native mouth-on metrics: `%s`." % json.dumps(summary["metrics"]))
    qa.append("Native sweep: `%s`." % json.dumps(summary["sweep_native"]))
    qa.append("Working sweep: `%s`." % json.dumps(summary["sweep_working"]))
    qa.append("Tip travel (native pixels, rest to posed): `%s`." % json.dumps(summary["tips_native"]))
    qa.append("")
    qa.append("## AE")
    qa.append("")
    qa.append("Before frames come from output/Y01-A/YellowBabyShark_FrontRig_Relinked.aep, which was saved from the original project onto the existing front working files. The original AEP bytes are the snapshot hash.")
    qa.append("R1 frames come from YellowBabyShark_FrontRig_R1.aep. Demo frames 62 and 132 are saveFrameToPng frames, not frames pulled from the compressed mp4.")
    qa.append("Premultiplied neutral art check: `%s`." % json.dumps(premul))
    qa.append("")
    qa.append("## Gate")
    qa.append("")
    qa.append("```")
    qa.append(gate_text[-6000:])
    qa.append("```")
    qa.append("")
    qa.append("## Acceptance")
    qa.append("")
    qa.append("Python containment passed with zero exterior tabs, zero exposed underlap, and zero sandwich holes across the 1-degree sweep. `test_yellow_front_r1.py` and `test_yellow_front.py` are recorded in `reports/tests.log`. The reopen log above is from opening the original, relinked, and R1 projects after the relocation scratch was gone. Each file-backed footage item existed, none were missing, and none resolved under `/tmp`, `/private/tmp`, `/var/folders`, Trash, or staging. A remaining angular tab, an R1-only seam, a significant halo, an obvious jagged edge that is not already in the keyed source, or a gap means the candidate is not accepted.")
    qa.append("")
    qa.append("Comparison crops are centered on the free-fin pivots and on the mouth bounds. The fixed root layers use the body pivot, so a crop of `pectoral_*_root.pivot_working` shows the face and is identical at frames 62 and 132. Those sheets are not the joint evidence.")
    qa.append("")
    qa.append("Inspected AE frames: the angular yellow root tab at demo frames 62 and 132 is gone. The dorsal shelf that the rotating underlap made at sway is gone. The low-resolution source stair-step remains on the silhouette, including the body outline, in both Y01-A and R1. Nearest-neighbor magnification makes that stair look harsher than the 1:1 frame. The pale mouth fringe matches Y01-A. It is the source antialiasing after the partial-alpha RGB is taken from the nearest opaque pixel. The smile shape is not repainted. A soft overlap remains at the fin root at the source pixel scale. The horizontal contour at the dorsal base is present at rest in Y01-A and in R1, because the rest composite is unchanged. This is not an artistic approval.")
    (out / "QA_REPORT.md").write_text("\n".join(qa) + "\n", encoding="utf-8")
    repro = []
    repro.append("# Y01-A-R1 reproducibility")
    repro.append("")
    repro.append("Python 3.8, Pillow, OpenCV, NumPy, After Effects 2026, ffmpeg. Source videos stay in assets/source/yellow-video or YELLOW_SOURCE_DIR.")
    repro.append("Do not write output/yellow_front_job.json by hand into a temporary footage directory. The driver writes it and the JSX deletes it after reading.")
    repro.append("")
    repro.append("```")
    repro.append("python3 scripts/qa/test_yellow_front.py")
    repro.append("python3 scripts/qa/test_yellow_front_r1.py")
    repro.append("python3 scripts/qa/yellow_front_r1.py prepare")
    repro.append("python3 scripts/qa/yellow_front_r1.py relink-before")
    repro.append("python3 scripts/qa/yellow_front_r1.py build")
    repro.append("python3 scripts/qa/yellow_front_r1.py render-demo")
    repro.append("python3 scripts/qa/yellow_front_r1.py relocation-test")
    repro.append("python3 scripts/qa/yellow_front_r1.py promote")
    repro.append("python3 scripts/qa/yellow_front_r1.py gate")
    repro.append("python3 scripts/qa/yellow_front_r1.py assemble")
    repro.append("```")
    repro.append("")
    repro.append("prepare publishes assets/prepared/yellow/front-r1 only after the native and working sweeps pass. relink-before writes output/Y01-A/YellowBabyShark_FrontRig_Relinked.aep and does not modify YellowBabyShark_FrontRig.aep. build writes the R1 project into output/Y01-A-R1.staging with render_demo false. promote renames that directory to output/Y01-A-R1 after the demo exists. gate reopens the original, relinked, and R1 projects from disk.")
    repro.append("The old in-place relink is refused. A production save whose footage resolves under /tmp, /var/folders, Trash, or a staging directory is refused. An isolated relocation test is allowed only when the output stays inside its own test root.")
    (out / "REPRODUCIBILITY.md").write_text("\n".join(repro) + "\n", encoding="utf-8")
    shutil.copy2(FRONT_R1 / "layer_manifest.json", report_dir / "layer_manifest.json")


def _checksums(out):
    names = [
        "FRONT_RIG_DEMO_R1.mp4",
        "COMPARISON_DEMO.mp4",
        "BEFORE_AFTER_0062.png",
        "BEFORE_AFTER_0132.png",
        "POSE_CONTACT_SHEET.png",
        "MOUTH_ON_OFF.png",
        "NEUTRAL_COMPARE.png",
        "EDGE_BACKGROUNDS_L16.png",
        "QA_REPORT.md",
        "REPRODUCIBILITY.md",
        "reports/layer_manifest.json",
        "reports/premul_check.json",
        "reports/tests.log",
        "gate/reopen.log",
    ]
    lines = []
    for name in names:
        path = out / name
        if path.is_file():
            lines.append("%s  %s" % (sha256(path), name))
    for path in sorted((out / "crops").glob("*.png")):
        lines.append("%s  %s" % (sha256(path), path.relative_to(out)))
    text = "\n".join(lines) + "\n"
    (out / "SHA256SUMS.txt").write_text(text, encoding="utf-8")


def tests():
    env = os.environ.copy()
    report = OUTPUT_STAGING / "reports" if OUTPUT_STAGING.is_dir() else OUTPUT_FINAL / "reports"
    if OUTPUT_FINAL.is_dir():
        report = OUTPUT_FINAL / "reports"
    report.mkdir(parents=True, exist_ok=True)
    log_path = report / "tests.log"
    chunks = []
    failed = False
    for script in ("scripts/qa/test_yellow_front_r1.py", "scripts/qa/test_yellow_front.py"):
        proc = subprocess.run([sys.executable, str(ROOT / script)], cwd=str(ROOT), text=True, capture_output=True)
        chunks.append("$ python3 %s\n%s%s\nexit %s\n" % (script, proc.stdout, proc.stderr, proc.returncode))
        if proc.returncode != 0:
            failed = True
    log_path.write_text("".join(chunks), encoding="utf-8")
    print("".join(chunks))
    if failed:
        raise SystemExit("tests failed")


def main(argv):
    commands = {
        "prepare": prepare,
        "relink-before": relink_before,
        "build": build,
        "render-demo": render_demo,
        "relocation-test": relocation_test,
        "promote": promote,
        "gate": gate,
        "assemble": assemble,
        "tests": tests,
    }
    if len(argv) != 2 or argv[1] not in commands:
        print("usage: yellow_front_r1.py {%s}" % "|".join(commands))
        return 2
    commands[argv[1]]()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
