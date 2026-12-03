"""Synthetic checks for the VP01 assembler.

These tests do not read the song, the rig, or the source clips.
"""

from __future__ import annotations

import json
import sys
import traceback
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts" / "video"))
sys.path.insert(0, str(ROOT / "scripts" / "audio"))
import assemble_pilot as pilot  # noqa: E402
import vocal_pilot  # noqa: E402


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


def test_example_plan():
    plan = json.loads((ROOT / "examples" / "vp01_shot_plan.example.json").read_text(encoding="utf-8"))
    errors = pilot.validate_plan(plan)
    assert errors == [], errors


def test_lyric_keys_rejected():
    plan = json.loads((ROOT / "examples" / "vp01_shot_plan.example.json").read_text(encoding="utf-8"))
    plan["shots"][0]["lyric"] = "placeholder"
    errors = pilot.validate_plan(plan)
    assert any("lyric" in error for error in errors)


def test_window_contains_first_block():
    rms = np.full(40 * pilot.FPS, 0.001)
    rms[int(7.2 * pilot.FPS):int(14.9 * pilot.FPS)] = 0.08
    rms[int(19.8 * pilot.FPS):int(27.4 * pilot.FPS)] = 0.08
    window = pilot.choose_window(rms)
    assert window["status"] == "provisional"
    assert 20 * pilot.FPS <= window["duration_frames"] <= 30 * pilot.FPS
    assert window["start_seconds"] <= 7.2
    assert window["end_seconds"] >= 14.9
    beats = pilot.beat_table(pilot.BPM, pilot.PHASE, pilot.FPS, window["end_seconds"] + 2)
    plan = pilot.build_measured_plan(window, beats, "synthetic", pilot.rig_record("fallback-b1.aep"))
    assert plan["timing_source"] == "measured_provisional"
    assert plan["audio"]["tempo_alteration"] is False
    assert 5 <= len(plan["shots"]) <= 8
    assert plan["rig"]["eye_controls"] == "unavailable"
    modes = {shot["animation_mode"] for shot in plan["shots"]}
    assert modes == {"ae_singing", "source_clip"}
    for shot in plan["shots"]:
        assert shot["transition"] == "cut"
        assert shot["beat_cues"]


def test_eye_rig_record_and_keys():
    record = pilot.rig_record("/tmp/Y01-B2/YellowBabyShark_EyeRig.aep")
    assert record["eye_controls"] == "available"
    assert record["blink_policy"] == "held_at_zero"
    keys = pilot.eye_keys(90, [0, 15, 30, 45])
    by_name = {item["slider"]: item for item in keys}
    for frame, value in by_name["BLINK_BOTH"]["keys"]:
        assert value == 0
    for frame, value in by_name["EYE_LOOK_X"]["keys"]:
        assert -1 <= value <= 1
    assert by_name["EYE_LOOK_AMOUNT"]["keys"][0][1] == 100


def test_motion_stays_in_range():
    keys = pilot.motion_keys(90, [0, 16, 32])
    for item in keys:
        low, high = pilot.RANGES[item["slider"]]
        for _frame, value in item["keys"]:
            assert low <= value <= high


def test_singing_ranges_merge():
    plan = {"shots": [
        {"animation_mode": "ae_singing", "duration_frames": 10},
        {"animation_mode": "ae_singing", "duration_frames": 5},
        {"animation_mode": "source_clip", "duration_frames": 8},
        {"animation_mode": "ae_singing", "duration_frames": 4},
    ]}
    assert pilot.singing_ranges(plan) == [[0, 15], [23, 27]]


def test_key_keeps_yellow():
    image = np.zeros((48, 64, 3), np.uint8)
    image[:, :] = (40, 220, 40)
    image[12:36, 16:48] = (30, 210, 230)
    keyed = pilot.key_bgr(image)
    yellow = keyed[20, 30]
    green = keyed[4, 4]
    assert yellow[3] > 200
    assert green[3] < 10
    assert int(yellow[2]) > 180


def test_background_moves():
    first = pilot.background_frame(0)
    later = pilot.background_frame(20)
    assert first.shape == (pilot.HEIGHT, pilot.WIDTH, 3)
    assert int(np.abs(first.astype(np.int16) - later.astype(np.int16)).sum()) > 0


def test_mouth_selector_skips_closure_drawing():
    mapping = vocal_pilot.load_mapping(pilot.MAPPING)
    assert mapping["closed_index"] == 0
    assert mapping["downturn_index"] == 4
    sr = vocal_pilot.SR
    times = np.linspace(0, 1.2, int(sr * 1.2), endpoint=False)
    tone = (0.25 * np.sin(2 * np.pi * 220 * times)).astype(np.float32)
    stereo = np.stack([tone, tone], axis=1)
    events, _activity, _analysis = vocal_pilot.build_events(stereo, sr, mapping, 0.0, pilot.FPS)
    assert events
    assert all(event["text"] is None and event["phoneme"] is None for event in events)
    assert all(event["status"] == "acoustic_candidate" for event in events)
    assert all(event["mouth_index"] != 4 for event in events)


def main():
    check("example plan", test_example_plan)
    check("lyric keys", test_lyric_keys_rejected)
    check("window", test_window_contains_first_block)
    check("eyes", test_eye_rig_record_and_keys)
    check("motion", test_motion_stays_in_range)
    check("ranges", test_singing_ranges_merge)
    check("key", test_key_keeps_yellow)
    check("background", test_background_moves)
    check("mouth selector", test_mouth_selector_skips_closure_drawing)
    print("%d passed, %d failed" % (PASSED, FAILED))
    if FAILED:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
