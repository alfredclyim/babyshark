"""Synthetic checks for the Y01-B1-R1 mouth repaint.

The fixture is a drawn belly. It does not use project artwork. Indices 0, 3
and 4 are not repainted here. The Y01-B1 painter stays available unchanged.
"""

from __future__ import annotations

import sys
import traceback
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import yellow_mouth_shapes as mouths
import yellow_mouth_shapes_r1 as refined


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
    image[600:640, 900:960] = (240, 240, 245, 255)
    return image


def test_b1_painter_parameters_stay_put():
    shapes = mouths.authored_shapes()
    assert shapes[1]["upper"]["y_center"] == 922
    assert shapes[2]["thickness"] == 12
    assert shapes[5]["upper"]["y_center"] == 956
    assert shapes[6]["ry"] == 50
    assert set(shapes) == {1, 2, 3, 4, 5, 6}


def test_only_four_indices_are_revised():
    assert refined.REVISED == (1, 2, 5, 6)
    assert refined.PRESERVED == (0, 3, 4)
    painted, report = refined.paint_revised(_body())
    assert set(painted) == {1, 2, 5, 6}
    for index, image in painted.items():
        assert image.shape == (1392, 2064, 4)
        assert report[index]["outside_core"] == 0
        assert report[index]["outside_belly"] == 0
        assert report[index]["pale"] == 0
        assert report[index]["opaque"] > 2000
        assert abs(report[index]["centroid_x"] - mouths.CENTER_X) < 6.0
        box = mouths.bbox_of(mouths.mask_of(image))
        assert box[0] > 860 and box[1] > 880
        assert box[0] + box[2] < 1240 and box[1] + box[3] < 1100
        # The bbox corners are empty, so the drawing is not a rectangle patch.
        x, y, w, h = box
        mask = mouths.mask_of(image)
        # A rectangular patch would fill its bbox. These openings do not.
        assert int(mask.sum()) < int(0.92 * w * h)
        corners = (
            int(mask[y:y + 4, x:x + 4].sum()),
            int(mask[y:y + 4, x + w - 4:x + w].sum()),
            int(mask[y + h - 4:y + h, x:x + 4].sum()),
            int(mask[y + h - 4:y + h, x + w - 4:x + w].sum()),
        )
        assert min(corners) == 0


def test_apertures_read_as_different_openings():
    painted, report = refined.paint_revised(_body())
    wide = report[1]["aperture"]
    rounded = report[2]["aperture"]
    smile = report[5]["aperture"]
    tall = report[6]["aperture"]
    assert wide["width"] > 200 and wide["area"] > 9000
    assert smile["area"] > 5000
    assert wide["area"] > smile["area"] + 2000
    assert report[5]["upper_rise"] >= 12
    assert report[5]["upper_rise"] > report[1]["upper_rise"] + 4
    aspect = rounded["width"] / float(rounded["height"])
    assert 0.9 <= aspect <= 1.2
    assert 3 <= refined.rim_thickness(painted[2]) <= 8
    assert tall["height"] >= rounded["height"] + 20
    assert tall["width"] < rounded["width"]
    assert tall["area"] > 6000
    masks = [mouths.mask_of(painted[index]) for index in (1, 2, 5, 6)]
    for i in range(len(masks)):
        for j in range(i + 1, len(masks)):
            assert mouths.iou(masks[i], masks[j]) < 0.82


def test_shading_is_directional_and_the_interior_is_darker():
    _painted, report = refined.paint_revised(_body())
    for index in refined.REVISED:
        shade = report[index]["shading"]
        assert shade["cavity_lum"] < shade["lip_lum"] - 25
        assert shade["lip_std"] > 8
        assert shade["cavity_std"] > 4
        assert shade["top_minus_bottom"] > 12


def test_mapping_marks_authored_shapes_without_teeth():
    mapping = {
        "character": "yellow_baby_shark",
        "view": "front",
        "stage": "Y01-B1-R1",
        "revised_indices": [1, 2, 5, 6],
        "mouths": [],
        "invalid_index_policy": mouths.INVALID_INDEX_POLICY,
    }
    for row in mouths.MOUTH_CLASSES:
        item = dict(row)
        if row["index"] in refined.REFINED_EVIDENCE:
            item["evidence"] = refined.REFINED_EVIDENCE[row["index"]]
        mapping["mouths"].append(item)
    assert refined.validate_mapping(mapping)
    assert all(row["teeth"] is False and row["tongue"] is False for row in mapping["mouths"])
    assert mapping["mouths"][0]["origin"] == "observed"


def test_schemas_keep_the_b1_contract():
    root = Path(__file__).resolve().parents[2]
    historical = (root / "library" / "yellow_front_rig.schema.json").read_text(encoding="utf-8")
    b1 = (root / "library" / "yellow_front_mouth_rig.schema.json").read_text(encoding="utf-8")
    r1 = (root / "library" / "yellow_front_mouth_rig_r1.schema.json").read_text(encoding="utf-8")
    assert "Y01-B1-R1" not in historical
    assert "Y01-B1" not in historical
    assert '"Y01-B1"' in b1 or "Y01-B1" in b1
    assert "Y01-B1-R1" not in b1
    assert "Y01-B1-R1" in r1
    assert "revised_indices" in r1


def test_r1_does_not_change_the_hold_timeline():
    timeline = mouths.demo_timeline()
    assert timeline["demo_frames"] == 450
    assert timeline["fps"] == 30
    mouth = [row for row in timeline["keys"] if row["slider"] == "MOUTH_INDEX"][0]
    assert mouth["interpolation"] == "hold"
    assert [value for frame, value in mouth["keys"] if frame < 210] == [0, 1, 2, 3, 4, 5, 6]


def main():
    check("b1 painter", test_b1_painter_parameters_stay_put)
    check("four indices", test_only_four_indices_are_revised)
    check("apertures", test_apertures_read_as_different_openings)
    check("shading", test_shading_is_directional_and_the_interior_is_darker)
    check("mapping", test_mapping_marks_authored_shapes_without_teeth)
    check("schemas", test_schemas_keep_the_b1_contract)
    check("timeline", test_r1_does_not_change_the_hold_timeline)
    print("%d passed, %d failed" % (PASSED, FAILED))
    return 0 if FAILED == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
