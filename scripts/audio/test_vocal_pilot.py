"""Synthetic tests for the BS02-B1 vocal pilot. No song audio."""

from __future__ import annotations

import csv
import json
import sys
import tempfile
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import contract
import vocal_pilot


ROOT = Path(__file__).resolve().parents[2]
MAPPING = Path(__file__).resolve().parent / "fixtures" / "synthetic_mouth_mapping.json"
PASSED = 0
FAILED = 0


def check(condition, label):
    global PASSED, FAILED
    if condition:
        PASSED += 1
        print("PASS " + label)
    else:
        FAILED += 1
        print("FAIL " + label)


def mapping():
    return vocal_pilot.load_mapping(MAPPING)


def tone(sr, start, end, frequency, amplitude):
    count = int(round(end * sr)) - int(round(start * sr))
    time = np.arange(count) / float(sr)
    # A few harmonics so the band energy and flux are obvious.
    wave = np.sin(2 * np.pi * frequency * time)
    wave += 0.4 * np.sin(2 * np.pi * frequency * 2 * time)
    wave += 0.2 * np.sin(2 * np.pi * frequency * 3 * time)
    return amplitude * wave


def stereo_from_mono(mono):
    mono = np.asarray(mono, dtype=np.float32)
    return np.column_stack([mono, mono])


def test_half_up_and_coverage():
    table = mapping()
    boundary = 5.5 / 30.0
    segments = [
        {"kind": "rest", "clip_start": 0.0, "clip_end": boundary, "viseme_class": "rest",
         "mouth_index": table["rest_index"], "openness": 0.0, "brightness": 0.0, "flux": 0.0,
         "rms": 0.0, "side_to_mid": 0.0},
        {"kind": "hold", "clip_start": boundary, "clip_end": 10.0 / 30.0, "viseme_class": "wide_open",
         "mouth_index": table["wide_index"], "openness": 0.9, "brightness": 0.7, "flux": 1.0,
         "rms": 0.2, "side_to_mid": 0.0},
        {"kind": "rest", "clip_start": 10.0 / 30.0, "clip_end": 1.0, "viseme_class": "rest",
         "mouth_index": table["rest_index"], "openness": 0.0, "brightness": 0.0, "flux": 0.0,
         "rms": 0.0, "side_to_mid": 0.0},
    ]
    events = vocal_pilot.quantize_segments(segments, 30)
    events = vocal_pilot.stamp_events(events, 5.0)
    check(contract.nearest_frame(0.5 / 30.0) == 1, "half-up helper rounds the exact half upward")
    check(contract.nearest_frame(boundary) == 6, "half-up of frame 5.5 is frame 6")
    check(events[0]["end_frame_exclusive"] == 6, "a boundary on the half belongs to the later frame")
    check(events[1]["start_frame"] == 6, "open mouth starts on the rounded-up frame")
    check(events[1]["mouth_index"] == table["wide_index"], "wide index is preserved")
    check(vocal_pilot.coverage_errors(events, 30) == [], "quantized events cover every frame")
    keys = vocal_pilot.hold_keys(events)
    check(keys[0] == [0, table["rest_index"]], "first hold key is the rest index")
    check(all(keys[i][0] < keys[i + 1][0] for i in range(len(keys) - 1)), "hold keys are strictly increasing")
    check(all(isinstance(item[1], int) for item in keys), "hold keys are whole indices")


def test_vowel_choice_uses_mapping_not_guesswork():
    table = mapping()
    narrow, name = vocal_pilot.vowel_choice(0.1, 0.2, table)
    rounded, rounded_name = vocal_pilot.vowel_choice(0.4, 0.2, table)
    smile, smile_name = vocal_pilot.vowel_choice(0.4, 0.8, table)
    wide, wide_name = vocal_pilot.vowel_choice(0.95, 0.8, table)
    opened, opened_name = vocal_pilot.vowel_choice(0.7, 0.9, table)
    check(narrow == table["narrow_index"] and name == "narrow", "low openness selects the narrow slot")
    check(opened == table["open_index"] and opened_name == "open", "a bright open vowel does not select the downturn")
    check(opened != table["downturn_index"], "downturn stays unused without frown evidence")
    check(rounded == table["rounded_index"] and rounded_name == "rounded", "dark mid openness selects rounded")
    check(smile == table["smile_index"] and smile_name == "smile", "bright mid openness selects smile")
    check(wide == table["wide_index"] and wide_name == "wide_open", "high openness selects wide")


def test_silence_and_bursts():
    sr = 44100
    duration = 4.0
    mono = np.zeros(int(duration * sr), dtype=np.float64)
    bursts = [(1.00, 1.28), (1.55, 1.82), (2.10, 2.40), (3.00, 3.70)]
    for start, end in bursts:
        mono[int(start * sr):int(end * sr)] += tone(sr, start, end, 220.0, 0.35)
    events, activity, _analysis = vocal_pilot.build_events(stereo_from_mono(mono), sr, mapping(), 0.0)
    total = int(round(duration * vocal_pilot.FPS))
    check(vocal_pilot.coverage_errors(events, total) == [], "synthetic pilot covers every frame")
    check(all(event["text"] is None and event["phoneme"] is None for event in events), "no fabricated lyric or phoneme")
    check(all(event["status"] == "acoustic_candidate" for event in events), "status stays an acoustic candidate")
    check(all(0 <= event["mouth_index"] <= 6 for event in events), "indices stay inside 0-6")
    rest_at_start = events[0]
    check(rest_at_start["mouth_index"] == mapping()["rest_index"] and rest_at_start["start_frame"] == 0, "silence starts at rest")
    def index_at(second):
        frame = int(second * vocal_pilot.FPS)
        for event in events:
            if event["start_frame"] <= frame < event["end_frame_exclusive"]:
                return event["mouth_index"], event["kind"]
        return None, None
    start_index, _kind = index_at(0.4)
    burst_index, burst_kind = index_at(1.15)
    gap_index, gap_kind = index_at(1.40)
    later_index, _later_kind = index_at(3.30)
    check(start_index == mapping()["rest_index"], "instrumental gap stays on the rest mouth")
    check(burst_index != mapping()["rest_index"] and burst_kind in ("hold", "attack", "phrase_tail"), "a sung burst opens the mouth")
    check(gap_index == mapping()["rest_index"] and gap_kind == "rest", "the gap between bursts returns to rest")
    check(later_index != mapping()["rest_index"], "the long tone stays open")
    check(vocal_pilot.hold_keys(events)[0][1] == mapping()["rest_index"], "keys begin at rest")
    check(len(activity) >= 1, "activity rows were produced")


def test_csv_edits_regenerate_keys():
    table = mapping()
    segments = [
        {"kind": "rest", "clip_start": 0.0, "clip_end": 0.5, "viseme_class": "rest",
         "mouth_index": table["rest_index"], "openness": 0.0, "brightness": 0.0, "flux": 0.0,
         "rms": 0.0, "side_to_mid": 0.0},
        {"kind": "hold", "clip_start": 0.5, "clip_end": 1.0, "viseme_class": "smile",
         "mouth_index": table["smile_index"], "openness": 0.5, "brightness": 0.8, "flux": 0.2,
         "rms": 0.1, "side_to_mid": 0.0},
    ]
    events = vocal_pilot.stamp_events(vocal_pilot.quantize_segments(segments, 30), 5.0)
    original = vocal_pilot.hold_keys(events)
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "mouth_events.csv"
        vocal_pilot.write_csv(path, events, vocal_pilot.MOUTH_FIELDS)
        loaded = vocal_pilot.events_from_csv(path, table)
        check(vocal_pilot.hold_keys(loaded) == original, "csv round trip keeps the same hold keys")
        rows = list(csv.DictReader(path.open()))
        for row in rows:
            if row["kind"] == "hold":
                row["mouth_index"] = str(table["rounded_index"])
        with path.open("w", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=vocal_pilot.MOUTH_FIELDS)
            writer.writeheader()
            writer.writerows(rows)
        edited = vocal_pilot.events_from_csv(path, table)
        check(vocal_pilot.hold_keys(edited) != original, "an edited cue changes the regenerated keys")
        check(any(item[1] == table["rounded_index"] for item in vocal_pilot.hold_keys(edited)), "edited index is the new key")


def test_mapping_rejects_bad_index():
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "map.json"
        data = json.loads(MAPPING.read_text())
        data["wide_index"] = 8
        path.write_text(json.dumps(data))
        try:
            vocal_pilot.load_mapping(path)
            check(False, "index 8 is rejected")
        except ValueError:
            check(True, "index 8 is rejected")


def test_one_frame_is_absorbed():
    table = mapping()
    segments = [
        {"kind": "rest", "clip_start": 0.0, "clip_end": 0.2, "viseme_class": "rest",
         "mouth_index": table["rest_index"], "openness": 0.0, "brightness": 0.0, "flux": 0.0,
         "rms": 0.0, "side_to_mid": 0.0},
        {"kind": "hold", "clip_start": 0.2, "clip_end": 0.2 + 0.5 / 30.0, "viseme_class": "smile",
         "mouth_index": table["smile_index"], "openness": 0.5, "brightness": 0.7, "flux": 0.2,
         "rms": 0.1, "side_to_mid": 0.0},
        {"kind": "rest", "clip_start": 0.2 + 0.5 / 30.0, "clip_end": 1.0, "viseme_class": "rest",
         "mouth_index": table["rest_index"], "openness": 0.0, "brightness": 0.0, "flux": 0.0,
         "rms": 0.0, "side_to_mid": 0.0},
    ]
    events = vocal_pilot.quantize_segments(segments, 30)
    check(all(event["end_frame_exclusive"] - event["start_frame"] >= 2 for event in events), "one-frame holds are absorbed")
    check(vocal_pilot.coverage_errors(events, 30) == [], "absorbed events still cover the clip")


def main():
    test_half_up_and_coverage()
    test_vowel_choice_uses_mapping_not_guesswork()
    test_silence_and_bursts()
    test_csv_edits_regenerate_keys()
    test_mapping_rejects_bad_index()
    test_one_frame_is_absorbed()
    print("PASSED %d FAILED %d" % (PASSED, FAILED))
    if FAILED:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
