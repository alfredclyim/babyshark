"""BS02-A-R1 musical-structure and vocal-timing refinement.

The BS02-A beat timestamps stay as they are. Meter phase is resolved only
when separated windows agree. Vocal text is never marked confirmed from
acoustic energy or from automatic transcription. Nothing here uploads audio.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

import numpy as np
from scipy import signal

sys.path.insert(0, str(Path(__file__).resolve().parent))
import analyze
import contract


REFINED_SCHEMA = "bs02a.song_timing_refined.v1"
HOP_SECONDS = 0.02
FLUX_HOP = 256
SYLLABLE_REFRACTORY = 0.18
SYLLABLE_FLUX_THRESHOLD = 1.85
VOCAL_SCORE_THRESHOLD = 0.48
MIN_VOCAL_REGION = 1.2
MERGE_VOCAL_GAP = 1.0
# ASR gates. Singing often emits familiar words with a high no-speech score.
ASR_MAX_NO_SPEECH = 0.75
ASR_MIN_LOGPROB = -0.55
ASR_MIN_WORD_PROBABILITY = 0.45
ASR_MIN_WORD_SECONDS = 0.04
ASR_MAX_WORD_SECONDS = 1.50


def moving_mean(values, width):
    width = max(1, int(width))
    kernel = np.ones(width, dtype=np.float64) / float(width)
    return np.convolve(np.asarray(values, dtype=np.float64), kernel, mode="same")


def bandpass(samples, sample_rate, low_hz, high_hz):
    high_hz = min(high_hz, sample_rate / 2.0 - 50.0)
    low_hz = max(20.0, min(low_hz, high_hz - 20.0))
    sos = signal.butter(4, [low_hz, high_hz], btype="bandpass", fs=sample_rate, output="sos")
    return signal.sosfiltfilt(sos, np.asarray(samples, dtype=np.float64))


def hop_rms(samples, sample_rate, hop_seconds):
    hop = max(1, int(round(hop_seconds * sample_rate)))
    usable = len(samples) // hop
    if usable <= 0:
        return np.zeros(1, dtype=np.float64), hop / float(sample_rate)
    frames = np.asarray(samples[: usable * hop], dtype=np.float64).reshape(usable, hop)
    return np.sqrt(np.mean(frames * frames, axis=1) + 1e-20), hop / float(sample_rate)


def vocal_feature_curves(stereo, sample_rate):
    """Mid/side vocal-band energy and syllabic modulation. Not a lyric map."""
    stereo = np.asarray(stereo, dtype=np.float64)
    mid = stereo.mean(axis=1) if stereo.ndim == 2 else stereo
    side = (stereo[:, 0] - stereo[:, 1]) * 0.5 if stereo.ndim == 2 else np.zeros_like(mid)
    vocal_mid = bandpass(mid, sample_rate, 300.0, 3400.0)
    vocal_side = bandpass(side, sample_rate, 300.0, 3400.0)
    low_mid = bandpass(mid, sample_rate, 40.0, 160.0)
    high_mid = bandpass(mid, sample_rate, 5000.0, 10000.0)
    vocal_env, hop = hop_rms(vocal_mid, sample_rate, HOP_SECONDS)
    side_env, _ = hop_rms(vocal_side, sample_rate, hop)
    low_env, _ = hop_rms(low_mid, sample_rate, hop)
    high_env, _ = hop_rms(high_mid, sample_rate, hop)
    count = min(len(vocal_env), len(side_env), len(low_env), len(high_env))
    vocal_env = vocal_env[:count]
    side_env = side_env[:count]
    low_env = low_env[:count]
    high_env = high_env[:count]
    times = np.arange(count, dtype=np.float64) * hop
    vocal_db = 20.0 * np.log10(vocal_env + 1e-8)
    low_db = 20.0 * np.log10(low_env + 1e-8)
    center = vocal_env / (vocal_env + side_env + 1e-8)
    log_env = np.log(vocal_env + 1e-6)
    trend = moving_mean(log_env, int(round(0.80 / hop)))
    residual = log_env - trend
    modulation = residual
    if count > 32:
        sos = signal.butter(2, [2.5, 8.0], btype="bandpass", fs=1.0 / hop, output="sos")
        modulation = signal.sosfiltfilt(sos, residual)
    width = max(1, int(round(0.80 / hop)))
    mod_ratio = np.sqrt(moving_mean(modulation * modulation, width) + 1e-12)
    resid_rms = np.sqrt(moving_mean(residual * residual, width) + 1e-12)
    mod_ratio = mod_ratio / (resid_rms + 1e-6)
    level = np.clip((vocal_db + 36.0) / 14.0, 0.0, 1.0)
    mod_n = np.clip((mod_ratio - 0.42) / 0.30, 0.0, 1.0)
    center_n = np.clip((center - 0.68) / 0.22, 0.0, 1.0)
    score = level * (0.45 + 0.55 * mod_n) * (0.55 + 0.45 * center_n)
    score = np.where(vocal_db < -50.0, 0.0, score)
    score = moving_mean(score, max(1, int(round(0.40 / hop))))
    return {
        "hop_seconds": hop,
        "times": times,
        "vocal_env": vocal_env,
        "side_env": side_env,
        "low_env": low_env,
        "high_env": high_env,
        "vocal_db": vocal_db,
        "low_db": low_db,
        "center": center,
        "mod_ratio": mod_ratio,
        "score": score,
        "vocal_mid": vocal_mid,
        "mid": mid,
    }


def _sample_at(times, values, moment, spread=0.04):
    index = int(np.searchsorted(times, moment))
    index = max(0, min(len(values) - 1, index))
    radius = max(1, int(round(spread / max(1e-6, float(times[1] - times[0]) if len(times) > 1 else 0.02))))
    left = max(0, index - radius)
    right = min(len(values), index + radius + 1)
    return float(np.max(values[left:right]))


def beat_band_values(curves, beat_times):
    low = []
    high = []
    vocal = []
    for moment in beat_times:
        low.append(_sample_at(curves["times"], curves["low_env"], moment))
        high.append(_sample_at(curves["times"], curves["high_env"], moment))
        vocal.append(_sample_at(curves["times"], curves["vocal_env"], moment))
    return np.asarray(low), np.asarray(high), np.asarray(vocal)


def _phase_means(values, indices, beats_per_bar):
    means = []
    for phase in range(beats_per_bar):
        chosen = values[indices % beats_per_bar == phase]
        means.append(float(chosen.mean()) if len(chosen) else 0.0)
    return np.asarray(means, dtype=np.float64)


def _best_phase(means):
    """First maximum wins a tie, so equal accents do not invent a later phase."""
    best = int(np.argmax(means))
    others = [index for index in range(len(means)) if index != best]
    if not others:
        return best, best, 0.0
    second = max(others, key=lambda index: (float(means[index]), -index))
    gap = float(means[best] - means[second])
    if gap <= 1e-12:
        margin = 0.0
    else:
        margin = gap / (float(means.mean()) + 1e-9)
    return best, int(second), margin


def analyze_meter(beat_times, low_values, high_values, vocal_values, duration):
    """Compare bar-length hypotheses. Do not assume 4/4 or that beat 0 is a downbeat."""
    beat_times = np.asarray(beat_times, dtype=np.float64)
    low_values = np.asarray(low_values, dtype=np.float64)
    high_values = np.asarray(high_values, dtype=np.float64)
    vocal_values = np.asarray(vocal_values, dtype=np.float64)
    count = min(len(beat_times), len(low_values), len(high_values), len(vocal_values))
    beat_times = beat_times[:count]
    low_values = low_values[:count]
    high_values = high_values[:count]
    vocal_values = vocal_values[:count]
    indices = np.arange(count)
    loud = float(np.median(low_values)) if count else 0.0
    windows = []
    start = 0.0
    while start + 8.0 < min(duration, beat_times[-1] if count else 0.0):
        end = min(duration, start + 16.0)
        chosen = np.where((beat_times >= start) & (beat_times < end))[0]
        start += 16.0
        if len(chosen) < 8:
            continue
        if float(np.median(low_values[chosen])) < max(1e-4, 0.25 * loud):
            continue
        windows.append((float(beat_times[chosen[0]]), float(beat_times[chosen[-1]]), chosen))
    scopes = [("full_song", 0.0, float(duration), indices)]
    for number, (left, right, chosen) in enumerate(windows, start=1):
        scopes.append(("window_%02d" % number, left, right, chosen))

    rows = []
    for scope, left, right, chosen in scopes:
        if len(chosen) < 8:
            continue
        for beats_per_bar in (2, 3, 4, 6):
            if len(chosen) < beats_per_bar * 2:
                continue
            low_means = _phase_means(low_values[chosen], indices[chosen], beats_per_bar)
            high_means = _phase_means(high_values[chosen], indices[chosen], beats_per_bar)
            vocal_means = _phase_means(vocal_values[chosen], indices[chosen], beats_per_bar)
            phase, _second, margin = _best_phase(low_means)
            high_phase, _high_second, _high_margin = _best_phase(high_means)
            opposite = (phase + max(1, beats_per_bar // 2)) % beats_per_bar
            series = low_values[chosen]
            if len(series) > beats_per_bar + 2 and float(np.std(series)) > 1e-8:
                motif = float(np.corrcoef(series[:-beats_per_bar], series[beats_per_bar:])[0, 1])
                if not math.isfinite(motif):
                    motif = 0.0
            else:
                motif = 0.0
            contrast = 0.0
            if beats_per_bar == 4:
                contrast = float(low_means[phase] - low_means[(phase + 2) % 4]) / (float(low_means.mean()) + 1e-9)
            rows.append({
                "scope": scope,
                "window_start_seconds": round(left, 6),
                "window_end_seconds": round(right, 6),
                "beats_per_bar": beats_per_bar,
                "downbeat_phase_beat_index": phase,
                "accent_margin": round(margin, 4),
                "phase_means": [round(float(item), 6) for item in low_means],
                "high_band_best_phase": high_phase,
                "high_band_prefers_opposite": bool(high_phase == opposite),
                "vocal_band_phase_means": [round(float(item), 6) for item in vocal_means],
                "internal_downbeat_contrast": round(contrast, 4),
                "motif_period_score": round(motif, 4),
                "wins_window": bool(margin >= 0.08),
            })

    def full_rows(beats_per_bar):
        return [
            row for row in rows
            if row["scope"] == "full_song" and row["beats_per_bar"] == beats_per_bar
        ]

    def window_rows(beats_per_bar):
        return [
            row for row in rows
            if row["scope"].startswith("window_") and row["beats_per_bar"] == beats_per_bar
        ]

    def stable_phase(beats_per_bar):
        winning = [row for row in window_rows(beats_per_bar) if row["accent_margin"] >= 0.05]
        if len(winning) < 3:
            return None, 0.0
        phases = [row["downbeat_phase_beat_index"] for row in winning]
        best = max(set(phases), key=phases.count)
        fraction = phases.count(best) / float(len(winning))
        return best, fraction

    selected = None
    reason = "No bar length kept one phase across separated windows with a clear accent margin."
    full_best = {}
    for beats_per_bar in (2, 3, 4, 6):
        found = full_rows(beats_per_bar)
        if found:
            full_best[beats_per_bar] = found[0]
    phase2, fraction2 = stable_phase(2)
    phase4, fraction4 = stable_phase(4)
    phase3, fraction3 = stable_phase(3)
    nested = False
    contrast4 = 0.0
    if 2 in full_best and 4 in full_best:
        nested = (full_best[4]["downbeat_phase_beat_index"] % 2) == full_best[2]["downbeat_phase_beat_index"]
        contrast4 = full_best[4]["internal_downbeat_contrast"]
    # A 4-beat bar is accepted only when its phase repeats and beat 2 of that
    # bar is actually weaker than the proposed downbeat. Equal strong beats
    # are the nested 2-vs-4 ambiguity and stay unresolved.
    if (
        4 in full_best
        and phase4 is not None
        and phase4 == full_best[4]["downbeat_phase_beat_index"]
        and fraction4 >= 0.75
        and full_best[4]["accent_margin"] >= 0.12
        and contrast4 >= 0.12
    ):
        selected = {
            "beats_per_bar": 4,
            "downbeat_phase_beat_index": phase4,
            "confidence": round(min(0.8, 0.45 + full_best[4]["accent_margin"]), 3),
        }
        reason = "Four-beat phase was stable across windows and stronger than the opposite even beat."
    elif (
        3 in full_best
        and phase3 is not None
        and phase3 == full_best[3]["downbeat_phase_beat_index"]
        and fraction3 >= 0.75
        and full_best[3]["accent_margin"] >= 0.12
        and (2 not in full_best or full_best[3]["accent_margin"] > full_best[2]["accent_margin"] + 0.04)
    ):
        selected = {
            "beats_per_bar": 3,
            "downbeat_phase_beat_index": phase3,
            "confidence": round(min(0.75, 0.40 + full_best[3]["accent_margin"]), 3),
        }
        reason = "Three-beat phase was stable and stronger than the binary alternative."
    elif (
        2 in full_best
        and phase2 is not None
        and phase2 == full_best[2]["downbeat_phase_beat_index"]
        and fraction2 >= 0.75
        and full_best[2]["accent_margin"] >= 0.12
        and not (nested and contrast4 < 0.12)
    ):
        selected = {
            "beats_per_bar": 2,
            "downbeat_phase_beat_index": phase2,
            "confidence": round(min(0.7, 0.40 + full_best[2]["accent_margin"]), 3),
        }
        reason = "Two-beat phase was stable and was not nested inside an unresolved four-beat bar."
    confidence = 0.35
    if full_best:
        confidence = round(max(row["accent_margin"] for row in full_best.values()), 3)
        confidence = float(min(0.49, confidence))
    if selected is not None:
        confidence = selected["confidence"]
    return {
        "status": "resolved" if selected else "unresolved",
        "selected": selected,
        "confidence": confidence,
        "reason": reason,
        "nested_two_and_four": bool(nested),
        "four_beat_internal_contrast": round(float(contrast4), 4),
        "stable_fraction": {
            "2": None if phase2 is None else round(fraction2, 3),
            "3": None if phase3 is None else round(fraction3, 3),
            "4": None if phase4 is None else round(fraction4, 3),
        },
        "rows": rows,
        "listened": False,
    }


def mask_regions(times, mask, min_duration, merge_gap):
    times = np.asarray(times, dtype=np.float64)
    mask = np.asarray(mask, dtype=bool)
    raw = []
    start = None
    for index, flag in enumerate(mask):
        if flag and start is None:
            start = float(times[index])
        if (not flag or index == len(mask) - 1) and start is not None:
            end = float(times[index] if not flag else times[index] + (times[1] - times[0] if len(times) > 1 else 0.02))
            if end > start:
                raw.append([start, end])
            start = None
    merged = []
    for start, end in raw:
        if merged and start - merged[-1][1] <= merge_gap:
            merged[-1][1] = max(merged[-1][1], end)
        else:
            merged.append([start, end])
    return [[start, end] for start, end in merged if end - start >= min_duration]


def vocal_regions_from_score(times, score, threshold=VOCAL_SCORE_THRESHOLD):
    mask = np.asarray(score) >= threshold
    regions = mask_regions(times, mask, MIN_VOCAL_REGION, MERGE_VOCAL_GAP)
    scored = []
    for start, end in regions:
        chosen = (times >= start) & (times < end)
        mean_score = float(score[chosen].mean()) if np.any(chosen) else 0.0
        scored.append({
            "start_seconds": round(start, 6),
            "end_seconds": round(end, 6),
            "mean_score": round(mean_score, 4),
        })
    return scored


def select_pilot(regions, duration):
    """Earliest 20–30 s span that contains the first syllabic regions.

    The span may include rests and non-vocal gaps between those regions.
    It is a candidate window, not a claim that every moment is singing.
    """
    duration = float(duration)
    if not regions:
        if duration < 20.0:
            return None
        start = 0.0
        end = min(duration, 24.0)
        return {
            "start_seconds": start,
            "end_seconds": end,
            "selection_status": "no_verified_vocal_segment",
            "reason": "No syllabic centered region passed the vocal-score threshold.",
            "region_ids": [],
        }
    start = max(0.0, float(regions[0]["start_seconds"]) - 0.35)
    end = float(regions[0]["end_seconds"])
    used = [0]
    for index, region in enumerate(regions[1:], start=1):
        proposed = float(region["end_seconds"]) + 0.40
        if proposed - start > 30.0:
            break
        end = min(duration, proposed)
        used.append(index)
        if end - start >= 20.0 and index + 1 < len(regions):
            following = float(regions[index + 1]["end_seconds"]) + 0.40
            if following - start > 30.0:
                break
    if end - start < 20.0:
        end = min(duration, start + 22.0)
        # Pull the end back to a region boundary inside the span when one exists.
        for region in regions:
            boundary = float(region["end_seconds"]) + 0.40
            if start + 20.0 <= boundary <= start + 30.0:
                end = min(duration, boundary)
        if end - start < 20.0:
            end = min(duration, start + 20.0)
    if end - start > 30.0:
        end = start + 30.0
    end = min(duration, end)
    status = "candidate_segment"
    if end - start < 20.0 or end - start > 30.0:
        status = "no_verified_vocal_segment"
    return {
        "start_seconds": round(start, 6),
        "end_seconds": round(max(end, start), 6),
        "selection_status": status,
        "reason": (
            "Earliest span covering the first syllabic-centered regions, "
            "padded only enough to land near region edges and a 20–30 s duration."
        ),
        "region_ids": ["vocal_region_%02d" % (index + 1) for index in used],
    }


def spectral_flux(samples, sample_rate, hop=FLUX_HOP):
    samples = np.asarray(samples, dtype=np.float64)
    if len(samples) < 2048:
        times = np.arange(0, len(samples) / float(sample_rate), hop / float(sample_rate))
        return times, np.zeros(len(times))
    _frequencies, times, spectrum = signal.stft(
        samples,
        fs=sample_rate,
        nperseg=2048,
        noverlap=2048 - hop,
        boundary=None,
    )
    magnitude = np.abs(spectrum)
    delta = np.diff(magnitude, axis=1, prepend=magnitude[:, :1])
    flux = np.maximum(delta, 0.0).sum(axis=0)
    local = moving_mean(flux, max(3, int(round(0.40 / (hop / float(sample_rate)))))) + 1e-9
    normal = flux / local
    normal = moving_mean(normal, 3)
    return np.asarray(times, dtype=np.float64), np.asarray(normal, dtype=np.float64)


def pick_peaks(times, values, threshold, refractory):
    times = np.asarray(times, dtype=np.float64)
    values = np.asarray(values, dtype=np.float64)
    peaks = []
    last = -1e9
    for index in range(1, len(values) - 1):
        if values[index] < threshold:
            continue
        if values[index] < values[index - 1] or values[index] < values[index + 1]:
            continue
        moment = float(times[index])
        if moment - last < refractory:
            continue
        peaks.append({
            "time": moment,
            "strength": float(values[index]),
        })
        last = moment
    return peaks


def _envelope_value(times, envelope, moment):
    index = int(np.clip(np.searchsorted(times, moment), 0, len(envelope) - 1))
    return index, float(envelope[index])


def syllables_from_peaks(peaks, envelope_times, envelope, regions, pilot_start, pilot_end):
    """Non-overlapping lead events before gap fill. Times stay inside the pilot."""
    envelope_times = np.asarray(envelope_times, dtype=np.float64)
    envelope = np.asarray(envelope, dtype=np.float64)
    events = []
    hop = float(envelope_times[1] - envelope_times[0]) if len(envelope_times) > 1 else 0.005
    for peak in peaks:
        moment = peak["time"]
        if moment < pilot_start or moment >= pilot_end:
            continue
        index, _value = _envelope_value(envelope_times, envelope, moment)
        lookahead = max(1, int(round(0.08 / hop)))
        right = min(len(envelope), index + lookahead)
        peak_env = float(np.max(envelope[index:right])) if right > index else float(envelope[index])
        if peak_env <= 0:
            continue
        attack = index
        limit = max(0, index - int(round(0.12 / hop)))
        for cursor in range(index, limit, -1):
            if envelope[cursor] <= 0.35 * peak_env:
                attack = cursor
                break
            attack = cursor
        release = index
        limit = min(len(envelope) - 1, index + int(round(0.55 / hop)))
        held = 0
        max_hold = 0
        for cursor in range(index, limit + 1):
            release = cursor
            if envelope[cursor] >= 0.62 * peak_env:
                held += 1
                max_hold = max(max_hold, held)
            else:
                held = 0
            if envelope[cursor] <= 0.38 * peak_env and cursor > index + int(round(0.08 / hop)):
                break
        start = max(pilot_start, float(envelope_times[attack]))
        end = min(pilot_end, float(envelope_times[release]) + hop)
        if end - start < 0.06:
            end = min(pilot_end, start + 0.08)
        if end <= start:
            continue
        kind = "sung_hold" if (max_hold * hop) >= 0.32 and (end - start) >= 0.42 else "syllable"
        inside = False
        for region in regions:
            if moment >= region["start_seconds"] and moment <= region["end_seconds"]:
                inside = True
                break
        events.append({
            "kind": kind,
            "start_seconds": start,
            "end_seconds": end,
            "strength": peak["strength"],
            "inside_vocal_region": inside,
        })
    events.sort(key=lambda item: item["start_seconds"])
    cleaned = []
    for event in events:
        if cleaned and event["start_seconds"] < cleaned[-1]["end_seconds"]:
            if event["strength"] > cleaned[-1]["strength"] and event["start_seconds"] > cleaned[-1]["start_seconds"]:
                cleaned[-1]["end_seconds"] = event["start_seconds"]
            else:
                event["start_seconds"] = cleaned[-1]["end_seconds"]
            if event["end_seconds"] - event["start_seconds"] < 0.05:
                continue
            if cleaned[-1]["end_seconds"] - cleaned[-1]["start_seconds"] < 0.05:
                cleaned.pop()
        cleaned.append(event)
    return cleaned


def _inside_region(moment, regions):
    for region in regions:
        if region["start_seconds"] - 0.05 <= moment <= region["end_seconds"] + 0.05:
            return True
    return False


def fill_lead_partition(pilot_start, pilot_end, events, regions):
    """Lead stream covers the pilot exactly once. Overlaps are not added here."""
    cursor = float(pilot_start)
    pilot_end = float(pilot_end)
    rows = []
    ordered = sorted(events, key=lambda item: (item["start_seconds"], item["end_seconds"]))
    for event in ordered:
        start = max(cursor, float(event["start_seconds"]))
        end = min(pilot_end, float(event["end_seconds"]))
        # A few milliseconds between detector bounds is still the same boundary.
        if cursor < start <= cursor + 0.03:
            start = cursor
        elif start - cursor > 0.03:
            rows.append(_gap_row(cursor, start, regions))
        if end - start >= 0.04:
            rows.append({
                "kind": event["kind"],
                "start_seconds": start,
                "end_seconds": end,
                "strength": event.get("strength", 0.0),
                "inside_vocal_region": event.get("inside_vocal_region", False),
                "stream": "lead",
            })
            cursor = end
    if pilot_end - cursor > 1e-4:
        if pilot_end - cursor <= 0.03 and rows:
            rows[-1]["end_seconds"] = pilot_end
        else:
            rows.append(_gap_row(cursor, pilot_end, regions))
    return _snap_rounded_partition(rows, pilot_start, pilot_end, regions)


def _snap_rounded_partition(rows, pilot_start, pilot_end, regions):
    """Round to microseconds and force the lead rows to meet exactly."""
    pilot_start = round(float(pilot_start), 6)
    pilot_end = round(float(pilot_end), 6)
    nuclei = []
    for row in rows:
        if row["kind"] in ("vocal_rest", "consonant_transition", "non_vocal"):
            continue
        start = max(pilot_start, round(float(row["start_seconds"]), 6))
        end = min(pilot_end, round(float(row["end_seconds"]), 6))
        if end - start < 0.04:
            continue
        item = dict(row)
        item["start_seconds"] = start
        item["end_seconds"] = end
        nuclei.append(item)
    nuclei.sort(key=lambda item: (item["start_seconds"], item["end_seconds"]))
    cursor = pilot_start
    fixed = []
    for row in nuclei:
        start = max(cursor, row["start_seconds"])
        end = min(pilot_end, row["end_seconds"])
        if start - cursor > 1e-6:
            fixed.append(_gap_row(cursor, start, regions))
            start = fixed[-1]["end_seconds"]
        if end - start >= 0.04:
            row["start_seconds"] = start
            row["end_seconds"] = end
            fixed.append(row)
            cursor = end
    if pilot_end - cursor > 1e-6:
        fixed.append(_gap_row(cursor, pilot_end, regions))
    if not fixed:
        fixed = [_gap_row(pilot_start, pilot_end, regions)]
    kept = []
    for row in fixed:
        start = round(float(row["start_seconds"]), 6)
        end = round(float(row["end_seconds"]), 6)
        if kept:
            start = kept[-1]["end_seconds"]
        if end <= start:
            continue
        row["start_seconds"] = start
        row["end_seconds"] = end
        kept.append(row)
    if not kept:
        return [_gap_row(pilot_start, pilot_end, regions)]
    kept[0]["start_seconds"] = pilot_start
    kept[-1]["end_seconds"] = pilot_end
    for index in range(1, len(kept)):
        kept[index]["start_seconds"] = kept[index - 1]["end_seconds"]
    return kept


def _gap_row(start, end, regions):
    midpoint = (start + end) / 2.0
    inside = _inside_region(midpoint, regions)
    if inside and (end - start) < 0.09:
        kind = "consonant_transition"
    elif inside:
        kind = "vocal_rest"
    else:
        kind = "non_vocal"
    return {
        "kind": kind,
        "start_seconds": float(start),
        "end_seconds": float(end),
        "strength": 0.0,
        "inside_vocal_region": inside,
        "stream": "lead",
    }


def adopt_asr_words(asr_document):
    """Keep only words whose segment clears the no-speech and duration gates.

    Automatic transcription confidence does not confirm a lyric. Callers must
    leave adopted words as needs_human_review.
    """
    if not asr_document:
        return [], []
    adopted = []
    rejected = []
    for segment in asr_document.get("segments") or []:
        no_speech = float(segment.get("no_speech_prob") or 1.0)
        logprob = float(segment.get("avg_logprob") or -10.0)
        words = segment.get("words") or []
        usable = []
        for word in words:
            start = float(word.get("start") or 0.0)
            end = float(word.get("end") or 0.0)
            probability = float(word.get("probability") or 0.0)
            text = (word.get("text") or "").strip()
            duration = end - start
            if not text or duration < ASR_MIN_WORD_SECONDS or duration > ASR_MAX_WORD_SECONDS:
                continue
            if probability < ASR_MIN_WORD_PROBABILITY:
                continue
            usable.append({
                "start": round(start, 3),
                "end": round(end, 3),
                "probability": round(probability, 3),
                "text": text,
            })
        if no_speech >= ASR_MAX_NO_SPEECH or logprob <= ASR_MIN_LOGPROB or not usable:
            rejected.append({
                "start": segment.get("start"),
                "end": segment.get("end"),
                "no_speech_prob": no_speech,
                "avg_logprob": logprob,
                "text": segment.get("text") or "",
                "reason": "high_no_speech_or_weak_or_degenerate_timing",
            })
            continue
        adopted.extend(usable)
    return adopted, rejected


def _overlap(left_start, left_end, right_start, right_end):
    return max(0.0, min(left_end, right_end) - max(left_start, right_start))


def mark_asr_disagreement(rows, rejected):
    """An acoustic syllable under a rejected no-speech segment is not settled."""
    for row in rows:
        if row.get("stream") != "lead" or row.get("kind") not in ("syllable", "sung_hold", "vocal_energy"):
            continue
        if row.get("text"):
            continue
        duration = float(row["end_seconds"]) - float(row["start_seconds"])
        if duration <= 0:
            continue
        for segment in rejected:
            start = float(segment.get("start") or 0.0)
            end = float(segment.get("end") or 0.0)
            if _overlap(row["start_seconds"], row["end_seconds"], start, end) < 0.5 * duration:
                continue
            row["status"] = "needs_human_review"
            row["confidence"] = round(min(float(row.get("confidence") or 0.4), 0.4), 3)
            evidence = row.get("evidence") or ""
            if "asr_segment_rejected" not in evidence:
                row["evidence"] = evidence + "+asr_segment_rejected_no_speech"
            break
    return rows


def attach_asr_text(rows, words):
    for row in rows:
        if row["kind"] not in ("syllable", "sung_hold"):
            row["text"] = None
            row["asr_probability"] = None
            continue
        best = None
        best_overlap = 0.0
        for word in words:
            amount = _overlap(row["start_seconds"], row["end_seconds"], word["start"], word["end"])
            if amount > best_overlap:
                best = word
                best_overlap = amount
        word_span = 0.0 if best is None else max(0.001, best["end"] - best["start"])
        if best is not None and best_overlap / word_span >= 0.40:
            row["text"] = best["text"]
            row["asr_probability"] = best["probability"]
        else:
            row["text"] = None
            row["asr_probability"] = None
    return rows


def row_status(row):
    """Never promote ASR text or energy to confirmed."""
    if row.get("text"):
        return "needs_human_review"
    if row["kind"] in ("syllable", "sung_hold"):
        if row.get("inside_vocal_region") and row.get("strength", 0.0) >= SYLLABLE_FLUX_THRESHOLD:
            return "machine_candidate"
        return "needs_human_review"
    if row["kind"] in ("vocal_rest", "consonant_transition", "non_vocal"):
        return "machine_candidate"
    return "needs_human_review"


def row_confidence(row, status):
    if status == "confirmed":
        raise RuntimeError("confirmed is not assigned by this tool")
    if row.get("text"):
        probability = float(row.get("asr_probability") or 0.0)
        return round(min(0.45, 0.20 + 0.25 * probability), 3)
    if status == "machine_candidate" and row["kind"] in ("syllable", "sung_hold"):
        strength = min(1.0, float(row.get("strength") or 0.0) / 4.0)
        return round(min(0.74, 0.45 + 0.25 * strength), 3)
    if status == "machine_candidate":
        return 0.55
    return 0.35


def side_overlap_rows(rows, curves):
    """Flag a wide side image. Centered doubles are not separable by this method."""
    extra = []
    times = curves["times"]
    side = curves["side_env"]
    vocal = curves["vocal_env"]
    for row in rows:
        if row["kind"] not in ("syllable", "sung_hold"):
            continue
        chosen = (times >= row["start_seconds"]) & (times < row["end_seconds"])
        if not np.any(chosen):
            continue
        ratio = float(np.median(side[chosen] / (vocal[chosen] + 1e-8)))
        if ratio >= 0.55:
            extra.append({
                "kind": "overlapping_voice",
                "stream": "overlap",
                "start_seconds": row["start_seconds"],
                "end_seconds": row["end_seconds"],
                "text": None,
                "strength": ratio,
                "inside_vocal_region": True,
                "asr_probability": None,
                "note": "Side-channel vocal-band energy is high. This may be a second voice or a wide instrument.",
            })
    return extra


def _beat_at_or_before(beat_times, moment):
    if moment < beat_times[0]:
        return None
    index = int(np.searchsorted(beat_times, moment, side="right") - 1)
    if index < 0:
        return None
    return int(min(index, len(beat_times) - 1))


def _frame_fields(start, end):
    return {
        "start_seconds": round(float(start), 6),
        "end_seconds": round(float(end), 6),
        "start_frame": contract.inclusive_start_frame(float(start)),
        "end_frame_exclusive": contract.exclusive_end_frame(float(end)),
    }


def structure_from_curves(curves, duration, base_sections):
    times = curves["times"]
    score = curves["score"]
    vocal_db = curves["vocal_db"]
    low_db = curves["low_db"]
    labels = []
    for moment, value, vocal, low in zip(times, score, vocal_db, low_db):
        if vocal < -55.0 and low < -55.0:
            label = "silence"
        elif value >= VOCAL_SCORE_THRESHOLD:
            label = "syllabic_centered"
        elif vocal >= -32.0:
            label = "centered_low_modulation"
        else:
            label = "reduced_texture"
        labels.append(label)
    half = max(1, int(round(0.70 / curves["hop_seconds"])) // 2)
    smoothed = []
    for index in range(len(labels)):
        window = labels[max(0, index - half):index + half + 1]
        smoothed.append(max(set(window), key=window.count))
    labels = smoothed
    spans = []
    start_index = 0
    for index in range(1, len(labels) + 1):
        if index == len(labels) or labels[index] != labels[start_index]:
            start = float(times[start_index])
            end = float(times[index - 1] + curves["hop_seconds"])
            spans.append([labels[start_index], start, min(duration, end)])
            start_index = index
    merged = []
    for label, start, end in spans:
        if merged and merged[-1][0] == label:
            merged[-1][2] = end
            continue
        merged.append([label, start, end])
    # A short blip between two equal labels is not a new section. A longer
    # gap keeps its own label, so syllabic regions do not swallow the rests.
    for index in range(1, len(merged) - 1):
        length = merged[index][2] - merged[index][1]
        if length < 1.0 and merged[index - 1][0] == merged[index + 1][0]:
            merged[index][0] = merged[index - 1][0]
    collapsed = []
    for label, start, end in merged:
        if collapsed and collapsed[-1][0] == label:
            collapsed[-1][2] = end
        else:
            collapsed.append([label, start, end])
    merged = collapsed
    if not merged:
        merged = [["reduced_texture", 0.0, duration]]
    merged[0][1] = 0.0
    merged[-1][2] = float(duration)
    # Close tiny numerical gaps by giving the boundary to the following span.
    for index in range(1, len(merged)):
        merged[index][1] = merged[index - 1][2]
    rows = []
    for number, (label, start, end) in enumerate(merged, start=1):
        if end <= start:
            continue
        fields = _frame_fields(start, end)
        base_id = None
        midpoint = (start + end) / 2.0
        for section in base_sections:
            if section["start_seconds"] <= midpoint < section["end_seconds"] or (
                midpoint >= section["start_seconds"] and section is base_sections[-1]
            ):
                base_id = section["id"]
                break
        chosen = (times >= start) & (times < end)
        mean_score = float(score[chosen].mean()) if np.any(chosen) else 0.0
        rows.append({
            "id": "structure_%02d" % number,
            "label": label,
            "base_section_id": base_id,
            "confidence": 0.62 if label == "syllabic_centered" else 0.48,
            "status": "machine_candidate" if label != "syllabic_centered" else "needs_human_review",
            "evidence": "mid_vocal_band_level_modulation_and_center_ratio",
            "repeat_group": None,
            "mean_vocal_score": round(mean_score, 4),
            **fields,
        })
    return rows


def assign_structure_repeats(rows):
    features = []
    for row in rows:
        features.append(np.array([
            row["end_seconds"] - row["start_seconds"],
            row.get("mean_vocal_score") or 0.0,
            1.0 if row["label"] == "syllabic_centered" else 0.0,
        ], dtype=np.float64))
    group = 0
    assigned = [None] * len(rows)
    for left in range(len(rows)):
        if assigned[left] is not None or rows[left]["label"] == "silence":
            continue
        members = [left]
        for right in range(left + 1, len(rows)):
            if rows[right]["label"] != rows[left]["label"]:
                continue
            duration_left = features[left][0]
            duration_right = features[right][0]
            if duration_left < 2.0 or abs(duration_left - duration_right) / duration_left > 0.2:
                continue
            if abs(features[left][1] - features[right][1]) > 0.12:
                continue
            members.append(right)
        if len(members) >= 2:
            group += 1
            name = "texture_repeat_%02d" % group
            for member in members:
                assigned[member] = name
                rows[member]["repeat_group"] = name


def build_vocal_intervals(regions, structure_rows, adopted_words, rejected_segments, duration):
    """Rough full-song vocal map. Syllables are not claimed outside the pilot."""
    rows = []
    for index, region in enumerate(regions, start=1):
        fields = _frame_fields(region["start_seconds"], min(duration, region["end_seconds"]))
        overlap_words = [
            word["text"] for word in adopted_words
            if _overlap(fields["start_seconds"], fields["end_seconds"], word["start"], word["end"]) > 0.05
        ]
        text = " ".join(overlap_words) if overlap_words else None
        rows.append({
            "id": "vocal_region_%02d" % index,
            "label": "syllabic_centered_candidate",
            "stream": "lead_candidate",
            "text": text,
            "text_source": None if text is None else "local_asr_provisional",
            "confidence": 0.4 if text else round(min(0.7, 0.35 + region["mean_score"] / 2.0), 3),
            "status": "needs_human_review",
            "evidence": "vocal_score_threshold_%.2f" % VOCAL_SCORE_THRESHOLD,
            "mean_score": region["mean_score"],
            **fields,
        })
    for index, segment in enumerate(rejected_segments, start=1):
        if not segment.get("text"):
            continue
        start = float(segment.get("start") or 0.0)
        end = float(segment.get("end") or start)
        if end <= start or start >= duration:
            continue
        fields = _frame_fields(start, min(duration, end))
        rows.append({
            "id": "asr_rejected_%02d" % index,
            "label": "asr_hypothesis_not_adopted",
            "stream": "asr_rejected",
            "text": None,
            "asr_hypothesis": segment.get("text"),
            "text_source": "local_asr_rejected",
            "confidence": 0.15,
            "status": "needs_human_review",
            "evidence": "no_speech_prob=%.2f" % float(segment.get("no_speech_prob") or 1),
            **fields,
        })
    # Instrumental complement from structure, lead stream only, non-overlapping
    # with vocal regions. Rejected ASR rows are annotations and may overlap.
    lead = [row for row in rows if row["stream"] == "lead_candidate"]
    lead.sort(key=lambda item: item["start_seconds"])
    return rows, lead


def finalize_syllable_rows(raw_rows, beat_times, adopted_words, curves):
    attach_asr_text(raw_rows, adopted_words)
    overlap = side_overlap_rows(raw_rows, curves)
    numbered = []
    for index, row in enumerate(raw_rows, start=1):
        status = row_status(row)
        fields = _frame_fields(row["start_seconds"], row["end_seconds"])
        start_beat = _beat_at_or_before(beat_times, fields["start_seconds"])
        end_beat = _beat_at_or_before(beat_times, max(fields["start_seconds"], fields["end_seconds"] - 1e-4))
        evidence = ["envelope_and_vocal_band_flux"]
        if row.get("text"):
            evidence.append("asr_word_overlap_not_confirmed")
        if row["kind"] == "non_vocal":
            evidence = ["outside_syllabic_score_mask"]
        elif row["kind"] == "vocal_rest":
            evidence = ["gap_inside_syllabic_region"]
        elif row["kind"] == "consonant_transition":
            evidence = ["short_gap_between_syllable_nuclei"]
        numbered.append({
            "id": "lead_%03d" % index,
            "stream": "lead",
            "kind": row["kind"],
            "text": row.get("text"),
            "phonetic": None,
            "source": "local_asr_provisional" if row.get("text") else "local_acoustic",
            "evidence": "+".join(evidence),
            "confidence": row_confidence(row, status),
            "status": status,
            "beat_index_at_start": start_beat,
            "beat_index_at_end": end_beat,
            "asr_probability": row.get("asr_probability"),
            "flux_strength": round(float(row.get("strength") or 0.0), 4),
            **fields,
        })
    for index, row in enumerate(overlap, start=1):
        status = "needs_human_review"
        fields = _frame_fields(row["start_seconds"], row["end_seconds"])
        numbered.append({
            "id": "overlap_%03d" % index,
            "stream": "overlap",
            "kind": "overlapping_voice",
            "text": None,
            "phonetic": None,
            "source": "local_acoustic",
            "evidence": "side_to_mid_vocal_band_ratio",
            "confidence": 0.3,
            "status": status,
            "beat_index_at_start": _beat_at_or_before(beat_times, fields["start_seconds"]),
            "beat_index_at_end": _beat_at_or_before(beat_times, fields["end_seconds"]),
            "asr_probability": None,
            "flux_strength": round(float(row["strength"]), 4),
            "note": row["note"],
            **fields,
        })
    return numbered


def excerpt_alignment(musical_start, musical_end, sample_rate, fps=contract.FPS):
    origin_frame = contract.inclusive_start_frame(musical_start, fps)
    end_frame = contract.exclusive_end_frame(musical_end, fps)
    if end_frame <= origin_frame:
        end_frame = origin_frame + 1
    origin_seconds = origin_frame / float(fps)
    samples_per_frame = sample_rate / float(fps)
    if abs(samples_per_frame - round(samples_per_frame)) > 1e-6:
        origin_sample = int(round(origin_seconds * sample_rate))
        samples_per_frame_int = None
    else:
        samples_per_frame_int = int(round(samples_per_frame))
        origin_sample = origin_frame * samples_per_frame_int
    frame_count = end_frame - origin_frame
    return {
        "rule": "local_seconds = absolute_seconds - excerpt_origin_seconds",
        "frame_rule": "excerpt frame 0 is the inclusive start frame of the musical start",
        "musical_start_seconds": round(float(musical_start), 6),
        "musical_end_seconds": round(float(musical_end), 6),
        "excerpt_origin_seconds": round(origin_seconds, 9),
        "excerpt_origin_frame": origin_frame,
        "excerpt_origin_sample": origin_sample,
        "excerpt_end_frame_exclusive": end_frame,
        "excerpt_frame_count": frame_count,
        "excerpt_end_sample_exclusive": origin_sample + frame_count * (samples_per_frame_int or 0),
        "sample_rate": sample_rate,
        "fps": fps,
        "samples_per_frame": samples_per_frame_int,
        "local_musical_start_seconds": round(float(musical_start) - origin_seconds, 6),
        "soundtrack": "original decoded samples from excerpt_origin_sample, no time stretch and no trim of the master",
    }


def validate_refined(document, base_document):
    errors = []

    def need(condition, message):
        if not condition:
            errors.append(message)

    need(document.get("schema_version") == REFINED_SCHEMA, "schema_version mismatch")
    need(document.get("meter", {}).get("status") in ("resolved", "unresolved"), "meter status missing")
    if document.get("meter", {}).get("status") != "resolved":
        for beat in document.get("beats") or []:
            if beat.get("is_downbeat") is not None or beat.get("bar_index") is not None:
                errors.append("unresolved meter wrote a downbeat onto beat %s" % beat.get("beat_index"))
                break
    base_beats = base_document["beats"]
    beats = document.get("beats") or []
    need(len(beats) == len(base_beats), "beat count changed")
    for index, (left, right) in enumerate(zip(beats, base_beats)):
        if left.get("time_seconds") != right.get("time_seconds") or left.get("beat_index") != right.get("beat_index"):
            errors.append("beat %d timestamp changed" % index)
            break
        if left.get("frame") != right.get("frame") or left.get("status") != right.get("status"):
            errors.append("beat %d frame or status changed" % index)
            break
    pilot = document.get("pilot") or {}
    start = pilot.get("musical_start_seconds")
    end = pilot.get("musical_end_seconds")
    need(isinstance(start, (int, float)) and isinstance(end, (int, float)) and end > start, "pilot bounds missing")
    if isinstance(start, (int, float)) and isinstance(end, (int, float)):
        duration = end - start
        if pilot.get("selection_status") == "candidate_segment":
            need(20.0 - 1e-6 <= duration <= 30.0 + 1e-6, "pilot duration %.3f is outside 20–30 s" % duration)
        lead = [row for row in document.get("pilot_syllables") or [] if row.get("stream") == "lead"]
        cursor = float(start)
        for index, row in enumerate(lead):
            row_start = float(row["start_seconds"])
            row_end = float(row["end_seconds"])
            need(row_end > row_start, "lead row %d is empty" % index)
            need(abs(row_start - cursor) < 1e-3, "lead row %d does not continue the partition" % index)
            need(row.get("status") in ("machine_candidate", "needs_human_review", "confirmed"), "bad status")
            need(row.get("status") != "confirmed", "automatic tool marked a row confirmed")
            if row.get("text"):
                need(row.get("status") == "needs_human_review", "ASR text must stay needs_human_review")
            need("mouth_index" not in row, "mouth index assigned")
            cursor = row_end
        if lead:
            need(abs(cursor - float(end)) < 1e-3, "lead rows do not cover the pilot")
    need(_contains_key(document, "mouth_index") is False, "mouth_index present")
    return errors


def _contains_key(value, key):
    if isinstance(value, dict):
        if key in value:
            return True
        return any(_contains_key(item, key) for item in value.values())
    if isinstance(value, list):
        return any(_contains_key(item, key) for item in value)
    return False


def downsample_curve(times, values, hop_out=0.1):
    if len(times) == 0:
        return []
    grid = np.arange(0.0, float(times[-1]) + hop_out, hop_out)
    sampled = []
    for moment in grid:
        index = int(np.clip(np.searchsorted(times, moment), 0, len(values) - 1))
        sampled.append(round(float(values[index]), 4))
    return sampled


def build_document(base, curves, meter, regions, pilot, syllables, structure_rows, vocal_rows, asr_summary):
    source = dict(base["source"])
    alignment = excerpt_alignment(
        pilot["start_seconds"],
        pilot["end_seconds"],
        int(source["sample_rate"]),
    )
    beat_times = [beat["time_seconds"] for beat in base["beats"]]
    first_beat = _beat_at_or_before(np.asarray(beat_times, dtype=np.float64), alignment["musical_start_seconds"])
    last_beat = _beat_at_or_before(
        np.asarray(beat_times, dtype=np.float64),
        alignment["musical_end_seconds"] - 1e-4,
    )
    lead = [row for row in syllables if row["stream"] == "lead"]
    counts = {
        "confirmed": sum(1 for row in syllables if row["status"] == "confirmed"),
        "machine_candidate": sum(1 for row in syllables if row["status"] == "machine_candidate"),
        "needs_human_review": sum(1 for row in syllables if row["status"] == "needs_human_review"),
        "lead_rows": len(lead),
        "syllable_rows": sum(1 for row in lead if row["kind"] == "syllable"),
        "sung_hold_rows": sum(1 for row in lead if row["kind"] == "sung_hold"),
        "vocal_rest_rows": sum(1 for row in lead if row["kind"] == "vocal_rest"),
        "consonant_transition_rows": sum(1 for row in lead if row["kind"] == "consonant_transition"),
        "non_vocal_rows": sum(1 for row in lead if row["kind"] == "non_vocal"),
        "overlap_rows": sum(1 for row in syllables if row["stream"] == "overlap"),
        "rows_with_text": sum(1 for row in syllables if row.get("text")),
    }
    return {
        "schema_version": REFINED_SCHEMA,
        "derived_from_schema": base.get("schema_version"),
        "time_origin": "decoded_playback_start",
        "fps": contract.FPS,
        "frame_rounding": {
            "rule": "half_up",
            "index_base": 0,
            "nearest_frame": "floor(time_seconds * fps + 1/2), exact halves snap up",
            "inclusive_start_frame": "floor(time_seconds * fps); an exact boundary starts the later frame",
            "exclusive_end_frame": "ceil(time_seconds * fps)",
            "excerpt_local_time": alignment["rule"],
        },
        "source": source,
        "beat_grid": {
            "preserved": True,
            "primary_bpm": base["tempo"].get("primary_bpm"),
            "phase_origin_seconds": base["tempo"].get("phase_origin_seconds"),
            "tempo_status": base["tempo"].get("status"),
            "beat_count": len(base["beats"]),
            "first_time_seconds": base["beats"][0]["time_seconds"],
            "last_time_seconds": base["beats"][-1]["time_seconds"],
            "note": "Beat timestamps, frames, and observed/grid/extrapolated status are copied from BS02-A.",
        },
        "beats": base["beats"],
        "meter": {
            "status": meter["status"],
            "selected": meter["selected"],
            "confidence": meter["confidence"],
            "reason": meter["reason"],
            "nested_two_and_four": meter["nested_two_and_four"],
            "four_beat_internal_contrast": meter["four_beat_internal_contrast"],
            "stable_fraction": meter["stable_fraction"],
            "listened": False,
            "is_downbeat_written": False,
        },
        "musical_structure": structure_rows,
        "vocal_regions": regions,
        "vocal_intervals": vocal_rows,
        "pilot": {
            "selection_status": pilot["selection_status"],
            "reason": pilot["reason"],
            "region_ids": pilot["region_ids"],
            "musical_start_seconds": alignment["musical_start_seconds"],
            "musical_end_seconds": alignment["musical_end_seconds"],
            "duration_seconds": round(alignment["musical_end_seconds"] - alignment["musical_start_seconds"], 6),
            "beat_index_at_start": first_beat,
            "beat_index_at_end": last_beat,
            "approval": "human_review_candidate",
            "text_confirmed": False,
            "listened": False,
        },
        "excerpt": alignment,
        "pilot_syllables": syllables,
        "pilot_counts": counts,
        "asr": asr_summary,
        "feature_curve": {
            "hop_seconds": 0.1,
            "vocal_score": downsample_curve(curves["times"], curves["score"], 0.1),
        },
        "uncertainty": [
            "meter_not_applied_to_beat_grid" if meter["status"] != "resolved" else "meter_resolved_by_accent_windows",
            "no_human_listening",
            "asr_text_provisional",
            "pitch_strength_is_not_vocal_evidence",
            "centered_double_tracks_not_separated",
            "no_mouth_index",
            "beat_grid_unchanged",
        ],
        "approval": {
            "technical_beat_grid": "preserved",
            "musical_meter": "unresolved" if meter["status"] != "resolved" else "candidate",
            "vocal_timing": "human_review_candidate",
            "do_not_start_bs02b": True,
        },
    }


def asr_summary_from(asr_document, adopted, rejected):
    if asr_document is None:
        return {
            "available": False,
            "adopted_word_count": 0,
            "rejected_segment_count": 0,
            "note": "No local ASR JSON was supplied. Vocal text is null.",
        }
    return {
        "available": True,
        "tool": asr_document.get("tool"),
        "tool_version": asr_document.get("tool_version"),
        "engine": asr_document.get("engine"),
        "engine_version": asr_document.get("engine_version"),
        "model_name": asr_document.get("model_name"),
        "model_snapshot": asr_document.get("model_snapshot"),
        "model_sha256": asr_document.get("model_sha256"),
        "license": asr_document.get("license"),
        "local_files_only": asr_document.get("local_files_only"),
        "offline": asr_document.get("offline"),
        "language": asr_document.get("language"),
        "language_probability": asr_document.get("language_probability"),
        "settings": asr_document.get("settings"),
        "limitation": asr_document.get("limitation"),
        "adopted_word_count": len(adopted),
        "rejected_segment_count": len(rejected),
        "adopted_words": adopted,
        "rejected_segments": rejected,
    }


def write_csv(path, rows, fieldnames):
    contract.write_csv(path, rows, fieldnames)


def write_tables(document, directory):
    directory = Path(directory)
    write_csv(
        directory / "musical_structure.csv",
        document["musical_structure"],
        [
            "id", "label", "start_seconds", "end_seconds", "start_frame",
            "end_frame_exclusive", "confidence", "status", "evidence",
            "repeat_group", "base_section_id", "mean_vocal_score",
        ],
    )
    meter_rows = []
    for index, row in enumerate(document_meter_rows(document), start=1):
        meter_rows.append({
            "candidate_id": "meter_%03d" % index,
            "beats_per_bar": row["beats_per_bar"],
            "downbeat_phase_beat_index": row["downbeat_phase_beat_index"],
            "scope": row["scope"],
            "window_start_seconds": row["window_start_seconds"],
            "window_end_seconds": row["window_end_seconds"],
            "accent_margin": row["accent_margin"],
            "high_band_prefers_opposite": row["high_band_prefers_opposite"],
            "high_band_best_phase": row["high_band_best_phase"],
            "internal_downbeat_contrast": row["internal_downbeat_contrast"],
            "motif_period_score": row["motif_period_score"],
            "wins_window": row["wins_window"],
            "status": "candidate" if document["meter"]["status"] != "resolved" else "selected_elsewhere",
            "confidence": document["meter"]["confidence"],
            "source": "low_band_accent_high_band_and_window_stability",
        })
    # Full-song status row makes the unresolved decision explicit in the editable table.
    meter_rows.append({
        "candidate_id": "meter_decision",
        "beats_per_bar": None if not document["meter"]["selected"] else document["meter"]["selected"]["beats_per_bar"],
        "downbeat_phase_beat_index": None if not document["meter"]["selected"] else document["meter"]["selected"]["downbeat_phase_beat_index"],
        "scope": "decision",
        "window_start_seconds": 0.0,
        "window_end_seconds": document["source"]["duration_seconds"],
        "accent_margin": "",
        "high_band_prefers_opposite": "",
        "high_band_best_phase": "",
        "internal_downbeat_contrast": document["meter"]["four_beat_internal_contrast"],
        "motif_period_score": "",
        "wins_window": False,
        "status": document["meter"]["status"],
        "confidence": document["meter"]["confidence"],
        "source": document["meter"]["reason"],
    })
    write_csv(
        directory / "downbeat_candidates.csv",
        meter_rows,
        [
            "candidate_id", "beats_per_bar", "downbeat_phase_beat_index", "scope",
            "window_start_seconds", "window_end_seconds", "accent_margin",
            "high_band_prefers_opposite", "high_band_best_phase",
            "internal_downbeat_contrast", "motif_period_score", "wins_window",
            "status", "confidence", "source",
        ],
    )
    write_csv(
        directory / "vocal_intervals.csv",
        document["vocal_intervals"],
        [
            "id", "label", "stream", "start_seconds", "end_seconds", "start_frame",
            "end_frame_exclusive", "text", "asr_hypothesis", "text_source",
            "confidence", "status", "evidence", "mean_score",
        ],
    )
    syllables = []
    for row in document["pilot_syllables"]:
        item = dict(row)
        item["local_start_seconds"] = round(row["start_seconds"] - document["excerpt"]["excerpt_origin_seconds"], 6)
        item["local_end_seconds"] = round(row["end_seconds"] - document["excerpt"]["excerpt_origin_seconds"], 6)
        syllables.append(item)
    write_csv(
        directory / "pilot_syllables.csv",
        syllables,
        [
            "id", "stream", "kind", "text", "phonetic", "start_seconds", "end_seconds",
            "local_start_seconds", "local_end_seconds", "start_frame", "end_frame_exclusive",
            "beat_index_at_start", "beat_index_at_end", "evidence", "confidence",
            "status", "source", "asr_probability", "flux_strength", "note",
        ],
    )


def document_meter_rows(document):
    return document.get("_meter_rows") or []


def write_pilot_review(document, directory):
    pilot = document["pilot"]
    payload = {
        "schema_version": REFINED_SCHEMA,
        "status": "human_review_candidate",
        "technical_beat_grid": "preserved",
        "musical_approval": False,
        "vocal_approval": False,
        "meter_status": document["meter"]["status"],
        "meter_reason": document["meter"]["reason"],
        "meter_selected": document["meter"]["selected"],
        "pilot": pilot,
        "excerpt": document["excerpt"],
        "counts": document["pilot_counts"],
        "listening_performed": False,
        "asr_adopted_word_count": document["asr"].get("adopted_word_count", 0),
        "asr_rejected_segment_count": document["asr"].get("rejected_segment_count", 0),
        "language": document["asr"].get("language"),
        "language_probability": document["asr"].get("language_probability"),
        "do_not_start_bs02b": True,
        "how_to_correct": (
            "Edit pilot_syllables.csv text, status, and times. "
            "Set status to confirmed only after a person listens. "
            "Do not change beat timestamps in the BS02-A grid."
        ),
    }
    Path(directory, "pilot_review.json").write_text(json.dumps(payload, indent=1) + "\n")
    return payload


def refine(base, stereo, asr_document):
    sample_rate = int(base["source"]["sample_rate"])
    duration = float(base["source"]["duration_seconds"])
    if stereo.shape[0] != int(base["source"]["sample_count"]):
        raise RuntimeError("decoded sample count does not match the BS02-A document")
    curves = vocal_feature_curves(stereo, sample_rate)
    beat_times = np.asarray([beat["time_seconds"] for beat in base["beats"]], dtype=np.float64)
    low_values, high_values, vocal_values = beat_band_values(curves, beat_times)
    meter = analyze_meter(beat_times, low_values, high_values, vocal_values, duration)
    regions = vocal_regions_from_score(curves["times"], curves["score"])
    pilot = select_pilot(regions, duration)
    if pilot is None:
        raise RuntimeError("pilot selection failed")
    flux_times, flux = spectral_flux(curves["vocal_mid"], sample_rate)
    # Envelope on a 5 ms grid from the vocal-band waveform already filtered.
    env, env_hop = hop_rms(curves["vocal_mid"], sample_rate, 0.005)
    env_times = np.arange(len(env), dtype=np.float64) * env_hop
    peaks = pick_peaks(flux_times, flux, SYLLABLE_FLUX_THRESHOLD, SYLLABLE_REFRACTORY)
    nuclei = syllables_from_peaks(
        peaks, env_times, env, regions, pilot["start_seconds"], pilot["end_seconds"],
    )
    # Drop nuclei that fall outside syllabic regions. Those stay non_vocal in the fill.
    nuclei = [item for item in nuclei if item["inside_vocal_region"]]
    for region in regions:
        left = max(pilot["start_seconds"], float(region["start_seconds"]))
        right = min(pilot["end_seconds"], float(region["end_seconds"]))
        if right - left < 0.4:
            continue
        covered = any(
            _overlap(left, right, item["start_seconds"], item["end_seconds"]) > 0.2
            for item in nuclei
        )
        if not covered:
            nuclei.append({
                "kind": "vocal_energy",
                "start_seconds": left,
                "end_seconds": right,
                "strength": 0.0,
                "inside_vocal_region": True,
            })
    partition = fill_lead_partition(pilot["start_seconds"], pilot["end_seconds"], nuclei, regions)
    adopted, rejected = adopt_asr_words(asr_document)
    syllables = finalize_syllable_rows(partition, beat_times, adopted, curves)
    syllables = mark_asr_disagreement(syllables, rejected)
    structure_rows = structure_from_curves(curves, duration, base["sections"])
    assign_structure_repeats(structure_rows)
    vocal_rows, _lead = build_vocal_intervals(regions, structure_rows, adopted, rejected, duration)
    asr_summary = asr_summary_from(asr_document, adopted, rejected)
    document = build_document(
        base, curves, meter, regions, pilot, syllables, structure_rows, vocal_rows, asr_summary,
    )
    document["_meter_rows"] = meter["rows"]
    errors = validate_refined(document, base)
    if errors:
        raise RuntimeError("refined document failed validation: %s" % "; ".join(errors[:8]))
    return document, curves


def main(argv=None):
    parser = argparse.ArgumentParser(description="Refine BS02-A meter and vocal timing.")
    parser.add_argument("--song", required=True)
    parser.add_argument("--base", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--asr-json", default=None)
    args = parser.parse_args(argv)
    song = Path(args.song)
    digest = analyze.sha256_file(song)
    if digest != analyze.EXPECTED_SHA256:
        print("song sha256 mismatch", file=sys.stderr)
        print(digest, file=sys.stderr)
        return 2
    base = json.loads(Path(args.base).read_text())
    if base["source"]["sha256"] != digest:
        print("base timing document was not built from this master", file=sys.stderr)
        return 2
    asr_document = None
    if args.asr_json:
        asr_document = json.loads(Path(args.asr_json).read_text())
    stereo = analyze.decode_pcm(song)
    document, _curves = refine(base, stereo, asr_document)
    meter_rows = document.pop("_meter_rows")
    destination = Path(args.out)
    destination.mkdir(parents=True, exist_ok=True)
    document["_meter_rows"] = meter_rows
    (destination / "song_timing_refined.json").write_text(json.dumps(
        {key: value for key, value in document.items() if key != "_meter_rows"},
        indent=1,
    ) + "\n")
    # Keep meter rows available for the CSV writer.
    write_tables(document, destination)
    write_pilot_review({key: value for key, value in document.items() if key != "_meter_rows"}, destination)
    summary = document["pilot_counts"]
    print(
        "meter %s pilot %.3f–%.3f syllables %s text_rows %s machine %s review %s"
        % (
            document["meter"]["status"],
            document["pilot"]["musical_start_seconds"],
            document["pilot"]["musical_end_seconds"],
            summary["syllable_rows"],
            summary["rows_with_text"],
            summary["machine_candidate"],
            summary["needs_human_review"],
        )
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
