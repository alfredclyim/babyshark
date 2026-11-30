"""Synthetic tests for BS02-A-R1 meter, vocal text gates, and pilot timing.

Run: python3 scripts/audio/test_refine.py
No master recording is read.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import contract
import refine_structure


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


def test_half_up_excerpt_samples():
    info = refine_structure.excerpt_alignment(7.65, 28.4, 44100)
    check(info["samples_per_frame"] == 1470, "44100 Hz at 30 fps is 1470 samples per frame")
    check(info["excerpt_origin_sample"] == info["excerpt_origin_frame"] * 1470, "frame origin is a sample boundary")
    check(info["excerpt_origin_seconds"] <= 7.65, "excerpt origin is not after the musical start")
    check(info["excerpt_end_frame_exclusive"] / 30.0 >= 28.4 - 1e-9, "exclusive end covers the musical end")
    local = refine_structure.excerpt_alignment(2.0, 24.0, 44100)
    check(local["local_musical_start_seconds"] == 0.0, "a frame-aligned musical start has local time 0")
    check(contract.nearest_frame(0.5 / 30.0) == 1, "half-up still rounds an exact half upward")


def test_meter_cases():
    beats = np.arange(128) * 0.5
    even = np.tile(np.array([1.0, 0.4, 1.0, 0.4]), 32)
    high = np.tile(np.array([0.2, 1.0, 0.2, 1.0]), 32)
    nested = refine_structure.analyze_meter(beats, even, high, even, 64.0)
    check(nested["status"] == "unresolved", "equal beats 1 and 3 do not become a 4/4 downbeat")
    check(nested["nested_two_and_four"] is True, "two-beat and four-beat accents are marked nested")
    check(nested["selected"] is None, "nested accent pattern selects nothing")

    clear = np.tile(np.array([1.0, 0.35, 0.55, 0.30]), 32)
    resolved = refine_structure.analyze_meter(beats, clear, high, np.ones(128), 64.0)
    check(resolved["status"] == "resolved", "a stable stronger downbeat resolves")
    check(resolved["selected"]["beats_per_bar"] == 4, "resolved bar length is 4")
    check(resolved["selected"]["downbeat_phase_beat_index"] == 0, "the strong beat is phase 0, not an assumed label")

    flat = refine_structure.analyze_meter(beats, np.ones(128), np.ones(128), np.ones(128), 64.0)
    check(flat["status"] == "unresolved", "flat accents stay unresolved")
    check(flat["selected"] is None, "flat accents do not invent a phase")

    triple = np.tile(np.array([1.0, 0.25, 0.25]), 48)
    triple_beats = np.arange(144) * 0.5
    triple_meter = refine_structure.analyze_meter(
        triple_beats, triple, np.ones(144), np.ones(144), 72.0,
    )
    check(triple_meter["status"] == "resolved", "a stable three-beat accent can resolve")
    check(triple_meter["selected"]["beats_per_bar"] == 3, "three-beat pattern is not forced into 4")
    check(triple_meter["selected"]["downbeat_phase_beat_index"] == 0, "three-beat phase follows the accent")


def test_asr_gate_and_status():
    payload = {
        "segments": [
            {
                "start": 1.0,
                "end": 2.0,
                "no_speech_prob": 0.98,
                "avg_logprob": -0.3,
                "text": "Title words",
                "words": [{"start": 1.0, "end": 1.5, "probability": 0.99, "text": " Title"}],
            },
            {
                "start": 3.0,
                "end": 4.2,
                "no_speech_prob": 0.22,
                "avg_logprob": -0.28,
                "text": "doo doo",
                "words": [
                    {"start": 3.0, "end": 3.25, "probability": 0.91, "text": " doo"},
                    {"start": 3.30, "end": 3.31, "probability": 0.99, "text": "x"},
                    {"start": 3.40, "end": 3.70, "probability": 0.20, "text": "maybe"},
                ],
            },
        ]
    }
    adopted, rejected = refine_structure.adopt_asr_words(payload)
    check(len(rejected) == 1, "high no-speech segment is rejected")
    check(rejected[0]["text"] == "Title words", "rejected text is retained only as a hypothesis record")
    check(len(adopted) == 1 and adopted[0]["text"] == "doo", "only a timed high-probability word is adopted")
    sung = {
        "kind": "syllable",
        "text": "doo",
        "strength": 3.2,
        "inside_vocal_region": True,
        "asr_probability": 0.91,
        "start_seconds": 3.0,
        "end_seconds": 3.25,
    }
    check(refine_structure.row_status(sung) == "needs_human_review", "ASR text cannot be confirmed")
    check(refine_structure.row_confidence(sung, "needs_human_review") <= 0.45, "ASR confidence is capped")
    acoustic = dict(sung)
    acoustic["text"] = None
    check(refine_structure.row_status(acoustic) == "machine_candidate", "a strong acoustic syllable stays a candidate")
    check(refine_structure.row_status(acoustic) != "confirmed", "acoustic evidence is not confirmed")
    try:
        refine_structure.row_confidence(sung, "confirmed")
        check(False, "confirmed confidence is refused")
    except RuntimeError:
        check(True, "confirmed confidence is refused")


def test_pilot_and_partition():
    regions = [
        {"start_seconds": 8.0, "end_seconds": 15.0, "mean_score": 0.7},
        {"start_seconds": 20.0, "end_seconds": 28.0, "mean_score": 0.72},
        {"start_seconds": 32.0, "end_seconds": 40.0, "mean_score": 0.7},
    ]
    pilot = refine_structure.select_pilot(regions, 129.0)
    duration = pilot["end_seconds"] - pilot["start_seconds"]
    check(pilot["selection_status"] == "candidate_segment", "two early regions form a candidate segment")
    check(20.0 <= duration <= 30.0, "candidate duration is 20–30 s (%.3f)" % duration)
    check(pilot["start_seconds"] < 10.0, "the candidate starts at the earliest region")
    check(pilot["end_seconds"] < 32.0, "a later region that would pass 30 s is left out")
    empty = refine_structure.select_pilot([], 129.0)
    check(empty["selection_status"] == "no_verified_vocal_segment", "no vocal region does not pretend to be verified")

    times = np.arange(0.0, 5.0, 0.01)
    values = np.zeros_like(times)
    expected = np.arange(0.40, 4.2, 0.26)
    for moment in expected:
        values[int(round(moment / 0.01))] = 3.0
    peaks = refine_structure.pick_peaks(times, values, 1.85, 0.18)
    check(abs(len(peaks) - len(expected)) <= 1, "peak picker keeps the synthetic syllable spacing")
    if peaks:
        error = min(abs(peaks[0]["time"] - expected[0]), 1.0)
        check(error <= 0.02, "first synthetic peak is within 20 ms")

    envelope_times = np.arange(0.0, 4.0, 0.005)
    envelope = np.zeros_like(envelope_times)
    for moment in (0.5, 0.76, 1.02):
        center = int(round(moment / 0.005))
        envelope[center - 8:center + 20] = np.hanning(28)
    nuclei = refine_structure.syllables_from_peaks(
        [{"time": 0.5, "strength": 3.0}, {"time": 0.76, "strength": 3.0}, {"time": 1.02, "strength": 2.4}],
        envelope_times,
        envelope,
        [{"start_seconds": 0.2, "end_seconds": 1.4}],
        0.0,
        2.0,
    )
    check(len(nuclei) == 3, "three non-overlapping nuclei are kept")
    check(all(nuclei[i]["end_seconds"] <= nuclei[i + 1]["start_seconds"] + 1e-9 for i in range(len(nuclei) - 1)), "nuclei do not overlap")
    partition = refine_structure.fill_lead_partition(0.0, 2.0, nuclei, [{"start_seconds": 0.2, "end_seconds": 1.4}])
    check(abs(partition[0]["start_seconds"] - 0.0) < 1e-9, "partition starts at the pilot origin")
    check(abs(partition[-1]["end_seconds"] - 2.0) < 1e-6, "partition ends at the pilot end")
    cursor = 0.0
    overlap = False
    for row in partition:
        if row["start_seconds"] < cursor - 1e-6:
            overlap = True
        cursor = row["end_seconds"]
    check(not overlap and abs(cursor - 2.0) < 1e-6, "lead partition covers the pilot once")
    kinds = {row["kind"] for row in partition}
    check("vocal_rest" in kinds or "consonant_transition" in kinds or "non_vocal" in kinds, "gaps are explicit")


def _base_document():
    beats = []
    for index in range(8):
        moment = round(0.5 + index * 0.5, 6)
        beats.append({
            "beat_index": index,
            "time_seconds": moment,
            "frame": contract.nearest_frame(moment),
            "status": "observed",
            "is_downbeat": None,
            "bar_index": None,
            "beat_in_bar": None,
        })
    return {
        "schema_version": contract.SCHEMA_VERSION,
        "source": {
            "sha256": "a" * 64,
            "filename": "synthetic.wav",
            "sample_rate": 44100,
            "channels": 2,
            "sample_count": 44100 * 5,
            "duration_seconds": 5.0,
        },
        "tempo": {"primary_bpm": 120.0, "phase_origin_seconds": 0.5, "status": "constant"},
        "beats": beats,
        "sections": [{
            "id": "section_01",
            "start_seconds": 0.0,
            "end_seconds": 5.0,
        }],
    }


def test_validation_guards():
    base = _base_document()
    pilot = {
        "start_seconds": 0.4,
        "end_seconds": 22.0,
        "selection_status": "candidate_segment",
        "reason": "synthetic",
        "region_ids": [],
    }
    # Duration is forced through excerpt math by building rows directly.
    document = {
        "schema_version": refine_structure.REFINED_SCHEMA,
        "meter": {"status": "unresolved", "selected": None},
        "beats": json.loads(json.dumps(base["beats"])),
        "pilot": {
            "selection_status": "candidate_segment",
            "musical_start_seconds": 0.4,
            "musical_end_seconds": 22.0,
        },
        "pilot_syllables": [{
            "stream": "lead",
            "kind": "non_vocal",
            "text": None,
            "start_seconds": 0.4,
            "end_seconds": 22.0,
            "status": "machine_candidate",
        }],
        "source": base["source"],
    }
    errors = refine_structure.validate_refined(document, base)
    check(errors == [], "a covered unresolved document passes (%s)" % errors)
    shifted = json.loads(json.dumps(document))
    shifted["beats"][3]["time_seconds"] = 9.0
    check(any("timestamp" in error for error in refine_structure.validate_refined(shifted, base)), "a moved beat is rejected")
    confirmed = json.loads(json.dumps(document))
    confirmed["pilot_syllables"][0]["status"] = "confirmed"
    confirmed["pilot_syllables"][0]["text"] = "word"
    check(any("confirmed" in error for error in refine_structure.validate_refined(confirmed, base)), "confirmed text is rejected")
    mouthed = json.loads(json.dumps(document))
    mouthed["pilot_syllables"][0]["mouth_index"] = 2
    check(any("mouth" in error for error in refine_structure.validate_refined(mouthed, base)), "a mouth index is rejected")
    labeled = json.loads(json.dumps(document))
    labeled["beats"][0]["is_downbeat"] = True
    check(any("downbeat" in error for error in refine_structure.validate_refined(labeled, base)), "an unresolved grid cannot gain a downbeat")
    gapped = json.loads(json.dumps(document))
    gapped["pilot_syllables"][0]["end_seconds"] = 10.0
    check(any("cover" in error for error in refine_structure.validate_refined(gapped, base)), "a lead gap is rejected")
    check(pilot["start_seconds"] == 0.4, "synthetic pilot fixture stays available")


def test_schema_file():
    path = Path(__file__).resolve().parent / "schema" / "song_timing_refined.schema.json"
    schema = json.loads(path.read_text())
    check(schema["properties"]["schema_version"]["const"] == refine_structure.REFINED_SCHEMA, "refined schema version matches the tool")
    check("mouth_index" not in json.dumps(schema["properties"].get("pilot_syllables", {})), "schema does not define a mouth index")


def main():
    test_half_up_excerpt_samples()
    test_meter_cases()
    test_asr_gate_and_status()
    test_pilot_and_partition()
    test_validation_guards()
    test_schema_file()
    print("passed %d failed %d" % (PASSED, FAILED))
    return 1 if FAILED else 0


if __name__ == "__main__":
    sys.exit(main())
