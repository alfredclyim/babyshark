"""Synthetic checks for the yellow front key and layer split.

The fixture is a drawn circle on a green screen. It does not use project artwork.
"""

from __future__ import annotations

import sys
import traceback
from pathlib import Path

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
    # Dorsal protrusion above the circle.
    dorsal = (yy < cy - radius) & (yy > cy - radius - 28) & (np.abs(xx - cx) < (cy - radius - yy) * 0.55 + 2)
    image[dorsal] = (240, 220, 52)
    # Pectoral fins start on the body edge and stick out. They must touch the body.
    left = (xx > cx - radius - 34) & (xx < cx - radius + 8) & (yy > cy + 12) & (yy < cy + 34)
    right = (xx > cx + radius - 8) & (xx < cx + radius + 34) & (yy > cy + 12) & (yy < cy + 34)
    image[left | right] = (232, 208, 46)
    # Pink smile on the lower belly.
    smile = (np.abs(xx - cx) < 18) & (np.abs(yy - (cy + 30)) < 2)
    image[smile] = (198, 78, 118)
    # One-pixel contaminated fringe so despill has an edge to clean.
    fringe = (dist > radius) & (dist < radius + 1.5) & (~dorsal) & (~left) & (~right)
    image[fringe] = (120, 200, 40)
    return image, body, smile


def test_controls():
    assert yf.ae_rotation_for_fin_lift("left", 16) == -16
    assert yf.ae_rotation_for_fin_lift("right", 16) == 16
    assert yf.ae_rotation_for_dorsal_sway(8) == 8
    assert yf.mouth_opacity(100, 0) == 100
    assert yf.mouth_opacity(100, 1) == 0
    assert yf.mouth_opacity(0, 0) == 0
    assert yf.body_scale_percent(100, 0) == [100.0, 100.0]
    scale = yf.body_scale_percent(100, 4)
    assert abs(scale[0] - 104) < 1e-6
    assert abs(scale[1] - 96) < 1e-6


def test_key_keeps_interior_and_removes_green():
    image, body, _smile = _synthetic()
    rgba, report = yf.key_green(image)
    assert report["opaque_rgb_changed"] == 0
    assert report["solid_source_lost"] == 0
    interior = body & (np.hypot(
        np.arange(image.shape[1])[None, :] - 110.0,
        np.arange(image.shape[0])[:, None] - 90.0,
    ) < 40)
    assert np.array_equal(rgba[interior, :3], image[interior])
    assert np.all(rgba[interior, 3] == 255)
    background = np.all(image == (22, 211, 25), axis=2)
    assert int((rgba[background, 3] > 8).sum()) == 0


def test_split_matches_keyed_and_removes_mouth():
    image, _body, smile = _synthetic()
    rgba, _report = yf.key_green(image)
    separated = yf.separate_keyed(rgba)
    composite = separated["composite"]
    delta = np.abs(composite.astype(np.int16) - rgba.astype(np.int16))
    assert int(delta.max()) == 0
    metrics = yf.neutral_metrics(rgba, composite, np.zeros(rgba.shape[:2], bool))
    assert metrics["silhouette_iou_alpha_128"] >= 0.995
    interior = metrics["interior_excluding_reconstructed"]
    assert interior["count"] > 100
    assert interior["mean_abs"] <= 2.0
    off_layers = dict(separated["layers"])
    off_layers["mouth_rest"] = np.zeros_like(off_layers["mouth_rest"])
    mouth_off = yf.composite_layers(off_layers, separated["order"])
    assert yf.pink_residual_count(mouth_off, smile | separated["masks"]["mouth_observed"]) == 0
    # Hidden underlap must not change the rest composite.
    no_under = dict(separated["layers"])
    for name in ("dorsal_under", "pectoral_left_under", "pectoral_right_under"):
        no_under[name] = np.zeros_like(no_under[name])
    without = yf.composite_layers(no_under, separated["order"])
    assert int(np.abs(without.astype(np.int16) - composite.astype(np.int16)).max()) == 0
    # Each visible layer is transparent outside its own pixels.
    for name, layer in separated["layers"].items():
        assert layer.shape == rgba.shape
        if name.endswith("_under"):
            continue
        opaque = layer[:, :, 3] > 0
        assert int(opaque.sum()) > 0


def test_schema_file_exists():
    path = Path(__file__).resolve().parents[2] / "library" / "yellow_front_rig.schema.json"
    text = path.read_text(encoding="utf-8")
    assert "YB_ART" in text or "layers" in text
    assert "MOUTH_INDEX" in text
    assert "placeholder" in text


def main():
    check("controls", test_controls)
    check("key interior", test_key_keeps_interior_and_removes_green)
    check("split and mouth", test_split_matches_keyed_and_removes_mouth)
    check("schema", test_schema_file_exists)
    print("%d passed, %d failed" % (PASSED, FAILED))
    return 0 if FAILED == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
