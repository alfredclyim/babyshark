"""Derive a beat, section, and vocal-activity map from a local recording.

Two onset methods are used: spectral-flux autocorrelation and a low-frequency
onset comb. A constant grid is kept only when an independent transient chain
agrees with it. Nothing in this module calls a network service.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import shutil
import subprocess
import sys
from pathlib import Path

import numpy as np
from scipy import signal

sys.path.insert(0, str(Path(__file__).resolve().parent))
import contract


EXPECTED_SHA256 = "27aaa1c7809f69ddf8d940767d0e2ad672366cb21aa4685fad43497ee66636f0"
DEFAULT_NAME = "Baby shark extended 2.mp3"
TACTUS_MIN = 70.0
TACTUS_MAX = 160.0
ANCHOR_MEDIAN_MS = 25.0
ANCHOR_P95_MS = 50.0


def sha256_file(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def tool_version(command):
    output = subprocess.check_output([command, "-version"], text=True, stderr=subprocess.STDOUT)
    return output.splitlines()[0].strip()


def probe_media(path):
    output = subprocess.check_output(
        [
            "ffprobe", "-v", "error", "-print_format", "json",
            "-show_format", "-show_streams", "-show_chapters", str(path),
        ],
        text=True,
    )
    return json.loads(output)


def decode_pcm(path):
    """Decode the master to float32 stereo PCM without trimming or normalizing."""
    process = subprocess.run(
        [
            "ffmpeg", "-v", "error", "-i", str(path),
            "-map", "0:a:0", "-ac", "2", "-ar", "44100",
            "-c:a", "pcm_f32le", "-f", "f32le", "pipe:1",
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )
    if process.returncode != 0:
        raise RuntimeError(process.stderr.decode("utf-8", "replace")[-2000:])
    raw = np.frombuffer(process.stdout, dtype=np.float32)
    if raw.size % 2 != 0 or raw.size == 0:
        raise RuntimeError("decoded PCM is empty or not stereo")
    stereo = raw.reshape(-1, 2).astype(np.float64)
    return stereo


def _smooth(values, width):
    width = int(width)
    if width <= 2:
        return values
    kernel = np.hanning(width)
    total = float(kernel.sum())
    if total <= 0:
        return values
    kernel /= total
    return np.convolve(values, kernel, mode="same")


def _local_max(envelope, half):
    half = max(1, int(half))
    padded = np.pad(envelope, (half, half), mode="edge")
    windows = np.lib.stride_tricks.sliding_window_view(padded, 2 * half + 1)
    return windows.max(axis=1)


def spectral_flux(mono, sr):
    hop = 256
    _freqs, times, spectrum = signal.stft(
        mono, fs=sr, window="hann", nperseg=1024, noverlap=1024 - hop,
        boundary=None, padded=False,
    )
    magnitude = np.abs(spectrum)
    delta = np.diff(np.log1p(magnitude), axis=1)
    delta[delta < 0] = 0
    flux = delta.mean(axis=0)
    flux = _smooth(flux, max(1, int(round(0.02 * sr / hop))))
    return times[1:], flux


def low_band_onset(mono, sr):
    hop = 256
    window = 512
    filtered = signal.sosfiltfilt(
        signal.butter(4, [40.0, 160.0], btype="bandpass", fs=sr, output="sos"),
        mono,
    )
    cumulative = np.concatenate([[0.0], np.cumsum(filtered * filtered)])
    count = 1 + (len(filtered) - window) // hop
    starts = np.arange(count) * hop
    ends = starts + window
    energy = np.maximum(cumulative[ends] - cumulative[starts], 0.0) / window
    rms = np.sqrt(energy)
    onset = np.diff(rms, prepend=rms[0])
    onset[onset < 0] = 0
    onset = _smooth(onset, max(1, int(round(0.015 * sr / hop))))
    times = (starts + window / 2.0) / float(sr)
    return times, onset, rms


def high_band_envelope(mono, sr):
    hop = 256
    window = 256
    filtered = signal.sosfiltfilt(
        signal.butter(4, 1500.0, btype="highpass", fs=sr, output="sos"),
        mono,
    )
    cumulative = np.concatenate([[0.0], np.cumsum(filtered * filtered)])
    count = 1 + (len(filtered) - window) // hop
    starts = np.arange(count) * hop
    ends = starts + window
    rms = np.sqrt(np.maximum(cumulative[ends] - cumulative[starts], 0.0) / window)
    times = (starts + (window / 2.0)) / float(sr)
    return times, rms


def tempo_peaks(envelope, hop_seconds, limit=6):
    centered = envelope - float(np.mean(envelope))
    size = 1 << int(math.ceil(math.log2(max(4, len(centered) * 2))))
    spectrum = np.fft.rfft(centered, size)
    correlation = np.fft.irfft(spectrum * np.conj(spectrum), size)[: len(centered)]
    correlation /= abs(correlation[0]) + 1e-12
    min_lag = max(2, int(round((60.0 / 240.0) / hop_seconds)))
    max_lag = min(len(correlation) - 2, int(round((60.0 / 40.0) / hop_seconds)))
    found = []
    for lag in range(min_lag, max_lag):
        if correlation[lag] >= correlation[lag - 1] and correlation[lag] > correlation[lag + 1]:
            if correlation[lag] < 0.12:
                continue
            left, mid, right = correlation[lag - 1], correlation[lag], correlation[lag + 1]
            denom = left - 2 * mid + right
            delta = 0.0 if abs(denom) < 1e-12 else 0.5 * (left - right) / denom
            delta = float(np.clip(delta, -0.5, 0.5))
            bpm = 60.0 / ((lag + delta) * hop_seconds)
            found.append((float(mid), float(bpm)))
    found.sort(reverse=True)
    # Collapse peaks that are the same tempo within 1.5 BPM.
    chosen = []
    for score, bpm in found:
        if any(abs(bpm - previous) < 1.5 for _score, previous in chosen):
            continue
        chosen.append((score, bpm))
        if len(chosen) >= limit:
            break
    return chosen


def _score_phases(local_max, times, bpm, phase_step):
    period = 60.0 / float(bpm)
    tmax = float(times[-1]) - 0.05
    if tmax <= period * 4:
        return None
    phases = np.arange(0.0, period, phase_step)
    count = int(tmax / period)
    if count < 8:
        return None
    steps = np.arange(count)
    grids = phases[:, None] + steps[None, :] * period
    valid = grids < tmax
    clipped = np.clip(grids, float(times[0]), float(times[-1]))
    indices = np.searchsorted(times, clipped)
    indices = np.clip(indices, 0, len(local_max) - 1)
    values = np.where(valid, local_max[indices], np.nan)
    scores = np.nanmean(values, axis=1)
    best = int(np.nanargmax(scores))
    return float(scores[best]), float(phases[best])


def refine_tempo(local_max, times, bpm_guess):
    coarse = []
    for bpm in np.arange(bpm_guess - 2.0, bpm_guess + 2.0 + 1e-9, 0.05):
        if bpm < 40 or bpm > 260:
            continue
        scored = _score_phases(local_max, times, bpm, 0.004)
        if scored is not None:
            coarse.append((scored[0], float(bpm), scored[1]))
    if not coarse:
        return None
    _score, center, _phase = max(coarse)
    fine = []
    for bpm in np.arange(center - 0.12, center + 0.12 + 1e-9, 0.005):
        scored = _score_phases(local_max, times, bpm, 0.001)
        if scored is not None:
            fine.append((scored[0], float(bpm), scored[1]))
    if not fine:
        return None
    score, bpm, phase = max(fine)
    return {"score": score, "bpm": bpm, "phase_seconds": phase}


def collect_candidates(envelope, times, method):
    hop = float(np.median(np.diff(times)))
    peaks = tempo_peaks(envelope, hop)
    if not peaks:
        return []
    local = _local_max(envelope, max(1, int(round(0.012 / hop))))
    seeds = [peaks[0][1], peaks[0][1] / 2.0, peaks[0][1] * 2.0]
    seeds.extend(bpm for _score, bpm in peaks[1:3])
    found = []
    seen = []
    for seed in seeds:
        if seed < 40 or seed > 260:
            continue
        if any(abs(seed - previous) < 1.0 for previous in seen):
            continue
        seen.append(seed)
        refined = refine_tempo(local, times, seed)
        if refined is None:
            continue
        refined["method"] = method
        refined["autocorr_seed_bpm"] = float(seed)
        found.append(refined)
    return found


def _normalize_candidate_scores(candidates):
    """Make comb scores comparable across onset methods."""
    grouped = {}
    for item in candidates:
        grouped.setdefault(item["method"], []).append(item)
    for group in grouped.values():
        peak = max(item["score"] for item in group) or 1.0
        for item in group:
            item["raw_score"] = item["score"]
            item["score"] = item["score"] / peak


def select_tactus(candidates):
    if not candidates:
        raise RuntimeError("no tempo candidate")
    best = max(candidates, key=lambda item: item["score"])
    in_band = [item for item in candidates if TACTUS_MIN <= item["bpm"] <= TACTUS_MAX]
    if not in_band:
        return best
    band = max(in_band, key=lambda item: item["score"])
    if band["score"] >= 0.75 * best["score"]:
        return band
    return best


def _grid_strength(local_max, times, bpm, phase):
    period = 60.0 / float(bpm)
    tmax = float(times[-1]) - 0.05
    beats = []
    time = float(phase)
    while time < tmax:
        if time >= 0:
            beats.append(time)
        time += period
    if len(beats) < 8:
        return 0.0
    indices = np.clip(np.searchsorted(times, np.array(beats)), 0, len(local_max) - 1)
    return float(local_max[indices].mean())


def prefer_low_band_downpulse(low_local, low_times, bpm, phase):
    """Move the phase by half a period when the low band is stronger there.

    This distinguishes the tactus from a subdivision that won a high-band comb.
    It does not choose a bar downbeat.
    """
    period = 60.0 / float(bpm)
    direct = _grid_strength(low_local, low_times, bpm, phase % period)
    shifted_phase = (phase + period / 2.0) % period
    shifted = _grid_strength(low_local, low_times, bpm, shifted_phase)
    if shifted > direct * 1.12:
        return shifted_phase, "half_period_shift_to_low_band"
    return phase % period, "low_band_phase_kept"


def constant_grid(bpm, phase, duration):
    period = 60.0 / float(bpm)
    phase = float(phase) % period
    times = []
    time = phase
    guard = 0
    while time < float(duration) - 1e-9 and guard < 100000:
        times.append(time)
        time += period
        guard += 1
    return times


def dynamic_beats(onset, times, period_seconds):
    hop = float(np.median(np.diff(times)))
    period = period_seconds / hop
    min_lag = max(1, int(round(period * 0.65)))
    max_lag = max(min_lag + 1, int(round(period * 1.45)))
    values = onset / (float(np.max(onset)) + 1e-12)
    count = len(values)
    score = values.copy()
    previous = np.full(count, -1, dtype=np.int32)
    for index in range(count):
        start = index + min_lag
        stop = min(count, index + max_lag + 1)
        if start >= count:
            break
        base = score[index]
        lags = np.arange(start, stop) - index
        penalty = ((lags - period) / (0.22 * period)) ** 2
        candidate = base + values[start:stop] - penalty
        current = score[start:stop]
        better = candidate > current
        if np.any(better):
            score[start:stop] = np.where(better, candidate, current)
            previous[start:stop] = np.where(better, index, previous[start:stop])
    end = int(np.argmax(score))
    path = []
    seen = set()
    while end >= 0 and end not in seen:
        seen.add(end)
        path.append(end)
        end = int(previous[end])
    path.reverse()
    if len(path) < 4:
        return np.array([])
    return times[np.array(path)]


def score_window(local_max, times, bpm, start, end, phase_step=0.003):
    """Best comb score and absolute phase for beats inside [start, end)."""
    period = 60.0 / float(bpm)
    if end - start < period * 3:
        return None
    phases = np.arange(0.0, period, phase_step)
    count = int((end - start) / period) + 3
    first = max(0, int(start / period) - 1)
    steps = np.arange(first, first + count)
    grids = phases[:, None] + steps[None, :] * period
    valid = (grids >= start) & (grids < end)
    if int(valid.sum()) < 4:
        return None
    clipped = np.clip(grids, float(times[0]), float(times[-1]))
    indices = np.clip(np.searchsorted(times, clipped), 0, len(local_max) - 1)
    values = np.where(valid, local_max[indices], np.nan)
    counts = np.sum(valid, axis=1)
    scores = np.nanmean(values, axis=1)
    scores = np.where(counts >= 4, scores, -np.inf)
    if not np.any(np.isfinite(scores)):
        return None
    best = int(np.argmax(scores))
    return float(scores[best]), float(phases[best])


def _promote_subdivision(local_max, times, bpm, phase, score, start, end):
    """Prefer a double tempo when the slow grid's off-beats are also onsets."""
    period = 60.0 / float(bpm)
    off_phase = (float(phase) + period / 2.0) % period
    on_value = _grid_strength_between(local_max, times, bpm, phase, start, end)
    off_value = _grid_strength_between(local_max, times, bpm, off_phase, start, end)
    doubled = float(bpm) * 2.0
    # A high off-beat means the slow candidate is a half-note of a faster pulse.
    if doubled <= 260 and on_value > 0 and off_value >= on_value * 0.55:
        promoted = score_window(local_max, times, doubled, start, end)
        if promoted is not None:
            return doubled, promoted[1], promoted[0]
    return float(bpm), float(phase), float(score)


def _grid_strength_between(local_max, times, bpm, phase, start, end):
    period = 60.0 / float(bpm)
    beats = []
    time = float(phase) % period
    while time < start:
        time += period
    while time < end:
        beats.append(time)
        time += period
    if len(beats) < 3:
        return 0.0
    indices = np.clip(np.searchsorted(times, np.array(beats)), 0, len(local_max) - 1)
    return float(local_max[indices].mean())


def regional_tempo(candidates, local_max, times, duration):
    """Return (variable, segments) by scoring tempo candidates in short windows."""
    seeds = []
    for item in sorted(candidates, key=lambda candidate: -candidate["score"]):
        bpm = float(item["bpm"])
        if bpm < 40 or bpm > 260:
            continue
        if any(abs(bpm - previous) < 2.0 for previous in seeds):
            continue
        seeds.append(bpm)
        if len(seeds) >= 6:
            break
    if len(seeds) < 1 or duration < 6:
        return False, []
    window = min(8.0, max(3.0, duration / 3.0))
    hop = window / 2.0
    rows = []
    active = local_max[local_max > 0]
    energy_floor = float(np.median(active) * 0.2) if len(active) else 0.0
    start = 0.0
    while start + window * 0.75 < duration:
        end = min(duration, start + window)
        inside = (times >= start) & (times < end)
        if not np.any(inside) or float(np.mean(local_max[inside])) < energy_floor:
            start += hop
            continue
        best = None
        for bpm in seeds:
            scored = score_window(local_max, times, bpm, start, end)
            if scored is None:
                continue
            if best is None or scored[0] > best[0]:
                best = (scored[0], bpm, scored[1])
        if best is not None:
            bpm, phase, score = _promote_subdivision(local_max, times, best[1], best[2], best[0], start, end)
            rows.append({
                "start": start,
                "end": end,
                "score": score,
                "bpm": bpm,
                "phase_seconds": phase,
            })
        start += hop
    if len(rows) < 2:
        return False, []

    def canonical(bpm):
        value = float(bpm)
        while value > TACTUS_MAX and value / 2.0 >= 40:
            value /= 2.0
        while value < TACTUS_MIN and value * 2.0 <= 260:
            value *= 2.0
        return value

    folded = [canonical(row["bpm"]) for row in rows]
    fastest = max(folded)
    slowest = min(folded)
    if slowest <= 0 or (fastest - slowest) / slowest <= 0.08:
        return False, []
    segments = []
    for row in rows:
        if not segments or abs(row["bpm"] - segments[-1]["bpm"]) / segments[-1]["bpm"] > 0.08:
            segments.append({
                "start_seconds": row["start"],
                "end_seconds": row["end"],
                "bpm": row["bpm"],
                "phase_origin_seconds": row["phase_seconds"],
                "confidence": 0.55,
                "score": row["score"],
            })
        else:
            segments[-1]["end_seconds"] = row["end"]
            if row["score"] > segments[-1]["score"]:
                segments[-1]["bpm"] = row["bpm"]
                segments[-1]["phase_origin_seconds"] = row["phase_seconds"]
                segments[-1]["score"] = row["score"]
    if len(segments) < 2:
        return False, []
    segments[0]["start_seconds"] = 0.0
    segments[-1]["end_seconds"] = float(duration)
    for segment in segments:
        segment.pop("score", None)
    return True, segments


def grid_from_segments(segments, duration):
    grid = []
    for segment in segments:
        period = 60.0 / float(segment["bpm"])
        phase = float(segment["phase_origin_seconds"]) % period
        time = phase
        while time < segment["start_seconds"] - 1e-9:
            time += period
        while time < min(segment["end_seconds"], duration) - 1e-9:
            if time >= segment["start_seconds"] - 1e-6:
                grid.append(time)
            time += period
    cleaned = []
    for time in sorted(grid):
        if cleaned and time - cleaned[-1] < 0.05:
            continue
        if 0 <= time < duration:
            cleaned.append(time)
    return cleaned


def halves_disagree(beat_times):
    if len(beat_times) < 8:
        return False
    intervals = np.diff(beat_times)
    mid = len(intervals) // 2
    first = float(np.median(intervals[:mid]))
    second = float(np.median(intervals[mid:]))
    return abs(first - second) / max(first, 1e-6) > 0.06


def piecewise_from_track(track, duration):
    intervals = np.diff(track)
    split = None
    window = 4
    for index in range(window, len(intervals) - window):
        before = float(np.median(intervals[index - window:index]))
        after = float(np.median(intervals[index:index + window]))
        if abs(after - before) / max(before, 1e-6) > 0.06:
            split = index
            break
    if split is None:
        split = len(track) // 2
    pieces = [track[: split + 1], track[split:]]
    segments = []
    grid = []
    for piece in pieces:
        if len(piece) < 3:
            continue
        indices = np.arange(len(piece), dtype=np.float64)
        slope, intercept = np.polyfit(indices, piece, 1)
        if slope <= 0:
            continue
        bpm = 60.0 / float(slope)
        start = float(piece[0])
        # Rebuild from the fitted line, beginning at the first tracked beat.
        time = float(intercept)
        # polyfit intercept is the time of local index 0, which is piece[0]'s fit.
        local = []
        step = 0
        while time < float(piece[-1]) + slope * 0.25 and time < duration - 1e-9 and step < 100000:
            if time >= start - slope * 0.25:
                local.append(time)
            time += float(slope)
            step += 1
        if not local:
            continue
        segments.append({
            "start_seconds": local[0],
            "end_seconds": min(duration, local[-1] + float(slope)),
            "bpm": bpm,
            "phase_origin_seconds": local[0],
            "confidence": 0.55,
        })
        grid.extend(local)
    # Unique sorted grid inside the file.
    cleaned = []
    for time in sorted(grid):
        if time < 0 or time >= duration:
            continue
        if cleaned and time - cleaned[-1] < 0.05:
            continue
        cleaned.append(time)
    return cleaned, segments


def rising_edges(times, envelope, refractory):
    """Peak-pick an envelope and return parabolic peak times."""
    if len(envelope) < 5:
        return np.array([])
    threshold = float(np.percentile(envelope, 82))
    hop = float(np.median(np.diff(times)))
    minimum = max(1, int(round(refractory / hop)))
    peaks = []
    last = -10 ** 9
    for index in range(1, len(envelope) - 1):
        if envelope[index] < threshold:
            continue
        if envelope[index] < envelope[index - 1] or envelope[index] <= envelope[index + 1]:
            continue
        if index - last < minimum:
            if peaks and envelope[index] > envelope[last]:
                left, mid, right = envelope[index - 1], envelope[index], envelope[index + 1]
                denom = left - 2 * mid + right
                delta = 0.0 if abs(denom) < 1e-12 else 0.5 * (left - right) / denom
                delta = float(np.clip(delta, -0.5, 0.5))
                peaks[-1] = float(times[index] + delta * hop)
                last = index
            continue
        left, mid, right = envelope[index - 1], envelope[index], envelope[index + 1]
        denom = left - 2 * mid + right
        delta = 0.0 if abs(denom) < 1e-12 else 0.5 * (left - right) / denom
        delta = float(np.clip(delta, -0.5, 0.5))
        peaks.append(float(times[index] + delta * hop))
        last = index
    return np.array(peaks, dtype=np.float64)


def chain_near_period(peak_times, period, low_times, low_rms):
    """Chain peaks whose interval is near `period`. Prefer the low-band pulse."""
    if len(peak_times) < 4:
        return np.array([])
    period = float(period)
    candidates = []
    for start in peak_times[:6]:
        chain = [float(start)]
        cursor = float(start)
        while True:
            target = cursor + period
            window = (peak_times > cursor + period * 0.55) & (peak_times < cursor + period * 1.45)
            choices = peak_times[window]
            if len(choices) == 0:
                break
            nearest = float(choices[np.argmin(np.abs(choices - target))])
            if abs(nearest - target) > period * 0.22:
                break
            chain.append(nearest)
            cursor = nearest
        if len(chain) >= 4:
            candidates.append(np.array(chain))
    if not candidates:
        return np.array([])

    def low_support(chain):
        total = 0.0
        for time in chain:
            index = int(np.clip(np.searchsorted(low_times, time), 0, len(low_rms) - 1))
            total += float(low_rms[index])
        return total / len(chain)

    best = max(candidates, key=low_support)
    return best


def residual_report(anchors, grid):
    anchors = np.asarray(anchors, dtype=np.float64)
    grid = np.asarray(grid, dtype=np.float64)
    if len(anchors) == 0 or len(grid) == 0:
        return {
            "count": 0,
            "median_abs_ms": None,
            "p95_abs_ms": None,
            "slope_ms_per_s": None,
            "pass": False,
            "times": [],
            "residuals_ms": [],
        }
    residuals = []
    kept_times = []
    for time in anchors:
        nearest = float(grid[np.argmin(np.abs(grid - time))])
        residual_ms = (time - nearest) * 1000.0
        # Drop events that are clearly a different subdivision or a false peak.
        if abs(residual_ms) <= 80.0:
            residuals.append(residual_ms)
            kept_times.append(float(time))
    residuals = np.array(residuals, dtype=np.float64)
    kept_times = np.array(kept_times, dtype=np.float64)
    if len(residuals) < 12:
        return {
            "count": int(len(residuals)),
            "median_abs_ms": None if len(residuals) == 0 else float(np.median(np.abs(residuals))),
            "p95_abs_ms": None if len(residuals) == 0 else float(np.percentile(np.abs(residuals), 95)),
            "slope_ms_per_s": None,
            "pass": False,
            "times": kept_times.tolist(),
            "residuals_ms": residuals.tolist(),
        }
    slope = float(np.polyfit(kept_times, residuals, 1)[0])
    median_abs = float(np.median(np.abs(residuals)))
    p95 = float(np.percentile(np.abs(residuals), 95))
    passed = median_abs <= ANCHOR_MEDIAN_MS and p95 <= ANCHOR_P95_MS and abs(slope) <= 0.20
    return {
        "count": int(len(residuals)),
        "median_abs_ms": median_abs,
        "p95_abs_ms": p95,
        "slope_ms_per_s": slope,
        "pass": passed,
        "times": kept_times.tolist(),
        "residuals_ms": residuals.tolist(),
    }


def _window_rms(mono, sr, time, half=0.08):
    start = max(0, int((time - half) * sr))
    stop = min(len(mono), int((time + half) * sr))
    if stop <= start:
        return 0.0
    segment = mono[start:stop]
    return float(np.sqrt(np.mean(segment * segment)))


def classify_beats(mono, sr, grid, anchor_times):
    anchors = np.asarray(anchor_times, dtype=np.float64)
    rows = []
    for time in grid:
        rms = _window_rms(mono, sr, time)
        if len(anchors):
            distance = float(np.min(np.abs(anchors - time)))
        else:
            distance = 999.0
        if rms < 0.008 and distance > 0.05:
            status = "extrapolated"
            evidence = "silence_no_transient"
            confidence = 0.5
        elif distance <= 0.04:
            status = "observed"
            evidence = "independent_transient_within_40ms"
            confidence = 0.86
        else:
            status = "grid"
            evidence = "constant_grid_through_musical_energy"
            confidence = 0.72
        rows.append((status, evidence, confidence, rms))
    return rows


def meter_analysis(low_rms, low_times, beat_times):
    values = []
    for time in beat_times:
        index = int(np.clip(np.searchsorted(low_times, time), 0, len(low_rms) - 1))
        a = max(0, index - 2)
        b = min(len(low_rms), index + 6)
        values.append(float(np.max(low_rms[a:b])))
    values = np.array(values)
    candidates = []
    for beats_per_bar in (2, 3, 4):
        if len(values) < beats_per_bar * 4:
            continue
        phase_means = []
        for phase in range(beats_per_bar):
            phase_means.append(float(values[phase::beats_per_bar].mean()))
        phase_means = np.array(phase_means)
        order = list(np.argsort(phase_means)[::-1])
        best = int(order[0])
        margin = float(phase_means[best] - phase_means[order[1]]) / (float(phase_means.mean()) + 1e-9)
        thirds = []
        cuts = [0, len(values) // 3, 2 * len(values) // 3, len(values)]
        for left, right in zip(cuts, cuts[1:]):
            part = values[left:right]
            if len(part) < beats_per_bar:
                continue
            means = [float(part[phase::beats_per_bar].mean()) for phase in range(beats_per_bar)]
            thirds.append(int(np.argmax(means)))
        consistent = len(set(thirds)) == 1 and len(thirds) == 3
        candidates.append({
            "beats_per_bar": beats_per_bar,
            "downbeat_phase": best,
            "phase_means": [round(float(item), 6) for item in phase_means],
            "margin": round(margin, 4),
            "thirds_argmax": thirds,
            "consistent_across_thirds": consistent,
        })
    resolved = None
    for candidate in candidates:
        if candidate["consistent_across_thirds"] and candidate["margin"] >= 0.12:
            if resolved is None or candidate["margin"] > resolved["margin"]:
                resolved = candidate
    return {
        "status": "resolved" if resolved else "unresolved",
        "selected": resolved,
        "candidates": candidates,
        "confidence": 0.7 if resolved else 0.28,
    }


def segment_sections(mono, sr, duration):
    hop = int(0.50 * sr)
    count = max(1, len(mono) // hop)
    rms = np.array([
        float(np.sqrt(np.mean(mono[i * hop:(i + 1) * hop] ** 2)))
        for i in range(count)
    ])
    smooth = _smooth(rms, 5)
    cuts = [0]
    index = 0
    while index < count:
        end = index + 8
        if end >= count:
            break
        base = float(np.median(smooth[index:end]))
        found = None
        for cursor in range(end, count - 4):
            recent = float(np.median(smooth[cursor:cursor + 4]))
            if abs(recent - base) >= 0.012 and abs(recent - base) / (abs(base) + 1e-6) >= 0.18:
                if cursor - index >= 8:
                    found = cursor
                    break
        if found is None:
            break
        cuts.append(found)
        index = found
    # Trailing silence cut.
    silent = np.where(smooth < 0.008)[0]
    if len(silent):
        run_start = int(silent[0])
        for position in silent:
            if position >= run_start and smooth[position] < 0.008:
                continue
            run_start = int(position)
        if count - run_start >= 2 and run_start not in cuts and run_start > cuts[-1]:
            cuts.append(run_start)
    boundaries = [0.0]
    for cut in cuts[1:]:
        boundaries.append(min(duration, cut * 0.5))
    boundaries.append(float(duration))
    cleaned = [boundaries[0]]
    for value in boundaries[1:]:
        if value - cleaned[-1] < 1.0 and value < duration - 1e-6:
            continue
        cleaned.append(value)
    cleaned[0] = 0.0
    cleaned[-1] = float(duration)
    rounded = [round(float(value), 6) for value in cleaned]
    rounded[0] = 0.0
    rounded[-1] = round(float(duration), 6)
    levels = []
    for start, end in zip(cleaned, cleaned[1:]):
        a = min(len(rms) - 1, int(start / 0.5))
        b = max(a + 1, min(len(rms), int(math.ceil(end / 0.5))))
        levels.append(float(np.mean(rms[a:b])))
    reference = float(np.median([level for level in levels if level >= 0.008] or levels))
    sections = []
    used = {}
    for number, ((start, end), level) in enumerate(zip(zip(rounded, rounded[1:]), levels), start=1):
        if level < 0.008:
            label = "trailing_silence" if end >= duration - 0.05 else "silence"
        elif start <= 0.05 and level <= reference:
            label = "opening_texture"
        elif end >= duration - 0.05 and level < reference * 0.85:
            label = "closing_texture"
        elif level >= reference * 1.15:
            label = "higher_energy"
        elif level <= reference * 0.85:
            label = "reduced_energy"
        else:
            label = "mid_energy"
        used[label] = used.get(label, 0) + 1
        if used[label] > 1:
            label = "%s_%d" % (label, used[label])
        confidence = 0.45 if label.startswith("silence") or label.startswith("trailing") else 0.58
        sections.append({
            "id": "section_%02d" % number,
            "label": label,
            "start_seconds": float(start),
            "end_seconds": float(end),
            "start_frame": contract.inclusive_start_frame(float(start)),
            "end_frame_exclusive": contract.exclusive_end_frame(float(end)),
            "confidence": confidence,
            "repeat_group": None,
            "mean_rms": round(level, 6),
        })
    return sections


def assign_repeat_groups(mono, sr, sections):
    if len(sections) < 2:
        return
    bands = [(40, 120), (120, 400), (400, 1200), (1200, 3000), (3000, 8000)]
    features = []
    for section in sections:
        start = int(section["start_seconds"] * sr)
        stop = max(start + 1, int(section["end_seconds"] * sr))
        segment = mono[start:stop]
        vector = []
        for low, high in bands:
            filtered = signal.sosfiltfilt(
                signal.butter(2, [low, min(high, sr / 2 - 50)], btype="bandpass", fs=sr, output="sos"),
                segment,
            )
            vector.append(float(np.sqrt(np.mean(filtered * filtered))))
        features.append(np.array(vector))
    features = [item / (np.linalg.norm(item) + 1e-9) for item in features]
    group_index = 0
    assigned = [None] * len(sections)
    for left in range(len(sections)):
        if assigned[left] is not None:
            continue
        members = [left]
        for right in range(left + 1, len(sections)):
            duration_left = sections[left]["end_seconds"] - sections[left]["start_seconds"]
            duration_right = sections[right]["end_seconds"] - sections[right]["start_seconds"]
            if duration_left <= 0 or abs(duration_left - duration_right) / duration_left > 0.25:
                continue
            cosine = float(np.dot(features[left], features[right]))
            others = [
                float(np.dot(features[left], features[other]))
                for other in range(len(sections))
                if other not in (left, right)
            ]
            typical = float(np.median(others)) if others else 0.0
            if cosine >= 0.995 and cosine - typical >= 0.02:
                members.append(right)
        if len(members) >= 2:
            group_index += 1
            name = "repeat_%02d" % group_index
            for member in members:
                assigned[member] = name
                sections[member]["repeat_group"] = name


def vocal_candidates(mono, sr, duration):
    """Pitch-strength regions only. These are not listening-confirmed vocals or lyrics."""
    filtered = signal.sosfiltfilt(
        signal.butter(4, [90.0, 900.0], btype="bandpass", fs=sr, output="sos"),
        mono,
    )
    hop = int(0.20 * sr)
    width = int(0.08 * sr)
    lag_min = int(sr / 450.0)
    lag_max = int(sr / 85.0)
    flags = []
    times = []
    count = max(0, (len(filtered) - width) // hop)
    for index in range(count):
        start = index * hop
        segment = filtered[start:start + width]
        times.append(start / float(sr))
        segment = segment - float(segment.mean())
        energy = float(np.dot(segment, segment))
        if energy < 1e-4:
            flags.append(False)
            continue
        size = 1 << int(math.ceil(math.log2(width * 2)))
        spectrum = np.fft.rfft(segment, size)
        correlation = np.fft.irfft(spectrum * np.conj(spectrum), size)
        peak = float(correlation[lag_min:lag_max].max()) / (float(correlation[0]) + 1e-12)
        flags.append(peak >= 0.55)
    regions = []
    start = None
    for index, flag in enumerate(flags):
        if flag and start is None:
            start = index
        if not flag and start is not None:
            regions.append((start, index))
            start = None
    if start is not None:
        regions.append((start, len(flags)))
    merged = []
    for begin, end in regions:
        start_t = float(times[begin])
        end_index = min(end, len(times) - 1)
        end_t = float(times[end_index]) + 0.08
        if end_t - start_t < 0.45:
            continue
        if merged and start_t - merged[-1][1] <= 0.35:
            merged[-1] = (merged[-1][0], max(merged[-1][1], end_t))
        else:
            merged.append((start_t, end_t))
    phrases = []
    for number, (start_t, end_t) in enumerate(merged, start=1):
        end_t = min(float(duration), end_t)
        start_t = round(start_t, 6)
        end_t = round(end_t, 6)
        if end_t - start_t < 0.40:
            continue
        phrases.append({
            "id": "phrase_%02d" % number,
            "start_seconds": start_t,
            "end_seconds": end_t,
            "start_frame": contract.inclusive_start_frame(start_t),
            "end_frame_exclusive": contract.exclusive_end_frame(end_t),
            "text": None,
            "words": None,
            "status": "unverified_acoustic_candidate",
            "confidence": 0.3,
            "note": (
                "Pitch strength in 90-900 Hz. Not confirmed by listening. "
                "May be an instrumental melody. No lyric text and no mouth index."
            ),
        })
    return phrases


def _round_beat_time(time_seconds, sample_rate, sample_count):
    stored = round(float(time_seconds), 6)
    if stored < 0:
        stored = 0.0
    sample_index = int(round(stored * sample_rate))
    sample_index = max(0, min(sample_count - 1, sample_index))
    return stored, sample_index


def assemble_document(mono, sr, grid, beat_rows, sections, phrases, tempo_block, meter, analysis, source):
    duration = len(mono) / float(sr)
    beats = []
    max_quant = 0.0
    for index, (time_seconds, (status, evidence, confidence, _rms)) in enumerate(zip(grid, beat_rows)):
        stored, sample_index = _round_beat_time(time_seconds, sr, len(mono))
        frame = contract.nearest_frame(stored)
        error = contract.quantization_error(stored)
        max_quant = max(max_quant, abs(error))
        beats.append({
            "beat_index": index,
            "time_seconds": stored,
            "sample_index": sample_index,
            "frame": frame,
            "quantization_error_seconds": round(error, 6),
            "bar_index": None,
            "beat_in_bar": None,
            "human_bar": None,
            "is_downbeat": None,
            "confidence": confidence,
            "status": status,
            "evidence": evidence,
        })
    if meter["status"] == "resolved" and meter["selected"] is not None:
        beats_per_bar = int(meter["selected"]["beats_per_bar"])
        phase = int(meter["selected"]["downbeat_phase"])
        for beat in beats:
            position = (beat["beat_index"] - phase) % beats_per_bar
            # Beats before the first resolved downbeat stay unmarked.
            if beat["beat_index"] < phase:
                continue
            beat["beat_in_bar"] = position + 1
            beat["bar_index"] = (beat["beat_index"] - phase) // beats_per_bar
            beat["human_bar"] = beat["bar_index"] + 1
            beat["is_downbeat"] = position == 0
    for section in sections:
        section.pop("mean_rms", None)
    document = {
        "schema_version": contract.SCHEMA_VERSION,
        "fps": contract.FPS,
        "time_origin": "decoded_playback_start",
        "frame_rounding": {
            "index_base": 0,
            "rule": "half_up",
            "formula": "floor(time_seconds * fps + 0.5), snapping values within 1e-8 of n+0.5 onto that half",
            "exclusive_end": "ceil(duration_seconds * fps)",
            "section_start": "floor(start_seconds * fps), exact boundaries belong to the later section",
        },
        "beat_index_convention": {
            "beat_index": "zero-based musical beat for animation; beat 0 is the first beat in the map, not song time 0",
            "bar_index": "zero-based bar, null when the downbeat is unresolved",
            "beat_in_bar": "one-based beat inside the bar, null when unresolved",
            "human_bar": "one-based bar number, null when unresolved",
            "is_downbeat": "true, false, or null; null means the downbeat was not established",
        },
        "source": source,
        "analysis": analysis,
        "tempo": tempo_block,
        "meter_segments": [{
            "start_seconds": 0.0,
            "end_seconds": round(duration, 6),
            "beats_per_bar": None if meter["status"] != "resolved" else meter["selected"]["beats_per_bar"],
            "downbeat_phase_beat_index": None if meter["status"] != "resolved" else meter["selected"]["downbeat_phase"],
            "status": "provisional" if meter["status"] != "resolved" else "resolved",
            "confidence": meter["confidence"],
            "candidates": meter["candidates"],
        }],
        "beats": beats,
        "sections": sections,
        "vocal_phrases": phrases,
        "uncertainty": [],
        "validation_summary": {
            "quantization_max_abs_seconds": round(max_quant, 6),
            "listening": False,
            "transcription": "not_performed",
            "mouth_index_assigned": False,
        },
        "b02_bridge": {},
    }
    return document


def bridge_report(document):
    tempo = document["tempo"]
    times = [beat["time_seconds"] for beat in document["beats"]]
    report = {
        "existing_builder": "scripts/after_effects/library_support.jsx beatFrame(beat, bpm, fps) = round(beat * fps * 60 / bpm)",
        "existing_builder_assumes_beat_zero_at_time_zero": True,
        "existing_builder_modified": False,
        "song_beat_zero_seconds": times[0] if times else None,
        "helper": "seconds_to_song_beat / song_beat_to_seconds interpolate the explicit timestamps",
        "out_of_range": "rejected unless extrapolate=True, which is flagged and uses only the edge interval",
    }
    if tempo.get("status") == "constant" and tempo.get("primary_bpm"):
        bpm = float(tempo["primary_bpm"])
        naive = [contract.b02_beat_to_seconds(index, bpm) for index in range(len(times))]
        delta = [abs(actual - guess) for actual, guess in zip(times, naive)]
        report.update({
            "fixed_bpm_can_approximate_this_map": True,
            "approximation_bpm": bpm,
            "max_abs_error_vs_beat_zero_at_time_zero_seconds": round(max(delta) if delta else 0.0, 6),
            "caveat": (
                "The fixed-BPM builder has no time origin. Any non-zero first beat, "
                "and any later tempo change, is outside that formula. BS02-C should "
                "place events from these timestamps instead of from bpm alone."
            ),
        })
    else:
        report.update({
            "fixed_bpm_can_approximate_this_map": False,
            "caveat": (
                "Tempo is not a single constant grid. The BS01-B02 builder cannot "
                "represent it. BS02-C needs absolute beat timestamps."
            ),
        })
    report["minimum_bs02c_extension"] = (
        "Read song_timing.json beats[].time_seconds and place each choreography event "
        "with an absolute start time. Do not call beatFrame() for song sync. Keep the "
        "existing action comps, channels, and fixed blink width unchanged."
    )
    return report


def analyse_mono(mono, sr, source, analysis_meta):
    duration = len(mono) / float(sr)
    flux_times, flux = spectral_flux(mono, sr)
    low_times, low_onset, low_rms = low_band_onset(mono, sr)
    high_times, high_rms = high_band_envelope(mono, sr)
    candidates = []
    candidates.extend(collect_candidates(flux, flux_times, "spectral_flux"))
    candidates.extend(collect_candidates(low_onset, low_times, "low_band_onset"))
    _normalize_candidate_scores(candidates)
    chosen = select_tactus(candidates)
    low_local = _local_max(low_onset, max(1, int(round(0.012 / np.median(np.diff(low_times))))))
    phase, phase_note = prefer_low_band_downpulse(
        low_local, low_times, chosen["bpm"], chosen["phase_seconds"],
    )
    period = 60.0 / float(chosen["bpm"])
    track = dynamic_beats(low_onset, low_times, period)
    variable, region_segments = regional_tempo(candidates, low_local, low_times, duration)
    # Anchors come from the onset family that did not set the grid phase.
    if chosen["method"] == "spectral_flux":
        anchor_chain = rising_edges(low_times, low_onset, refractory=period * 0.72)
    else:
        anchor_chain = rising_edges(high_times, high_rms, refractory=period * 0.55)
    if variable:
        grid = grid_from_segments(region_segments, duration)
        if len(grid) < 4:
            grid = constant_grid(chosen["bpm"], phase, duration)
            variable = False
        else:
            tempo_block = {
                "primary_bpm": None,
                "alternatives": _alternatives(candidates, chosen),
                "status": "variable",
                "confidence": 0.6,
                "tempo_segments": region_segments,
                "phase_origin_seconds": round(float(grid[0]), 6),
                "phase_note": "windowed tempo candidates disagree; piecewise grid, not a single BPM",
            }
    if not variable:
        grid = constant_grid(chosen["bpm"], phase, duration)
        preview = residual_report(anchor_chain, grid)
        confidence = 0.84 if preview["pass"] and (preview["median_abs_ms"] or 99) <= 15 else 0.62
        tempo_block = {
            "primary_bpm": round(float(chosen["bpm"]), 4),
            "alternatives": _alternatives(candidates, chosen),
            "status": "constant",
            "confidence": confidence,
            "tempo_segments": [{
                "start_seconds": 0.0,
                "end_seconds": round(duration, 6),
                "bpm": round(float(chosen["bpm"]), 4),
                "phase_origin_seconds": round(float(phase), 6),
                "confidence": confidence,
            }],
            "phase_origin_seconds": round(float(phase), 6),
            "phase_note": phase_note,
        }
        tempo_block["anchor_check"] = {
            key: preview[key]
            for key in ("count", "median_abs_ms", "p95_abs_ms", "slope_ms_per_s", "pass")
        }
    residuals = residual_report(anchor_chain if len(anchor_chain) else track, grid)
    beat_rows = classify_beats(mono, sr, grid, residuals["times"] or anchor_chain.tolist())
    meter = meter_analysis(low_rms, low_times, grid)
    sections = segment_sections(mono, sr, duration)
    assign_repeat_groups(mono, sr, sections)
    phrases = vocal_candidates(mono, sr, duration)
    source = dict(source)
    source["sample_rate"] = int(sr)
    source["sample_count"] = int(len(mono))
    source["duration_seconds"] = round(duration, 9)
    source.setdefault("channels", 1)
    analysis = dict(analysis_meta)
    analysis["methods"] = [
        {
            "name": "spectral_flux_autocorrelation",
            "role": "tempo candidates from positive spectral-flux change",
            "window": "hann 1024",
            "hop_samples": 256,
        },
        {
            "name": "low_band_onset_comb",
            "role": "tempo candidates and tactus phase; a half-period shift is kept only when the low-band off-pulse is stronger",
            "band_hz": [40, 160],
            "hop_samples": 256,
        },
        {
            "name": "independent_onset_anchors",
            "role": "anchors from the onset family that did not set the grid: low-band rising edges when the grid method is spectral flux, otherwise high-band envelope peaks",
            "highpass_hz": 1500,
            "selected_anchor_family": "low_band_onset" if chosen["method"] == "spectral_flux" else "high_band_envelope",
        },
        {
            "name": "regional_tempo_windows",
            "role": "piecewise tempo only when window tempos still disagree by more than 8 percent after subdivision promotion and folding into the 70-160 BPM tactus band",
        },
        {
            "name": "pitch_strength_vocal_candidates",
            "role": "provisional 90-900 Hz pitch-strength intervals; text is null and listening is not performed",
        },
    ]
    document = assemble_document(
        mono, sr, grid, beat_rows, sections, phrases, tempo_block, meter, analysis, source,
    )
    summary = document["validation_summary"]
    summary.update({
        "anchor_count": residuals["count"],
        "anchor_median_abs_ms": residuals["median_abs_ms"],
        "anchor_p95_abs_ms": residuals["p95_abs_ms"],
        "anchor_residual_slope_ms_per_s": residuals["slope_ms_per_s"],
        "anchors_pass": residuals["pass"],
        "anchor_times_seconds": [round(value, 6) for value in residuals["times"]],
        "meter_status": meter["status"],
        "beat_count": len(document["beats"]),
        "observed_beats": sum(1 for beat in document["beats"] if beat["status"] == "observed"),
        "grid_beats": sum(1 for beat in document["beats"] if beat["status"] == "grid"),
        "extrapolated_beats": sum(1 for beat in document["beats"] if beat["status"] == "extrapolated"),
        "section_count": len(document["sections"]),
        "vocal_phrase_count": len(document["vocal_phrases"]),
        "dynamic_track_beats": int(len(track)),
        "dynamic_track_intervals_disagree": bool(halves_disagree(track)) if len(track) else None,
    })
    flags = []
    if meter["status"] != "resolved":
        flags.append("meter_and_downbeat_unresolved")
    if not residuals["pass"]:
        flags.append("independent_anchor_tolerance_not_met")
    flags.append("vocal_text_unknown")
    flags.append("vocal_not_confirmed_by_listening")
    flags.append("no_lyric_transcription")
    if any(beat["status"] == "extrapolated" for beat in document["beats"]):
        flags.append("grid_extended_across_silence")
    if tempo_block["status"] != "constant":
        flags.append("tempo_not_constant")
    if abs(float(document["beats"][0]["time_seconds"])) > 0.001:
        flags.append("first_beat_is_not_at_decoded_time_zero")
    document["uncertainty"] = flags
    document["b02_bridge"] = bridge_report(document)
    errors = contract.validate_timing_document(document)
    if errors:
        raise RuntimeError("timing document failed validation: " + "; ".join(errors[:12]))
    return document


def _alternatives(candidates, chosen):
    rows = []
    seen = []
    for item in sorted(candidates, key=lambda candidate: -candidate["score"]):
        bpm = round(float(item["bpm"]), 3)
        if any(abs(bpm - previous) < 0.8 for previous in seen):
            continue
        seen.append(bpm)
        role = "selected" if abs(item["bpm"] - chosen["bpm"]) < 0.2 and item["method"] == chosen["method"] else "alternative"
        if role != "selected" and chosen["bpm"] > 0:
            ratio = item["bpm"] / chosen["bpm"]
            if 1.9 <= ratio <= 2.1:
                role = "double_time_or_subdivision"
            elif 0.45 <= ratio <= 0.55:
                role = "half_time"
        rows.append({
            "bpm": bpm,
            "score": round(float(item["score"]), 6),
            "method": item["method"],
            "phase_seconds": round(float(item["phase_seconds"]), 6),
            "role": role,
        })
        if len(rows) >= 8:
            break
    return rows


def resolve_song_path(explicit):
    if explicit:
        return Path(explicit).expanduser()
    env = os.environ.get("BABYSHARK_SONG")
    if env:
        return Path(env).expanduser()
    return Path.home() / "Desktop" / DEFAULT_NAME


def build_source(path, probe, stereo):
    stream = probe["streams"][0]
    fmt = probe["format"]
    sample_count = int(stereo.shape[0])
    sample_rate = int(stream["sample_rate"])
    duration = sample_count / float(sample_rate)
    container_duration = float(fmt.get("duration") or stream.get("duration") or 0)
    start_time = float(fmt.get("start_time") or stream.get("start_time") or 0)
    chapters = []
    for chapter in probe.get("chapters") or []:
        tags = chapter.get("tags") or {}
        chapters.append({
            "start_seconds": float(chapter.get("start_time") or 0),
            "end_seconds": float(chapter.get("end_time") or 0),
            "title": tags.get("title"),
        })
    return {
        "sha256": sha256_file(path),
        "filename": path.name,
        "sample_rate": sample_rate,
        "channels": int(stereo.shape[1]),
        "sample_count": sample_count,
        "duration_seconds": round(duration, 9),
        "container_duration_seconds": container_duration,
        "container_start_time_seconds": start_time,
        "codec": stream.get("codec_name"),
        "file_size_bytes": int(path.stat().st_size),
        "container_chapters": chapters,
        "initial_padding_samples": int(stream["initial_padding"]) if stream.get("initial_padding") is not None else None,
        "encoder_delay_note": (
            "Decoded PCM length matches the ffprobe stream duration. "
            "container_start_time_seconds is a container timestamp, not leading silence "
            "in the decoded samples. Canonical time 0 is the first decoded sample. "
            "The master was not trimmed, normalized, or time-stretched."
        ),
    }


def write_outputs(document, directory):
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / "song_timing.json"
    path.write_text(json.dumps(document, indent=2, sort_keys=False) + "\n")
    contract.export_tables(document, directory)
    return path


def main(argv=None):
    parser = argparse.ArgumentParser(description="Build a BS02-A song timing map from a local MP3.")
    parser.add_argument("--song", help="Override BABYSHARK_SONG and the Desktop default.")
    parser.add_argument("--out", required=True, help="Private staging directory.")
    parser.add_argument("--expect-sha256", default=EXPECTED_SHA256)
    args = parser.parse_args(argv)
    song = resolve_song_path(args.song)
    if not song.is_file():
        print("STOP missing input: %s" % song)
        print("Set BABYSHARK_SONG or pass --song. No substitute track was used.")
        return 2
    digest = sha256_file(song)
    if digest != args.expect_sha256:
        print("STOP hash mismatch")
        print("path %s" % song)
        print("actual %s" % digest)
        print("expected %s" % args.expect_sha256)
        return 2
    probe = probe_media(song)
    stereo = decode_pcm(song)
    mono = stereo.mean(axis=1)
    source = build_source(song, probe, stereo)
    # Duration and sample count of the document follow the mono decode, which has
    # one sample per stereo frame. Restore the stereo channel count.
    source["channels"] = int(stereo.shape[1])
    source["sample_count"] = int(stereo.shape[0])
    source["duration_seconds"] = round(stereo.shape[0] / float(source["sample_rate"]), 9)
    analysis = {
        "local_input_path": str(song.resolve()),
        "python": sys.version.split()[0],
        "numpy": np.__version__,
        "scipy": __import__("scipy").__version__,
        "ffmpeg": tool_version("ffmpeg"),
        "ffprobe": tool_version("ffprobe"),
        "decode_command": (
            "ffmpeg -v error -i <song> -map 0:a:0 -ac 2 -ar 44100 "
            "-c:a pcm_f32le -f f32le pipe:1"
        ),
        "network_transcription": False,
        "listening_performed": False,
        "tempo_measurement_ignores_container_chapters": True,
    }
    document = analyse_mono(mono, int(source["sample_rate"]), source, analysis)
    # analyse_mono rewrites sample_count from the mono buffer. Put stereo facts back.
    document["source"]["channels"] = source["channels"]
    document["source"]["sample_count"] = source["sample_count"]
    document["source"]["duration_seconds"] = source["duration_seconds"]
    document["source"]["sha256"] = source["sha256"]
    document["source"]["filename"] = source["filename"]
    document["source"]["container_duration_seconds"] = source["container_duration_seconds"]
    document["source"]["container_start_time_seconds"] = source["container_start_time_seconds"]
    document["source"]["codec"] = source["codec"]
    document["source"]["file_size_bytes"] = source["file_size_bytes"]
    document["source"]["encoder_delay_note"] = source["encoder_delay_note"]
    errors = contract.validate_timing_document(document)
    if errors:
        print("INVALID")
        for error in errors:
            print(error)
        return 1
    write_outputs(document, args.out)
    summary = document["validation_summary"]
    print("WROTE %s" % (Path(args.out) / "song_timing.json"))
    print("bpm %s status %s phase %s" % (
        document["tempo"].get("primary_bpm"),
        document["tempo"].get("status"),
        document["tempo"].get("phase_origin_seconds"),
    ))
    print("beats %s anchors %s med_ms %s p95_ms %s pass %s" % (
        summary["beat_count"], summary["anchor_count"],
        summary["anchor_median_abs_ms"], summary["anchor_p95_abs_ms"], summary["anchors_pass"],
    ))
    print("sections %s phrases %s meter %s" % (
        summary["section_count"], summary["vocal_phrase_count"], summary["meter_status"],
    ))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
