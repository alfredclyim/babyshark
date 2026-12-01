"""Musical cue table for a fixed clip of an already-tracked song.

The beat grid comes from a BS02-A timing document. This module does not
re-track tempo, assign a meter, or call a network service. Drums and bass
are required. Piano, glockenspiel and voices are optional evidence.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import os
import sys
from pathlib import Path

import numpy as np
from scipy.signal import butter, sosfiltfilt

sys.path.insert(0, str(Path(__file__).resolve().parent))
import contract


CLIP_START = 5.0
CLIP_END = 30.0
FPS = 30
SR = 44100
MASTER_SAMPLES = 5706157
MASTER_NAME = "Baby shark extended 2.mp3"
STEMS = {
    "drums": "Baby Shark extended 2 - Drums.mp3",
    "bass": "Baby Shark extended 2 - Bass.mp3",
    "piano": "Baby Shark extended 2 - Piano.mp3",
    "glockenspiel": "Baby Shark extended 2 - Glockenspiel.mp3",
    "electro_piano": "Baby Shark extended 2 - Electro piano.mp3",
    "synthesizer": "Baby Shark extended 2 - Synthesizer.mp3",
    "voices": "Baby Shark extended 2 - Voices.mp3",
}
REQUIRED = ("drums", "bass")
OPTIONAL = ("piano", "glockenspiel", "electro_piano", "synthesizer", "voices")


def signed_half_up_frame(time_seconds, fps=FPS):
    """Nearest frame, ties toward +infinity. Negative times stay signed."""
    scaled = float(time_seconds) * float(fps)
    if not math.isfinite(scaled):
        raise contract.TimingError("frame time is not finite")
    base = math.floor(scaled)
    half = base + 0.5
    if abs(scaled - half) < 1e-8:
        scaled = half
    return int(math.floor(scaled + 0.5))


def clip_frame(absolute_seconds, clip_start, fps=FPS):
    """Frame index inside a clip. Frame 0 is clip_start. The end is exclusive."""
    return signed_half_up_frame(float(absolute_seconds) - float(clip_start), fps)


def mono_mix(stereo):
    audio = np.asarray(stereo, dtype=np.float64)
    if audio.ndim == 1:
        return audio
    return audio.mean(axis=1)


def frame_rms(mono, hop):
    usable = (len(mono) // hop) * hop
    if usable < hop:
        return np.zeros(1, dtype=np.float64), np.zeros(1, dtype=np.float64)
    frames = mono[:usable].reshape(-1, hop)
    rms = np.sqrt(np.mean(frames * frames, axis=1) + 1e-12)
    times = (np.arange(len(rms), dtype=np.float64) * hop + (hop * 0.5)) / SR
    return times, rms


def positive_flux(rms):
    delta = np.diff(rms, prepend=rms[:1])
    return np.maximum(delta, 0.0)


def lowpass(mono, cutoff):
    if len(mono) < 64:
        return np.asarray(mono, dtype=np.float64)
    sos = butter(4, cutoff, btype="low", fs=SR, output="sos")
    return sosfiltfilt(sos, np.asarray(mono, dtype=np.float64))


def onset_series(mono, hop=256, low_hz=None):
    signal = mono if low_hz is None else lowpass(mono, low_hz)
    times, rms = frame_rms(signal, hop)
    return times, positive_flux(rms), rms


def nearest_value(times, values, instant, half_window):
    """Max value and its time inside [instant-window, instant+window]."""
    if len(times) == 0:
        return 0.0, None
    lo = instant - half_window
    hi = instant + half_window
    mask = (times >= lo) & (times <= hi)
    if not np.any(mask):
        return 0.0, None
    local = values[mask]
    local_t = times[mask]
    index = int(np.argmax(local))
    return float(local[index]), float(local_t[index])


def percentile(values, fraction):
    if len(values) == 0:
        return 0.0
    return float(np.percentile(np.asarray(values, dtype=np.float64), fraction))


def beats_overlapping(document, clip_start, clip_end):
    """Beats whose interval overlaps [clip_start, clip_end). Downbeats stay unknown."""
    tempo = document["tempo"]
    bpm = float(tempo["primary_bpm"])
    phase = float(tempo["phase_origin_seconds"])
    period = 60.0 / bpm
    rows = []
    for beat in document["beats"]:
        start = float(beat["time_seconds"])
        end = start + period
        if end <= clip_start or start >= clip_end:
            continue
        expected = phase + int(beat["beat_index"]) * period
        rows.append({
            "beat_index": int(beat["beat_index"]),
            "time_seconds": start,
            "interval_end_seconds": end,
            "phase_error_seconds": start - expected,
            "partial_start": start < clip_start,
            "partial_end": end > clip_end,
            "grid_status": beat.get("status"),
            "grid_confidence": beat.get("confidence"),
            "is_downbeat": None,
        })
    rows.sort(key=lambda item: item["beat_index"])
    return {
        "bpm": bpm,
        "phase_origin_seconds": phase,
        "period_seconds": period,
        "beats": rows,
    }


def _norm(value, scale):
    if scale <= 1e-9:
        return 0.0
    return float(value) / float(scale)


def score_grid(grid, stems, clip_start, clip_end):
    """Attach drum, bass and optional accent evidence. Meter is not inferred."""
    drums_t, drums_on, drums_rms = stems["drums"]
    bass_t, bass_on, bass_rms = stems["bass"]
    voice = stems.get("voices")
    piano = stems.get("piano")
    glock = stems.get("glockenspiel")
    window = 0.055
    beat_rows = []
    drum_peaks = []
    bass_peaks = []
    for beat in grid["beats"]:
        drum, drum_at = nearest_value(drums_t, drums_on, beat["time_seconds"], window)
        bass, bass_at = nearest_value(bass_t, bass_on, beat["time_seconds"], window)
        drum_energy, _ = nearest_value(drums_t, drums_rms, beat["time_seconds"], window)
        bass_energy, _ = nearest_value(bass_t, bass_rms, beat["time_seconds"], 0.08)
        voice_energy = 0.0
        if voice is not None:
            voice_energy, _ = nearest_value(voice[0], voice[2], beat["time_seconds"], 0.08)
        drum_peaks.append(drum)
        bass_peaks.append(bass)
        beat_rows.append({
            "beat": beat,
            "drum": drum,
            "drum_at": drum_at,
            "bass": bass,
            "bass_at": bass_at,
            "drum_energy": drum_energy or 0.0,
            "bass_energy": bass_energy or 0.0,
            "voice_energy": voice_energy,
        })
    drum_scale = max(percentile(drum_peaks, 90), 1e-9)
    bass_scale = max(percentile(bass_peaks, 90), 1e-9)
    voice_scale = 1.0
    if voice is not None:
        voice_scale = max(percentile([row["voice_energy"] for row in beat_rows], 90), 1e-9)
    for row in beat_rows:
        row["drum_norm"] = _norm(row["drum"], drum_scale)
        row["bass_norm"] = _norm(row["bass"], bass_scale)
        row["voice_norm"] = _norm(row["voice_energy"], voice_scale)
        row["strength"] = 0.62 * row["drum_norm"] + 0.38 * row["bass_norm"]
        offsets = []
        if row["drum_at"] is not None and row["drum"] > 0:
            offsets.append(abs(row["drum_at"] - row["beat"]["time_seconds"]))
        if row["bass_at"] is not None and row["bass"] > 0:
            offsets.append(abs(row["bass_at"] - row["beat"]["time_seconds"]))
        row["onset_offset"] = min(offsets) if offsets else None
    strengths = [row["strength"] for row in beat_rows]
    median_strength = percentile(strengths, 50)
    accents = _select_accents(beat_rows, median_strength)
    cues = []
    for row in beat_rows:
        beat = row["beat"]
        kind = "accent" if beat["beat_index"] in accents else "beat"
        evidence = _beat_evidence(row, piano, glock, kind)
        confidence = _confidence(row, beat)
        cues.append(_cue(
            beat["time_seconds"], clip_start, beat["beat_index"], kind,
            row["strength"], confidence, evidence, beat, row,
        ))
    cues.extend(_subdivisions(
        grid, drums_t, drums_on, drum_scale, median_strength, clip_start, clip_end,
    ))
    cues.extend(_bass_attacks(
        grid, bass_t, bass_on, bass_scale, clip_start, clip_end,
    ))
    cues.sort(key=lambda item: (item["absolute_seconds"], item["type"] != "accent", item["type"]))
    return {
        "cues": cues,
        "median_strength": median_strength,
        "drum_scale": drum_scale,
        "bass_scale": bass_scale,
        "accent_beat_indexes": sorted(accents),
        "vocal_regions": _vocal_regions(voice, clip_start, clip_end) if voice is not None else [],
    }


def _select_accents(rows, median_strength):
    """Local rhythmic peaks only. Not every transient and not a bar grid."""
    chosen = set()
    for index, row in enumerate(rows):
        left = rows[index - 1]["strength"] if index else -1.0
        right = rows[index + 1]["strength"] if index + 1 < len(rows) else -1.0
        stronger = row["strength"] >= left and row["strength"] >= right
        if index == 0:
            stronger = row["strength"] >= right
        if index == len(rows) - 1:
            stronger = row["strength"] >= left
        if not stronger:
            continue
        if row["strength"] < max(0.72, median_strength * 1.08):
            continue
        if row["drum_norm"] < 0.45 and row["bass_norm"] < 0.55:
            continue
        chosen.add(row["beat"]["beat_index"])
    if len(chosen) > 12:
        ranked = sorted(rows, key=lambda item: item["strength"], reverse=True)
        keep = []
        for row in ranked:
            if row["beat"]["beat_index"] in chosen:
                keep.append(row["beat"]["beat_index"])
            if len(keep) == 12:
                break
        chosen = set(keep)
    return chosen


def _beat_evidence(row, piano, glock, kind):
    parts = []
    beat = row["beat"]
    if beat["partial_start"]:
        parts.append("partial_beat_enters_from_before_clip")
    if beat["partial_end"]:
        parts.append("partial_beat_continues_past_clip_end")
    parts.append("grid_status_%s" % (beat.get("grid_status") or "unknown"))
    if row["drum_at"] is None:
        parts.append("drums_no_onset_in_55ms")
    else:
        delta_ms = (row["drum_at"] - beat["time_seconds"]) * 1000.0
        parts.append("drums_onset_%+.1fms_norm_%.2f" % (delta_ms, row["drum_norm"]))
    if row["bass_at"] is None:
        parts.append("bass_no_attack_in_55ms")
    else:
        delta_ms = (row["bass_at"] - beat["time_seconds"]) * 1000.0
        parts.append("bass_attack_%+.1fms_norm_%.2f" % (delta_ms, row["bass_norm"]))
    parts.append("voice_norm_%.2f" % row["voice_norm"])
    if kind == "accent":
        parts.append("local_peak_stronger_than_neighbors")
    else:
        parts.append("tactus_not_an_accent")
    parts.append("downbeat_unresolved")
    _optional_onset(parts, "piano", piano, beat["time_seconds"])
    _optional_onset(parts, "glockenspiel", glock, beat["time_seconds"])
    return "; ".join(parts)


def _optional_onset(parts, name, series, instant):
    if series is None:
        parts.append("%s_unavailable" % name)
        return
    value, at = nearest_value(series[0], series[1], instant, 0.045)
    scale = float(np.percentile(series[1], 90)) if len(series[1]) else 0.0
    norm = _norm(value, scale)
    if at is None or norm < 0.55:
        parts.append("%s_quiet" % name)
        return
    delta_ms = (at - instant) * 1000.0
    parts.append("%s_onset_%+.1fms_norm_%.2f" % (name, delta_ms, norm))


def _confidence(row, beat):
    base = float(beat.get("grid_confidence") or 0.7)
    offset = row["onset_offset"]
    if offset is None:
        return round(min(base, 0.46), 3)
    if offset <= 0.02:
        timing = 0.95
    elif offset <= 0.04:
        timing = 0.82
    elif offset <= 0.055:
        timing = 0.68
    else:
        timing = 0.5
    if row["strength"] < 0.35:
        timing = min(timing, 0.6)
    return round(min(0.97, 0.45 * base + 0.55 * timing), 3)


def _cue(absolute, clip_start, beat_index, kind, strength, confidence, evidence, beat, measured):
    local = float(absolute) - float(clip_start)
    return {
        "absolute_seconds": round(float(absolute), 6),
        "clip_seconds": round(local, 6),
        "absolute_frame": signed_half_up_frame(absolute),
        "clip_frame": clip_frame(absolute, clip_start),
        "beat_index": beat_index,
        "type": kind,
        "strength": round(float(strength), 4),
        "confidence": confidence,
        "evidence": evidence,
        "partial_start": bool(beat.get("partial_start")),
        "partial_end": bool(beat.get("partial_end")),
        "drum_norm": None if measured is None else round(float(measured.get("drum_norm", 0.0)), 4),
        "bass_norm": None if measured is None else round(float(measured.get("bass_norm", 0.0)), 4),
        "voice_norm": None if measured is None else round(float(measured.get("voice_norm", 0.0)), 4),
        "is_downbeat": None,
    }


def _subdivisions(grid, times, onset, scale, median_strength, clip_start, clip_end):
    rows = []
    period = grid["period_seconds"]
    beats = grid["beats"]
    for index, beat in enumerate(beats):
        if index + 1 >= len(beats):
            break
        instant = beat["time_seconds"] + period * 0.5
        if instant < clip_start or instant >= clip_end:
            continue
        if instant >= beats[index + 1]["time_seconds"] - 0.04:
            continue
        value, at = nearest_value(times, onset, instant, 0.04)
        if at is None:
            continue
        if min(abs(at - beat["time_seconds"]), abs(at - beats[index + 1]["time_seconds"])) < 0.07:
            continue
        norm = _norm(value, scale)
        if norm < 0.62 or norm < median_strength * 0.85:
            continue
        frac = beat["beat_index"] + 0.5
        evidence = "offbeat_drums_onset_%+.1fms_norm_%.2f; not_a_downbeat; no_gesture_required" % (
            (at - instant) * 1000.0, norm,
        )
        rows.append(_cue(
            at, clip_start, round(frac, 3), "subdivision", norm, 0.64, evidence,
            {"partial_start": False, "partial_end": False},
            {"drum_norm": norm, "bass_norm": 0.0, "voice_norm": 0.0},
        ))
    rows.sort(key=lambda item: item["strength"], reverse=True)
    return rows[:8]


def _bass_attacks(grid, times, onset, scale, clip_start, clip_end):
    if len(times) < 3:
        return []
    beat_times = [beat["time_seconds"] for beat in grid["beats"]]
    refractory = 0.12
    peaks = []
    last = -1.0
    threshold = percentile(onset, 88)
    for index in range(1, len(onset) - 1):
        if onset[index] < threshold:
            continue
        if onset[index] < onset[index - 1] or onset[index] < onset[index + 1]:
            continue
        instant = float(times[index])
        if instant < clip_start or instant >= clip_end:
            continue
        if instant - last < refractory:
            continue
        nearest = min(abs(instant - beat) for beat in beat_times) if beat_times else 9.0
        if nearest < 0.07:
            continue
        last = instant
        norm = _norm(float(onset[index]), scale)
        left = max([beat for beat in beat_times if beat <= instant], default=instant)
        frac = None
        for beat in grid["beats"]:
            if abs(beat["time_seconds"] - left) < 1e-6:
                frac = beat["beat_index"] + (instant - left) / grid["period_seconds"]
                break
        evidence = "bass_note_attack_%.0fms_from_nearest_beat; norm_%.2f; not_a_downbeat" % (
            nearest * 1000.0, norm,
        )
        peaks.append(_cue(
            instant, clip_start, None if frac is None else round(frac, 3),
            "bass_attack", norm, 0.6, evidence,
            {"partial_start": False, "partial_end": False},
            {"drum_norm": 0.0, "bass_norm": norm, "voice_norm": 0.0},
        ))
    peaks.sort(key=lambda item: item["strength"], reverse=True)
    return peaks[:6]


def _vocal_regions(voice, clip_start, clip_end):
    times, _onset, rms = voice
    if len(times) == 0:
        return []
    scale = max(float(np.percentile(rms, 95)), 1e-9)
    norm = rms / scale
    active = norm >= 0.28
    regions = []
    start = None
    for index, flag in enumerate(active):
        instant = float(times[index])
        if instant < clip_start or instant >= clip_end:
            continue
        if flag and start is None:
            start = instant
        if not flag and start is not None:
            regions.append((start, instant))
            start = None
    if start is not None:
        regions.append((start, clip_end))
    merged = []
    for begin, end in regions:
        if merged and begin - merged[-1][1] < 0.28:
            merged[-1] = (merged[-1][0], end)
        elif end - begin >= 0.35:
            merged.append((begin, end))
    return [
        {
            "start_seconds": round(begin, 4),
            "end_seconds": round(end, 4),
            "start_clip_frame": clip_frame(begin, clip_start),
            "end_clip_frame_exclusive": clip_frame(end, clip_start),
            "label": "voice_energy",
        }
        for begin, end in merged
    ]


def prepare_stem(stereo, low_hz=None):
    return onset_series(mono_mix(stereo), 256, low_hz)


def build_cues(document, decoded, clip_start=CLIP_START, clip_end=CLIP_END):
    grid = beats_overlapping(document, clip_start, clip_end)
    stems = {}
    for name in ("drums", "bass", "voices", "piano", "glockenspiel"):
        audio = decoded.get(name)
        if audio is None:
            continue
        if name == "bass":
            stems[name] = prepare_stem(audio, 180.0)
        else:
            stems[name] = prepare_stem(audio, None)
    if "drums" not in stems or "bass" not in stems:
        raise contract.TimingError("drums and bass stems are required")
    scored = score_grid(grid, stems, clip_start, clip_end)
    max_phase = max(abs(beat["phase_error_seconds"]) for beat in grid["beats"]) if grid["beats"] else 0.0
    return {
        "schema_version": "bs02c.musical_cues.v1",
        "clip": {
            "start_seconds": clip_start,
            "end_seconds_exclusive": clip_end,
            "fps": FPS,
            "frames": int(round((clip_end - clip_start) * FPS)),
            "frame_rounding": "signed_half_up",
            "end_exclusive": True,
        },
        "tempo": {
            "bpm": grid["bpm"],
            "phase_origin_seconds": grid["phase_origin_seconds"],
            "period_seconds": grid["period_seconds"],
            "meter": "unresolved",
            "max_abs_phase_error_seconds": round(max_phase, 6),
            "source": "bs02a.song_timing beats[].time_seconds",
        },
        "summary": {
            "beats_in_window": len(grid["beats"]),
            "partial_start_beats": sum(1 for beat in grid["beats"] if beat["partial_start"]),
            "partial_end_beats": sum(1 for beat in grid["beats"] if beat["partial_end"]),
            "accents": len(scored["accent_beat_indexes"]),
            "accent_beat_indexes": scored["accent_beat_indexes"],
            "subdivisions": sum(1 for cue in scored["cues"] if cue["type"] == "subdivision"),
            "bass_attacks": sum(1 for cue in scored["cues"] if cue["type"] == "bass_attack"),
            "median_strength": round(scored["median_strength"], 4),
            "vocal_regions": scored["vocal_regions"],
        },
        "cues": scored["cues"],
    }


def write_tables(document, directory):
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    json_path = directory / "musical_cues.json"
    csv_path = directory / "musical_cues.csv"
    json_path.write_text(json.dumps(document, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    fields = [
        "absolute_seconds", "clip_seconds", "absolute_frame", "clip_frame", "beat_index",
        "type", "strength", "confidence", "partial_start", "partial_end",
        "drum_norm", "bass_norm", "voice_norm", "is_downbeat", "evidence",
    ]
    with csv_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        for cue in document["cues"]:
            writer.writerow(cue)
    return json_path, csv_path


def find_audio(audio_dir):
    search = []
    if audio_dir:
        search.append(Path(audio_dir))
    env = os.environ.get("BABYSHARK_AUDIO_DIR")
    if env:
        search.append(Path(env))
    home = Path.home()
    search.append(home / "Desktop" / "babyshark-audio")
    found = {}
    for name, filename in [("master", MASTER_NAME)] + list(STEMS.items()):
        path = None
        for folder in search:
            candidate = folder / filename
            if candidate.is_file():
                path = candidate
                break
        found[name] = path
    return found


def decode_checked(path, expected_samples=None):
    import vocal_pilot
    audio = vocal_pilot.decode_pcm(path)
    if expected_samples is not None and len(audio) != expected_samples:
        raise SystemExit("%s decoded %d samples, expected %d" % (path, len(audio), expected_samples))
    return audio


def alignment_report(master, others):
    import qa_preview
    reference = mono_mix(master)
    report = []
    span = SR * 3
    positions = [10.0, 40.0, 70.0, 100.0, 120.0]
    for name, audio in others.items():
        if audio is None:
            report.append({"name": name, "available": False})
            continue
        candidate = mono_mix(audio)
        windows = []
        for start_s in positions:
            start = int(start_s * SR)
            if start + span > len(reference) or start + span > len(candidate):
                continue
            lag = qa_preview.lag_samples(reference[start:start + span], candidate[start:start + span], SR // 20)
            windows.append({"start_seconds": start_s, "lag_samples": int(lag)})
        lags = [item["lag_samples"] for item in windows]
        report.append({
            "name": name,
            "available": True,
            "samples": int(len(audio)),
            "master_samples": int(len(master)),
            "length_delta_samples": int(len(audio) - len(master)),
            "windows": windows,
            "median_lag_samples": int(np.median(lags)) if lags else None,
        })
    return report


def main():
    parser = argparse.ArgumentParser(description="Build a BS02-C musical cue table from local stems")
    parser.add_argument("--timing", required=True)
    parser.add_argument("--audio-dir", default=None)
    parser.add_argument("--out", required=True)
    parser.add_argument("--clip-start", type=float, default=CLIP_START)
    parser.add_argument("--clip-end", type=float, default=CLIP_END)
    args = parser.parse_args()
    timing = json.loads(Path(args.timing).read_text(encoding="utf-8"))
    contract_errors = contract.validate_timing_document(timing)
    if contract_errors:
        raise SystemExit("timing document: " + "; ".join(contract_errors[:8]))
    paths = find_audio(args.audio_dir)
    if paths["master"] is None or paths["drums"] is None or paths["bass"] is None:
        raise SystemExit("master, drums and bass are required")
    decoded = {"master": decode_checked(paths["master"], MASTER_SAMPLES)}
    availability = {}
    for name in STEMS:
        path = paths.get(name)
        availability[name] = path is not None
        if path is None:
            continue
        decoded[name] = decode_checked(path, MASTER_SAMPLES)
    document = build_cues(timing, decoded, args.clip_start, args.clip_end)
    document["alignment"] = alignment_report(decoded["master"], {key: decoded.get(key) for key in STEMS})
    document["availability"] = availability
    document["sources"] = {name: None if path is None else path.name for name, path in paths.items()}
    write_tables(document, args.out)
    summary = document["summary"]
    print(json.dumps({
        "cues": len(document["cues"]),
        "beats": summary["beats_in_window"],
        "accents": summary["accent_beat_indexes"],
        "subdivisions": summary["subdivisions"],
        "bass_attacks": summary["bass_attacks"],
        "vocal_regions": summary["vocal_regions"],
        "availability": availability,
        "alignment": [
            {"name": item["name"], "lag": item.get("median_lag_samples"), "delta": item.get("length_delta_samples")}
            for item in document["alignment"]
        ],
    }, indent=2))


if __name__ == "__main__":
    main()
