"""Synthetic checks for the BS02-C dance adapter. No song audio is required."""

from __future__ import annotations

import json
import sys
import traceback
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import contract
import dance_choreography
import dance_cues


ROOT = Path(__file__).resolve().parents[2]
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


def test_half_up_and_clip_origin():
    assert dance_cues.signed_half_up_frame(0.5 / 30.0) == 1
    assert dance_cues.signed_half_up_frame(-0.5 / 30.0) == 0
    bpm = 115.0016
    phase = 0.006
    period = 60.0 / bpm
    beat9 = phase + 9 * period
    beat10 = phase + 10 * period
    beat58 = phase + 58 * period
    assert beat9 < 5.0 < beat10
    assert dance_cues.clip_frame(beat9, 5.0) < 0
    assert dance_cues.clip_frame(beat10, 5.0) == 7
    assert dance_cues.clip_frame(5.0, 5.0) == 0
    assert dance_cues.clip_frame(30.0, 5.0) == 750
    assert beat58 >= 30.0
    # The fixed-BPM builder puts beat 0 on frame 0. The song beat does not.
    assert contract.b02_beat_to_frame(0, bpm) == 0
    assert dance_cues.clip_frame(beat10, 5.0) != contract.b02_beat_to_frame(0, bpm)


def test_partial_window_keeps_pre_roll():
    document = {
        "tempo": {"primary_bpm": 120.0, "phase_origin_seconds": 0.0},
        "beats": [
            {"beat_index": index, "time_seconds": index * 0.5, "status": "observed", "confidence": 0.9}
            for index in range(6)
        ],
    }
    # Clip end falls inside beat 3 (1.5–2.0), so that beat is a partial ending.
    window = dance_cues.beats_overlapping(document, 0.25, 1.9)
    indexes = [beat["beat_index"] for beat in window["beats"]]
    assert indexes[0] == 0
    assert window["beats"][0]["partial_start"] is True
    assert indexes[-1] == 3
    assert window["beats"][-1]["partial_end"] is True
    assert 4 not in indexes
    # An interval that ends exactly on the exclusive clip boundary is kept, not partial.
    exact = dance_cues.beats_overlapping(document, 0.25, 2.0)
    assert [beat["beat_index"] for beat in exact["beats"]][-1] == 3
    assert exact["beats"][-1]["partial_end"] is False


def test_source_offset_and_peak():
    rate = dance_choreography.playback_rate(115.0016, 120.0)
    assert 0.83 <= rate <= 1.17
    start = dance_choreography.align_start(100, 12, rate)
    peak = dance_choreography.dest_frame(start, 12, rate)
    assert abs(peak - 100) <= 0.5
    assert dance_choreography.dest_frame(10, 8, rate, 20) is None
    shifted = dance_choreography.dest_frame(10, 28, rate, 20)
    unshifted = dance_choreography.dest_frame(10, 28, rate, 0)
    assert shifted < unshifted
    assert abs((shifted - 10) * rate - 8) < 1e-6


def test_channel_filter_and_blend():
    action = ["body", "fin_left", "mouth", "gaze", "blink", "cheerful"]
    # Mouth stays out unless the request names it. Channels the action lacks are dropped.
    written = dance_choreography.selected_channels(
        ["body", "fin_left", "fin_right"], action,
    )
    assert written == ["body", "fin_left"]
    assert "mouth" not in written
    assert "mouth" not in dance_choreography.selected_channels(
        ["fin_left", "fin_right", "fin_lower", "fin_dorsal"],
        action + ["fin_right", "fin_lower", "fin_dorsal"],
    )
    legacy = dance_choreography.blend_frame_count({"transition_beats": 1, "bpm": 120})
    assert legacy == 15
    explicit = dance_choreography.blend_frame_count({"transition_frames": 6, "transition_beats": 1, "bpm": 120})
    assert explicit == 6


def test_synthetic_accent_not_every_click():
    sample_rate = 44100
    count = sample_rate * 2
    drums = np.zeros(count, dtype=np.float64)
    bass = np.zeros(count, dtype=np.float64)
    for time_s, amp in ((0.0, 0.3), (0.5, 0.35), (1.0, 1.0), (1.5, 0.3)):
        start = int(time_s * sample_rate)
        drums[start:start + 180] = amp
    off = int(0.75 * sample_rate)
    drums[off:off + 180] = 0.9
    bass_at = int(1.0 * sample_rate)
    bass[bass_at:bass_at + 300] = 1.0
    document = {
        "tempo": {"primary_bpm": 120.0, "phase_origin_seconds": 0.0},
        "beats": [
            {"beat_index": index, "time_seconds": index * 0.5, "status": "observed", "confidence": 0.9}
            for index in range(4)
        ],
    }
    stereo = lambda mono: np.stack([mono, mono], axis=1).astype(np.float32)
    scored = dance_cues.build_cues(document, {"drums": stereo(drums), "bass": stereo(bass)}, 0.0, 2.0)
    accents = [cue["beat_index"] for cue in scored["cues"] if cue["type"] == "accent"]
    beats = [cue for cue in scored["cues"] if cue["type"] in ("beat", "accent")]
    assert 2 in accents
    assert len(accents) < len(beats)
    assert any(cue["type"] == "subdivision" for cue in scored["cues"])
    assert all(cue["is_downbeat"] is None for cue in scored["cues"])


def test_real_plan_when_cues_exist():
    cues_path = ROOT / "output" / "BS02-C.staging" / "musical_cues.json"
    library_path = ROOT / "library" / "action_library.json"
    if not cues_path.is_file():
        return
    cues = json.loads(cues_path.read_text(encoding="utf-8"))
    library = json.loads(library_path.read_text(encoding="utf-8"))
    request = dance_choreography.build_request(cues, library)
    assert request["rest_mouth"] is True
    assert "mouth" in request["clear_channels"]
    assert "body" in request["clear_channels"]
    assert request["duration_frames"] == 750
    assert abs(request["playback_rate"] - (115.0016 / 120.0)) < 1e-9
    mouths = [event for event in request["events"] if "mouth" in event["channels"] or "cheerful" in event["channels"]]
    assert mouths == []
    assert all(event["action_id"] != "DANCE_SINGING_LOOP" for event in request["events"])
    blinks = [event for event in request["events"] if event["action_id"] == "FACE_BLINK"]
    assert len(blinks) == 3
    assert all(event["playback_rate"] == 1 and event["duration_frames"] == 15 for event in blinks)
    flashes = request["beat_flash_frames"]
    assert flashes[0] > 0
    assert flashes[-1] < 750
    assert dance_choreography.cue_by_beat(cues, 9)["clip_frame"] < 0
    assert  dance_choreography.cue_by_beat(cues, 9)["beat_index"] in request["partial_beats_preserved"]


def main():
    check("half up and clip origin", test_half_up_and_clip_origin)
    check("partial window keeps pre-roll", test_partial_window_keeps_pre_roll)
    check("source offset and peak", test_source_offset_and_peak)
    check("channel filter and blend", test_channel_filter_and_blend)
    check("synthetic accent", test_synthetic_accent_not_every_click)
    check("real plan", test_real_plan_when_cues_exist)
    print("%d passed, %d failed" % (PASSED, FAILED))
    if FAILED:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
