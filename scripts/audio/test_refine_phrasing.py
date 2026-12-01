"""Synthetic tests for BS02-B2 phrase timing. No song audio."""

from __future__ import annotations

import csv
import sys
import tempfile
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import refine_phrasing
import vocal_pilot


MAPPING = vocal_pilot.load_mapping(Path(__file__).resolve().parent / "fixtures" / "synthetic_mouth_mapping.json")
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


def tone(sample_rate, start, end, frequency, amplitude):
    count = int(round(end * sample_rate)) - int(round(start * sample_rate))
    time = np.arange(count) / float(sample_rate)
    wave = np.sin(2 * np.pi * frequency * time)
    wave += 0.35 * np.sin(2 * np.pi * frequency * 2 * time)
    return amplitude * wave


def frame_row(rms, openness, brightness, flux=0.0):
    return {
        "rms": rms,
        "openness": openness,
        "brightness": brightness,
        "flux": flux,
        "side_to_mid": 0.0,
        "voiced": rms > 0.01,
    }


def test_hysteresis_holds_and_releases():
    hop = 0.01
    envelope = np.zeros(80)
    envelope[10:70] = 1.0
    # Above the low threshold: the phrase must not flicker off.
    envelope[30:35] = 0.35
    mask, _high, _low = refine_phrasing.phrase_mask_from_envelope(envelope, hop, high=0.5, low=0.2)
    check(bool(mask[10] and mask[32] and mask[60]), "a dip above the low threshold stays inside the phrase")
    check(not bool(mask[5]), "silence before the phrase stays outside it")
    # Below the low threshold but shorter than the 180 ms hole fill.
    short = envelope.copy()
    short[30:35] = 0.0
    short_mask, _high, _low = refine_phrasing.phrase_mask_from_envelope(short, hop, high=0.5, low=0.2)
    check(bool(short_mask[32]), "a 50 ms hole is filled and does not end the phrase")
    # Longer than the hole fill: a real gap.
    long = envelope.copy()
    long[30:60] = 0.0
    long_mask, _high, _low = refine_phrasing.phrase_mask_from_envelope(long, hop, high=0.5, low=0.2)
    check(bool(long_mask[15]) and not bool(long_mask[40]) and bool(long_mask[65]), "a 300 ms hole splits the phrase")
    check(not bool(long_mask[0]) and not bool(long_mask[-1]), "leading and trailing silence stay at rest")


def test_one_frame_dip_does_not_close():
    frames = [frame_row(0.2, 0.7, 0.6) for _ in range(20)]
    frames[10] = frame_row(0.0, 0.0, 0.0)
    phrase = np.ones(20, dtype=bool)
    assignment = refine_phrasing.assign_mouths(frames, MAPPING, phrase, 0.05)
    check(assignment["kinds"][10] != "closure", "a one-frame energy dip is not a closure")
    check(assignment["indices"][10] != MAPPING["rest_index"] or assignment["kinds"][10] == "hold", "a one-frame dip stays with the vowel")
    check(all(assignment["indices"][index] != MAPPING["downturn_index"] for index in range(20)), "the downturn index is not selected")


def test_deep_gap_closes_and_short_gap_does_not_rest():
    frames = [frame_row(0.2, 0.62, 0.3) for _ in range(24)]
    for index in range(8, 12):
        frames[index] = frame_row(0.0, 0.0, 0.0)
    phrase = np.ones(24, dtype=bool)
    assignment = refine_phrasing.assign_mouths(frames, MAPPING, phrase, 0.05)
    closure_frames = [index for index in range(8, 12) if assignment["kinds"][index] == "closure"]
    check(len(closure_frames) >= 2, "a four-frame dip inside a phrase keeps a real closure")
    check(all(assignment["indices"][index] == MAPPING["closed_index"] for index in closure_frames), "the closure uses the closed mouth")
    check(assignment["kinds"][6] == "hold" and assignment["kinds"][14] == "hold", "the notes on either side stay vowels")
    check(assignment["kinds"][12] in ("hold", "attack"), "the vowel after the dip is open on the energy, or one to two frames early")
    frames[10] = frame_row(0.2, 0.62, 0.3)
    frames[11] = frame_row(0.2, 0.62, 0.3)
    # Frames 8 and 9 are the only dip: two frames.
    short = refine_phrasing.assign_mouths(frames, MAPPING, phrase, 0.05)
    check(short["kinds"][8] == "articulation" and short["kinds"][9] == "articulation", "a two-frame dip is articulation")
    check(short["indices"][8] == MAPPING["narrow_index"], "articulation uses the narrow mouth, not a new rest")
    check(short["kinds"][8] != "rest", "a two-frame dip is not labeled as instrumental rest")


def test_short_flicker_is_absorbed_and_attack_can_stay():
    frames = [frame_row(0.2, 0.7, 0.55) for _ in range(24)]
    for index in range(10, 13):
        frames[index] = frame_row(0.2, 0.2, 0.2)
    phrase = np.ones(24, dtype=bool)
    assignment = refine_phrasing.assign_mouths(frames, MAPPING, phrase, 0.01)
    check(len(set(assignment["indices"])) == 1, "a three-frame class flicker inside a vowel is absorbed")
    check(assignment["indices"][12] == MAPPING["open_index"], "the sustained open class wins the flicker")
    attack_frames = [frame_row(0.05, 0.2, 0.2, flux=0.9) for _ in range(3)]
    attack_frames += [frame_row(0.4, 0.9, 0.7, flux=0.2) for _ in range(18)]
    attack = refine_phrasing.assign_mouths(attack_frames, MAPPING, np.ones(21, dtype=bool), 0.01)
    check(attack["kinds"][0] == "attack" and attack["indices"][0] == MAPPING["narrow_index"], "a short narrow approach before a wide vowel stays")
    check(attack["indices"][10] == MAPPING["wide_index"], "the vowel after the approach is the wide mouth")


def test_near_boundary_short_note_keeps_the_neighbor():
    frames = [frame_row(0.2, 0.2, 0.2) for _ in range(8)]
    frames += [frame_row(0.0, 0.0, 0.0) for _ in range(4)]
    # 0.36 is just above the narrow/rounded boundary.
    frames += [frame_row(0.2, 0.36, 0.2) for _ in range(4)]
    phrase = np.ones(16, dtype=bool)
    assignment = refine_phrasing.assign_mouths(frames, MAPPING, phrase, 0.05)
    check(all(assignment["indices"][index] == MAPPING["narrow_index"] for index in range(8)), "the first short note is narrow")
    check(all(assignment["indices"][index] == MAPPING["narrow_index"] for index in range(12, 16)), "a short note within 0.04 of the boundary keeps the neighbor class")
    check(any(assignment["kinds"][index] == "closure" for index in range(8, 12)), "the gap between those notes still closes")


def test_anticipation_is_at_most_two_frames():
    frames = [frame_row(0.0, 0.0, 0.0) for _ in range(10)]
    frames += [frame_row(0.4, 0.72, 0.5) for _ in range(16)]
    phrase = np.array([False] * 10 + [True] * 16)
    assignment = refine_phrasing.assign_mouths(frames, MAPPING, phrase, 0.05)
    vowel_at = [index for index, kind in enumerate(assignment["kinds"]) if kind in ("hold", "attack")]
    check(vowel_at[0] == 8, "a sharp onset opens the mouth two frames early")
    check(assignment["kinds"][7] == "rest", "anticipation does not reach a third frame")
    check(assignment["anticipation_frames"] == 2, "the early frames are counted as anticipation")
    check(all(assignment["kinds"][index] == "rest" for index in range(0, 8)), "the rest of the silence stays closed")


def test_quiet_tail_does_not_replace_the_loud_vowel():
    frames = [frame_row(0.20, 0.50, 0.20) for _ in range(16)]
    frames += [frame_row(0.04, 0.42, 0.70) for _ in range(14)]
    assignment = refine_phrasing.assign_mouths(frames, MAPPING, np.ones(30, dtype=bool), 0.01)
    check(all(assignment["indices"][index] == MAPPING["rounded_index"] for index in range(30)), "a quieter bright tail does not replace the loud vowel")


def test_preroll_and_closure_survive_anticipation():
    frames = [frame_row(0.0, 0.0, 0.0) for _ in range(8)]
    frames += [frame_row(0.08, 0.2, 0.2) for _ in range(2)]
    frames += [frame_row(0.0, 0.0, 0.0) for _ in range(2)]
    frames += [frame_row(0.4, 0.7, 0.4) for _ in range(12)]
    phrase = np.array([False] * 8 + [True] * 16)
    assignment = refine_phrasing.assign_mouths(frames, MAPPING, phrase, 0.05)
    check(assignment["kinds"][8] == "rest", "a quiet blip before the real note does not open the mouth")
    check(assignment["kinds"][12] in ("hold", "attack"), "the loud note still opens")
    early = [index for index, kind in enumerate(assignment["kinds"]) if kind in ("hold", "attack")]
    check(early and early[0] >= 10, "the quiet blip is not turned into a two-frame-early vowel of its own")
    check(early and 12 - early[0] <= 2, "the real onset is still anticipated by at most two frames")
    gap = [frame_row(0.3, 0.62, 0.3) for _ in range(8)]
    gap += [frame_row(0.0, 0.0, 0.0) for _ in range(4)]
    gap += [frame_row(0.3, 0.62, 0.3) for _ in range(8)]
    dipped = refine_phrasing.assign_mouths(gap, MAPPING, np.ones(20, dtype=bool), 0.05)
    closed = [index for index in range(8, 12) if dipped["kinds"][index] == "closure"]
    check(len(closed) >= 3, "an in-phrase closure keeps at least three frames after anticipation")


def test_long_hold_and_key_conversion():
    frames = [frame_row(0.0, 0.0, 0.0) for _ in range(6)]
    frames += [frame_row(0.3, 0.5, 0.3) for _ in range(36)]
    frames += [frame_row(0.0, 0.0, 0.0) for _ in range(6)]
    phrase = np.array([False] * 6 + [True] * 36 + [False] * 6)
    assignment = refine_phrasing.assign_mouths(frames, MAPPING, phrase, 0.05)
    events = refine_phrasing.events_from_assignment(frames, assignment, MAPPING)
    events = vocal_pilot.stamp_events(events, 0.0)
    holds = [event for event in events if event["kind"] == "hold"]
    check(len(holds) == 1, "a steady tone becomes one hold")
    check(holds[0]["end_frame_exclusive"] - holds[0]["start_frame"] >= 30, "the hold covers the sustained note")
    check(vocal_pilot.coverage_errors(events, len(frames)) == [], "events cover every frame without one-frame holds")
    keys = vocal_pilot.hold_keys(events)
    check(all(keys[index][0] < keys[index + 1][0] for index in range(len(keys) - 1)), "hold keys are strictly increasing")
    check(all(keys[index][1] != keys[index + 1][1] for index in range(len(keys) - 1)), "adjacent identical indices coalesce into one key")
    check(all(isinstance(item[1], int) and 0 <= item[1] <= 6 for item in keys), "keys are legal whole indices")
    check(all(event["text"] is None and event["phoneme"] is None for event in events), "text and phoneme stay null")
    check(all(event["status"] == refine_phrasing.STATUS for event in events), "status is the phrase-aware acoustic candidate")


def test_editable_csv_changes_keys():
    frames = [frame_row(0.0, 0.0, 0.0) for _ in range(4)]
    frames += [frame_row(0.3, 0.5, 0.7) for _ in range(12)]
    phrase = np.array([False] * 4 + [True] * 12)
    assignment = refine_phrasing.assign_mouths(frames, MAPPING, phrase, 0.05)
    events = vocal_pilot.stamp_events(refine_phrasing.events_from_assignment(frames, assignment, MAPPING), 0.0)
    original = vocal_pilot.hold_keys(events)
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "mouth_events.csv"
        vocal_pilot.write_csv(path, events, vocal_pilot.MOUTH_FIELDS)
        loaded = vocal_pilot.events_from_csv(path, MAPPING)
        check(vocal_pilot.hold_keys(loaded) == original, "the editable csv round-trips to the same keys")
        rows = list(csv.DictReader(path.open()))
        edited = False
        for row in rows:
            if row["kind"] == "hold":
                row["mouth_index"] = str(MAPPING["rounded_index"])
                edited = True
        check(edited, "the fixture has a hold row to edit")
        with path.open("w", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=vocal_pilot.MOUTH_FIELDS)
            writer.writeheader()
            writer.writerows(rows)
        changed = vocal_pilot.events_from_csv(path, MAPPING)
        check(any(item[1] == MAPPING["rounded_index"] for item in vocal_pilot.hold_keys(changed)), "an edited csv regenerates the new index")
        check(vocal_pilot.hold_keys(changed) != original, "the edited key list differs from the original")


def test_phrase_gaps_on_synthetic_audio():
    sample_rate = 44100
    duration = 4.0
    mono = np.zeros(int(duration * sample_rate), dtype=np.float64)
    # Two tones separated by a long instrumental gap, then a short articulation gap.
    spans = [(0.30, 0.70), (2.20, 2.60), (2.75, 3.15)]
    for start, end in spans:
        left = int(round(start * sample_rate))
        right = int(round(end * sample_rate))
        mono[left:right] += tone(sample_rate, start, end, 220.0, 0.4)
    stereo = np.column_stack([mono, mono]).astype(np.float32)
    events, diagnostics, _analysis, phrase = refine_phrasing.refine_from_stereo(stereo, sample_rate, MAPPING, 0.0)
    total = int(round(duration * refine_phrasing.FPS))
    check(vocal_pilot.coverage_errors(events, total) == [], "synthetic phrases cover every frame")
    check(diagnostics["one_frame_events"] == 0, "synthetic phrases have no one-frame events")
    check(diagnostics["downturn_frames"] == 0, "synthetic audio does not select the downturn")

    def at(second):
        frame = int(second * refine_phrasing.FPS)
        for event in events:
            if event["start_frame"] <= frame < event["end_frame_exclusive"]:
                return event
        return None

    early = at(0.10)
    first = at(0.50)
    gap = at(1.40)
    second = at(2.40)
    between = at(2.68)
    third = at(2.95)
    check(early is not None and early["kind"] == "rest" and early["mouth_index"] == MAPPING["rest_index"], "the opening silence is rest")
    check(first is not None and first["mouth_index"] != MAPPING["rest_index"], "the first tone opens a vowel")
    check(gap is not None and gap["kind"] == "rest", "a 1.5 second gap stays instrumental rest")
    check(second is not None and second["mouth_index"] != MAPPING["rest_index"], "the second tone is a vowel, not suppressed")
    check(between is not None and between["kind"] in ("closure", "articulation", "hold", "attack"), "a 150 ms gap is not an instrumental rest")
    check(between is not None and between["kind"] != "rest", "the short gap keeps a phrase-local label")
    check(third is not None and third["mouth_index"] != MAPPING["rest_index"], "the third tone is still a vowel")
    check(diagnostics["phrase_frames"] > 0 and len(diagnostics["phrase_spans"]) >= 2, "the separate detector found more than one phrase")
    # The long gap must not be inside a phrase span.
    long_gap_frame = int(1.40 * refine_phrasing.FPS)
    inside = any(span["start_frame"] <= long_gap_frame < span["end_frame_exclusive"] for span in diagnostics["phrase_spans"])
    check(not inside, "the long instrumental gap is outside every phrase span")


def test_cue_table_labels_kept_and_changed():
    baseline = [
        {"id": "mouth_001", "kind": "rest", "mouth_index": 0, "start_frame": 0, "end_frame_exclusive": 4},
        {"id": "mouth_002", "kind": "hold", "mouth_index": 5, "start_frame": 4, "end_frame_exclusive": 10},
    ]
    current = [
        {"kind": "rest", "mouth_index": 0, "start_frame": 0, "end_frame_exclusive": 4, "evidence": "long_unvoiced_gap"},
        {"kind": "hold", "mouth_index": 2, "start_frame": 4, "end_frame_exclusive": 10, "evidence": "sustained_class_dwell"},
    ]
    rows = refine_phrasing.compare_cues(baseline, current)
    check(rows[0]["decision"] == "kept" and "Kept index 0" in rows[0]["justification"], "an unchanged cue is kept with a justification")
    check(rows[1]["decision"] == "changed" and "Changed index 5 to 2" in rows[1]["justification"], "a replaced cue records the indices and the evidence")


def main():
    test_hysteresis_holds_and_releases()
    test_one_frame_dip_does_not_close()
    test_deep_gap_closes_and_short_gap_does_not_rest()
    test_short_flicker_is_absorbed_and_attack_can_stay()
    test_near_boundary_short_note_keeps_the_neighbor()
    test_anticipation_is_at_most_two_frames()
    test_quiet_tail_does_not_replace_the_loud_vowel()
    test_preroll_and_closure_survive_anticipation()
    test_long_hold_and_key_conversion()
    test_editable_csv_changes_keys()
    test_phrase_gaps_on_synthetic_audio()
    test_cue_table_labels_kept_and_changed()
    print("PASSED %d FAILED %d" % (PASSED, FAILED))
    if FAILED:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
