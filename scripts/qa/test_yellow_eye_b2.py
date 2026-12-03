"""Synthetic checks for Yellow gaze and blink geometry.

The fixture is a drawn face. It does not use project artwork.
"""

from __future__ import annotations

import sys
import traceback
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import yellow_eye_shapes as eyes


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


def _eye(image, cx, cy, white_r=36, pupil_r=16):
    height, width = image.shape[:2]
    yy, xx = np.ogrid[:height, :width]
    white = (xx - cx) ** 2 + (yy - cy) ** 2 <= white_r ** 2
    image[white] = (250, 248, 240, 255)
    pupil = (xx - cx) ** 2 + (yy - cy) ** 2 <= pupil_r ** 2
    image[pupil] = (8, 8, 10, 255)
    image[cy - 8:cy - 2, cx - 6:cx + 2] = (255, 255, 255, 255)


def _face():
    image = np.zeros((240, 420, 4), np.uint8)
    yy, xx = np.ogrid[:240, :420]
    body = (xx - 210) ** 2 / 190.0 ** 2 + (yy - 120) ** 2 / 100.0 ** 2 <= 1.0
    image[body] = (232, 208, 48, 255)
    _eye(image, 150, 100)
    _eye(image, 270, 102)
    return image


def _dark_centroid(image, x0, x1):
    crop = image[:, x0:x1]
    rgb = crop[:, :, :3]
    dark = (crop[:, :, 3] > 200) & (rgb.max(axis=2) < 40)
    ys, xs = np.where(dark)
    assert len(xs) > 30
    return float(xs.mean() + x0), float(ys.mean())


def test_rest_reconstruction_is_exact():
    face = _face()
    prepared = eyes.prepare_eyes(face)
    assert len(prepared["masks"]) == 2
    delta = np.abs(prepared["socket"].astype(np.int16) - face.astype(np.int16))
    # The socket differs only where the iris is opaque.
    assert int(np.count_nonzero(prepared["iris"][:, :, 3])) > 400
    rest = eyes.composite_iris(prepared["socket"], prepared["iris"], 0, 0)
    assert int(np.abs(rest.astype(np.int16) - face.astype(np.int16)).max()) == 0
    assert prepared["limits"]["max_x"] >= 4
    assert prepared["limits"]["max_up"] >= 4
    assert prepared["limits"]["max_down"] >= 4


def test_highlight_moves_with_the_pupil():
    face = _face()
    prepared = eyes.prepare_eyes(face)
    iris = prepared["iris"]
    bright = (iris[:, :, 3] > 0) & (iris[:, :, :3].min(axis=2) > 230)
    assert int(bright.sum()) > 20
    dx, dy = eyes.gaze_pixels(-1, 0, 100, prepared["limits"])
    assert dx < 0 and dy == 0
    moved = eyes.composite_iris(prepared["socket"], iris, dx, dy)
    before = _dark_centroid(face, 110, 190)
    after = _dark_centroid(moved, 80, 200)
    assert abs((after[0] - before[0]) - dx) <= 1.0
    assert abs(after[1] - before[1]) <= 1.0


def test_amount_zero_and_clamps():
    limits = {"max_x": 10, "max_up": 8, "max_down": 6}
    assert eyes.gaze_pixels(1, 1, 0, limits) == (0, 0)
    assert eyes.gaze_pixels(1, 0, 100, limits) == (10, 0)
    assert eyes.gaze_pixels(-1, 0, 50, limits) == (-5, 0)
    assert eyes.gaze_pixels(0, -1, 100, limits) == (0, -8)
    assert eyes.gaze_pixels(0, 1, 100, limits) == (0, 6)
    assert eyes.gaze_pixels(4, -4, 250, limits) == (10, -8)


def test_gaze_stays_inside_the_face():
    face = _face()
    prepared = eyes.prepare_eyes(face)
    limits = prepared["limits"]
    dx, dy = eyes.gaze_pixels(1, 1, 100, limits)
    moved = eyes.composite_iris(prepared["socket"], prepared["iris"], dx, dy)
    # Outside a padded eye box the face is unchanged.
    guard = np.zeros(face.shape[:2], bool)
    for mask in prepared["masks"]:
        ys, xs = np.where(mask > 0)
        pad = limits["max_x"] + limits["max_up"] + limits["max_down"] + 6
        guard[ys.min() - pad:ys.max() + pad + 1, xs.min() - pad:xs.max() + pad + 1] = True
    delta = np.abs(moved.astype(np.int16) - face.astype(np.int16)).max(axis=2)
    assert int(np.count_nonzero((delta > 0) & ~guard)) == 0
    assert int(np.count_nonzero(delta > 0)) > 0


def test_blink_covers_one_eye_at_a_time():
    face = _face()
    prepared = eyes.prepare_eyes(face)
    rest = eyes.composite_iris(prepared["socket"], prepared["iris"], 0, 0)
    assert eyes.blink_shift(0, 40) == -40
    assert eyes.blink_shift(100, 40) == 0
    assert eyes.blink_shift(50, 40) == -20
    open_face = eyes.composite_lids(rest, prepared["lids"], prepared["travels"], [0, 0])
    assert int(np.abs(open_face.astype(np.int16) - rest.astype(np.int16)).max()) == 0

    def dark_count(image, x0, x1):
        crop = image[:, x0:x1]
        return int(np.count_nonzero((crop[:, :, 3] > 200) & (crop[:, :, :3].max(axis=2) < 40)))

    left = eyes.composite_lids(rest, prepared["lids"], prepared["travels"], [100, 0])
    right = eyes.composite_lids(rest, prepared["lids"], prepared["travels"], [0, 100])
    both = eyes.composite_lids(rest, prepared["lids"], prepared["travels"], [100, 100])
    assert dark_count(left, 110, 190) < dark_count(rest, 110, 190) * 0.25
    assert abs(dark_count(left, 230, 320) - dark_count(rest, 230, 320)) <= 5
    assert dark_count(right, 230, 320) < dark_count(rest, 230, 320) * 0.25
    assert abs(dark_count(right, 110, 190) - dark_count(rest, 110, 190)) <= 5
    assert dark_count(both, 110, 320) < dark_count(rest, 110, 320) * 0.25
    assert eyes.effective_blink(0, 100) == 100
    assert eyes.effective_blink(40, 10) == 40
    assert eyes.effective_blink(-10, 120) == 100


def test_empty_image_fails():
    blank = np.zeros((80, 80, 4), np.uint8)
    blank[:, :] = (232, 208, 48, 255)
    try:
        eyes.prepare_eyes(blank)
    except ValueError:
        return
    raise AssertionError("a face with no pupil was accepted")


def test_demo_timeline_channels_are_independent():
    timeline = eyes.demo_timeline()
    assert timeline["fps"] == 30
    assert timeline["demo_frames"] == 420
    sliders = [row["slider"] for row in timeline["keys"]]
    assert sliders.count("EYE_LOOK_X") == 1
    assert sliders.count("BLINK_BOTH") == 1
    assert sliders.count("MOUTH_INDEX") == 1
    assert sliders.count("FIN_L_ANGLE") == 1
    for row in timeline["keys"]:
        frames = [frame for frame, _value in row["keys"]]
        assert frames == sorted(frames)
        assert frames[0] == 0
        assert frames[-1] <= 419
        if row["slider"].startswith("BLINK") or row["slider"].startswith("MOUTH"):
            assert row["interpolation"] == "hold"
    both = eyes.channel_keys(timeline, "BLINK_BOTH")
    left = eyes.channel_keys(timeline, "BLINK_LEFT")
    right = eyes.channel_keys(timeline, "BLINK_RIGHT")
    mouth = eyes.channel_keys(timeline, "MOUTH_INDEX")
    gaze = eyes.channel_keys(timeline, "EYE_LOOK_X")
    fin = eyes.channel_keys(timeline, "FIN_L_ANGLE")
    assert eyes.value_at(both, 160) == 100
    assert eyes.value_at(left, 160) == 0
    assert eyes.value_at(right, 190) == 0
    assert eyes.value_at(left, 190) == 100
    assert eyes.value_at(right, 220) == 100
    assert eyes.value_at(mouth, 160) == 0
    assert eyes.value_at(gaze, 20) == -1
    assert eyes.value_at(gaze, 40) == 1
    assert eyes.value_at(fin, 20) == 0
    # Combined section: mouth, gaze, blink and a fin are all away from rest.
    assert eyes.value_at(mouth, 270) != 0
    assert eyes.value_at(gaze, 320) != 0
    assert eyes.value_at(both, 308) == 100
    assert eyes.value_at(fin, 320) != 0
    assert abs(eyes.value_at(fin, 320)) <= 12
    assert abs(eyes.value_at(eyes.channel_keys(timeline, "DORSAL_SWAY"), 340)) <= 8


def main():
    check("rest reconstruction", test_rest_reconstruction_is_exact)
    check("highlight moves with pupil", test_highlight_moves_with_the_pupil)
    check("amount zero and clamps", test_amount_zero_and_clamps)
    check("gaze stays inside the face", test_gaze_stays_inside_the_face)
    check("blink covers one eye", test_blink_covers_one_eye_at_a_time)
    check("empty image fails", test_empty_image_fails)
    check("demo timeline", test_demo_timeline_channels_are_independent)
    print("%s passed, %s failed" % (PASSED, FAILED))
    return 1 if FAILED else 0


if __name__ == "__main__":
    sys.exit(main())
