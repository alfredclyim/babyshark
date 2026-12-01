"""Phrase-aware mouth timing for the singing pilot.

The isolated voice stem supplies the envelope. It does not supply lyrics.
Text and phoneme stay null. This is a phrase-aware acoustic candidate.

The phrase mask is a separate detector from the BS02-B1 voiced flag. Both
read the same vocal-band envelope, but the thresholds, minimum voice length,
and hole fill are different. B1's voiced boolean is not an input to the
mouth decision.

Mouth indices come only from the mapping produced by the rendered contact
sheet. Nothing here uploads audio.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import vocal_pilot


FPS = vocal_pilot.FPS
PILOT_START = vocal_pilot.PILOT_START
PILOT_END = vocal_pilot.PILOT_END
PILOT_FRAMES = vocal_pilot.PILOT_FRAMES
STATUS = "phrase_aware_acoustic_candidate"

# Separate from B1 (B1 uses p20*8 / p95*0.16, low = 0.42*high,
# 70 ms minimum voice, 50 ms hole fill).
PHRASE_FLOOR_PERCENTILE = 15
PHRASE_LOUD_PERCENTILE = 90
PHRASE_FLOOR_SCALE = 6.0
PHRASE_LOUD_SCALE = 0.12
PHRASE_LOW_RATIO = 0.25
PHRASE_MIN_VOICE_SECONDS = 0.09
PHRASE_HOLE_SECONDS = 0.18
# Closure offset is a multiple of this detector's own low threshold.
CLOSURE_LEVEL_RATIO = 2.2
CLOSURE_MIN_FRAMES = 3
ARTICULATION_FRAMES = 2
MIN_CLASS_FRAMES = 5
NEAR_BOUNDARY_FRAMES = 8
BOUNDARY_MARGIN = 0.04
SHORT_SYLLABLE_FRAMES = 6
ANTICIPATION_MAX = 2
TAIL_MAX_FRAMES = 2
DETECTOR_NOTE = (
    "Phrase mask uses its own hysteresis on the vocal-band envelope: "
    "high = max(p15*6, p90*0.12), low = 0.25*high, drop voiced blips "
    "shorter than 90 ms, fill holes shorter than 180 ms. "
    "The BS02-B1 voiced flag is not read. Closure level is 2.2 times "
    "this detector's low threshold."
)


def _median_filter(values, width):
    values = np.asarray(values, dtype=np.float64)
    if len(values) == 0 or width <= 1:
        return values.copy()
    radius = int(width) // 2
    out = np.empty(len(values), dtype=np.float64)
    for index in range(len(values)):
        left = max(0, index - radius)
        right = min(len(values), index + radius + 1)
        out[index] = float(np.median(values[left:right]))
    return out


def phrase_mask_from_envelope(envelope, hop_seconds, high=None, low=None):
    """Return a boolean phrase mask and the thresholds that produced it.

    `hop_seconds` is the envelope step. Leading and trailing silence stay
    outside the phrase. A dip that remains above `low` never leaves the
    phrase. A dip below `low` that is shorter than the hole fill is put
    back. A longer dip is a real gap between phrases.
    """
    envelope = np.asarray(envelope, dtype=np.float64)
    if high is None or low is None:
        floor = float(np.percentile(envelope, PHRASE_FLOOR_PERCENTILE)) if envelope.size else 0.0
        loud = float(np.percentile(envelope, PHRASE_LOUD_PERCENTILE)) if envelope.size else 0.0
        high = max(floor * PHRASE_FLOOR_SCALE, loud * PHRASE_LOUD_SCALE, 1e-4)
        low = high * PHRASE_LOW_RATIO
    high = float(high)
    low = float(low)
    mask = vocal_pilot._hysteresis_mask(envelope, high, low)
    hop_seconds = max(float(hop_seconds), 1e-6)
    min_voice = max(1, int(round(PHRASE_MIN_VOICE_SECONDS / hop_seconds)))
    min_hole = max(1, int(round(PHRASE_HOLE_SECONDS / hop_seconds)))
    for start, end in vocal_pilot._runs(mask):
        if end - start < min_voice:
            mask[start:end] = False
    for start, end in vocal_pilot._runs(~mask):
        if end - start < min_hole and start > 0 and end < len(mask):
            mask[start:end] = True
    return mask, high, low


def _frame_samples(times, values, count, pilot_start):
    centers = pilot_start + (np.arange(count) + 0.5) / float(FPS)
    # `times` in an analysis are clip-relative. Callers pass clip times.
    if len(times) == 0:
        return np.zeros(count)
    return np.interp(centers - pilot_start, times, values, left=float(values[0]), right=float(values[-1]))


def _previous_vowel(indices, kinds, start):
    """Nearest vowel index within the local group, not across a long rest."""
    index = start - 1
    seen = 0
    while index >= 0 and seen < 15:
        if kinds[index] == "rest":
            return None
        if kinds[index] in ("hold", "attack", "phrase_tail") and indices[index] is not None:
            return int(indices[index])
        index -= 1
        seen += 1
    return None


def _boundary_margin(openness):
    return min(abs(float(openness) - 0.34), abs(float(openness) - 0.58), abs(float(openness) - 0.80))


def _choose(openness, brightness, mapping, previous):
    index, name = vocal_pilot.vowel_choice(float(openness), float(brightness), mapping)
    if previous is not None and index != previous and _boundary_margin(openness) < BOUNDARY_MARGIN:
        return int(previous), "boundary_hold"
    return int(index), name


def _class_runs(indices, names):
    runs = []
    start = 0
    while start < len(indices):
        end = start + 1
        while end < len(indices) and indices[end] == indices[start]:
            end += 1
        runs.append({
            "length": end - start,
            "index": int(indices[start]),
            "name": names[start],
            "kind": "hold",
            "openness": None,
        })
        start = end
    return runs


def _absorb_into(target, source):
    total = int(target["length"]) + int(source["length"])
    if total <= 0:
        return
    left = float(target.get("energy") or 0.0) * int(target["length"])
    right = float(source.get("energy") or 0.0) * int(source["length"])
    target["energy"] = (left + right) / float(total)
    target["length"] = total


def _coalesce_runs(runs):
    merged = []
    for run in runs:
        if merged and merged[-1]["index"] == run["index"] and merged[-1]["kind"] == run["kind"]:
            _absorb_into(merged[-1], run)
            continue
        merged.append(dict(run))
    return merged


def _needed_frames(run):
    openness = run.get("openness")
    if openness is not None and _boundary_margin(openness) < BOUNDARY_MARGIN:
        return NEAR_BOUNDARY_FRAMES
    return MIN_CLASS_FRAMES


def _merge_short_runs(runs):
    """Absorb classes that do not last long enough to be a real vowel change.

    A short narrow run at the start of an open or wide vowel is an attack
    and is kept. A class that only barely crosses a boundary must last
    longer than a clearly separated class.
    """
    guard = 0
    while guard < 12:
        guard += 1
        runs = _coalesce_runs(runs)
        victim = None
        for position, run in enumerate(runs):
            if run["kind"] == "attack":
                continue
            if run["length"] < _needed_frames(run) and len(runs) > 1:
                victim = position
                break
        if victim is None:
            break
        if victim == 0:
            _absorb_into(runs[1], runs[0])
            del runs[0]
            continue
        if victim == len(runs) - 1:
            _absorb_into(runs[victim - 1], runs[victim])
            del runs[victim]
            continue
        if runs[victim + 1]["length"] > runs[victim - 1]["length"]:
            _absorb_into(runs[victim + 1], runs[victim])
        else:
            _absorb_into(runs[victim - 1], runs[victim])
        del runs[victim]
    return _coalesce_runs(runs)


def _shape_chunk(openness, brightness, flux, rms, mapping, previous):
    length = len(openness)
    if length <= 0:
        return []
    if length <= SHORT_SYLLABLE_FRAMES:
        loud = np.asarray(openness)
        level = np.median(loud)
        # The louder half of a short note is the vowel, not the edge.
        core = loud >= level
        if int(core.sum()) == 0:
            core = np.ones(length, dtype=bool)
        index, name = _choose(float(np.median(openness[core])), float(np.median(brightness[core])), mapping, previous)
        return [{"length": length, "index": index, "name": name, "kind": "hold"}]
    smooth_open = _median_filter(openness, 5)
    smooth_bright = _median_filter(brightness, 5)
    raw_index = []
    raw_name = []
    for index in range(length):
        chosen, name = vocal_pilot.vowel_choice(float(smooth_open[index]), float(smooth_bright[index]), mapping)
        raw_index.append(int(chosen))
        raw_name.append(name)
    runs = _class_runs(raw_index, raw_name)
    large = {int(mapping["open_index"]), int(mapping["wide_index"])}
    narrow = int(mapping["narrow_index"])
    cursor = 0
    level = np.asarray(rms, dtype=np.float64) if len(rms) else np.zeros(length)
    for run in runs:
        run["openness"] = float(np.median(smooth_open[cursor:cursor + run["length"]]))
        run["energy"] = float(np.mean(level[cursor:cursor + run["length"]]))
        cursor += run["length"]
    if len(runs) >= 2 and runs[0]["index"] == narrow and 2 <= runs[0]["length"] <= 4 and runs[1]["index"] in large:
        peak_flux = float(np.max(flux[:runs[0]["length"]])) if len(flux) else 0.0
        body_flux = float(np.median(flux)) if len(flux) else 0.0
        if peak_flux >= body_flux:
            runs[0]["kind"] = "attack"
            runs[0]["name"] = "narrow"
    runs = _merge_short_runs(runs)
    runs = _stabilize_long_chunk(runs)
    if previous is not None and runs:
        first_open = float(np.median(smooth_open[:max(1, runs[0]["length"])]))
        if runs[0]["length"] < NEAR_BOUNDARY_FRAMES and _boundary_margin(first_open) < BOUNDARY_MARGIN:
            if runs[0]["index"] != previous and runs[0]["kind"] != "attack":
                runs[0]["index"] = int(previous)
                runs[0]["name"] = "boundary_hold"
                runs = _coalesce_runs(runs)
    return runs


def _stabilize_long_chunk(runs):
    """Inside one continuous note, follow the loud sustained class.

    A quieter stretch with a different brightness does not replace the vowel
    the note is actually singing. A later crest that is louder and lasts
    several frames can still change the shape.
    """
    if len(runs) <= 1:
        return runs
    total = sum(run["length"] for run in runs)
    if total < 12:
        return runs

    def score(run):
        return float(run.get("energy") or 0.0) * int(run["length"])

    dominant = max(runs, key=score)
    dominant_energy = max(float(dominant.get("energy") or 0.0), 1e-8)
    kept = []
    for run in runs:
        if run["kind"] == "attack" or run["index"] == dominant["index"]:
            kept.append(run)
            continue
        energy = float(run.get("energy") or 0.0)
        delta = abs(float(run.get("openness") or 0.0) - float(dominant.get("openness") or 0.0))
        louder_crest = energy >= dominant_energy * 1.25 and run["length"] >= 6 and delta >= 0.12
        if louder_crest:
            kept.append(run)
            continue
        absorbed = dict(run)
        absorbed["index"] = dominant["index"]
        absorbed["name"] = dominant["name"]
        absorbed["kind"] = "hold"
        kept.append(absorbed)
    return _coalesce_runs(kept)


def _drop_weak_preroll(indices, kinds, evidence, rms, phrase, rest_index):
    """Drop a quiet blip at the start of a phrase before the real onset.

    The phrase mask can turn on a few frames early. A short chunk that is
    much quieter than the next note is not a syllable. Anticipation, applied
    later, may still open the mouth by one or two frames.
    """
    total = len(indices)
    frame = 0
    while frame < total:
        if not phrase[frame]:
            frame += 1
            continue
        end = frame + 1
        while end < total and phrase[end]:
            end += 1
        cursor = frame
        while cursor < end and kinds[cursor] not in ("hold", "attack"):
            cursor += 1
        if cursor >= end:
            frame = end
            continue
        vowel_end = cursor + 1
        while vowel_end < end and kinds[vowel_end] in ("hold", "attack") and indices[vowel_end] == indices[cursor]:
            vowel_end += 1
        nxt = vowel_end
        while nxt < end and kinds[nxt] not in ("hold", "attack"):
            nxt += 1
        # Adjacent shapes are one note. A preroll has a dip before the real note.
        if nxt <= vowel_end or nxt >= end:
            frame = end
            continue
        first_len = vowel_end - cursor
        first_peak = float(np.max(rms[cursor:vowel_end]))
        next_end = min(end, nxt + 12)
        next_peak = float(np.max(rms[nxt:next_end])) if next_end > nxt else 0.0
        if first_len <= 4 and next_peak > 0 and first_peak < 0.55 * next_peak:
            for index in range(frame, nxt):
                indices[index] = int(rest_index)
                kinds[index] = "rest"
                evidence[index] = "weak_onset_preroll"
        frame = end


def _apply_anticipation(indices, kinds, evidence, rms):
    """Open the mouth 1 or 2 frames before a sharp onset. Audio is not moved."""
    count = 0
    frame = 0
    total = len(indices)
    while frame < total:
        if kinds[frame] not in ("hold", "attack"):
            frame += 1
            continue
        start = frame
        while frame < total and kinds[frame] == kinds[start] and indices[frame] == indices[start]:
            frame += 1
        if start == 0 or kinds[start - 1] not in ("rest", "closure"):
            continue
        gap_end = start
        gap_start = start - 1
        while gap_start > 0 and kinds[gap_start - 1] == kinds[start - 1]:
            gap_start -= 1
        gap_length = gap_end - gap_start
        previous_rms = float(rms[start - 1])
        attack_rms = float(rms[start])
        ratio = attack_rms / max(previous_rms, 1e-8)
        shift = 0
        if ratio >= 3.0 and gap_length >= 3 and attack_rms > 0:
            shift = 1
        # Two frames of anticipation only out of a real rest. Taking two
        # frames out of every in-phrase closure would erase the closure.
        if kinds[start - 1] == "rest" and ratio >= 8.0 and gap_length >= 4 and attack_rms > 0:
            shift = 2
        shift = min(shift, ANTICIPATION_MAX)
        if kinds[start - 1] == "closure":
            shift = min(shift, 1, max(0, gap_length - 2))
        if gap_length - shift == 1:
            shift = max(0, shift - 1)
        for offset in range(shift):
            target = start - 1 - offset
            indices[target] = indices[start]
            kinds[target] = kinds[start]
            evidence[target] = evidence[start] + "+anticipation_%df" % shift
            count += 1
    return count


def _apply_tail(indices, kinds, evidence, rms, phrase, closure_level):
    """Hold the last vowel across a short decaying tail, then rest."""
    count = 0
    total = len(indices)
    frame = 0
    while frame < total:
        if not phrase[frame]:
            frame += 1
            continue
        end = frame + 1
        while end < total and phrase[end]:
            end += 1
        if kinds[end - 1] in ("hold", "attack") and indices[end - 1] not in (None,):
            vowel = indices[end - 1]
            vowel_kind_evidence = evidence[end - 1]
            for extra in range(TAIL_MAX_FRAMES):
                target = end + extra
                if target >= total or phrase[target]:
                    break
                if float(rms[target]) < closure_level * 0.45:
                    break
                indices[target] = vowel
                kinds[target] = "phrase_tail"
                evidence[target] = "reverberant_tail"
                if "anticipation" in vowel_kind_evidence:
                    evidence[target] += "+" + vowel_kind_evidence.split("+")[-1]
                count += 1
        frame = end
    return count


def assign_mouths(frames, mapping, phrase, closure_level):
    """Assign one legal mouth index per frame.

    `phrase` is the separate phrase mask. Frames outside it stay at rest.
    Inside a phrase, a deep dip of at least three frames is a closure on
    the closed index. A two-frame dip narrows the mouth and does not use
    the rest pose. One-frame dips stay with the vowel.
    """
    total = len(frames)
    phrase = np.asarray(phrase, dtype=bool)
    if len(phrase) != total:
        raise ValueError("phrase mask length does not match frames")
    indices = [None] * total
    kinds = ["rest"] * total
    evidence = ["long_unvoiced_gap"] * total
    rms = np.array([float(frame["rms"]) for frame in frames], dtype=np.float64)
    for index in range(total):
        if phrase[index]:
            kinds[index] = "hold"
            evidence[index] = "in_phrase"
    dip = phrase & (rms < float(closure_level))
    for start, end in vocal_pilot._runs(dip):
        length = end - start
        if length >= CLOSURE_MIN_FRAMES:
            for index in range(start, end):
                indices[index] = int(mapping["closed_index"])
                kinds[index] = "closure"
                evidence[index] = "deep_energy_dip"
        elif length == ARTICULATION_FRAMES:
            for index in range(start, end):
                indices[index] = int(mapping["narrow_index"])
                kinds[index] = "articulation"
                evidence[index] = "two_frame_dip_not_full_closure"
        # A one-frame dip is left as part of the vowel.
    chunks = []
    frame = 0
    while frame < total:
        if kinds[frame] != "hold":
            frame += 1
            continue
        end = frame + 1
        while end < total and kinds[end] == "hold":
            end += 1
        chunks.append((frame, end))
        frame = end
    for start, end in chunks:
        window = frames[start:end]
        openness = np.array([float(item["openness"]) for item in window])
        brightness = np.array([float(item["brightness"]) for item in window])
        flux = np.array([float(item.get("flux") or 0.0) for item in window])
        level = np.array([float(item["rms"]) for item in window])
        previous = _previous_vowel(indices, kinds, start)
        shaped = _shape_chunk(openness, brightness, flux, level, mapping, previous)
        cursor = start
        for run in shaped:
            run_end = cursor + int(run["length"])
            reason = {
                "hold": "sustained_class_dwell" if run["length"] >= MIN_CLASS_FRAMES else "short_syllable_core",
                "attack": "narrow_approach_before_open_vowel",
            }.get(run["kind"], "sustained_class_dwell")
            if run["name"] == "boundary_hold":
                reason = "near_boundary_held_with_neighbor"
            for index in range(cursor, run_end):
                indices[index] = int(run["index"])
                kinds[index] = run["kind"]
                evidence[index] = reason
            cursor = run_end
    _drop_weak_preroll(indices, kinds, evidence, rms, phrase, int(mapping["rest_index"]))
    anticipation = _apply_anticipation(indices, kinds, evidence, rms)
    tails = _apply_tail(indices, kinds, evidence, rms, phrase, closure_level)
    rest_index = int(mapping["rest_index"])
    for index in range(total):
        if indices[index] is None:
            indices[index] = rest_index
            kinds[index] = "rest"
            evidence[index] = "long_unvoiced_gap"
        indices[index] = int(indices[index])
        if indices[index] < 0 or indices[index] > 6:
            raise ValueError("mouth index outside 0-6")
    return {
        "indices": indices,
        "kinds": kinds,
        "evidence": evidence,
        "anticipation_frames": int(anticipation),
        "tail_frames": int(tails),
    }


def _confidence(kind, length):
    if kind == "rest":
        return 0.82
    if kind == "closure":
        return 0.66
    if kind == "articulation":
        return 0.47
    if kind == "attack":
        return 0.52
    if kind == "phrase_tail":
        return 0.44
    if length >= 8:
        return 0.6
    return 0.5


def events_from_assignment(frames, assignment, mapping):
    indices = assignment["indices"]
    kinds = assignment["kinds"]
    evidence = assignment["evidence"]
    total = len(frames)
    events = []
    frame = 0
    while frame < total:
        end = frame + 1
        while end < total and indices[end] == indices[frame] and kinds[end] == kinds[frame]:
            end += 1
        window = frames[frame:end]
        reasons = []
        for item in evidence[frame:end]:
            if any(item == earlier or item in earlier for earlier in reasons):
                continue
            reasons = [earlier for earlier in reasons if earlier not in item]
            reasons.append(item)
        events.append({
            "kind": kinds[frame],
            "viseme_class": _viseme_name(indices[frame], mapping, kinds[frame]),
            "mouth_index": int(indices[frame]),
            "start_frame": frame,
            "end_frame_exclusive": end,
            "confidence": _confidence(kinds[frame], end - frame),
            "evidence": "+".join(reasons),
            "openness": round(float(np.median([item["openness"] for item in window])), 4),
            "rms": round(float(np.median([item["rms"] for item in window])), 6),
            "flux": round(float(np.max([item.get("flux") or 0.0 for item in window])), 6),
            "side_to_mid": round(float(np.median([item.get("side_to_mid") or 0.0 for item in window])), 4),
            "text": None,
            "phoneme": None,
            "status": STATUS,
        })
        frame = end
    events = vocal_pilot._absorb_one_frame(events, total)
    return events


def _viseme_name(index, mapping, kind):
    if kind == "rest":
        return "rest"
    if kind == "closure":
        return "closed"
    if kind in ("articulation", "attack", "phrase_tail") and index == int(mapping["narrow_index"]):
        return "narrow"
    pairs = (
        ("wide_index", "wide_open"),
        ("open_index", "open"),
        ("smile_index", "smile"),
        ("rounded_index", "rounded"),
        ("narrow_index", "narrow"),
        ("closed_index", "closed"),
        ("rest_index", "rest"),
    )
    for key, name in pairs:
        if index == int(mapping[key]):
            return name
    return "mouth_%d" % index


def refine_from_frames(frames, envelope, hop_seconds, mapping, high=None, low=None):
    """Refine from frame rows plus the hop envelope those frames came from."""
    mask, high, low = phrase_mask_from_envelope(envelope, hop_seconds, high=high, low=low)
    times = np.arange(len(envelope)) * float(hop_seconds)
    phrase = _frame_samples(times, mask.astype(np.float64), len(frames), 0.0) >= 0.5
    closure_level = float(low) * CLOSURE_LEVEL_RATIO
    assignment = assign_mouths(frames, mapping, phrase, closure_level)
    events = events_from_assignment(frames, assignment, mapping)
    diagnostics = _diagnostics(frames, phrase, assignment, events, high, low, closure_level)
    return events, diagnostics


def refine_from_analysis(analysis, mapping, total_frames=None):
    frames = list(analysis["frames"])
    if total_frames is not None and len(frames) != total_frames:
        raise ValueError("analysis frames %d != %d" % (len(frames), total_frames))
    hop_seconds = float(analysis["hop"]) / float(analysis["sample_rate"])
    mask, high, low = phrase_mask_from_envelope(analysis["vocal"], hop_seconds)
    centers = (np.arange(len(frames)) + 0.5) / float(FPS)
    phrase_value = np.interp(centers, analysis["times"], mask.astype(np.float64), left=0.0, right=0.0)
    phrase = phrase_value >= 0.5
    closure_level = float(low) * CLOSURE_LEVEL_RATIO
    assignment = assign_mouths(frames, mapping, phrase, closure_level)
    events = events_from_assignment(frames, assignment, mapping)
    events = vocal_pilot.stamp_events(events, float(analysis.get("pilot_start") or 0.0))
    diagnostics = _diagnostics(frames, phrase, assignment, events, high, low, closure_level)
    diagnostics["b1_voiced_frames"] = int(sum(1 for frame in frames if frame.get("voiced")))
    return events, diagnostics, phrase


def refine_from_stereo(stereo, sample_rate, mapping, pilot_start=0.0, total_frames=None):
    analysis = vocal_pilot.analyze_excerpt(stereo, sample_rate, pilot_start)
    if total_frames is not None and len(analysis["frames"]) != total_frames:
        raise ValueError("excerpt produced %d frames, expected %d" % (len(analysis["frames"]), total_frames))
    events, diagnostics, phrase = refine_from_analysis(analysis, mapping, total_frames)
    return events, diagnostics, analysis, phrase


def _diagnostics(frames, phrase, assignment, events, high, low, closure_level):
    indices = assignment["indices"]
    counts = {str(index): 0 for index in range(7)}
    for index in indices:
        counts[str(index)] += 1
    spans = []
    for start, end in vocal_pilot._runs(np.asarray(phrase, dtype=bool)):
        spans.append({"start_frame": int(start), "end_frame_exclusive": int(end)})
    short = []
    long_holds = []
    for event in events:
        length = int(event["end_frame_exclusive"]) - int(event["start_frame"])
        if event["kind"] != "rest" and 2 <= length <= 4:
            short.append(event["start_frame"])
        if event["kind"] == "hold" and length >= 20:
            long_holds.append({
                "start_frame": event["start_frame"],
                "end_frame_exclusive": event["end_frame_exclusive"],
                "mouth_index": event["mouth_index"],
                "evidence": event["evidence"],
            })
    return {
        "detector": "separate_phrase_hysteresis",
        "detector_note": DETECTOR_NOTE,
        "thresholds": {
            "high": high,
            "low": low,
            "closure_level": closure_level,
        },
        "phrase_frames": int(np.asarray(phrase).sum()),
        "phrase_spans": spans,
        "closure_frames": int(sum(1 for kind in assignment["kinds"] if kind == "closure")),
        "articulation_frames": int(sum(1 for kind in assignment["kinds"] if kind == "articulation")),
        "anticipation_frames": assignment["anticipation_frames"],
        "tail_frames": assignment["tail_frames"],
        "index_frames": counts,
        "short_nonrest_events": len(short),
        "long_holds": long_holds,
        "events": len(events),
        "mouth_changes": max(0, len(vocal_pilot.hold_keys(events)) - 1),
        "one_frame_events": sum(1 for event in events if event["end_frame_exclusive"] - event["start_frame"] == 1),
        "downturn_frames": counts.get("4", 0),
    }


def compare_cues(baseline_events, events):
    """One row per baseline cue. Decision is kept, changed, or split."""
    rows = []
    for baseline in baseline_events:
        start = int(baseline["start_frame"])
        end = int(baseline["end_frame_exclusive"])
        counts = {}
        kinds = []
        evidences = []
        changed = 0
        for event in events:
            overlap_start = max(start, int(event["start_frame"]))
            overlap_end = min(end, int(event["end_frame_exclusive"]))
            if overlap_end <= overlap_start:
                continue
            span = overlap_end - overlap_start
            index = int(event["mouth_index"])
            counts[index] = counts.get(index, 0) + span
            if event["kind"] not in kinds:
                kinds.append(event["kind"])
            if event["evidence"] not in evidences:
                evidences.append(event["evidence"])
            if index != int(baseline["mouth_index"]):
                changed += span
        total = max(1, end - start)
        if not counts:
            decision = "changed"
            dominant = None
            justification = "No B2 cue overlaps this B1 cue."
        else:
            dominant = max(counts, key=lambda key: (counts[key], -key))
            share = counts[dominant] / float(total)
            if share < 0.8:
                decision = "split"
            elif dominant == int(baseline["mouth_index"]):
                decision = "kept"
            else:
                decision = "changed"
            evidence = "; ".join(evidences)
            if decision == "kept":
                justification = (
                    "Kept index %d on %d of %d frames. The overlapping B2 evidence is %s."
                    % (dominant, counts[dominant], total, evidence)
                )
            elif decision == "changed":
                justification = (
                    "Changed index %d to %d on %d of %d frames. Evidence: %s."
                    % (int(baseline["mouth_index"]), dominant, changed, total, evidence)
                )
            else:
                parts = ", ".join("%d:%d" % (index, counts[index]) for index in sorted(counts))
                justification = (
                    "Split this cue across mouth indices %s. Evidence: %s."
                    % (parts, evidence)
                )
        rows.append({
            "b1_id": baseline.get("id") or "",
            "b1_start_frame": start,
            "b1_end_frame_exclusive": end,
            "b1_mouth_index": int(baseline["mouth_index"]),
            "b1_kind": baseline.get("kind") or "",
            "b2_mouth_index": "" if dominant is None else int(dominant),
            "b2_kinds": "|".join(kinds),
            "decision": decision,
            "frames_changed": changed,
            "justification": justification,
        })
    return rows


CUE_FIELDS = (
    "b1_id", "b1_start_frame", "b1_end_frame_exclusive", "b1_mouth_index", "b1_kind",
    "b2_mouth_index", "b2_kinds", "decision", "frames_changed", "justification",
)


def activity_from_events(events):
    rows = []
    for event in events:
        rows.append({
            "id": event["id"],
            "kind": event["kind"],
            "absolute_start_seconds": event["absolute_start_seconds"],
            "absolute_end_seconds": event["absolute_end_seconds"],
            "clip_start_seconds": event["clip_start_seconds"],
            "clip_end_seconds": event["clip_end_seconds"],
            "start_frame": event["start_frame"],
            "end_frame_exclusive": event["end_frame_exclusive"],
            "mean_rms": event.get("rms", 0.0),
            "peak_rms": event.get("rms", 0.0),
            "onset_flux": event.get("flux", 0.0),
            "openness": event.get("openness", 0.0),
            "side_to_mid": event.get("side_to_mid", 0.0),
            "confidence": event["confidence"],
            "evidence": event["evidence"],
            "status": event["status"],
        })
    return rows


def write_outputs(directory, events, activity, analysis, mapping, diagnostics, cue_rows):
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    vocal_pilot.write_csv(directory / "mouth_events.csv", events, vocal_pilot.MOUTH_FIELDS)
    vocal_pilot.write_csv(directory / "vocal_activity.csv", activity, vocal_pilot.ACTIVITY_FIELDS)
    vocal_pilot.write_csv(directory / "cue_changes.csv", cue_rows, CUE_FIELDS)
    keys = vocal_pilot.hold_keys(events)
    kept = sum(1 for row in cue_rows if row["decision"] == "kept")
    changed = sum(1 for row in cue_rows if row["decision"] == "changed")
    split = sum(1 for row in cue_rows if row["decision"] == "split")
    document = {
        "schema": "bs02b2.mouth_events.v1",
        "status": STATUS,
        "phoneme_alignment": False,
        "confirmed_phonetic_cues": 0,
        "text": None,
        "note": "Phrase-aware acoustic candidate. No lyric text and no confirmed phonemes.",
        "pilot": {
            "absolute_start_seconds": PILOT_START,
            "absolute_end_seconds": PILOT_END,
            "frames": len(analysis["frames"]),
            "fps": FPS,
        },
        "detector": diagnostics,
        "cue_decisions": {"kept": kept, "changed": changed, "split": split, "baseline_cues": len(cue_rows)},
        "mouth_changes": max(0, len(keys) - 1),
        "hold_key_count": len(keys),
        "events": events,
        "keys": keys,
        "mapping_indices": {key: mapping[key] for key in mapping if str(key).endswith("_index")},
        "limitations": list(vocal_pilot.UNSUPPORTED_SHAPES),
    }
    with (directory / "mouth_events.json").open("w", encoding="utf-8") as handle:
        json.dump(document, handle, indent=2)
        handle.write("\n")
    with (directory / "frame_features.csv").open("w", encoding="utf-8", newline="") as handle:
        import csv
        writer = csv.DictWriter(handle, fieldnames=[
            "frame", "clip_seconds", "absolute_seconds", "rms", "openness",
            "brightness", "flux", "side_to_mid", "voiced",
        ])
        writer.writeheader()
        writer.writerows(analysis["frames"])
    return document


def run_refine(args):
    master, voices, stems = vocal_pilot.find_audio(args.master, args.voices, args.audio_dir)
    vocal_pilot.verify_hash(master, vocal_pilot.MASTER_SHA256, "master")
    vocal_pilot.verify_hash(voices, vocal_pilot.VOICES_SHA256, "voices")
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    master_pcm = vocal_pilot.decode_pcm(master)
    voice_pcm = vocal_pilot.decode_pcm(voices)
    if master_pcm.shape[0] != voice_pcm.shape[0]:
        raise SystemExit("decoded length mismatch")
    excerpt = vocal_pilot.excerpt_stereo(master_pcm, PILOT_START, PILOT_END)
    voice_excerpt = vocal_pilot.excerpt_stereo(voice_pcm, PILOT_START, PILOT_END)
    expected = PILOT_FRAMES * (vocal_pilot.SR // FPS)
    if excerpt.shape[0] != expected or voice_excerpt.shape[0] != expected:
        raise SystemExit("excerpt length mismatch")
    vocal_pilot.write_wav(out / "audio" / "master_excerpt.wav", excerpt)
    # The accepted B1 project still points at this path. Restore the excerpt
    # so that project opens. The bytes are the same master excerpt.
    legacy = Path("output/BS02-B1.staging/audio")
    legacy.mkdir(parents=True, exist_ok=True)
    vocal_pilot.write_wav(legacy / "master_excerpt.wav", excerpt)
    mapping = vocal_pilot.load_mapping(args.mapping)
    events, diagnostics, analysis, _phrase = refine_from_stereo(
        voice_excerpt, vocal_pilot.SR, mapping, PILOT_START, PILOT_FRAMES,
    )
    errors = vocal_pilot.coverage_errors(events, PILOT_FRAMES)
    if errors:
        raise SystemExit("coverage failed: " + "; ".join(errors))
    baseline_events = []
    if args.baseline:
        baseline = json.loads(Path(args.baseline).read_text())
        baseline_events = baseline["events"] if isinstance(baseline, dict) else baseline
    cue_rows = compare_cues(baseline_events, events)
    activity = activity_from_events(events)
    document = write_outputs(out, events, activity, analysis, mapping, diagnostics, cue_rows)
    stem_pcm = []
    for path in stems:
        if path is None:
            continue
        stem_pcm.append(vocal_pilot.decode_pcm(path))
    alignment = vocal_pilot.alignment_report(master_pcm, stem_pcm) if len(stem_pcm) == 7 else {"skipped": True}
    voice_lag = vocal_pilot.lag_samples(excerpt[:, 0], voice_excerpt[:, 0], int(0.05 * vocal_pilot.SR))
    decisions = document["cue_decisions"]
    meta = {
        "master": {
            "path": str(master),
            "sha256": vocal_pilot.MASTER_SHA256,
            "samples": int(master_pcm.shape[0]),
            "decoded_seconds": round(master_pcm.shape[0] / float(vocal_pilot.SR), 6),
            "container_seconds": round(vocal_pilot.probe_duration(master), 6),
        },
        "voices": {
            "path": str(voices),
            "sha256": vocal_pilot.VOICES_SHA256,
            "samples": int(voice_pcm.shape[0]),
            "container_seconds": round(vocal_pilot.probe_duration(voices), 6),
        },
        "alignment": alignment,
        "voice_vs_master_lag_samples": int(voice_lag),
        "voice_vs_master_lag_ms": round(voice_lag / float(vocal_pilot.SR) * 1000.0, 4),
        "excerpt_samples": int(excerpt.shape[0]),
        "mouth_changes": document["mouth_changes"],
        "events": len(events),
        "confirmed_phonetic_cues": 0,
        "lyrics": None,
        "status": STATUS,
        "detector_note": DETECTOR_NOTE,
        "cue_decisions": decisions,
        "index_frames": diagnostics["index_frames"],
        "anticipation_frames": diagnostics["anticipation_frames"],
        "phrase_spans": diagnostics["phrase_spans"],
        "short_nonrest_events": diagnostics["short_nonrest_events"],
        "long_holds": diagnostics["long_holds"],
        "b1_voiced_frames": diagnostics.get("b1_voiced_frames"),
    }
    with (out / "analysis_meta.json").open("w", encoding="utf-8") as handle:
        json.dump(meta, handle, indent=2)
        handle.write("\n")
    print("events %d mouth_changes %d kept %d changed %d split %d anticipation %d" % (
        len(events), document["mouth_changes"], decisions["kept"], decisions["changed"],
        decisions["split"], diagnostics["anticipation_frames"],
    ))
    return meta


def main():
    parser = argparse.ArgumentParser(description="BS02-B2 phrase-aware mouth timing")
    parser.add_argument("--master")
    parser.add_argument("--voices")
    parser.add_argument("--audio-dir")
    parser.add_argument("--mapping", required=True)
    parser.add_argument("--baseline")
    parser.add_argument("--out", required=True)
    args = parser.parse_args()
    run_refine(args)


if __name__ == "__main__":
    main()
