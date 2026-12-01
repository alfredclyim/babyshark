"""Synthetic checks for the BS02-D mouth merge. No song audio is required."""

from __future__ import annotations

import sys
import traceback
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import merge_pilot
import qa_preview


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


def test_protected_paths(tmp_path=None):
    root = Path(tmp_path) if tmp_path is not None else Path("/tmp/bs02d-merge-test")
    if root.exists():
        for child in root.rglob("*"):
            if child.is_file():
                child.unlink()
    stage = root / "output" / "BS02-D"
    stage.mkdir(parents=True, exist_ok=True)
    for name in merge_pilot.PROTECTED_NAMES:
        path = stage / name
        path.write_bytes(b"protected")
        try:
            merge_pilot.assert_merge_target(path)
        except ValueError:
            pass
        else:
            raise AssertionError("accepted protected %s" % name)
    outside = root / "BlueShark_CombinedPilot.aep"
    outside.write_bytes(b"outside")
    try:
        merge_pilot.assert_merge_target(outside)
    except ValueError:
        pass
    else:
        raise AssertionError("accepted a project outside BS02-D")
    other = root / "output" / "BS02-C" / "BlueShark_CombinedPilot.aep"
    other.parent.mkdir(parents=True, exist_ok=True)
    other.write_bytes(b"c")
    try:
        merge_pilot.assert_merge_target(other)
    except ValueError:
        pass
    else:
        raise AssertionError("accepted a project in BS02-C")
    combined = stage / "BlueShark_CombinedPilot.aep"
    combined.write_bytes(b"combined")
    assert merge_pilot.assert_merge_target(combined) == combined
    staging = root / "output" / "BS02-D.staging" / "BlueShark_CombinedPilot.aep"
    staging.parent.mkdir(parents=True, exist_ok=True)
    staging.write_bytes(b"staging")
    assert merge_pilot.assert_merge_target(staging) == staging
    wrong = stage / "BlueShark_DancePilot.aep"
    wrong.write_bytes(b"named")
    try:
        merge_pilot.assert_merge_target(wrong)
    except ValueError:
        pass
    else:
        raise AssertionError("accepted a protected name inside the stage")
    alias = stage / "OtherPilot.aep"
    alias.write_bytes(b"alias")
    try:
        merge_pilot.assert_merge_target(alias)
    except ValueError:
        pass
    else:
        raise AssertionError("accepted an unexpected project name")
    b1 = root / "output" / "BS02-B1" / "BlueShark_SingingPilot.aep"
    assert merge_pilot.assert_readonly_source(b1, "sample_b1").name == "BlueShark_SingingPilot.aep"
    try:
        merge_pilot.assert_readonly_source(combined, "sample_b1")
    except ValueError:
        pass
    else:
        raise AssertionError("sample_b1 accepted the combined project")


def test_discrete_holds_do_not_blend():
    keys = [[0, 0], [5, 6], [7, 1]]
    replay = merge_pilot.replay_holds(keys, 10)
    assert replay == [0, 0, 0, 0, 0, 6, 6, 1, 1, 1]
    assert all(value == int(value) for value in replay)


def test_coalesce_keeps_per_frame_output():
    events = [
        {"start_frame": 0, "end_frame_exclusive": 10, "mouth_index": 0},
        {"start_frame": 10, "end_frame_exclusive": 20, "mouth_index": 0},
        {"start_frame": 20, "end_frame_exclusive": 25, "mouth_index": 4},
        {"start_frame": 25, "end_frame_exclusive": 30, "mouth_index": 4},
    ]
    frames = merge_pilot.frames_from_events(events, 30)
    keys = merge_pilot.coalesce_holds(frames)
    assert keys == [[0, 0], [20, 4]]
    assert merge_pilot.holds_match_frames(keys, frames)


def test_full_clip_equality():
    events = [
        {"start_frame": 0, "end_frame_exclusive": 100, "mouth_index": 0},
        {"start_frame": 100, "end_frame_exclusive": 140, "mouth_index": 3},
        {"start_frame": 140, "end_frame_exclusive": 750, "mouth_index": 0},
    ]
    frames = merge_pilot.frames_from_events(events, 750)
    assert len(frames) == 750
    assert frames[0] == 0 and frames[100] == 3 and frames[139] == 3 and frames[140] == 0
    keys = merge_pilot.coalesce_holds(frames)
    assert merge_pilot.replay_holds(keys, 750) == frames
    mismatches, worst = merge_pilot.compare_mouth(frames, frames)
    assert mismatches == [] and worst == 0


def test_mouth_does_not_write_other_channels():
    before = [
        {"layer": "FACIAL_CONTROL", "control": "MOUTH_INDEX", "time": 0, "value": 0, "outInterp": "hold"},
        {"layer": "BODY_CONTROL", "control": "BODY_X", "time": 1.5, "value": 3.25, "outInterp": "bezier"},
        {"layer": "FIN_CONTROL", "control": "FIN_L_ANGLE", "time": 2, "value": -4, "outInterp": "linear"},
    ]
    after = before + [
        {"layer": "FACIAL_CONTROL", "control": "MOUTH_INDEX", "time": 4, "value": 5, "outInterp": "hold"},
    ]
    assert merge_pilot.changed_controls(before, after) == []
    moved = list(after)
    moved[1] = dict(moved[1], value=9)
    assert merge_pilot.changed_controls(before, moved) == ["BODY_X"]


def test_non_mouth_properties_are_independent():
    left = [
        {"MOUTH_INDEX": "0", "BODY_X": "1.000000", "DANCE_PHASE": "0"},
        {"MOUTH_INDEX": "0", "BODY_X": "-2.500000", "DANCE_PHASE": "0"},
    ]
    right = [
        {"MOUTH_INDEX": "5", "BODY_X": "1.000001", "DANCE_PHASE": "0"},
        {"MOUTH_INDEX": "3", "BODY_X": "-2.500000", "DANCE_PHASE": "0.000000"},
    ]
    mismatches, worst = merge_pilot.compare_columns(left, right, ["BODY_X", "DANCE_PHASE"])
    assert mismatches == []
    assert worst <= merge_pilot.SAMPLE_TOLERANCE
    drifted = [
        {"MOUTH_INDEX": "5", "BODY_X": "1.100000", "DANCE_PHASE": "0"},
        right[1],
    ]
    mismatches, _worst = merge_pilot.compare_columns(left, drifted, ["BODY_X", "DANCE_PHASE"])
    assert len(mismatches) == 1 and mismatches[0]["control"] == "BODY_X"
    mouth_bad, _worst = merge_pilot.compare_mouth([0, 0], [5, 3])
    assert len(mouth_bad) == 2
    before = [{
        "layer": "SHARK_RIG", "control": "ADBE Position", "time": 0.0,
        "value": [1804.0, 1332.0], "inInterp": "linear", "outInterp": "bezier",
        "inSpeed": 0.0, "inInfluence": 16.666667, "outSpeed": 0.0, "outInfluence": 16.666667,
        "continuous": False, "autoBezier": False,
    }]
    after = [{
        "layer": "SHARK_RIG", "control": "ADBE Position", "time": 0.0,
        "value": [1804.000001, 1332.0], "inInterp": "linear", "outInterp": "bezier",
        "inSpeed": 0.0, "inInfluence": 16.666667, "outSpeed": 0.0, "outInfluence": 16.666667,
        "continuous": False, "autoBezier": False,
    }]
    assert merge_pilot.compare_key_props(before, after, ignore=()) == []
    shifted = [dict(after[0], value=[1810.0, 1332.0])]
    found = merge_pilot.compare_key_props(before, shifted, ignore=())
    assert len(found) == 1 and found[0]["field"] == "value"


def test_clear_channels_guard():
    root = Path("/tmp/bs02d-merge-guard")
    project = root / "output" / "BS02-D" / "BlueShark_CombinedPilot.aep"
    project.parent.mkdir(parents=True, exist_ok=True)
    project.write_bytes(b"combined")
    events = [
        {"start_frame": 0, "end_frame_exclusive": 4, "mouth_index": 0},
        {"start_frame": 4, "end_frame_exclusive": 8, "mouth_index": 2},
    ]
    request = merge_pilot.build_merge_request(events, project, 8)
    assert "clear_channels" not in request
    assert request["rest_mouth"] is False
    assert request["writes"] == ["MOUTH_INDEX"]
    assert request["mouth_keys"] == [[0, 0], [4, 2]]
    destructive = dict(request)
    destructive["clear_channels"] = ["mouth", "body"]
    try:
        merge_pilot.reject_destructive_request(destructive)
    except ValueError:
        pass
    else:
        raise AssertionError("clear_channels was accepted")
    rested = dict(request)
    rested["rest_mouth"] = True
    try:
        merge_pilot.reject_destructive_request(rested)
    except ValueError:
        pass
    else:
        raise AssertionError("rest_mouth was accepted")


def test_audio_offset():
    first, last = merge_pilot.excerpt_bounds()
    assert first == 220500
    assert last == 1323000
    assert last - first == 1102500
    assert merge_pilot.SR // merge_pilot.FPS == 1470
    master = np.zeros(merge_pilot.SR * 2, dtype=np.float64)
    start = merge_pilot.SR // 2
    master[start + 1000:start + 1400] = np.hanning(400)
    window = master[start:start + merge_pilot.SR]
    exact = np.array(window, copy=True)
    assert qa_preview.lag_samples(window, exact, 1470) == 0
    late = np.concatenate([np.zeros(20), window[:-20]])
    assert qa_preview.lag_samples(window, late, 1470) == 20


def test_optional_real_b1_events():
    path = Path(__file__).resolve().parents[2] / "output" / "BS02-B1" / "mouth_events.json"
    if not path.is_file():
        return
    import json
    document = json.loads(path.read_text(encoding="utf-8"))
    frames = merge_pilot.frames_from_events(document["events"], 750)
    keys = merge_pilot.coalesce_holds(frames)
    assert merge_pilot.holds_match_frames(keys, frames)
    assert all(0 <= value <= 6 for value in frames)
    assert max(0, len(keys) - 1) == document["mouth_changes"] or len(keys) <= document["hold_key_count"]


def main():
    check("protected paths", test_protected_paths)
    check("discrete hold keys", test_discrete_holds_do_not_blend)
    check("coalesce keeps per-frame output", test_coalesce_keeps_per_frame_output)
    check("full 750-frame equality", test_full_clip_equality)
    check("mouth writes do not touch other channels", test_mouth_does_not_write_other_channels)
    check("independent non-mouth properties", test_non_mouth_properties_are_independent)
    check("clear_channels guard", test_clear_channels_guard)
    check("audio offset", test_audio_offset)
    check("real B1 events when present", test_optional_real_b1_events)
    print("%d passed, %d failed" % (PASSED, FAILED))
    if FAILED:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
