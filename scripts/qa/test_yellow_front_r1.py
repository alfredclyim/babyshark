"""Synthetic checks for the Y01-A-R1 fin root repair and relink guard.

The fixture is a drawn character on a green screen. It does not use project artwork.
"""

from __future__ import annotations

import sys
import traceback
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import yellow_front as yf
import yellow_front_paths as paths


PASSED = 0
FAILED = 0


def check(name, fn):
    global PASSED, FAILED
    try:
        fn()
    except Exception:
        FAILED += 1
        print("FAIL " + name)
        traceback.print_exc()
        return
    PASSED += 1
    print("PASS " + name)


def _synthetic():
    height, width = 180, 220
    image = np.zeros((height, width, 3), np.uint8)
    image[:, :] = (22, 211, 25)
    yy, xx = np.ogrid[:height, :width]
    cx, cy, radius = 110.0, 90.0, 48.0
    dist = np.hypot(xx - cx, yy - cy)
    body = dist <= radius
    image[body] = (236, 214, 48)
    belly = body & (yy > cy + 8)
    image[belly] = (226, 220, 232)
    dorsal = (yy < cy - radius) & (yy > cy - radius - 28) & (np.abs(xx - cx) < (cy - radius - yy) * 0.55 + 2)
    image[dorsal] = (240, 220, 52)
    left = (xx > cx - radius - 34) & (xx < cx - radius + 8) & (yy > cy + 12) & (yy < cy + 34)
    right = (xx > cx + radius - 8) & (xx < cx + radius + 34) & (yy > cy + 12) & (yy < cy + 34)
    image[left | right] = (232, 208, 46)
    smile = (np.abs(xx - cx) < 18) & (np.abs(yy - (cy + 30)) < 2)
    image[smile] = (198, 78, 118)
    fringe = (dist > radius) & (dist < radius + 1.5) & (~dorsal) & (~left) & (~right)
    image[fringe] = (120, 200, 40)
    return image


def _repaired():
    image = _synthetic()
    rgba, _report = yf.key_green(image)
    separated = yf.separate_keyed(rgba)
    repaired = yf.repair_fin_layers(separated)
    return rgba, separated, repaired


def _tip_delta(layer_a, layer_b, side):
    start = yf.outer_tip_centroid(layer_a, side)
    end = yf.outer_tip_centroid(layer_b, side)
    return [end[0] - start[0], end[1] - start[1]]


def test_rest_matches_keyed_and_hides_underlap():
    rgba, _separated, repaired = _repaired()
    delta = np.abs(repaired["composite"].astype(np.int16) - rgba.astype(np.int16))
    assert int(delta.max()) == 0
    assert yf.root_exposure(repaired["layers"]) == 0
    metrics = yf.neutral_metrics(rgba, repaired["composite"], np.zeros(rgba.shape[:2], bool))
    assert metrics["silhouette_iou_alpha_128"] >= 0.995
    assert metrics["interior_excluding_reconstructed"]["mean_abs"] <= 2.0
    off, layers = yf.pose_repaired(repaired, mouth=False)
    assert yf.pink_residual_count(off, repaired["masks"]["mouth_observed"]) == 0
    assert yf.root_exposure(layers) == 0


def test_rotation_matches_baseline_direction_without_a_tab():
    _rgba, separated, repaired = _repaired()
    cases = (
        ("pectoral_left", "left", {"left": 16}),
        ("pectoral_right", "right", {"right": 16}),
        ("dorsal", "dorsal", {"dorsal": 10}),
    )
    for name, side, kwargs in cases:
        posed, layers = yf.pose_repaired(repaired, **kwargs)
        assert yf.root_exposure(layers) == 0
        assert yf.exterior_underlap_components(layers, posed) == []
        assert sum(yf.detached_free_pixels(layers).values()) == 0
        holes = yf.joint_holes(posed, repaired["pivots"], layers["body"])
        assert holes["total"] == 0, holes
        baseline, _old_layers = yf.pose_shared_pivot(separated, **kwargs)
        repaired_move = _tip_delta(repaired["layers"][name + "_front"], layers[name + "_front"], side)
        # Baseline tip uses the unsplit front layer, which includes the root pixels.
        base_move = _tip_delta(separated["layers"][name + "_front"], _warped_front(separated, name, kwargs), side)
        dot = repaired_move[0] * base_move[0] + repaired_move[1] * base_move[1]
        assert dot > 0, (name, repaired_move, base_move)
        assert np.hypot(*repaired_move) > 0.45 * np.hypot(*base_move)
        assert baseline.shape == posed.shape


def _warped_front(separated, name, kwargs):
    left = kwargs.get("left", 0)
    right = kwargs.get("right", 0)
    dorsal = kwargs.get("dorsal", 0)
    degrees = {
        "pectoral_left": -yf.ae_rotation_for_fin_lift("left", left),
        "pectoral_right": -yf.ae_rotation_for_fin_lift("right", right),
        "dorsal": -yf.ae_rotation_for_dorsal_sway(dorsal),
    }
    return yf.warp_layer(separated["layers"][name + "_front"], separated["pivots"][name], degrees[name])


def test_sweep_contains_roots():
    _rgba, _separated, repaired = _repaired()
    report = yf.sweep_repaired(repaired, fin_step=1, dorsal_step=1)
    assert report["samples"] > 80
    assert report["worst_holes"] == 0
    assert report["worst_exposed_under"] == 0
    assert report["worst_detached"] == 0
    assert report["worst_exterior_tabs"] == 0
    assert report["failing"] == []


def test_upscale_keeps_underlap_inside_and_edge_color():
    _rgba, _separated, repaired = _repaired()
    rig = yf.upscale_rig(repaired, 3)
    assert yf.root_exposure(rig["layers"]) == 0
    posed, layers = yf.pose_repaired(rig, left=16, right=16, dorsal=10)
    assert yf.root_exposure(layers) == 0
    assert yf.exterior_underlap_components(layers, posed) == []
    assert yf.joint_holes(posed, rig["pivots"], layers["body"], radius=42 * 3)["total"] == 0


def test_clean_upscale_keeps_edge_color():
    image = np.zeros((32, 32, 4), np.uint8)
    image[8:24, 8:24] = (200, 40, 80, 255)
    plain = yf.upscale_rgba(image, 3)
    clean = yf.upscale_rgba_clean(image, 3)
    partial = (clean[:, :, 3] > 16) & (clean[:, :, 3] < 240)
    assert int(partial.sum()) > 10
    mean = clean[partial][:, :3].astype(np.float32).mean(axis=0)
    assert mean[0] > 170
    assert mean[1] < 90
    assert mean[2] < 120
    assert abs(float(mean[0]) - 200.0) < 25
    plain_partial = (plain[:, :, 3] > 16) & (plain[:, :, 3] < 240)
    assert int(plain_partial.sum()) > 0


def test_rotated_blob_leaves_the_body_and_a_fixed_one_does_not():
    height, width = 120, 120
    body = np.zeros((height, width, 4), np.uint8)
    yy, xx = np.ogrid[:height, :width]
    disk = (xx - 60) ** 2 + (yy - 60) ** 2 <= 36 ** 2
    body[disk] = (240, 210, 40, 255)
    under = np.zeros_like(body)
    blob = (xx > 32) & (xx < 52) & (yy > 36) & (yy < 58) & disk
    under[blob] = (230, 200, 30, 255)
    rotated = yf.warp_layer(under, (36, 60), 40)
    solid = body[:, :, 3] >= 250
    exposed = int(((rotated[:, :, 3] > 128) & (~solid)).sum())
    fixed = int(((under[:, :, 3] > 128) & (~solid)).sum())
    assert exposed > 10
    assert fixed == 0


def _spec(root, footage, output, **extra):
    source = root / "source.aep"
    source.write_bytes(b"aep")
    footage.mkdir(parents=True, exist_ok=True)
    (footage / "body.png").write_bytes(b"png")
    spec = {
        "input_project": str(source),
        "output_project": str(output),
        "footage_dir": str(footage),
        "protected_outputs": [str(source)],
        "production_roots": [str(root / "production")],
    }
    spec.update(extra)
    return spec


def test_relink_guard_rejects_temporary_production_footage(tmp_path=None):
    import shutil
    root = Path(__file__).resolve().parents[2] / "output" / "y01a-r1-path-fixture"
    if root.exists():
        shutil.rmtree(root)
    root.mkdir(parents=True)
    production = root / "production"
    production.mkdir()
    durable = root / "durable_footage"
    spec = _spec(root, durable, production / "Relinked.aep")
    paths.validate_relink_spec(spec)
    spec["output_project"] = spec["input_project"]
    try:
        paths.validate_relink_spec(spec)
        raise AssertionError("same path was accepted")
    except ValueError:
        pass
    spec = _spec(root, durable, production / "Relinked.aep")
    spec["output_project"] = spec["protected_outputs"][0]
    try:
        paths.validate_relink_spec(spec)
        raise AssertionError("protected overwrite was accepted")
    except ValueError:
        pass
    temp_footage = Path("/tmp/y01a_r1_path_guard_footage")
    if temp_footage.exists():
        import shutil
        shutil.rmtree(temp_footage)
    spec = _spec(root, temp_footage, production / "Relinked.aep")
    try:
        paths.validate_relink_spec(spec)
        raise AssertionError("temp footage into production was accepted")
    except ValueError:
        pass
    link_parent = root / "link_parent"
    link_parent.mkdir()
    link = link_parent / "footage"
    link.symlink_to(temp_footage)
    spec = _spec(root, link, production / "Relinked.aep")
    try:
        paths.validate_relink_spec(spec)
        raise AssertionError("symlink to temp footage was accepted")
    except ValueError:
        pass
    staging = root / "production" / "Y01-A.staging" / "footage"
    spec = _spec(root, staging, production / "Relinked.aep")
    try:
        paths.validate_relink_spec(spec)
        raise AssertionError("staging footage was accepted")
    except ValueError:
        pass
    isolated = Path("/tmp/y01a_r1_isolated_reloc")
    if isolated.exists():
        import shutil
        shutil.rmtree(isolated)
    isolated_footage = isolated / "footage"
    isolated_out = isolated / "copy.aep"
    spec = _spec(
        root,
        isolated_footage,
        isolated_out,
        relocation_test=True,
        isolated_test_root=str(isolated),
    )
    paths.validate_relink_spec(spec)
    spec["output_project"] = str(production / "Relinked.aep")
    try:
        paths.validate_relink_spec(spec)
        raise AssertionError("relocation test was allowed to write production")
    except ValueError:
        pass
    shutil.rmtree(root)
    shutil.rmtree(temp_footage, ignore_errors=True)
    shutil.rmtree(isolated, ignore_errors=True)


def test_comparison_boxes_use_fin_joints_not_the_body_pivot():
    import yellow_front_r1 as r1
    body = [1031, 747]
    by_name = {
        "pectoral_left_front": {"pivot_working": [737, 936]},
        "pectoral_right_front": {"pivot_working": [1340, 949]},
        "dorsal_front": {"pivot_working": [1027, 407]},
        "pectoral_left_root": {"pivot_working": list(body)},
        "pectoral_right_root": {"pivot_working": list(body)},
        "dorsal_root": {"pivot_working": list(body)},
        "mouth_rest": {"pivot_working": list(body), "bounds_native": [300, 312, 88, 24]},
    }
    boxes = r1.comparison_boxes(by_name)

    def center(box):
        return (box[0] + box[2] / 2.0, box[1] + box[3] / 2.0)

    left = center(boxes["root_left"])
    right = center(boxes["root_right"])
    dorsal = center(boxes["dorsal"])
    body_hd = (body[0] - r1.HD_ORIGIN[0], body[1] - r1.HD_ORIGIN[1])
    assert abs(left[0] - (737 - r1.HD_ORIGIN[0])) < 1
    assert abs(left[1] - (936 - r1.HD_ORIGIN[1])) < 1
    assert abs(right[0] - left[0]) > 400
    assert dorsal[1] < body_hd[1] - 200
    assert abs(left[0] - body_hd[0]) > 150
    mouth = boxes["mouth"]
    mouth_center_y = mouth[1] + mouth[3] / 2.0
    assert mouth[1] < 780 < mouth[1] + mouth[3]
    assert abs(mouth_center_y - body_hd[1]) > 80
    assert boxes["root_left"] != boxes["root_right"]
    assert boxes["dorsal"] != boxes["root_left"]


def test_r1_layer_plan_keeps_roots_on_the_body():
    import yellow_front_r1 as r1
    order = r1.R1_LAYER_ORDER_TOP
    assert order[0] == "mouth_rest"
    assert order[-1] == "dorsal_under"
    assert len(order) == 11
    for name in (
        "pectoral_left_root", "pectoral_right_root", "dorsal_root",
        "pectoral_left_under", "pectoral_right_under", "dorsal_under", "body",
    ):
        assert r1.R1_PARENT[name] == "BODY_PIVOT"
        assert r1.pivot_key(name) == "body"
    assert r1.R1_PARENT["mouth_rest"] == "BODY_PIVOT"
    assert r1.pivot_key("mouth_rest") == "mouth_rest"
    assert r1.R1_PARENT["pectoral_left_front"] == "FIN_L"
    assert r1.R1_PARENT["pectoral_right_front"] == "FIN_R"
    assert r1.R1_PARENT["dorsal_front"] == "DORSAL"
    assert r1.pivot_key("pectoral_left_front") == "pectoral_left"
    assert r1.pivot_key("dorsal_front") == "dorsal"


def main():
    check("rest exact", test_rest_matches_keyed_and_hides_underlap)
    check("rotation containment", test_rotation_matches_baseline_direction_without_a_tab)
    check("sweep", test_sweep_contains_roots)
    check("upscale containment", test_upscale_keeps_underlap_inside_and_edge_color)
    check("clean upscale", test_clean_upscale_keeps_edge_color)
    check("rotated blob", test_rotated_blob_leaves_the_body_and_a_fixed_one_does_not)
    check("relink guard", test_relink_guard_rejects_temporary_production_footage)
    check("comparison crops", test_comparison_boxes_use_fin_joints_not_the_body_pivot)
    check("layer plan", test_r1_layer_plan_keeps_roots_on_the_body)
    print("%d passed, %d failed" % (PASSED, FAILED))
    return 0 if FAILED == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
