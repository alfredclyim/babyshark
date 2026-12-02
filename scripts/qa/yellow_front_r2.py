"""Y01-A-R2 driver: clean Yellow front edges and the mouth base.

R1 layers, the R1 project, the relinked baseline, and the original project stay
in place. New layers go to assets/prepared/yellow/front-r2/. The R2 project is
output/Y01-A-R2/YellowBabyShark_FrontRig_R2.aep.

Commands: prepare, build, render-demo, relocation-test, promote, gate, assemble, tests.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
import prepare_yellow_front as prep
import yellow_front as yf
import yellow_front_paths as paths
import yellow_front_r1 as r1


ROOT = Path(__file__).resolve().parents[2]
FRONT_R2 = ROOT / "assets" / "prepared" / "yellow" / "front-r2"
FRONT_R2_STAGING = ROOT / "assets" / "prepared" / "yellow" / "front-r2.staging"
OUTPUT_STAGING = ROOT / "output" / "Y01-A-R2.staging"
OUTPUT_FINAL = ROOT / "output" / "Y01-A-R2"
R1_DIR = ROOT / "output" / "Y01-A-R1"
R1_AEP = R1_DIR / "YellowBabyShark_FrontRig_R1.aep"
R2_AEP_NAME = "YellowBabyShark_FrontRig_R2.aep"
JOB = ROOT / "output" / "yellow_front_job.json"


def production_roots():
    return [
        str(ROOT / "output" / "Y01-A"),
        str(ROOT / "output" / "Y01-A-R1"),
        str(ROOT / "output" / "Y01-A-R1.staging"),
        str(OUTPUT_FINAL),
        str(OUTPUT_STAGING),
        str(ROOT / "assets" / "prepared"),
    ]


def protected_outputs():
    return [
        str(r1.BASELINE_AEP),
        str(r1.RELINKED_AEP),
        str(R1_AEP),
        str(OUTPUT_FINAL / R2_AEP_NAME),
        str(OUTPUT_STAGING / R2_AEP_NAME),
    ]


def preserved_files():
    files = [r1.BASELINE_AEP, r1.RELINKED_AEP, R1_AEP]
    files.extend(sorted((r1.FRONT_R1 / "working").glob("*.png")))
    return [path for path in files if path.is_file()]


def preserved_hashes():
    return {str(path): r1.sha256(path) for path in preserved_files()}


def assert_preserved(before):
    for path, digest in before.items():
        if r1.sha256(path) != digest:
            raise SystemExit("preserved file changed: %s" % path)


def _sweep_or_die(rig, fin_step, label, radius):
    started = time.time()
    print("sweep %s step %s" % (label, fin_step), flush=True)
    report = yf.sweep_repaired(rig, fin_step=fin_step, dorsal_step=1, radius=radius)
    report["seconds"] = round(time.time() - started, 2)
    print(
        "sweep %s samples %s worst holes %s exposed %s detached %s tabs %s" % (
            label, report["samples"], report["worst_holes"], report["worst_exposed_under"],
            report["worst_detached"], report["worst_exterior_tabs"],
        ),
        flush=True,
    )
    if report["failing"]:
        raise SystemExit("%s sweep failed %s poses" % (label, len(report["failing"])))
    report.pop("failing")
    return report


def _load_r1_working(order):
    layers = {}
    folder = r1.FRONT_R1 / "working"
    for name in order:
        path = folder / (name + ".png")
        if not path.is_file():
            raise SystemExit("missing R1 working layer %s" % path)
        layers[name] = np.array(Image.open(path).convert("RGBA"))
    return layers


def _tip_motion(repaired, refined):
    tips = {}
    cases = (("left_16", 16, 0, 0, "left", "pectoral_left_front"), ("right_16", 0, 16, 0, "right", "pectoral_right_front"), ("dorsal_10", 0, 0, 10, "dorsal", "dorsal_front"))
    for label, left, right, dorsal, side, fin in cases:
        _old_comp, old_layers = yf.pose_repaired(repaired, left, right, dorsal)
        _new_comp, new_layers = yf.pose_repaired(refined, left, right, dorsal)
        old = r1.tip_report(repaired["layers"][fin], old_layers[fin], side)
        new = r1.tip_report(refined["layers"][fin], new_layers[fin], side)
        dot = old["delta"][0] * new["delta"][0] + old["delta"][1] * new["delta"][1]
        old_norm = (old["delta"][0] ** 2 + old["delta"][1] ** 2) ** 0.5
        new_norm = (new["delta"][0] ** 2 + new["delta"][1] ** 2) ** 0.5
        if dot <= 0 or new_norm < 0.45 * old_norm:
            raise SystemExit("refined tip motion regressed: %s old %s new %s" % (label, old, new))
        tips[label] = {"r1": old, "r2": new, "dot": round(dot, 3), "norm_ratio": round(new_norm / old_norm, 3)}
    return tips


def _sample_poses(rig, radius):
    samples = []
    for left, right, dorsal in ((16, 0, 0), (0, 16, 0), (0, 0, 10), (0, 0, -10), (18, -12, 10)):
        metrics = r1.pose_metrics(rig, left, right, dorsal)
        if metrics["holes"] or metrics["exposed_under"] or metrics["exterior_tabs"] or sum(metrics["detached"].values()):
            raise SystemExit("sample pose leaked %s" % {key: metrics[key] for key in ("left", "right", "dorsal", "holes", "exposed_under", "detached", "exterior_tabs")})
        samples.append({key: metrics[key] for key in ("left", "right", "dorsal", "holes", "exposed_under")})
    return samples


def prepare():
    if FRONT_R2.exists() or FRONT_R2_STAGING.exists():
        raise SystemExit("front-r2 already exists; refusing to replace it")
    if not (r1.FRONT_R1 / "working").is_dir():
        raise SystemExit("R1 working layers are required and were not found")
    if not R1_AEP.is_file():
        raise SystemExit("R1 project is required and was not found")
    r1.check_protected()
    r1.verify_snapshot()
    kept = preserved_hashes()
    folder = prep.source_dir()
    sources = prep.verify_sources(folder)
    before_sources = {name: r1.sha256(folder / name) for name in prep.EXPECTED}
    try:
        _prepare_body(sources, before_sources, kept)
    except BaseException:
        if FRONT_R2_STAGING.exists() and not FRONT_R2.exists():
            shutil.rmtree(FRONT_R2_STAGING)
        raise
    assert_preserved(kept)
    r1.verify_snapshot()
    print("prepared %s" % FRONT_R2)


def _prepare_body(sources, before_sources, kept):
    folder = prep.source_dir()
    report_dir = FRONT_R2_STAGING / "reports"
    report_dir.mkdir(parents=True, exist_ok=True)
    rgb = yf.load_rgb(folder / prep.FRONT_PNG)
    keyed, key_report = yf.key_green(rgb)
    separated = yf.separate_keyed(keyed)
    repaired = yf.repair_fin_layers(separated, **r1.REPAIR)
    native = yf.refine_native_appearance(repaired)
    edit_band = native["masks"]["edit_band"]
    native_delta = np.any(native["composite"] != repaired["composite"], axis=2)
    outside = int((native_delta & ~edit_band).sum())
    if outside:
        raise SystemExit("native composite changed outside the edit band: %s" % outside)
    full_delta = np.abs(native["composite"].astype(np.int16) - repaired["composite"].astype(np.int16))
    tips = _tip_motion(repaired, native)
    _sample_poses(native, 42)
    print("loading R1 working layers", flush=True)
    r1_working = _load_r1_working(repaired["order"])
    worked = yf.apply_working_edges(native, r1_working, prep.WORKING_SCALE)
    working_rig = {
        "layers": worked["layers"],
        "pivots": {name: yf.scale_point(point, prep.WORKING_SCALE) for name, point in native["pivots"].items()},
        "order": list(native["order"]),
        "masks": native["masks"],
        "composite": worked["composite"],
        "repair": native["repair"],
    }
    _sample_poses(working_rig, 42 * prep.WORKING_SCALE)
    native_sweep = _sweep_or_die(native, 1, "native", 42)
    working_sweep = _sweep_or_die(working_rig, 1, "working", 42 * prep.WORKING_SCALE)
    native_dir = FRONT_R2_STAGING / "native"
    working_dir = FRONT_R2_STAGING / "working"
    mask_dir = native_dir / "masks"
    for path in (native_dir, working_dir, mask_dir):
        path.mkdir(parents=True, exist_ok=True)
    for name, layer in native["layers"].items():
        yf.save_png(native_dir / (name + ".png"), layer)
        yf.save_png(working_dir / (name + ".png"), worked["layers"][name])
    yf.save_png(native_dir / "composite_mouth_on.png", native["composite"])
    off = dict(native["layers"])
    off["mouth_rest"] = np.zeros_like(off["mouth_rest"])
    yf.save_png(native_dir / "composite_mouth_off.png", yf.composite_layers(off, native["order"]))
    yf.save_png(working_dir / "composite_mouth_on.png", worked["composite"])
    working_off = dict(worked["layers"])
    working_off["mouth_rest"] = np.zeros_like(working_off["mouth_rest"])
    yf.save_png(working_dir / "composite_mouth_off.png", yf.composite_layers(working_off, worked["order"]))
    for name, mask in native["masks"].items():
        if getattr(mask, "dtype", None) == bool:
            prep.save_mask(mask_dir / (name + ".png"), mask)
    records = r1.r1_records(native, working_rig)
    build = r1.rig_build_r1(records, FRONT_R2 / "working", OUTPUT_STAGING)
    build["project_name"] = R2_AEP_NAME
    build["marker"] = "Y01-A-R2 edge and mouth-base cleanup. R1 fin roots kept. Rest mouth only."
    if paths.temporary_reason(FRONT_R2 / "working"):
        raise SystemExit("final footage path looks temporary")
    manifest = {
        "character": "yellow_baby_shark",
        "view": "front",
        "stage": "Y01-A-R2",
        "native_canvas": [int(keyed.shape[1]), int(keyed.shape[0])],
        "working_scale": prep.WORKING_SCALE,
        "working_canvas": [int(keyed.shape[1] * prep.WORKING_SCALE), int(keyed.shape[0] * prep.WORKING_SCALE)],
        "interpolation": "R1 premultiplied Lanczos x3 kept outside the edit band. Silhouette alpha is a clamped contour resampled at 3x.",
        "source_reference": prep.FRONT_PNG,
        "source_hashes": sources,
        "key": key_report,
        "repair": repaired["repair"],
        "refine": native["refine"],
        "layers": records,
        "draw_order_top_to_bottom": r1.R1_LAYER_ORDER_TOP,
        "composite_order_bottom_to_top": list(native["order"]),
        "controls": r1.controls_for_r1(),
        "placeholders": ["MOUTH_INDEX other than 0", "EYE_LOOK_X", "EYE_LOOK_Y", "EYE_LOOK_AMOUNT", "BLINK_BOTH", "BLINK_LEFT", "BLINK_RIGHT"],
        "native_outside_edit_band": outside,
        "native_full_max_abs": int(full_delta.max()),
        "native_changed_pixels": int(native_delta.sum()),
        "edit_band_pixels": int(edit_band.sum()),
        "working_junction_sealed": int(worked["junction_sealed"]),
        "working_sandwich_sealed": int(worked["sandwich_sealed"]),
        "working_affected_pixels": int(worked["affected_pixels"]),
        "tips_native": tips,
        "sweep_native": {key: native_sweep[key] for key in ("samples", "worst_holes", "worst_exposed_under", "worst_detached", "worst_exterior_tabs", "seconds")},
        "sweep_working": {key: working_sweep[key] for key in ("samples", "worst_holes", "worst_exposed_under", "worst_detached", "worst_exterior_tabs", "seconds")},
        "candidate": True,
        "source_resolution_limit": "The supplied master is 688x464. Edge cleanup anti-aliases that contour. It does not invent a higher-resolution drawing.",
    }
    r1.write_json(FRONT_R2_STAGING / "layer_manifest.json", manifest)
    r1.write_json(FRONT_R2_STAGING / "rig_build.json", build)
    r1.write_json(report_dir / "prepare_summary.json", {
        "refine": native["refine"],
        "tips_native": tips,
        "native_outside_edit_band": outside,
        "native_full_max_abs": int(full_delta.max()),
        "native_changed_pixels": int(native_delta.sum()),
        "edit_band_pixels": int(edit_band.sum()),
        "sweep_native": manifest["sweep_native"],
        "sweep_working": manifest["sweep_working"],
        "repair": repaired["repair"],
    })
    after_sources = {name: r1.sha256(folder / name) for name in prep.EXPECTED}
    if after_sources != before_sources:
        raise SystemExit("source package changed during prepare")
    assert_preserved(kept)
    r1.verify_snapshot()
    FRONT_R2_STAGING.rename(FRONT_R2)


def build():
    r1.verify_snapshot()
    kept = preserved_hashes()
    build_json = FRONT_R2 / "rig_build.json"
    if not build_json.is_file():
        raise SystemExit("missing %s" % build_json)
    spec = json.loads(build_json.read_text(encoding="utf-8"))
    if Path(spec["footage_dir"]).resolve() != (FRONT_R2 / "working").resolve():
        raise SystemExit("rig footage_dir is not the durable front-r2 working directory")
    if paths.temporary_reason(spec["footage_dir"]):
        raise SystemExit("refusing to build with temporary footage")
    if spec.get("project_name") != R2_AEP_NAME:
        raise SystemExit("build json project name is not R2")
    OUTPUT_STAGING.mkdir(parents=True, exist_ok=True)
    log_path = OUTPUT_STAGING / "build.log"
    if log_path.exists():
        log_path.unlink()
    r1.write_job({
        "action": "build",
        "build_json": str(build_json),
        "render_demo": False,
        "log": str(log_path),
    })
    r1.run_ae("scripts/after_effects/build_yellow_front_rig.jsx", 2400)
    r1.assert_ae_log(log_path)
    project = OUTPUT_STAGING / R2_AEP_NAME
    if not project.is_file():
        raise SystemExit("R2 AEP was not written")
    assert_preserved(kept)
    r1.verify_snapshot()
    print("built %s" % project)


def render_demo():
    r1.verify_snapshot()
    kept = preserved_hashes()
    project = OUTPUT_STAGING / R2_AEP_NAME
    if not project.is_file():
        raise SystemExit("build the R2 project before the demo")
    frames = OUTPUT_STAGING / "renders" / "demo_frames"
    if frames.exists():
        shutil.rmtree(frames)
    frames.mkdir(parents=True)
    log_path = OUTPUT_STAGING / "ae" / "render_demo.log"
    log_path.parent.mkdir(parents=True, exist_ok=True)
    r1.write_job({
        "action": "render",
        "log": str(log_path),
        "input_project": str(project),
        "output_project": str(project),
        "footage_dir": str(FRONT_R2 / "working"),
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
    })
    r1.run_ae("scripts/after_effects/relink_yellow_front_rig.jsx", 7200)
    r1.assert_ae_log(log_path)
    dest = OUTPUT_STAGING / "FRONT_RIG_DEMO_R2.mp4"
    r1._encode_demo(frames, dest)
    reclaimed = _directory_bytes(frames)
    shutil.rmtree(frames)
    r1.write_json(OUTPUT_STAGING / "reports" / "scratch_reclaimed.json", {"demo_frames_bytes": reclaimed})
    assert_preserved(kept)
    r1.verify_snapshot()
    print("demo encoded, reclaimed %s bytes of frames" % reclaimed)


def _directory_bytes(folder):
    total = 0
    for path in Path(folder).rglob("*"):
        if path.is_file():
            total += path.stat().st_size
    return total


def relocation_test():
    r1.verify_snapshot()
    kept = preserved_hashes()
    before = r1.sha256(r1.BASELINE_AEP)
    relinked_before = r1.sha256(r1.RELINKED_AEP)
    isolated = Path("/tmp/y01a-r2-isolated-reloc").resolve()
    if isolated.exists():
        shutil.rmtree(isolated)
    footage = isolated / "footage"
    footage.mkdir(parents=True)
    for name in (
        "dorsal_under", "pectoral_left_under", "pectoral_right_under", "dorsal_front",
        "pectoral_left_front", "pectoral_right_front", "body", "mouth_rest",
    ):
        shutil.copy2(r1.BASELINE_WORKING / (name + ".png"), footage / (name + ".png"))
    shutil.copy2(r1.BASELINE_AEP, isolated / "input.aep")
    OUTPUT_STAGING.mkdir(parents=True, exist_ok=True)
    refused = OUTPUT_STAGING / "must_not_save.aep"
    if refused.exists():
        refused.unlink()
    log_path = isolated / "refuse.log"
    r1.write_job({
        "action": "relink",
        "input_project": str(isolated / "input.aep"),
        "output_project": str(refused),
        "footage_dir": str(footage),
        "protected_outputs": protected_outputs(),
        "production_roots": production_roots(),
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
        "protected_outputs": protected_outputs(),
        "production_roots": production_roots(),
        "relocation_test": True,
        "isolated_test_root": str(isolated),
        "log": str(allowed_log),
    })
    r1.run_ae("scripts/after_effects/relink_yellow_front_rig.jsx", 600)
    r1.assert_ae_log(allowed_log)
    if not allowed_out.is_file():
        raise SystemExit("isolated relocation did not write its own AEP")
    if r1.sha256(r1.BASELINE_AEP) != before or r1.sha256(r1.RELINKED_AEP) != relinked_before:
        raise SystemExit("baseline AEP changed during relocation")
    note = OUTPUT_STAGING / "ae" / "relocation_test.txt"
    note.parent.mkdir(parents=True, exist_ok=True)
    note.write_text("refusal_contains_ERROR=1\nisolated_output=%s\n" % allowed_out, encoding="utf-8")
    shutil.rmtree(isolated)
    assert_preserved(kept)
    r1.verify_snapshot()
    print("relocation test passed and scratch removed")


def promote():
    r1.verify_snapshot()
    if OUTPUT_FINAL.exists():
        raise SystemExit("refusing to replace %s" % OUTPUT_FINAL)
    if not (OUTPUT_STAGING / R2_AEP_NAME).is_file():
        raise SystemExit("nothing to promote")
    if not (OUTPUT_STAGING / "FRONT_RIG_DEMO_R2.mp4").is_file():
        raise SystemExit("demo is missing; not promoting")
    OUTPUT_STAGING.rename(OUTPUT_FINAL)
    if not (OUTPUT_FINAL / R2_AEP_NAME).is_file():
        raise SystemExit("promoted AEP missing")
    print("promoted %s" % OUTPUT_FINAL)


def gate():
    r1.verify_snapshot()
    kept = preserved_hashes()
    project = OUTPUT_FINAL / R2_AEP_NAME
    if not project.is_file():
        raise SystemExit("missing %s" % project)
    before = r1.sha256(project)
    gate_dir = OUTPUT_FINAL / "gate" / "r2"
    gate_dir.mkdir(parents=True, exist_ok=True)
    log_path = OUTPUT_FINAL / "gate" / "reopen.log"
    if log_path.exists():
        log_path.unlink()
    frames = [
        {"comp": "YB_FRONT_DEMO", "file": str(gate_dir / ("frame_%04d.png" % frame)), "frame": frame}
        for frame in (0, 62, 132)
    ]
    frames.append({
        "comp": "YB_FRONT_NEUTRAL",
        "file": str(gate_dir / "mouth_off.png"),
        "frame": 0,
        "sliders": [{"comp": "YB_ART_MASTER", "control": "FACIAL_CONTROL", "name": "MOUTH_VISIBLE", "value": 0}],
    })
    r1.write_job({
        "action": "gate",
        "log": str(log_path),
        "footage_dir": str(FRONT_R2 / "working"),
        "protected_outputs": protected_outputs(),
        "production_roots": production_roots(),
        "projects": [{"path": str(project), "frames": frames}],
    })
    r1.run_ae("scripts/after_effects/relink_yellow_front_rig.jsx", 1800)
    text = r1.assert_ae_log(log_path)
    if "missing=1" in text or "temporary footage" in text:
        raise SystemExit("gate found missing or temporary footage")
    if r1.sha256(project) != before:
        raise SystemExit("gate changed the R2 project")
    assert_preserved(kept)
    r1.verify_snapshot()
    print("gate passed")


def _open_rgb(path):
    return Image.open(path).convert("RGB")


def _pair(left, right, left_label, right_label, dest):
    image = r1._hstack_images([
        r1._caption(left, left_label),
        r1._caption(right, right_label),
    ])
    image.save(dest)


def assemble():
    out = OUTPUT_FINAL if OUTPUT_FINAL.is_dir() else OUTPUT_STAGING
    manifest = json.loads((FRONT_R2 / "layer_manifest.json").read_text(encoding="utf-8"))
    by_name = {layer["name"]: layer for layer in manifest["layers"]}
    boxes = r1.comparison_boxes(by_name)
    r1_gate = R1_DIR / "gate" / "r1"
    r2_gate = out / "gate" / "r2"
    poses_r1 = R1_DIR / "renders" / "poses"
    poses_r2 = out / "renders" / "poses"
    crop_dir = out / "crops"
    crop_dir.mkdir(parents=True, exist_ok=True)
    pairs = [
        ("0000", r1_gate / "frame_0000.png", r2_gate / "frame_0000.png"),
        ("0062", r1_gate / "frame_0062.png", r2_gate / "frame_0062.png"),
        ("0132", r1_gate / "frame_0132.png", r2_gate / "frame_0132.png"),
    ]
    for label, old_path, new_path in pairs:
        if not old_path.is_file() or not new_path.is_file():
            raise SystemExit("missing comparison frame %s" % label)
        old = _open_rgb(old_path)
        new = _open_rgb(new_path)
        if old.size != (1920, 1080) or new.size != (1920, 1080):
            raise SystemExit("frame size %s" % label)
        _pair(old, new, "R1 " + label, "R2 " + label, out / ("BEFORE_AFTER_%s.png" % label))
        for name, box in boxes.items():
            crop_old = r1._crop_image(old, box)
            crop_new = r1._crop_image(new, box)
            _pair(crop_old, crop_new, "R1", "R2", crop_dir / ("%s_%s.png" % (name, label)))
    pose_names = ["D10", "D-10", "L16", "L18", "R16", "R18", "combo_18_n12_10", "combo_n12_18_n10"]
    for name in pose_names:
        old_path = poses_r1 / (name + ".png")
        new_path = poses_r2 / (name + ".png")
        if not old_path.is_file() or not new_path.is_file():
            raise SystemExit("missing pose still %s" % name)
        old = _open_rgb(old_path)
        new = _open_rgb(new_path)
        _pair(old, new, "R1 " + name, "R2 " + name, out / ("POSE_%s.png" % name))
        for crop_name in ("root_left", "root_right", "dorsal", "mouth"):
            box = boxes[crop_name]
            _pair(r1._crop_image(old, box), r1._crop_image(new, box), "R1", "R2", crop_dir / ("%s_%s.png" % (crop_name, name)))
    r1._contact_sheet(poses_r2, out / "POSE_CONTACT_SHEET.png")
    on_path = out / "renders" / "neutral_hd.png"
    off_path = poses_r2 / "mouth_off.png"
    if on_path.is_file() and off_path.is_file():
        _pair(_open_rgb(on_path), _open_rgb(off_path), "mouth on", "mouth off", out / "MOUTH_ON_OFF.png")
    r1_neutral = R1_DIR / "renders" / "neutral_hd.png"
    if r1_neutral.is_file() and on_path.is_file():
        _pair(_open_rgb(r1_neutral), _open_rgb(on_path), "R1 neutral", "R2 neutral", out / "NEUTRAL_COMPARE.png")
    _background_sheet(FRONT_R2 / "working" / "composite_mouth_on.png", out / "EDGE_BACKGROUNDS.png")
    _comparison_video(out)
    _write_reports(out, manifest)
    _checksums(out)
    print("assembled %s" % out)


def _background_sheet(path, dest):
    rgba = np.array(Image.open(path).convert("RGBA"))
    ys, xs = np.where(rgba[:, :, 3] > 16)
    pad = 8
    crop = rgba[max(0, ys.min() - pad):ys.max() + pad, max(0, xs.min() - pad):xs.max() + pad]
    scale = 900.0 / max(crop.shape[0], crop.shape[1])
    preview = np.array(Image.fromarray(crop).resize((int(crop.shape[1] * scale), int(crop.shape[0] * scale)), Image.Resampling.LANCZOS))
    colors = [("black", (0, 0, 0)), ("white", (255, 255, 255)), ("gray", (128, 128, 128)), ("blue", (20, 60, 220)), ("green", (20, 160, 50))]
    tiles = [r1._label(yf.over_bg(preview, color), name) for name, color in colors]
    Image.fromarray(r1._hstack_rgb(tiles)).save(dest)


def _comparison_video(out):
    original = R1_DIR / "FRONT_RIG_DEMO_R1.mp4"
    repaired = out / "FRONT_RIG_DEMO_R2.mp4"
    dest = out / "COMPARISON_DEMO.mp4"
    if not original.is_file() or not repaired.is_file():
        return
    proc = subprocess.run(
        [
            "ffmpeg", "-y", "-v", "error",
            "-i", str(original), "-i", str(repaired),
            "-filter_complex", "[0:v]scale=960:540[a];[1:v]scale=960:540[b];[a][b]hstack=inputs=2[v]",
            "-map", "[v]", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "18",
            str(dest),
        ],
        text=True,
    )
    if proc.returncode != 0:
        raise SystemExit("comparison video encode failed")


def _write_reports(out, manifest):
    summary = json.loads((FRONT_R2 / "reports" / "prepare_summary.json").read_text(encoding="utf-8"))
    gate_log = out / "gate" / "reopen.log"
    gate_text = gate_log.read_text(encoding="utf-8", errors="replace") if gate_log.is_file() else "(gate not run)"
    refine = summary["refine"]
    qa = []
    qa.append("# Y01-A-R2 QA")
    qa.append("")
    qa.append("Candidate. The supplied master is 688x464. This pass anti-aliases that contour and cleans the mouth fringe. It does not invent a higher-resolution drawing, and it is not an artistic approval.")
    qa.append("")
    qa.append("## What changed")
    qa.append("")
    qa.append("Silhouette alpha in a narrow band is a clamped moving-average contour, area-sampled at 3x, with rim RGB taken from the nearest opaque interior pixel. The dorsal-base color is a vertical-only blur. The smile is the original footprint, colored from the saturated pink core, and the belly under it is local source shading. R1 root, free-fin, and underlap geometry is unchanged.")
    qa.append("Parameters: `%s`." % json.dumps(refine.get("params", {})))
    qa.append("Native silhouette shift (alpha >= 128): `%s`." % json.dumps(refine.get("silhouette_shift", {})))
    qa.append("Native pixels changed: %s. Edit-band pixels: %s. Pixels outside that band that differ from R1: %s. Full-frame max absolute delta, including the band: %s." % (
        summary["native_changed_pixels"], summary["edit_band_pixels"], summary["native_outside_edit_band"], summary["native_full_max_abs"],
    ))
    qa.append("Mouth-off pink residual: %s. Pale opaque pixels on the mouth layer: %s." % (refine.get("mouth_off_pink"), refine.get("mouth_pale_fringe")))
    qa.append("Junction pixels repainted so the fin stays against the belly: native %s, working %s. Clear sandwich pixels sealed on the body: %s." % (
        refine.get("junction_sealed"), manifest.get("working_junction_sealed"), manifest.get("working_sandwich_sealed"),
    ))
    qa.append("")
    qa.append("## Motion")
    qa.append("")
    qa.append("Pivots, parents, slider signs, ranges, and demo keys match R1. Tip travel: `%s`." % json.dumps(summary["tips_native"]))
    qa.append("Native sweep: `%s`." % json.dumps(summary["sweep_native"]))
    qa.append("Working sweep: `%s`." % json.dumps(summary["sweep_working"]))
    qa.append("")
    qa.append("## What remains")
    qa.append("")
    qa.append("At review size the silhouette, dorsal base, and mouth-off belly read clean, and the smile no longer carries the white fringe. At 1:1 a short stair can remain where a pectoral tucks under the belly. That is the 688-wide source plus the overlap, not a new fin tab. No playback was listened to. ffprobe is the duration check.")
    qa.append("")
    qa.append("## Gate")
    qa.append("")
    qa.append("```")
    qa.append(gate_text[-6000:])
    qa.append("```")
    (out / "QA_REPORT.md").write_text("\n".join(qa) + "\n", encoding="utf-8")
    repro = []
    repro.append("# Y01-A-R2 reproducibility")
    repro.append("")
    repro.append("Python 3, Pillow, OpenCV, NumPy, SciPy, After Effects 2026, ffmpeg. Source videos stay in assets/source/yellow-video or YELLOW_SOURCE_DIR. R1 layers stay in assets/prepared/yellow/front-r1.")
    repro.append("")
    repro.append("```")
    repro.append("python3 scripts/qa/test_yellow_front.py")
    repro.append("python3 scripts/qa/test_yellow_front_r1.py")
    repro.append("python3 scripts/qa/test_yellow_front_r2.py")
    repro.append("python3 scripts/qa/yellow_front_r2.py prepare")
    repro.append("python3 scripts/qa/yellow_front_r2.py build")
    repro.append("python3 scripts/qa/yellow_front_r2.py render-demo")
    repro.append("python3 scripts/qa/yellow_front_r2.py relocation-test")
    repro.append("python3 scripts/qa/yellow_front_r2.py promote")
    repro.append("python3 scripts/qa/yellow_front_r2.py gate")
    repro.append("python3 scripts/qa/yellow_front_r2.py assemble")
    repro.append("```")
    repro.append("")
    repro.append("prepare writes assets/prepared/yellow/front-r2 only after the native and working sweeps pass. It does not modify front-r1, the R1 project, the relinked baseline, or the original project. build writes output/Y01-A-R2.staging. promote renames that directory after the demo exists. gate reopens the promoted R2 project and renders frames 0, 62, 132, and mouth-off.")
    (out / "REPRODUCIBILITY.md").write_text("\n".join(repro) + "\n", encoding="utf-8")
    report_dir = out / "reports"
    report_dir.mkdir(parents=True, exist_ok=True)
    shutil.copy2(FRONT_R2 / "layer_manifest.json", report_dir / "layer_manifest.json")


def _checksums(out):
    names = [
        "FRONT_RIG_DEMO_R2.mp4",
        "COMPARISON_DEMO.mp4",
        "BEFORE_AFTER_0000.png",
        "BEFORE_AFTER_0062.png",
        "BEFORE_AFTER_0132.png",
        "POSE_CONTACT_SHEET.png",
        "MOUTH_ON_OFF.png",
        "NEUTRAL_COMPARE.png",
        "EDGE_BACKGROUNDS.png",
        "QA_REPORT.md",
        "REPRODUCIBILITY.md",
        "reports/layer_manifest.json",
        "gate/reopen.log",
    ]
    lines = []
    for name in names:
        path = out / name
        if path.is_file():
            lines.append("%s  %s" % (r1.sha256(path), name))
    for path in sorted((out / "crops").glob("*.png")):
        lines.append("%s  %s" % (r1.sha256(path), str(path.relative_to(out))))
    for path in sorted(out.glob("POSE_*.png")):
        lines.append("%s  %s" % (r1.sha256(path), path.name))
    (out / "SHA256SUMS.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")


def tests():
    report = OUTPUT_FINAL / "reports" if OUTPUT_FINAL.is_dir() else OUTPUT_STAGING / "reports"
    report.mkdir(parents=True, exist_ok=True)
    log_path = report / "tests.log"
    chunks = []
    failed = False
    for script in ("scripts/qa/test_yellow_front.py", "scripts/qa/test_yellow_front_r1.py", "scripts/qa/test_yellow_front_r2.py"):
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
        "build": build,
        "render-demo": render_demo,
        "relocation-test": relocation_test,
        "promote": promote,
        "gate": gate,
        "assemble": assemble,
        "tests": tests,
    }
    if len(argv) != 2 or argv[1] not in commands:
        print("usage: yellow_front_r2.py {%s}" % "|".join(commands))
        return 2
    commands[argv[1]]()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
