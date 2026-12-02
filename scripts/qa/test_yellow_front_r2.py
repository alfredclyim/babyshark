"""Synthetic checks for the Y01-A-R2 edge and mouth cleanup.

The fixture is a drawn character on a green screen. It does not use project artwork.
"""

from __future__ import annotations

import sys
import traceback
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import yellow_front as yf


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
    # Pale fringe pasted around the smile. It is not green, so the key keeps it.
    fringe = (np.abs(xx - cx) < 20) & (np.abs(yy - (cy + 30)) < 4) & (~smile)
    image[fringe] = (236, 228, 234)
    edge = (dist > radius) & (dist < radius + 1.5) & (~dorsal) & (~left) & (~right) & (~fringe)
    image[edge] = (120, 200, 40)
    return image


def _repaired():
    rgba, _report = yf.key_green(_synthetic())
    separated = yf.separate_keyed(rgba)
    repaired = yf.repair_fin_layers(separated)
    return rgba, separated, repaired


def _max_axis_run(binary):
    contours, _ = cv2.findContours(binary, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    points = max(contours, key=cv2.contourArea).reshape(-1, 2)
    best = 1
    run = 1
    for index in range(1, len(points)):
        same_axis = points[index, 0] == points[index - 1, 0] or points[index, 1] == points[index - 1, 1]
        if same_axis:
            run += 1
            best = max(best, run)
        else:
            run = 1
    return best


def _tip_delta(rest, posed, side):
    start = yf.outer_tip_centroid(rest, side)
    end = yf.outer_tip_centroid(posed, side)
    return [end[0] - start[0], end[1] - start[1]]


def test_contour_coverage_reduces_a_stair_within_a_bound():
    mask = np.zeros((64, 64), np.uint8)
    for row in range(8, 56):
        mask[row, : 8 + (row // 3)] = 1
    coverage = yf.contour_coverage(mask, 3, 9, 0.90, 4)
    smooth = (coverage >= 0.5).astype(np.uint8)
    nearest = cv2.resize(mask * 255, (192, 192), interpolation=cv2.INTER_NEAREST)
    nearest = (nearest >= 128).astype(np.uint8)
    assert _max_axis_run(smooth) < _max_axis_run(nearest)
    assert int(((coverage > 0.05) & (coverage < 0.95)).sum()) > 50
    native = cv2.resize((coverage * 255.0).astype(np.uint8), (64, 64), interpolation=cv2.INTER_AREA) >= 128
    shift = yf.mask_shift(mask, native.astype(np.uint8))
    assert shift["max"] <= 3.0
    # Interior of the mask, away from the boundary, stays covered.
    inside = cv2.erode(mask, np.ones((15, 15), np.uint8)) > 0
    assert int((~native & inside).sum()) == 0


def test_interior_outside_the_edit_band_is_unchanged():
    _rgba, _separated, repaired = _repaired()
    native = yf.refine_native_appearance(repaired)
    delta = np.any(native["composite"] != repaired["composite"], axis=2)
    outside = delta & ~native["masks"]["edit_band"]
    assert int(outside.sum()) == 0
    assert native["pivots"] == repaired["pivots"]
    assert native["order"] == repaired["order"]
    assert native["refine"]["silhouette_shift"]["max"] <= 3.0
    for name, layer in native["layers"].items():
        if name.endswith("_under"):
            assert np.array_equal(layer, repaired["layers"][name])


def test_rim_tracks_interior_color_on_contrasting_backgrounds():
    _rgba, _separated, repaired = _repaired()
    native = yf.refine_native_appearance(repaired)
    comp = native["composite"]
    rim = (comp[:, :, 3] > 16) & (comp[:, :, 3] < 250)
    assert np.any(rim)
    for background in ((0, 0, 0), (255, 255, 255), (128, 128, 128), (40, 90, 220), (30, 160, 60)):
        assert yf.edge_halo_score(comp, rim, background) < 12.0
    rgb = comp[:, :, :3].astype(np.int16)
    excess = rgb[:, :, 1] - np.maximum(rgb[:, :, 0], rgb[:, :, 2])
    assert int(excess[rim].max()) <= 15


def test_mouth_fringe_is_removed_and_the_off_state_stays_clean():
    _rgba, _separated, repaired = _repaired()
    native = yf.refine_native_appearance(repaired)
    assert native["refine"]["mouth_pale_fringe"] == 0
    assert native["refine"]["mouth_off_pink"] == 0
    mouth = native["layers"]["mouth_rest"]
    assert int((mouth[:, :, 3] > 0).sum()) > 0
    # The smile stays on the original footprint.
    shape = native["masks"]["mouth_shape"]
    drawn = mouth[:, :, 3] > 16
    assert int((drawn & ~yf._dilate_px(shape, 2)).sum()) == 0
    off = dict(native["layers"])
    off["mouth_rest"] = np.zeros_like(mouth)
    mouth_off = yf.composite_layers(off, native["order"])
    region = yf._dilate_px(shape, 3)
    red = mouth_off[:, :, 0].astype(np.int16)
    green = mouth_off[:, :, 1].astype(np.int16)
    pink = region & (mouth_off[:, :, 3] > 200) & (red > green + 30)
    assert int(pink.sum()) == 0
    pale = region & (mouth_off[:, :, 0] > 230) & (mouth_off[:, :, 1] > 220) & (mouth_off[:, :, 2] > 220)
    assert int(pale.sum()) == 0


def test_refine_preserves_fin_motion_and_containment():
    _rgba, _separated, repaired = _repaired()
    native = yf.refine_native_appearance(repaired)
    cases = ((16, 0, 0, "left"), (0, 16, 0, "right"), (0, 0, 10, "dorsal"), (18, -12, 10, "left"))
    for left, right, dorsal, side in cases:
        _old_comp, old_layers = yf.pose_repaired(repaired, left, right, dorsal)
        new_comp, new_layers = yf.pose_repaired(native, left, right, dorsal)
        assert yf.joint_holes(new_comp, native["pivots"], new_layers["body"])["total"] == 0
        assert yf.root_exposure(new_layers) == 0
        assert sum(yf.detached_free_pixels(new_layers).values()) == 0
        assert yf.exterior_underlap_components(new_layers, new_comp) == []
        fin = {"left": "pectoral_left_front", "right": "pectoral_right_front", "dorsal": "dorsal_front"}[side]
        old_delta = _tip_delta(repaired["layers"][fin], old_layers[fin], side)
        new_delta = _tip_delta(native["layers"][fin], new_layers[fin], side)
        dot = old_delta[0] * new_delta[0] + old_delta[1] * new_delta[1]
        old_norm = (old_delta[0] ** 2 + old_delta[1] ** 2) ** 0.5
        new_norm = (new_delta[0] ** 2 + new_delta[1] ** 2) ** 0.5
        assert dot > 0
        assert new_norm >= 0.45 * old_norm


def main():
    check("stair coverage", test_contour_coverage_reduces_a_stair_within_a_bound)
    check("interior band", test_interior_outside_the_edit_band_is_unchanged)
    check("rim color", test_rim_tracks_interior_color_on_contrasting_backgrounds)
    check("mouth fringe", test_mouth_fringe_is_removed_and_the_off_state_stays_clean)
    check("motion containment", test_refine_preserves_fin_motion_and_containment)
    print("%d passed, %d failed" % (PASSED, FAILED))
    return 0 if FAILED == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
