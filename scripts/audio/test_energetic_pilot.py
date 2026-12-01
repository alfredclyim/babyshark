"""Synthetic checks for the energetic dance and the five-shark role map.

No song audio, no After Effects project, and no measured verse times.
"""

from __future__ import annotations

import copy
import sys
import traceback
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import energetic_choreography as dance
import production_roles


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


def synthetic_cues():
    """A regular grid with the same kinds of marks the planner reads.

    Frame numbers are a test clock. They are not the song's beat map.
    """
    cues = []
    for index in range(48):
        frame = 8 + index * 15
        if frame >= 750:
            break
        voice = 0.8 if (80 <= frame <= 280 or 460 <= frame <= 660) else 0.02
        kind = "accent" if index % 3 == 0 else "beat"
        cues.append({
            "type": kind,
            "beat_index": index + 1,
            "clip_frame": frame,
            "drum_norm": 0.92,
            "bass_norm": 0.84,
            "voice_norm": voice,
            "strength": 0.9 if kind == "accent" else 0.8,
            "partial_start": False,
            "partial_end": False,
        })
    cues.append({
        "type": "beat",
        "beat_index": 0,
        "clip_frame": -8,
        "drum_norm": 0.5,
        "bass_norm": 0.4,
        "voice_norm": 0.0,
        "strength": 0.4,
        "partial_start": True,
        "partial_end": False,
    })
    cues.append({
        "type": "beat",
        "beat_index": 90,
        "clip_frame": 742,
        "drum_norm": 0.7,
        "bass_norm": 0.6,
        "voice_norm": 0.0,
        "strength": 0.7,
        "partial_start": False,
        "partial_end": True,
    })
    cues.append({
        "type": "bass_attack",
        "beat_index": 12.4,
        "clip_frame": 188,
        "drum_norm": 0.0,
        "bass_norm": 1.1,
        "voice_norm": 0.0,
        "strength": 1.0,
        "partial_start": False,
        "partial_end": False,
    })
    return {"cues": cues, "tempo": {"bpm": 120.0}}


def test_protected_paths():
    root = Path("/tmp/bs02-d-r1-path-test")
    if root.exists():
        for child in root.rglob("*"):
            if child.is_file():
                child.unlink()
    stage = root / "output" / "BS02-D-R1"
    stage.mkdir(parents=True, exist_ok=True)
    for name in dance.PROTECTED_NAMES:
        path = stage / name
        path.write_bytes(b"protected")
        try:
            dance.assert_energetic_target(path)
        except ValueError:
            pass
        else:
            raise AssertionError("accepted protected %s" % name)
    outside = root / dance.PROJECT_NAME
    outside.write_bytes(b"outside")
    try:
        dance.assert_energetic_target(outside)
    except ValueError:
        pass
    else:
        raise AssertionError("accepted a project outside the stage")
    good = stage / dance.PROJECT_NAME
    good.write_bytes(b"ok")
    assert dance.assert_energetic_target(good) == good
    staging = root / "output" / "BS02-D-R1.staging" / dance.PROJECT_NAME
    staging.parent.mkdir(parents=True, exist_ok=True)
    staging.write_bytes(b"staging")
    assert dance.assert_energetic_target(staging) == staging


def test_mouth_channel_stays_closed():
    performance = dance.build_performance(synthetic_cues(), "high")
    dance.assert_request_safe(performance)
    assert "MOUTH_INDEX" not in performance["writes"]
    assert "BLINK_BOTH" not in performance["writes"]
    assert performance["clear_channels"] is None
    assert performance["rest_mouth"] is False
    assert performance["channels"]
    for channel in performance["channels"]:
        assert channel["control"] not in dance.FORBIDDEN_CONTROLS
    bad = {"writes": ["BODY_X", "MOUTH_INDEX"], "clear_channels": None, "rest_mouth": False}
    try:
        dance.assert_request_safe(bad)
    except ValueError:
        pass
    else:
        raise AssertionError("mouth write was accepted")
    destructive = {"writes": ["BODY_Y"], "clear_channels": ["mouth"], "rest_mouth": False}
    try:
        dance.assert_request_safe(destructive)
    except ValueError:
        pass
    else:
        raise AssertionError("clear_channels was accepted")


def test_amplitude_timing_and_partials():
    cues = synthetic_cues()
    pair = dance.build_candidates(cues)
    high = pair["high"]
    lively = pair["lively"]
    high_frames = [item["frame"] for item in high["accents"]]
    lively_frames = [item["frame"] for item in lively["accents"]]
    assert high_frames == lively_frames
    assert len(high_frames) >= 12
    assert 3 <= len(high["dance_actions"]) <= 5
    assert set(high["dance_actions"]) <= set(dance.DANCE_ACTIONS)
    partial_frames = {742}
    assert all(item["frame"] not in partial_frames for item in high["accents"])
    intensity = [item for item in high["channels"] if item["control"] == "DANCE_INTENSITY"][0]
    assert intensity["keys"] == [[0, 100.0]]
    assert intensity["interpolation"] == "hold"

    def peak(document, control):
        channel = [item for item in document["channels"] if item["control"] == control][0]
        values = [abs(value) for _frame, value in channel["keys"]]
        return max(values)

    assert peak(high, "BODY_Y") > peak(lively, "BODY_Y")
    assert peak(high, "BODY_X") > peak(lively, "BODY_X")
    assert peak(high, "BODY_ROTATION") > peak(lively, "BODY_ROTATION")
    assert peak(high, "BODY_ROTATION") <= 12.0
    assert peak(high, "BODY_Y") <= 76.0
    for channel in high["channels"]:
        low, high_limit = dance.CLAMPS[channel["control"]]
        for _frame, value in channel["keys"]:
            assert low - 1e-6 <= value <= high_limit + 1e-6
    for side, bend_name, flex_name, cap in (
        ("L", "FIN_L_BEND", "FIN_L_FLEX", dance.COMBINED_BEND_FLEX["L"]),
        ("R", "FIN_R_BEND", "FIN_R_FLEX", dance.COMBINED_BEND_FLEX["R"]),
    ):
        bend = dance.sample_curve([item for item in high["channels"] if item["control"] == bend_name][0]["keys"])
        flex = dance.sample_curve([item for item in high["channels"] if item["control"] == flex_name][0]["keys"])
        worst = max(abs(bend[i]) + abs(flex[i]) for i in range(dance.CLIP_FRAMES))
        assert worst <= cap + 1e-6
    assert dance.recommend_profile({"high_clip_frames": 0, "high_min_margin": 10, "lively_clip_frames": 0, "lively_min_margin": 18}) == "high"
    assert dance.recommend_profile({"high_clip_frames": 2, "high_min_margin": 1, "lively_clip_frames": 0, "lively_min_margin": 12}) == "lively"


def test_role_assignment():
    example = production_roles.load_document(Path(__file__).resolve().parents[2] / "examples" / "five_shark_role_assignment.example.json")
    errors = production_roles.validate_role_document(example)
    if errors:
        raise AssertionError(errors)
    lyric = copy.deepcopy(example)
    lyric["lyrics"] = "do not store this"
    assert production_roles.validate_role_document(lyric)
    stamped = copy.deepcopy(example)
    stamped["song_timestamps"] = True
    assert production_roles.validate_role_document(stamped)
    singing = copy.deepcopy(example)
    for performer in singing["performers"]:
        if performer["role"] == "visible_non_singer":
            performer["tracks"]["mouth"] = {"active": True, "rest": False}
    assert any("non-singer mouth" in item for item in production_roles.validate_role_document(singing))
    quiet = copy.deepcopy(example)
    for performer in quiet["performers"]:
        if performer["role"] == "lead" and performer["character_id"] == "daddy_shark":
            performer["tracks"]["mouth"] = {"active": False, "rest": True}
    assert any("singer mouth" in item for item in production_roles.validate_role_document(quiet))
    tied = copy.deepcopy(example)
    for performer in tied["performers"]:
        if performer["character_id"] == "mommy_shark":
            performer["tracks"]["body"]["independent"] = False
    assert any("not independent" in item for item in production_roles.validate_role_document(tied))
    order = copy.deepcopy(example)
    order["characters"][2]["color"] = "yellow"
    assert any(item == "character sequence" for item in production_roles.validate_role_document(order))


def main():
    check("protected paths", test_protected_paths)
    check("mouth channel stays closed", test_mouth_channel_stays_closed)
    check("amplitude timing and partials", test_amplitude_timing_and_partials)
    check("role assignment", test_role_assignment)
    print("%d passed, %d failed" % (PASSED, FAILED))
    if FAILED:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
