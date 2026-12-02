"""Synthetic checks for the Y01-B1 mouth index rule and authored shapes.

The fixture is a drawn belly. It does not use project artwork.
"""

from __future__ import annotations

import math
import sys
import traceback
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import yellow_mouth_shapes as mouths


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


def _body():
    image = np.zeros((mouths.CANVAS[0], mouths.CANVAS[1], 4), np.uint8)
    yy, xx = np.ogrid[: mouths.CANVAS[0], : mouths.CANVAS[1]]
    belly = ((xx - 1032.0) / 300.0) ** 2 + ((yy - 980.0) / 150.0) ** 2 <= 1.0
    image[belly] = (230, 226, 236, 255)
    # A separate eye-white blob must not become the mouth boundary.
    image[600:640, 900:960] = (240, 240, 245, 255)
    return image


def test_javascript_rounding():
    assert mouths.js_round(0.5) == 1
    assert mouths.js_round(-0.5) == 0
    assert mouths.js_round(2.5) == 3
    assert mouths.js_round(6.5) == 7
    assert mouths.js_round(-1.5) == -1
    assert mouths.js_round(6.4) == 6
    assert math.isnan(mouths.js_round(float("nan")))


def test_exactly_one_mouth_or_none():
    samples = [-1, -0.5, -0.4, 0, 0.49, 0.5, 1, 2.5, 3.2, 6, 6.4, 6.5, 7, 99]
    for value in samples:
        shown = [index for index in range(7) if mouths.mouth_opacity(index, value, 100) == 100]
        rounded = mouths.js_round(value)
        if 0 <= rounded <= 6:
            assert shown == [int(rounded)], (value, shown)
        else:
            assert shown == [], (value, shown)
        hidden = [mouths.mouth_opacity(index, value, 49) for index in range(7)]
        assert hidden == [0, 0, 0, 0, 0, 0, 0]
    assert all(mouths.mouth_opacity(index, float("nan"), 100) == 0 for index in range(7))


def test_authored_shapes_stay_on_the_belly_and_differ():
    painted, report = mouths.paint_authored(_body())
    assert set(painted) == {1, 2, 3, 4, 5, 6}
    masks = []
    for index in range(1, 7):
        image = painted[index]
        assert image.shape == (1392, 2064, 4)
        assert report[index]["outside_core"] == 0
        assert report[index]["outside_belly"] == 0
        assert report[index]["pale"] == 0
        assert report[index]["opaque"] > 500
        mask = mouths.mask_of(image)
        assert mouths.bbox_of(mask) is not None
        masks.append(mask)
    for i in range(len(masks)):
        for j in range(i + 1, len(masks)):
            assert mouths.iou(masks[i], masks[j]) < 0.85


def test_classes_and_mapping_mark_the_rest_pose_as_observed():
    assert mouths.MOUTH_CLASSES[0]["origin"] == "observed"
    assert all(row["origin"] == "authored" for row in mouths.MOUTH_CLASSES[1:])
    assert all(row["teeth"] is False and row["tongue"] is False for row in mouths.MOUTH_CLASSES)
    mapping = {
        "character": "yellow_baby_shark",
        "stage": "Y01-B1",
        "mouths": list(mouths.MOUTH_CLASSES),
        "invalid_index_policy": mouths.INVALID_INDEX_POLICY,
    }
    assert mouths.validate_mapping(mapping)


def test_timeline_is_discrete_and_stays_in_range():
    timeline = mouths.demo_timeline()
    assert timeline["demo_frames"] == 450
    assert timeline["fps"] == 30
    by_slider = {(row["layer"], row["slider"]): row for row in timeline["keys"]}
    mouth = by_slider[("FACIAL_CONTROL", "MOUTH_INDEX")]
    visible = by_slider[("FACIAL_CONTROL", "MOUTH_VISIBLE")]
    assert mouth["interpolation"] == "hold"
    assert visible["interpolation"] == "hold"
    diagnostic = [value for frame, value in mouth["keys"] if frame < 210]
    assert diagnostic == [0, 1, 2, 3, 4, 5, 6]
    assert [frame for frame, value in visible["keys"] if value == 0] == [210, 434]
    ranges = {
        ("FIN_CONTROL", "FIN_L_ANGLE"): (-12, 18),
        ("FIN_CONTROL", "FIN_R_ANGLE"): (-12, 18),
        ("FIN_CONTROL", "DORSAL_SWAY"): (-10, 10),
        ("BODY_CONTROL", "BODY_X"): (-80, 80),
        ("BODY_CONTROL", "BODY_Y"): (-60, 60),
        ("BODY_CONTROL", "BODY_ROTATION"): (-12, 12),
        ("BODY_CONTROL", "BODY_SCALE"): (94, 106),
        ("BODY_CONTROL", "BODY_SQUASH_AMOUNT"): (-6, 6),
    }
    for key, (low, high) in ranges.items():
        row = by_slider[key]
        assert row["interpolation"] == "ease"
        for frame, value in row["keys"]:
            assert low <= value <= high
            if frame < 250 and key != ("BODY_CONTROL", "BODY_SCALE"):
                assert value == 0
            if frame < 250 and key == ("BODY_CONTROL", "BODY_SCALE"):
                assert value == 100


def test_historical_schema_is_unchanged_and_b1_schema_exists():
    root = Path(__file__).resolve().parents[2]
    old = (root / "library" / "yellow_front_rig.schema.json").read_text(encoding="utf-8")
    assert "placeholder" in old
    assert "Y01-B1" not in old
    new = (root / "library" / "yellow_front_mouth_rig.schema.json").read_text(encoding="utf-8")
    assert "Y01-B1" in new
    assert "observed" in new and "authored" in new


def main():
    check("rounding", test_javascript_rounding)
    check("one mouth", test_exactly_one_mouth_or_none)
    check("shapes", test_authored_shapes_stay_on_the_belly_and_differ)
    check("mapping", test_classes_and_mapping_mark_the_rest_pose_as_observed)
    check("timeline", test_timeline_is_discrete_and_stays_in_range)
    check("schemas", test_historical_schema_is_unchanged_and_b1_schema_exists)
    print("%d passed, %d failed" % (PASSED, FAILED))
    return 0 if FAILED == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
