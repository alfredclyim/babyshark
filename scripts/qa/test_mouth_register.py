"""Round-trip checks for the rest-pose mouth registration."""

from __future__ import annotations

import sys
import traceback
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import mouth_register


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


def test_identity_stays_put():
    point = (1000.0, 700.0)
    back = mouth_register.rest_to_current(
        point, mouth_register.REST_CHARACTER, mouth_register.REST_SHARK,
    )
    assert abs(back[0] - point[0]) < 1e-6
    assert abs(back[1] - point[1]) < 1e-6


def test_translation_scales_with_character():
    shark = dict(mouth_register.REST_SHARK)
    shark["position"] = (1814.0, 1312.0)
    point = (960.0, 616.0)
    moved = mouth_register.rest_to_current(point, mouth_register.REST_CHARACTER, shark)
    assert abs(moved[0] - (960.0 + 10.0 * 0.86)) < 1e-6
    assert abs(moved[1] - (616.0 - 20.0 * 0.86)) < 1e-6


def test_rotation_and_scale_round_trip():
    character = {
        "anchor": (1800.0, 1200.0),
        "position": (970.0, 600.0),
        "scale": (86.0, 90.0),
        "rotation": 12.0,
    }
    shark = {
        "anchor": (1204.0, 932.0),
        "position": (1790.0, 1280.0),
        "scale": (102.0, 97.0),
        "rotation": -8.0,
    }
    point = (1010.0, 640.0)
    art = mouth_register.screen_to_art(point, character, shark)
    back = mouth_register.art_to_screen(art, character, shark)
    assert abs(back[0] - point[0]) < 1e-6
    assert abs(back[1] - point[1]) < 1e-6


def main():
    check("identity", test_identity_stays_put)
    check("translation", test_translation_scales_with_character)
    check("rotation round trip", test_rotation_and_scale_round_trip)
    print("%d passed, %d failed" % (PASSED, FAILED))
    if FAILED:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
