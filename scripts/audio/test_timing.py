"""Synthetic tests for the BS02-A timing contract and beat tracker.

Run: python3 scripts/audio/test_timing.py
"""

from __future__ import annotations

import json
import sys
import traceback
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import analyze
import contract


ROOT = Path(__file__).resolve().parents[2]
FIXTURE = Path(__file__).resolve().parent / "fixtures" / "synthetic_song_timing.json"
ADAPTER = ROOT / "examples" / "bs02a_synthetic_adapter.json"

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


def test_rounding():
    check(contract.nearest_frame(0.0) == 0, "frame of 0 is 0")
    check(contract.nearest_frame(0.5 / 30.0) == 1, "exact half rounds up")
    check(contract.nearest_frame((0.5 / 30.0) - 1e-10) == 1, "near half rounds up")
    check(contract.nearest_frame(1.0 / 30.0) == 1, "exact frame 1")
    check(contract.nearest_frame(1.49 / 30.0) == 1, "below half stays")
    check(contract.exclusive_end_frame(2.0) == 60, "exclusive end of 2s is 60")
    check(contract.exclusive_end_frame(2.0 + 1e-6) == 61 or contract.exclusive_end_frame(2.01) == 61, "past 2s covers another frame")
    check(contract.inclusive_start_frame(1.0) == 30, "boundary starts the later frame")
    check(contract.inclusive_start_frame(1.0 / 30.0 + 0.0001) == 1, "just after frame 1 stays in frame 1")
    error = contract.quantization_error(1.25)
    check(abs(error - (38 / 30.0 - 1.25)) < 1e-9, "quantization error at 1.25s")


def test_conversion():
    times = [0.5, 1.1, 1.7, 2.3]
    inside = contract.seconds_to_song_beat(0.8, times)
    check(abs(inside["beat"] - 0.5) < 1e-9 and inside["extrapolated"] is False, "midpoint interpolates to beat 0.5")
    try:
        contract.seconds_to_song_beat(0.1, times, extrapolate=False)
        check(False, "before first beat is rejected")
    except contract.OutOfRange:
        check(True, "before first beat is rejected")
    early = contract.seconds_to_song_beat(0.1, times, extrapolate=True)
    check(early["extrapolated"] is True and early["beat"] < 0, "flagged extrapolation before the first beat is negative")
    try:
        contract.song_beat_to_seconds(8, times, extrapolate=False)
        check(False, "beat past the map is rejected")
    except contract.OutOfRange:
        check(True, "beat past the map is rejected")
    late = contract.song_beat_to_seconds(3.5, times, extrapolate=True)
    check(late["extrapolated"] is True and abs(late["seconds"] - 2.6) < 1e-9, "flagged extrapolation after the last beat")
    back = contract.song_beat_to_seconds(inside["beat"], times)
    check(abs(back["seconds"] - 0.8) < 1e-9, "beat to seconds inverts interpolation")
    # The first beat is not song time zero, so a fractional beat of 0 is 0.5s.
    origin = contract.song_beat_to_seconds(0, times)
    check(abs(origin["seconds"] - 0.5) < 1e-12, "beat 0 is not absolute time 0")


def test_b02_adapter():
    example = json.loads(ADAPTER.read_text())
    event = example["b02_choreography_request"]["events"][0]
    bpm = example["b02_choreography_request"]["bpm"]
    times = example["song_beat_times_seconds"]
    naive = contract.b02_beat_to_seconds(event["start_beat"], bpm)
    naive_frame = contract.b02_beat_to_frame(event["start_beat"], bpm)
    song = contract.song_beat_to_seconds(event["start_beat"], times)
    check(naive == 0.0 and naive_frame == 0, "B02 places start_beat 0 at time 0")
    check(abs(song["seconds"] - 0.5) < 1e-12, "song map places start_beat 0 at 0.5s")
    check(song["seconds"] != naive, "song-relative time differs from the fixed-bpm origin")
    check(example["comparison"]["naive_b02_start_seconds"] == 0.0, "example records the naive origin")
    check(example["comparison"]["song_relative_start_seconds"] == 0.5, "example records the song origin")


def test_fixture_document():
    document = json.loads(FIXTURE.read_text())
    errors = contract.validate_timing_document(document)
    check(errors == [], "synthetic fixture validates: " + "; ".join(errors[:6]))
    bad = json.loads(FIXTURE.read_text())
    bad["sections"][0]["end_seconds"] = 0.4
    errors = contract.validate_timing_document(bad)
    check(any("gap" in error or "overlap" in error or "cover" in error for error in errors), "gap in sections is rejected")
    mouth = json.loads(FIXTURE.read_text())
    mouth["beats"][0]["mouth_index"] = 3
    errors = contract.validate_timing_document(mouth)
    check(any("mouth" in error for error in errors), "mouth index on a beat is rejected")
    outside = json.loads(FIXTURE.read_text())
    outside["beats"][2]["time_seconds"] = 9.0
    outside["beats"][2]["frame"] = contract.nearest_frame(9.0)
    errors = contract.validate_timing_document(outside)
    check(any("out of range" in error or "increasing" in error for error in errors), "beat outside the file is rejected")


def _clicks(sr, duration, events):
    mono = np.zeros(int(duration * sr), dtype=np.float64)
    for time in events:
        start = int(time * sr)
        length = int(0.012 * sr)
        if start < 0 or start + length >= len(mono):
            continue
        envelope = np.linspace(1.0, 0.0, length)
        step = np.arange(length)
        click = envelope * (
            0.8 * np.sin(2 * np.pi * 80 * step / sr)
            + 0.4 * np.sin(2 * np.pi * 2400 * step / sr)
        )
        mono[start:start + length] += click
    return mono


def _source(sr, count):
    return {
        "sha256": "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef",
        "filename": "synthetic.wav",
        "channels": 1,
        "sample_rate": sr,
        "sample_count": count,
        "duration_seconds": count / float(sr),
    }


def test_constant_clicks():
    sr = 22050
    duration = 8.0
    bpm = 100.0
    phase = 0.2
    period = 60.0 / bpm
    clicks = []
    time = phase
    while time < duration - 0.2:
        clicks.append(time)
        time += period
    mono = _clicks(sr, duration, clicks)
    document = analyze.analyse_mono(mono, sr, _source(sr, len(mono)), {"listening_performed": False})
    errors = contract.validate_timing_document(document)
    check(errors == [], "constant click document validates: " + "; ".join(errors[:8]))
    check(document["tempo"]["status"] == "constant", "constant clicks stay on one tempo")
    measured = document["tempo"]["primary_bpm"]
    check(measured is not None and abs(measured - bpm) <= 1.0, "recovered BPM near 100 (got %s)" % measured)
    first = document["beats"][0]["time_seconds"]
    check(abs(first - phase) <= 0.03, "first beat near 0.2s not 0 (got %.4f)" % first)
    check(first > 0.05, "leading silence is not given a beat at time zero")
    grid = np.array([beat["time_seconds"] for beat in document["beats"]])
    matched = []
    for click in clicks:
        if len(grid) == 0:
            break
        matched.append(abs(click - grid[np.argmin(np.abs(grid - click))]) * 1000.0)
    matched = np.array(matched)
    median = float(np.median(matched)) if len(matched) else 999
    check(median <= 25.0, "click residual median %.2f ms" % median)
    summary = document["validation_summary"]
    check(summary["listening"] is False, "analyzer does not claim listening")
    roles = " ".join(item.get("role", "") for item in document["analysis"]["methods"])
    check("6 percent" not in roles and "6%" not in roles, "method notes do not claim a half-song 6 percent test")
    check(any(item["name"] == "regional_tempo_windows" for item in document["analysis"]["methods"]), "regional tempo is the variable-tempo method")


def test_variable_clicks():
    sr = 22050
    duration = 12.0
    clicks = []
    time = 0.15
    for _ in range(8):
        clicks.append(time)
        time += 60.0 / 90.0
    for _ in range(8):
        clicks.append(time)
        time += 60.0 / 140.0
    mono = _clicks(sr, duration, clicks)
    document = analyze.analyse_mono(mono, sr, _source(sr, len(mono)), {"listening_performed": False})
    errors = contract.validate_timing_document(document)
    check(errors == [], "variable click document validates: " + "; ".join(errors[:8]))
    check(document["tempo"]["status"] == "variable", "tempo change is not reported as constant (status %s)" % document["tempo"]["status"])
    segments = document["tempo"].get("tempo_segments") or []
    bpms = sorted(float(item["bpm"]) for item in segments if item.get("bpm"))
    check(len(bpms) >= 2, "piecewise map has at least two tempo segments")
    if len(bpms) >= 2:
        check(abs(bpms[0] - 90) <= 4 or abs(bpms[-1] - 140) <= 5, "a segment is near 90 or 140 BPM (got %s)" % bpms)
    grid = np.array([beat["time_seconds"] for beat in document["beats"]])
    errors_ms = []
    for click in clicks:
        errors_ms.append(abs(click - grid[np.argmin(np.abs(grid - click))]) * 1000.0)
    median = float(np.median(errors_ms))
    check(median <= 40.0, "variable click residual median %.2f ms" % median)


def test_schema_file():
    schema = json.loads((Path(__file__).resolve().parent / "schema" / "song_timing.schema.json").read_text())
    fixture = json.loads(FIXTURE.read_text())
    check(schema["properties"]["schema_version"]["const"] == contract.SCHEMA_VERSION, "schema version matches the validator")
    for key in schema["required"]:
        check(key in fixture, "fixture has schema key " + key)


def main():
    tests = [
        test_rounding,
        test_conversion,
        test_b02_adapter,
        test_fixture_document,
        test_schema_file,
        test_constant_clicks,
        test_variable_clicks,
    ]
    for test in tests:
        try:
            test()
        except Exception:
            global FAILED
            FAILED += 1
            print("FAIL " + test.__name__ + " raised")
            traceback.print_exc()
    print("RESULT pass %d fail %d" % (PASSED, FAILED))
    return 0 if FAILED == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
