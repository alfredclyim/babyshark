"""Acoustic mouth timing for a fixed pilot window.

The isolated voice stem supplies activity, onsets, gaps, and an openness
estimate. It does not supply lyrics. Phoneme text stays null. Mouth indices
come from a mapping file that was filled in from a rendered contact sheet.
Nothing here uploads audio.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import os
import subprocess
import sys
from pathlib import Path

import numpy as np
from scipy import signal

sys.path.insert(0, str(Path(__file__).resolve().parent))
import contract


FPS = 30
SR = 44100
PILOT_START = 5.0
PILOT_END = 30.0
PILOT_FRAMES = 750
MASTER_SHA256 = "27aaa1c7809f69ddf8d940767d0e2ad672366cb21aa4685fad43497ee66636f0"
VOICES_SHA256 = "3272e88f721ed007ad8bfe65fbe07a4460afd4c6d44bb1c65ca71615b97495d9"
DRUMS_SHA256 = "552e5f3ed876aa13c7e146a445a3258209199d32070c4a0e571352a673ec4302"
STEM_NAMES = (
    "Baby Shark extended 2 - Voices.mp3",
    "Baby Shark extended 2 - Drums.mp3",
    "Baby Shark extended 2 - Bass.mp3",
    "Baby Shark extended 2 - Electro piano.mp3",
    "Baby Shark extended 2 - Glockenspiel.mp3",
    "Baby Shark extended 2 - Piano.mp3",
    "Baby Shark extended 2 - Synthesizer.mp3",
)
MASTER_NAME = "Baby shark extended 2.mp3"

# Observed on the rendered front mouths. Legacy layer names are not used.
OBSERVED_MOUTHS = (
    {
        "mouth_index": 0,
        "observed_shape": "closed thin upward curve, no teeth, no tongue, no aperture",
        "viseme_classes": ["rest", "closed"],
        "openness_rank": 0,
        "teeth": False,
        "tongue": False,
        "rounded": False,
        "legacy_layer_name": "SMILE",
        "note": "Neutral rest. The only closed shape. It is not a separate bilabial stop.",
    },
    {
        "mouth_index": 1,
        "observed_shape": "widest aperture with upper and lower teeth and a red tongue",
        "viseme_classes": ["wide_open"],
        "openness_rank": 4,
        "teeth": True,
        "tongue": True,
        "rounded": False,
        "legacy_layer_name": "WIDE_TEETH",
        "note": "Largest opening.",
    },
    {
        "mouth_index": 2,
        "observed_shape": "tall black oval, no teeth, no tongue",
        "viseme_classes": ["rounded"],
        "openness_rank": 3,
        "teeth": False,
        "tongue": False,
        "rounded": True,
        "legacy_layer_name": "OVAL",
        "note": "Closest rounded vowel. Not a tight pursed shape.",
    },
    {
        "mouth_index": 3,
        "observed_shape": "short horizontal slit, no teeth, no tongue",
        "viseme_classes": ["narrow"],
        "openness_rank": 1,
        "teeth": False,
        "tongue": False,
        "rounded": False,
        "legacy_layer_name": "NARROW",
        "note": "Small opening and the approach into a larger vowel.",
    },
    {
        "mouth_index": 4,
        "observed_shape": "shallow toothy opening; bottom edge sits lower at the corners than at the center",
        "viseme_classes": ["downturn"],
        "openness_rank": 2,
        "teeth": True,
        "tongue": False,
        "rounded": False,
        "legacy_layer_name": "DOWNTURN_TEETH",
        "note": "Measured corner drop matches a downturn. Not used for this pilot: there is no acoustic evidence for a frown.",
    },
    {
        "mouth_index": 5,
        "observed_shape": "medium crescent with upper teeth and a red tongue",
        "viseme_classes": ["smile"],
        "openness_rank": 2,
        "teeth": True,
        "tongue": True,
        "rounded": False,
        "legacy_layer_name": "SMALL_SMILE",
        "note": "Tested smile. Medium opening.",
    },
    {
        "mouth_index": 6,
        "observed_shape": "tall oval aperture with upper and lower teeth and a red interior",
        "viseme_classes": ["open"],
        "openness_rank": 3,
        "teeth": True,
        "tongue": True,
        "rounded": False,
        "legacy_layer_name": "OPEN_TEETH",
        "note": "Tall open shape, smaller than the widest mouth.",
    },
)

UNSUPPORTED_SHAPES = (
    "bilabial stop distinct from the rest curve",
    "labiodental",
    "tight rounded purse distinct from the tall oval",
    "affective frown evidence, so the existing downturn teeth stay unused",
    "tongue-tip consonant",
    "wide flat EE distinct from the narrow slit",
)


def sha256_file(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def decode_pcm(path):
    process = subprocess.run(
        [
            "ffmpeg", "-v", "error", "-i", str(path),
            "-map", "0:a:0", "-ac", "2", "-ar", str(SR),
            "-c:a", "pcm_f32le", "-f", "f32le", "pipe:1",
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )
    if process.returncode != 0:
        raise RuntimeError(process.stderr.decode("utf-8", "replace")[-2000:])
    raw = np.frombuffer(process.stdout, dtype=np.float32)
    if raw.size == 0 or raw.size % 2 != 0:
        raise RuntimeError("decoded PCM is empty or not stereo")
    return raw.reshape(-1, 2).astype(np.float32)


def probe_duration(path):
    output = subprocess.check_output(
        [
            "ffprobe", "-v", "error", "-show_entries",
            "format=duration", "-of", "json", str(path),
        ],
        text=True,
    )
    return float(json.loads(output)["format"]["duration"])


def _smooth(values, width):
    width = int(width)
    if width <= 2:
        return values
    kernel = np.hanning(width)
    kernel /= kernel.sum()
    return np.convolve(values, kernel, mode="same")


def _rms_envelope(mono, sr, hop, window):
    padded = np.pad(mono.astype(np.float64), (window, window))
    squared = padded * padded
    cumulative = np.concatenate([[0.0], np.cumsum(squared)])
    count = int(math.ceil(len(mono) / float(hop)))
    starts = np.arange(count) * hop
    ends = np.minimum(starts + window, len(padded) - 1)
    energy = np.maximum(cumulative[ends] - cumulative[starts], 0.0) / float(window)
    times = np.minimum(starts, len(mono) - 1) / float(sr)
    return times, np.sqrt(energy)


def _band_rms(mono, sr, low, high, hop):
    sos = signal.butter(4, [low, high], btype="bandpass", fs=sr, output="sos")
    filtered = signal.sosfiltfilt(sos, mono.astype(np.float64))
    return _rms_envelope(filtered, sr, hop, hop * 2)


def _spectral_flux(mono, sr, hop):
    window = 1024
    if len(mono) < window * 2:
        times = np.arange(0, len(mono), hop) / float(sr)
        return times, np.zeros(len(times))
    noverlap = window - hop
    _freqs, times, spectrum = signal.stft(
        mono.astype(np.float64), fs=sr, window="hann", nperseg=window,
        noverlap=noverlap, boundary=None, padded=False,
    )
    magnitude = np.abs(spectrum)
    delta = np.diff(np.log1p(magnitude), axis=1)
    delta[delta < 0] = 0
    flux = delta.mean(axis=0)
    flux = _smooth(flux, max(1, int(round(0.02 * sr / hop))))
    return times[1:], flux


def _sample_at(times, values, stamps):
    if len(times) == 0:
        return np.zeros(len(stamps))
    return np.interp(stamps, times, values, left=values[0], right=values[-1])


def _hysteresis_mask(envelope, high, low):
    voiced = np.zeros(len(envelope), dtype=bool)
    state = False
    for index, value in enumerate(envelope):
        if not state and value >= high:
            state = True
        elif state and value < low:
            state = False
        voiced[index] = state
    return voiced


def _runs(mask):
    runs = []
    start = None
    for index, flag in enumerate(mask):
        if flag and start is None:
            start = index
        if start is not None and (not flag or index == len(mask) - 1):
            end = index if not flag else index + 1
            if end > start:
                runs.append((start, end))
            start = None
    return runs


def _peak_indices(values, minimum, distance):
    peaks = []
    last = -10 ** 9
    for index in range(1, len(values) - 1):
        if values[index] < minimum:
            continue
        if values[index] < values[index - 1] or values[index] < values[index + 1]:
            continue
        if index - last < distance:
            if values[index] > values[last]:
                peaks[-1] = index
                last = index
            continue
        peaks.append(index)
        last = index
    return peaks


def analyze_excerpt(stereo, sr, pilot_start):
    """Measure voice activity on one excerpt. Time zero is the excerpt start."""
    stereo = np.asarray(stereo, dtype=np.float64)
    left = stereo[:, 0]
    right = stereo[:, 1] if stereo.shape[1] > 1 else left
    mid = 0.5 * (left + right)
    side = 0.5 * (left - right)
    hop = 256
    times, rms = _rms_envelope(mid, sr, hop, 1024)
    _band_times, vocal = _band_rms(mid, sr, 300.0, 3400.0, hop)
    vocal = _sample_at(_band_times, vocal, times)
    _low_times, low = _band_rms(mid, sr, 300.0, 1200.0, hop)
    _high_times, high = _band_rms(mid, sr, 1500.0, 4000.0, hop)
    low = _sample_at(_low_times, low, times)
    high = _sample_at(_high_times, high, times)
    flux_times, flux = _spectral_flux(mid, sr, hop)
    flux = _sample_at(flux_times, flux, times)
    _side_times, side_rms = _rms_envelope(side, sr, hop, 1024)
    side_rms = _sample_at(_side_times, side_rms, times)
    brightness = high / (high + low + 1e-9)
    quiet = float(np.percentile(vocal, 20))
    loud = float(np.percentile(vocal, 95))
    high_threshold = max(quiet * 8.0, loud * 0.16, 1e-4)
    low_threshold = high_threshold * 0.42
    voiced = _hysteresis_mask(vocal, high_threshold, low_threshold)
    # Drop voiced blips shorter than 70 ms and fill holes shorter than 50 ms.
    min_voice = max(1, int(round(0.07 * sr / hop)))
    min_hole = max(1, int(round(0.05 * sr / hop)))
    for start, end in _runs(voiced):
        if end - start < min_voice:
            voiced[start:end] = False
    for start, end in _runs(~voiced):
        if end - start < min_hole and start > 0 and end < len(voiced):
            voiced[start:end] = True
    voiced_values = vocal[voiced] if voiced.any() else vocal
    reference = float(np.percentile(voiced_values, 90)) if voiced_values.size else loud
    reference = max(reference, 1e-6)
    openness = np.clip(0.62 * np.clip(vocal / reference, 0.0, 1.35) / 1.35 + 0.38 * brightness, 0.0, 1.0)
    side_ratio = side_rms / (np.maximum(vocal, 1e-8))
    flux_scale = float(np.percentile(flux[voiced], 90)) if voiced.any() else float(np.percentile(flux, 90))
    flux_scale = max(flux_scale, 1e-8)
    onset_floor = flux_scale * 0.45
    distance = max(1, int(round(0.15 * sr / hop)))
    onsets = []
    for start, end in _runs(voiced):
        local = flux[start:end]
        for peak in _peak_indices(local, onset_floor, distance):
            onsets.append(start + peak)
    frame_count = int(round((len(mid) / float(sr)) * FPS))
    centers = (np.arange(frame_count) + 0.5) / float(FPS)
    frame_rows = []
    for frame, center in enumerate(centers):
        frame_rows.append({
            "frame": frame,
            "clip_seconds": round(float(center), 6),
            "absolute_seconds": round(float(pilot_start + center), 6),
            "rms": round(float(_sample_at(times, vocal, [center])[0]), 6),
            "openness": round(float(_sample_at(times, openness, [center])[0]), 6),
            "brightness": round(float(_sample_at(times, brightness, [center])[0]), 6),
            "flux": round(float(_sample_at(times, flux, [center])[0]), 6),
            "side_to_mid": round(float(_sample_at(times, side_ratio, [center])[0]), 6),
            "voiced": bool(_sample_at(times, voiced.astype(np.float64), [center])[0] >= 0.5),
        })
    return {
        "sample_rate": sr,
        "hop": hop,
        "times": times,
        "vocal": vocal,
        "openness": openness,
        "brightness": brightness,
        "flux": flux,
        "side_ratio": side_ratio,
        "voiced": voiced,
        "onsets": onsets,
        "high_threshold": high_threshold,
        "low_threshold": low_threshold,
        "onset_floor": onset_floor,
        "quiet": quiet,
        "loud": loud,
        "frames": frame_rows,
        "pilot_start": pilot_start,
    }


def _time_of(analysis, index):
    times = analysis["times"]
    return float(times[max(0, min(len(times) - 1, index))])


def _subruns(start, end, flags):
    cursor = start
    while cursor < end:
        flag = bool(flags[cursor])
        nxt = cursor + 1
        while nxt < end and bool(flags[nxt]) == flag:
            nxt += 1
        yield cursor, nxt, flag
        cursor = nxt


def segments_from_analysis(analysis):
    """Continuous clip-time segments before mouth shaping."""
    times = analysis["times"]
    voiced = analysis["voiced"]
    vocal = analysis["vocal"]
    duration = float(analysis["frames"][-1]["clip_seconds"] + 0.5 / FPS) if analysis["frames"] else 0.0
    hop_seconds = analysis["hop"] / float(analysis["sample_rate"])
    low = vocal < analysis["low_threshold"]
    breath_floor = max(analysis["quiet"] * 3.0, analysis["high_threshold"] * 0.35)
    pieces = []
    for start, end in _runs(~voiced):
        for left, right, hot in _subruns(start, end, vocal >= breath_floor):
            span = (right - left) * hop_seconds
            kind = "breath" if hot and 0.12 <= span <= 0.70 else "rest"
            pieces.append((left, right, kind))
    for start, end in _runs(voiced):
        for left, right, dipped in _subruns(start, end, low):
            span = (right - left) * hop_seconds
            if dipped and span >= 0.06:
                pieces.append((left, right, "closure"))
                continue
            cuts = [left] + [index for index in analysis["onsets"] if left < index < right] + [right]
            for cut_left, cut_right in zip(cuts, cuts[1:]):
                if cut_right > cut_left:
                    pieces.append((cut_left, cut_right, "syllable"))
    pieces.sort(key=lambda item: (item[0], item[1]))
    segments = []
    for start, end, kind in pieces:
        clip_start = _time_of(analysis, start)
        clip_end = _time_of(analysis, end) if end < len(times) else duration
        if clip_end <= clip_start:
            clip_end = min(duration, clip_start + hop_seconds)
        window = slice(start, max(start + 1, end))
        segments.append({
            "kind": kind,
            "clip_start": clip_start,
            "clip_end": min(duration, clip_end),
            "openness": float(np.median(analysis["openness"][window])),
            "brightness": float(np.median(analysis["brightness"][window])),
            "flux": float(np.max(analysis["flux"][window])),
            "rms": float(np.mean(analysis["vocal"][window])),
            "peak": float(np.max(analysis["vocal"][window])),
            "side_to_mid": float(np.median(analysis["side_ratio"][window])),
            "onset": kind == "syllable",
        })
    if not segments:
        segments.append({
            "kind": "rest", "clip_start": 0.0, "clip_end": duration,
            "openness": 0.0, "brightness": 0.0, "flux": 0.0, "rms": 0.0,
            "peak": 0.0, "side_to_mid": 0.0, "onset": False,
        })
    return segments


def load_mapping(path):
    with open(path, "r", encoding="utf-8") as handle:
        data = json.load(handle)
    required = (
        "rest_index", "closed_index", "narrow_index", "rounded_index",
        "smile_index", "downturn_index", "open_index", "wide_index",
    )
    for key in required:
        value = int(data[key])
        if value < 0 or value > 6:
            raise ValueError("mapping %s is outside 0-6" % key)
        data[key] = value
    return data


def vowel_choice(openness, brightness, mapping):
    """Map an acoustic openness estimate to one existing mouth. Approximate only."""
    if openness < 0.34:
        return mapping["narrow_index"], "narrow"
    if openness < 0.58:
        if brightness < 0.46:
            return mapping["rounded_index"], "rounded"
        return mapping["smile_index"], "smile"
    if openness < 0.80:
        return mapping["open_index"], "open"
    return mapping["wide_index"], "wide_open"


def _append_piece(pieces, start, end, index, viseme, kind, source):
    if end <= start:
        return
    if pieces and pieces[-1]["mouth_index"] == index and pieces[-1]["kind"] == kind and abs(pieces[-1]["clip_end"] - start) < 1e-6:
        pieces[-1]["clip_end"] = end
        return
    piece = dict(source)
    piece.update({
        "clip_start": start,
        "clip_end": end,
        "mouth_index": int(index),
        "viseme_class": viseme,
        "kind": kind,
    })
    pieces.append(piece)


def shape_segments(segments, mapping):
    """Hold one vowel per syllable. Short attacks only into the larger mouths."""
    shaped = []
    large = {mapping["wide_index"], mapping["open_index"]}
    for segment in segments:
        start = float(segment["clip_start"])
        end = float(segment["clip_end"])
        kind = segment["kind"]
        if kind in ("rest", "breath"):
            viseme = "rest" if kind == "rest" else "breath"
            _append_piece(shaped, start, end, mapping["rest_index"], viseme, kind, segment)
            continue
        if kind == "closure":
            _append_piece(shaped, start, end, mapping["closed_index"], "closed", "closure", segment)
            continue
        index, viseme = vowel_choice(float(segment["openness"]), float(segment["brightness"]), mapping)
        duration = end - start
        attack = 0.0
        tail = 0.0
        floor = segment.get("onset_floor")
        if floor is None:
            floor = 0.0
        if index in large and duration >= 0.22 and float(segment["flux"]) >= float(floor):
            attack = 2.0 / FPS
        if index in large and duration >= 0.26:
            tail = 2.0 / FPS
        if attack + tail >= duration - (3.0 / FPS):
            attack = 0.0
            tail = 0.0
        cursor = start
        if attack:
            _append_piece(shaped, cursor, cursor + attack, mapping["narrow_index"], "narrow", "attack", segment)
            cursor += attack
        vowel_end = end - tail
        _append_piece(shaped, cursor, vowel_end, index, viseme, "hold", segment)
        if tail:
            _append_piece(shaped, vowel_end, end, mapping["narrow_index"], "narrow", "phrase_tail", segment)
    return shaped


def _clamp_frame(frame, total):
    return max(0, min(total, int(frame)))


def quantize_segments(segments, total_frames, fps=FPS):
    """Nearest-frame half-up boundaries. Later segments win an overlapping frame."""
    occupied = [None] * total_frames
    for order, segment in enumerate(segments):
        start = contract.nearest_frame(max(0.0, float(segment["clip_start"])), fps)
        end = contract.nearest_frame(max(0.0, float(segment["clip_end"])), fps)
        start = _clamp_frame(start, total_frames)
        end = _clamp_frame(end, total_frames)
        if end <= start:
            if float(segment["clip_end"]) - float(segment["clip_start"]) >= 0.04 and start < total_frames:
                end = min(total_frames, start + 2)
            else:
                continue
        for frame in range(start, end):
            occupied[frame] = (order, segment)
    events = []
    frame = 0
    while frame < total_frames:
        item = occupied[frame]
        if item is None:
            end = frame + 1
            while end < total_frames and occupied[end] is None:
                end += 1
            events.append(_event_from_gap(frame, end))
            frame = end
            continue
        _order, segment = item
        end = frame + 1
        while end < total_frames and occupied[end] is not None and occupied[end][0] == _order and occupied[end][1]["mouth_index"] == segment["mouth_index"] and occupied[end][1]["kind"] == segment["kind"]:
            end += 1
        events.append(_event_from_segment(segment, frame, end))
        frame = end
    return _absorb_one_frame(events, total_frames)


def _event_from_gap(start, end):
    return {
        "kind": "rest",
        "viseme_class": "rest",
        "mouth_index": 0,
        "start_frame": start,
        "end_frame_exclusive": end,
        "confidence": 0.7,
        "evidence": "no_voiced_energy",
        "openness": 0.0,
        "rms": 0.0,
        "flux": 0.0,
        "side_to_mid": 0.0,
        "text": None,
        "phoneme": None,
        "status": "acoustic_candidate",
    }


def _event_from_segment(segment, start, end):
    kind = segment["kind"]
    evidence = {
        "rest": "below_voicing_threshold",
        "breath": "low_level_burst_between_phrases",
        "closure": "envelope_dip_inside_voiced_region",
        "attack": "sharp_onset_before_open_vowel",
        "hold": "voiced_envelope_and_spectral_balance",
        "phrase_tail": "decaying_phrase_tail",
        "syllable": "voiced_envelope_and_spectral_balance",
    }.get(kind, "acoustic")
    if kind in ("rest", "breath"):
        confidence = 0.72 if kind == "rest" else 0.4
    elif kind == "closure":
        confidence = 0.48
    else:
        margin = float(segment.get("openness") or 0.0)
        confidence = round(min(0.66, 0.4 + 0.2 * margin), 3)
    side = float(segment.get("side_to_mid") or 0.0)
    if side > 0.55 and kind == "hold":
        evidence += "+possible_overlapping_energy"
        confidence = min(confidence, 0.45)
    return {
        "kind": kind,
        "viseme_class": segment["viseme_class"],
        "mouth_index": int(segment["mouth_index"]),
        "start_frame": start,
        "end_frame_exclusive": end,
        "confidence": confidence,
        "evidence": evidence,
        "openness": round(float(segment.get("openness") or 0.0), 4),
        "rms": round(float(segment.get("rms") or 0.0), 6),
        "flux": round(float(segment.get("flux") or 0.0), 6),
        "side_to_mid": round(side, 4),
        "text": None,
        "phoneme": None,
        "status": "acoustic_candidate",
    }


def _absorb_one_frame(events, total_frames):
    """Remove one-frame holds. A two-frame closure or attack may stay."""
    guard = 0
    while guard < 8:
        guard += 1
        changed = False
        rebuilt = []
        for index, event in enumerate(events):
            length = event["end_frame_exclusive"] - event["start_frame"]
            keep_short = event["kind"] in ("closure", "attack", "phrase_tail") and length >= 2
            if length <= 1 and not keep_short and rebuilt:
                rebuilt[-1]["end_frame_exclusive"] = event["end_frame_exclusive"]
                changed = True
                continue
            if length <= 1 and not keep_short and index + 1 < len(events):
                events[index + 1]["start_frame"] = event["start_frame"]
                changed = True
                continue
            if rebuilt and rebuilt[-1]["mouth_index"] == event["mouth_index"] and rebuilt[-1]["kind"] == event["kind"]:
                rebuilt[-1]["end_frame_exclusive"] = event["end_frame_exclusive"]
                changed = True
                continue
            rebuilt.append(event)
        events = rebuilt
        if not changed:
            break
    if events and events[0]["start_frame"] != 0:
        events[0]["start_frame"] = 0
    if events and events[-1]["end_frame_exclusive"] != total_frames:
        events[-1]["end_frame_exclusive"] = total_frames
    return events


def stamp_events(events, pilot_start, fps=FPS):
    stamped = []
    for index, event in enumerate(events):
        start = event["start_frame"]
        end = event["end_frame_exclusive"]
        item = dict(event)
        item["id"] = "mouth_%03d" % (index + 1)
        item["clip_start_seconds"] = round(start / float(fps), 6)
        item["clip_end_seconds"] = round(end / float(fps), 6)
        item["absolute_start_seconds"] = round(pilot_start + start / float(fps), 6)
        item["absolute_end_seconds"] = round(pilot_start + end / float(fps), 6)
        stamped.append(item)
    return stamped


def hold_keys(events):
    keys = []
    last = None
    for event in events:
        index = int(event["mouth_index"])
        if last is None or index != last:
            keys.append([int(event["start_frame"]), index])
            last = index
    if not keys:
        keys.append([0, 0])
    return keys


def coverage_errors(events, total_frames):
    errors = []
    cursor = 0
    for event in events:
        start = int(event["start_frame"])
        end = int(event["end_frame_exclusive"])
        if start != cursor:
            errors.append("gap or overlap at %d" % cursor)
        if end <= start:
            errors.append("empty event %s" % event.get("id"))
        if int(event["mouth_index"]) != event["mouth_index"] or not 0 <= int(event["mouth_index"]) <= 6:
            errors.append("illegal index")
        length = end - start
        if length == 1:
            errors.append("one-frame event at %d" % start)
        cursor = end
    if cursor != total_frames:
        errors.append("coverage ends at %d" % cursor)
    return errors


def build_events(stereo, sr, mapping, pilot_start=PILOT_START, total_frames=None):
    analysis = analyze_excerpt(stereo, sr, pilot_start)
    if total_frames is None:
        total_frames = len(analysis["frames"])
    raw = segments_from_analysis(analysis)
    for segment in raw:
        segment["onset_floor"] = analysis["onset_floor"]
    shaped = shape_segments(raw, mapping)
    events = quantize_segments(shaped, total_frames)
    # Rest index may differ from 0 in a synthetic mapping. Fill gaps already
    # used 0, so rewrite a leading manufactured gap if the mapping says otherwise.
    for event in events:
        if event["evidence"] == "no_voiced_energy":
            event["mouth_index"] = int(mapping["rest_index"])
    events = stamp_events(events, pilot_start)
    activity = activity_rows(analysis, raw, pilot_start)
    return events, activity, analysis


def activity_rows(analysis, segments, pilot_start):
    rows = []
    for index, segment in enumerate(segments):
        start = float(segment["clip_start"])
        end = float(segment["clip_end"])
        start_frame = contract.nearest_frame(max(0.0, start))
        end_frame = contract.nearest_frame(max(0.0, end))
        rows.append({
            "id": "activity_%03d" % (index + 1),
            "kind": segment["kind"],
            "absolute_start_seconds": round(pilot_start + start, 6),
            "absolute_end_seconds": round(pilot_start + end, 6),
            "clip_start_seconds": round(start, 6),
            "clip_end_seconds": round(end, 6),
            "start_frame": start_frame,
            "end_frame_exclusive": end_frame,
            "mean_rms": round(float(segment["rms"]), 6),
            "peak_rms": round(float(segment["peak"]), 6),
            "onset_flux": round(float(segment["flux"]), 6),
            "openness": round(float(segment["openness"]), 4),
            "side_to_mid": round(float(segment["side_to_mid"]), 4),
            "confidence": 0.55 if segment["kind"] == "syllable" else 0.5,
            "evidence": "isolated_voice_envelope",
            "status": "acoustic_candidate",
        })
    return rows


def events_from_csv(path, mapping):
    events = []
    with open(path, "r", encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            text = row.get("text") or ""
            phoneme = row.get("phoneme") or ""
            events.append({
                "id": row["id"],
                "kind": row["kind"],
                "viseme_class": row["viseme_class"],
                "mouth_index": int(row["mouth_index"]),
                "start_frame": int(row["start_frame"]),
                "end_frame_exclusive": int(row["end_frame_exclusive"]),
                "clip_start_seconds": float(row["clip_start_seconds"]),
                "clip_end_seconds": float(row["clip_end_seconds"]),
                "absolute_start_seconds": float(row["absolute_start_seconds"]),
                "absolute_end_seconds": float(row["absolute_end_seconds"]),
                "confidence": float(row["confidence"]),
                "evidence": row["evidence"],
                "text": None if text in ("", "null") else text,
                "phoneme": None if phoneme in ("", "null") else phoneme,
                "status": row["status"],
            })
    for event in events:
        if not 0 <= event["mouth_index"] <= 6:
            raise ValueError("edited index out of range")
    return events


MOUTH_FIELDS = (
    "id", "kind", "absolute_start_seconds", "absolute_end_seconds",
    "clip_start_seconds", "clip_end_seconds", "start_frame", "end_frame_exclusive",
    "mouth_index", "viseme_class", "confidence", "evidence", "text", "phoneme", "status",
)
ACTIVITY_FIELDS = (
    "id", "kind", "absolute_start_seconds", "absolute_end_seconds",
    "clip_start_seconds", "clip_end_seconds", "start_frame", "end_frame_exclusive",
    "mean_rms", "peak_rms", "onset_flux", "openness", "side_to_mid",
    "confidence", "evidence", "status",
)


def write_csv(path, rows, fields):
    with open(path, "w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            item = {}
            for field in fields:
                value = row.get(field)
                item[field] = "" if value is None else value
            writer.writerow(item)


def write_events(directory, events, activity, analysis, mapping):
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    write_csv(directory / "mouth_events.csv", events, MOUTH_FIELDS)
    write_csv(directory / "vocal_activity.csv", activity, ACTIVITY_FIELDS)
    document = {
        "schema": "bs02b1.mouth_events.v1",
        "status": "acoustic_candidate",
        "phoneme_alignment": False,
        "confirmed_phonetic_cues": 0,
        "pilot": {
            "absolute_start_seconds": PILOT_START,
            "absolute_end_seconds": PILOT_END,
            "frames": len(analysis["frames"]),
            "fps": FPS,
        },
        "thresholds": {
            "high": analysis["high_threshold"],
            "low": analysis["low_threshold"],
            "onset_floor": analysis["onset_floor"],
        },
        "mouth_changes": max(0, len(hold_keys(events)) - (0 if events and events[0]["start_frame"] == 0 else 0)),
        "hold_key_count": len(hold_keys(events)),
        "events": events,
        "keys": hold_keys(events),
        "mapping_indices": {key: mapping[key] for key in mapping if key.endswith("_index")},
        "limitations": list(UNSUPPORTED_SHAPES),
    }
    # mouth_changes counts index transitions, including the first key if we
    # count changes after frame 0. Report both.
    keys = document["keys"]
    document["mouth_changes"] = max(0, len(keys) - 1)
    with open(directory / "mouth_events.json", "w", encoding="utf-8") as handle:
        json.dump(document, handle, indent=2)
        handle.write("\n")
    features = directory / "frame_features.csv"
    with features.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=[
            "frame", "clip_seconds", "absolute_seconds", "rms", "openness",
            "brightness", "flux", "side_to_mid", "voiced",
        ])
        writer.writeheader()
        writer.writerows(analysis["frames"])
    return document


def lag_samples(reference, candidate, max_lag):
    length = min(len(reference), len(candidate))
    reference = np.asarray(reference[:length], dtype=np.float64)
    candidate = np.asarray(candidate[:length], dtype=np.float64)
    reference = reference - reference.mean()
    candidate = candidate - candidate.mean()
    corr = np.fft.irfft(np.fft.rfft(candidate) * np.conj(np.fft.rfft(reference)), n=length)
    lags = np.concatenate([np.arange(0, max_lag + 1), np.arange(-max_lag, 0)])
    scores = np.array([corr[lag % length] for lag in lags])
    return int(lags[int(np.argmax(scores))])


def alignment_report(master, stems):
    """Five windows of summed stems against the master. Lag is in samples."""
    limit = min([len(master)] + [len(item) for item in stems])
    mix = np.zeros(limit, dtype=np.float64)
    for stem in stems:
        mix += stem[:limit, 0].astype(np.float64)
    reference = master[:limit, 0].astype(np.float64)
    windows = []
    span = int(8 * SR)
    max_lag = int(0.02 * SR)
    for fraction in (0.10, 0.30, 0.50, 0.70, 0.90):
        start = int(fraction * (limit - span))
        start = max(0, min(start, limit - span))
        lag = lag_samples(reference[start:start + span], mix[start:start + span], max_lag)
        windows.append({
            "start_seconds": round(start / float(SR), 3),
            "lag_samples": lag,
            "lag_ms": round(lag / float(SR) * 1000.0, 4),
        })
    lags = [item["lag_samples"] for item in windows]
    return {
        "windows": windows,
        "median_lag_samples": int(np.median(lags)),
        "median_lag_ms": round(float(np.median(lags)) / float(SR) * 1000.0, 4),
    }


def find_audio(master_arg, voices_arg, audio_dir):
    search = []
    if audio_dir:
        search.append(Path(audio_dir))
    env = os.environ.get("BABYSHARK_AUDIO_DIR")
    if env:
        search.append(Path(env))
    home = Path.home()
    search.extend([
        home / "Desktop" / "babyshark-audio",
        home / "Desktop" / "mp3",
        home / "Desktop",
        home / "Downloads",
    ])
    def locate(explicit, name):
        if explicit:
            path = Path(explicit)
            if not path.is_file():
                raise SystemExit("missing %s" % path)
            return path
        for folder in search:
            candidate = folder / name
            if candidate.is_file():
                return candidate
        raise SystemExit("could not find %s" % name)
    master = locate(master_arg, MASTER_NAME)
    voices = locate(voices_arg, "Baby Shark extended 2 - Voices.mp3")
    stems = []
    for name in STEM_NAMES:
        if name.endswith("Voices.mp3"):
            stems.append(voices)
            continue
        found = None
        for folder in search:
            candidate = folder / name
            if candidate.is_file():
                found = candidate
                break
        stems.append(found)
    return master, voices, stems


def verify_hash(path, expected, label):
    digest = sha256_file(path)
    if digest != expected:
        raise SystemExit("%s hash mismatch for %s" % (label, path))
    return digest


def excerpt_stereo(stereo, start, end, sr=SR):
    a0 = int(round(start * sr))
    a1 = int(round(end * sr))
    return np.asarray(stereo[a0:a1], dtype=np.float32)


def write_wav(path, stereo, sr=SR):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    pcm = path.with_suffix(".f32")
    np.asarray(stereo, dtype=np.float32).tofile(pcm)
    subprocess.check_call([
        "ffmpeg", "-y", "-v", "error",
        "-f", "f32le", "-ar", str(sr), "-ac", "2", "-i", str(pcm),
        "-c:a", "pcm_s16le", str(path),
    ])
    pcm.unlink()


def measure_contact_images(paths):
    """Geometry of seven stills. Class names are not read from the index."""
    from PIL import Image
    images = [np.asarray(Image.open(path).convert("RGBA")) for path in paths]
    diff = np.zeros(images[0].shape[:2], dtype=np.int32)
    base = images[0].astype(np.int16)
    for image in images[1:]:
        delta = np.abs(image.astype(np.int16) - base).sum(axis=2)
        diff += (delta > 40).astype(np.int32)
    ys, xs = np.where(diff > 0)
    if len(xs) < 20:
        raise RuntimeError("contact stills do not differ")
    pad = 8
    x0 = max(0, int(xs.min()) - pad)
    y0 = max(0, int(ys.min()) - pad)
    x1 = min(images[0].shape[1], int(xs.max()) + pad)
    y1 = min(images[0].shape[0], int(ys.max()) + pad)
    metrics = []
    for index, image in enumerate(images):
        crop = image[y0:y1, x0:x1]
        rgb = crop[:, :, :3].astype(np.int16)
        alpha = crop[:, :, 3]
        luma = rgb.mean(axis=2)
        dark = int(((luma < 70) & (alpha > 10)).sum())
        red = int(((rgb[:, :, 0] > 140) & (rgb[:, :, 1] < 100) & (rgb[:, :, 2] < 110) & (alpha > 10)).sum())
        white = int(((rgb[:, :, 0] > 200) & (rgb[:, :, 1] > 200) & (rgb[:, :, 2] > 200) & (alpha > 10)).sum())
        columns = []
        dark_mask = (luma < 70) & (alpha > 10)
        for x in range(dark_mask.shape[1]):
            rows = np.where(dark_mask[:, x])[0]
            if len(rows):
                columns.append((x, int(rows.min()), int(rows.max())))
        curve = None
        if len(columns) > 12:
            cols = np.asarray(columns)
            xs = cols[:, 0]
            left = cols[xs <= np.percentile(xs, 20)]
            center = cols[(xs >= np.percentile(xs, 40)) & (xs <= np.percentile(xs, 60))]
            right = cols[xs >= np.percentile(xs, 80)]
            corner_bottom = float(np.mean(np.concatenate([left[:, 2], right[:, 2]])))
            center_bottom = float(np.mean(center[:, 2]))
            # Positive means the corners hang below the center in image coordinates.
            curve = round(corner_bottom - center_bottom, 2)
        metrics.append({
            "mouth_index": index,
            "dark": dark,
            "red": red,
            "white": white,
            "corner_drop_px": curve,
            "crop": [x0, y0, x1, y1],
        })
    errors = []
    by_index = {item["mouth_index"]: item for item in metrics}
    if not (by_index[1]["red"] > 500 and by_index[5]["red"] > 500 and by_index[6]["red"] > 500):
        errors.append("expected red interior on the three open toothy shapes")
    for index in (0, 2, 3, 4):
        if by_index[index]["red"] > 400:
            errors.append("unexpected red on index %d" % index)
    if not (by_index[1]["dark"] > by_index[2]["dark"] > by_index[0]["dark"]):
        errors.append("opening size order wide > oval > rest failed")
    if not (by_index[0]["dark"] < by_index[3]["dark"] < by_index[1]["dark"]):
        errors.append("opening size order rest < narrow < wide failed")
    if by_index[0]["corner_drop_px"] is None or by_index[0]["corner_drop_px"] >= 0:
        errors.append("rest curve is not a smile")
    if by_index[4]["corner_drop_px"] is None or by_index[4]["corner_drop_px"] <= 0:
        errors.append("index 4 does not drop at the corners")
    if errors:
        raise RuntimeError("; ".join(errors) + " metrics=" + json.dumps(metrics))
    return metrics


def write_mapping(directory, metrics):
    directory = Path(directory)
    selection = {
        "rest_index": 0,
        "closed_index": 0,
        "narrow_index": 3,
        "rounded_index": 2,
        "smile_index": 5,
        "downturn_index": 4,
        "open_index": 6,
        "wide_index": 1,
    }
    document = {
        "schema": "bs02b1.mouth_mapping.v1",
        "method": "Rendered seven MOUTH_INDEX values at the same scale and position. Classes describe the picture. Legacy layer names are recorded and were not used as the class.",
        "unsupported": list(UNSUPPORTED_SHAPES),
        "geometry": metrics,
        "indices": list(OBSERVED_MOUTHS),
    }
    document.update(selection)
    path = directory / "mouth_shape_mapping.json"
    with path.open("w", encoding="utf-8") as handle:
        json.dump(document, handle, indent=2)
        handle.write("\n")
    return document


def compose_contact_sheet(paths, destination):
    from PIL import Image, ImageDraw, ImageFont
    images = [Image.open(path).convert("RGB") for path in paths]
    width, height = images[0].size
    label = 36
    sheet = Image.new("RGB", (width * 7, height + label), (233, 233, 230))
    draw = ImageDraw.Draw(sheet)
    for index, image in enumerate(images):
        sheet.paste(image, (index * width, label))
        draw.text((index * width + 12, 8), "index %d" % index, fill=(20, 24, 28))
    destination = Path(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(destination)
    return destination


def run_analyze(args):
    master, voices, stems = find_audio(args.master, args.voices, args.audio_dir)
    verify_hash(master, MASTER_SHA256, "master")
    verify_hash(voices, VOICES_SHA256, "voices")
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    master_pcm = decode_pcm(master)
    voice_pcm = decode_pcm(voices)
    container = probe_duration(master)
    voice_container = probe_duration(voices)
    if master_pcm.shape[0] != voice_pcm.shape[0]:
        raise SystemExit("decoded length mismatch master %d voices %d" % (master_pcm.shape[0], voice_pcm.shape[0]))
    stem_pcm = []
    stem_report = []
    for path in stems:
        if path is None:
            stem_report.append({"path": None, "sha256": None})
            continue
        digest = sha256_file(path)
        if path.name.endswith("Drums.mp3") and digest != DRUMS_SHA256:
            raise SystemExit("drums hash mismatch")
        pcm = decode_pcm(path)
        stem_pcm.append(pcm)
        stem_report.append({
            "path": str(path),
            "sha256": digest,
            "samples": int(pcm.shape[0]),
            "container_seconds": round(probe_duration(path), 6),
        })
        if pcm.shape[0] != master_pcm.shape[0]:
            raise SystemExit("stem length mismatch %s" % path)
    alignment = alignment_report(master_pcm, stem_pcm) if len(stem_pcm) == 7 else {"skipped": True}
    excerpt = excerpt_stereo(master_pcm, PILOT_START, PILOT_END)
    voice_excerpt = excerpt_stereo(voice_pcm, PILOT_START, PILOT_END)
    expected = PILOT_FRAMES * (SR // FPS)
    if excerpt.shape[0] != expected or voice_excerpt.shape[0] != expected:
        raise SystemExit("excerpt samples %d voice %d expected %d" % (excerpt.shape[0], voice_excerpt.shape[0], expected))
    # Voice against the master in the vocal band, reported and not used to shift.
    hop_note = lag_samples(excerpt[:, 0], voice_excerpt[:, 0], int(0.05 * SR))
    write_wav(out / "audio" / "master_excerpt.wav", excerpt)
    mapping_path = Path(args.mapping) if args.mapping else None
    if mapping_path is None:
        raise SystemExit("pass --mapping after the contact sheet is accepted")
    mapping = load_mapping(mapping_path)
    events, activity, analysis = build_events(voice_excerpt, SR, mapping, PILOT_START, PILOT_FRAMES)
    errors = coverage_errors(events, PILOT_FRAMES)
    if errors:
        raise SystemExit("mouth coverage failed: " + "; ".join(errors))
    document = write_events(out, events, activity, analysis, mapping)
    meta = {
        "master": {"path": str(master), "sha256": MASTER_SHA256, "samples": int(master_pcm.shape[0]), "decoded_seconds": round(master_pcm.shape[0] / float(SR), 6), "container_seconds": round(container, 6)},
        "voices": {"path": str(voices), "sha256": VOICES_SHA256, "samples": int(voice_pcm.shape[0]), "container_seconds": round(voice_container, 6)},
        "stems": stem_report,
        "alignment": alignment,
        "voice_vs_master_lag_samples": hop_note,
        "voice_vs_master_lag_ms": round(hop_note / float(SR) * 1000.0, 4),
        "excerpt_samples": int(excerpt.shape[0]),
        "mouth_changes": document["mouth_changes"],
        "events": len(events),
        "confirmed_phonetic_cues": 0,
        "status": "acoustic_candidate",
    }
    with open(out / "analysis_meta.json", "w", encoding="utf-8") as handle:
        json.dump(meta, handle, indent=2)
        handle.write("\n")
    print("events %d mouth_changes %d voice_lag_ms %s" % (len(events), document["mouth_changes"], meta["voice_vs_master_lag_ms"]))
    return meta


def main():
    parser = argparse.ArgumentParser(description="BS02-B1 vocal pilot analysis")
    sub = parser.add_subparsers(dest="command")
    analyze = sub.add_parser("analyze")
    analyze.add_argument("--master")
    analyze.add_argument("--voices")
    analyze.add_argument("--audio-dir")
    analyze.add_argument("--mapping", required=True)
    analyze.add_argument("--out", required=True)
    sheet = sub.add_parser("mapping")
    sheet.add_argument("--stills", required=True)
    sheet.add_argument("--out", required=True)
    args = parser.parse_args()
    if args.command == "analyze":
        run_analyze(args)
        return
    if args.command == "mapping":
        stills = [str(Path(args.stills) / ("mouth_%d.png" % index)) for index in range(7)]
        metrics = measure_contact_images(stills)
        write_mapping(args.out, metrics)
        compose_contact_sheet(stills, Path(args.out) / "mouth_contact_sheet.png")
        # A tighter sheet of the differing crop helps review.
        from PIL import Image
        crops = []
        crop_box = metrics[0]["crop"]
        for path in stills:
            image = Image.open(path).convert("RGB")
            crops.append(image.crop(tuple(crop_box)))
        close = Path(args.out) / "mouth_contact_closeup.png"
        # temporary files via compose on saved crops
        tmp = Path(args.out) / "_crops"
        tmp.mkdir(parents=True, exist_ok=True)
        crop_paths = []
        for index, crop in enumerate(crops):
            dest = tmp / ("mouth_%d.png" % index)
            crop.save(dest)
            crop_paths.append(str(dest))
        compose_contact_sheet(crop_paths, close)
        print("mapping written", len(metrics))
        return
    parser.print_help()
    raise SystemExit(2)


if __name__ == "__main__":
    main()
