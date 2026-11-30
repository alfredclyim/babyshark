"""Song-timing contract for BS02-A.

Canonical time is seconds from the start of decoded playback.
Beat indices are zero-based and are not assumed to start at time zero.
Frame indices are zero-based. The nearest frame uses half-up rounding:
floor(time_seconds * fps + 1/2), with values within 1e-8 of an exact half
snapped onto that half before rounding so binary noise cannot round down.
"""

from __future__ import annotations

import csv
import math
from pathlib import Path


FPS = 30
SCHEMA_VERSION = "bs02a.song_timing.v1"


class TimingError(ValueError):
    """The timing document or a conversion request is invalid."""


class OutOfRange(TimingError):
    """The time or beat is outside the explicit beat map."""


def nearest_frame(time_seconds, fps=FPS):
    """Return the 0-based frame nearest to time_seconds. Ties round half up."""
    if time_seconds < -1e-12:
        raise TimingError("time_seconds must be >= 0")
    if time_seconds < 0:
        time_seconds = 0.0
    scaled = float(time_seconds) * float(fps)
    base = math.floor(scaled)
    half = base + 0.5
    if abs(scaled - half) < 1e-8:
        scaled = half
    return int(math.floor(scaled + 0.5))


def exclusive_end_frame(duration_seconds, fps=FPS):
    """First frame index at or after duration_seconds. The end index is exclusive."""
    if duration_seconds < 0:
        raise TimingError("duration_seconds must be >= 0")
    scaled = float(duration_seconds) * float(fps)
    if abs(scaled - round(scaled)) < 1e-8:
        scaled = float(round(scaled))
    return int(math.ceil(scaled - 1e-12))


def inclusive_start_frame(time_seconds, fps=FPS):
    """First frame whose interval contains time_seconds.

    Frame k covers [k/fps, (k+1)/fps). An exact boundary belongs to the frame
    that starts there, so adjacent sections do not share a frame.
    """
    if time_seconds < -1e-12:
        raise TimingError("time_seconds must be >= 0")
    scaled = float(time_seconds) * float(fps)
    if abs(scaled - round(scaled)) < 1e-8:
        scaled = float(round(scaled))
    return int(math.floor(scaled + 1e-12))


def quantization_error(time_seconds, fps=FPS):
    """Signed seconds: nearest frame timestamp minus the source time."""
    frame = nearest_frame(time_seconds, fps)
    return (frame / float(fps)) - float(time_seconds)


def beat_times_from_document(document):
    beats = document.get("beats") or []
    if not beats:
        raise TimingError("beat map is empty")
    ordered = sorted(beats, key=lambda item: item["beat_index"])
    indices = [int(item["beat_index"]) for item in ordered]
    times = [float(item["time_seconds"]) for item in ordered]
    if indices != list(range(indices[0], indices[0] + len(indices))):
        raise TimingError("beat_index values must be contiguous")
    if indices[0] != 0:
        raise TimingError("beat_index must start at 0")
    return times


def _edge_period(times, at_start):
    if len(times) < 2:
        raise TimingError("at least two beats are required to extrapolate")
    if at_start:
        period = times[1] - times[0]
    else:
        period = times[-1] - times[-2]
    if period <= 0:
        raise TimingError("beat periods must be positive")
    return period


def seconds_to_song_beat(time_seconds, beat_times, extrapolate=False):
    """Map absolute seconds to a fractional beat index.

    Interpolation is linear between explicit beat timestamps.
    Before the first beat and after the last beat, the call raises OutOfRange
    unless extrapolate is true. Extrapolation uses the first or last interval
    and is flagged. It is not a claim that the music continues.
    """
    times = [float(value) for value in beat_times]
    if any(times[i] >= times[i + 1] for i in range(len(times) - 1)):
        raise TimingError("beat times must be strictly increasing")
    t = float(time_seconds)
    if t < times[0] or t > times[-1]:
        if not extrapolate:
            raise OutOfRange(
                "time %.6f is outside explicit beats [%.6f, %.6f]"
                % (t, times[0], times[-1])
            )
        if t < times[0]:
            period = _edge_period(times, True)
            beat = (t - times[0]) / period
        else:
            period = _edge_period(times, False)
            beat = (len(times) - 1) + (t - times[-1]) / period
        return {"beat": beat, "extrapolated": True}
    # Rightmost exact beat, otherwise the interval that contains t.
    if t == times[-1]:
        return {"beat": float(len(times) - 1), "extrapolated": False}
    hi = 1
    while hi < len(times) and times[hi] < t:
        hi += 1
    lo = hi - 1
    if times[hi] == t:
        return {"beat": float(hi), "extrapolated": False}
    span = times[hi] - times[lo]
    frac = (t - times[lo]) / span
    return {"beat": lo + frac, "extrapolated": False}


def song_beat_to_seconds(beat, beat_times, extrapolate=False):
    """Map a fractional beat index to absolute seconds."""
    times = [float(value) for value in beat_times]
    if any(times[i] >= times[i + 1] for i in range(len(times) - 1)):
        raise TimingError("beat times must be strictly increasing")
    value = float(beat)
    last = len(times) - 1
    if value < 0 or value > last:
        if not extrapolate:
            raise OutOfRange(
                "beat %.6f is outside explicit beat indices 0..%d" % (value, last)
            )
        if value < 0:
            period = _edge_period(times, True)
            seconds = times[0] + value * period
        else:
            period = _edge_period(times, False)
            seconds = times[-1] + (value - last) * period
        return {"seconds": seconds, "extrapolated": True}
    lo = int(math.floor(value + 1e-12))
    if lo >= last:
        return {"seconds": times[-1], "extrapolated": False}
    frac = value - lo
    seconds = times[lo] + frac * (times[lo + 1] - times[lo])
    return {"seconds": seconds, "extrapolated": False}


def b02_beat_to_seconds(beat, bpm):
    """Existing BS01-B02 mapping. Beat 0 is composition time 0. Tempo is constant.

    This matches library_support.jsx beatFrame(): round(beat * fps * 60 / bpm) / fps
    at the time level, before frame rounding.
    """
    if bpm <= 0:
        raise TimingError("bpm must be positive")
    return float(beat) * 60.0 / float(bpm)


def b02_beat_to_frame(beat, bpm, fps=FPS):
    """Frame placement used by scripts/after_effects/library_support.jsx."""
    if bpm <= 0:
        raise TimingError("bpm must be positive")
    return int(round(float(beat) * float(fps) * 60.0 / float(bpm)))


def validate_timing_document(document):
    """Return a list of error strings. An empty list means the document passed."""
    errors = []

    def need(condition, message):
        if not condition:
            errors.append(message)

    need(isinstance(document, dict), "document is not an object")
    if not isinstance(document, dict):
        return errors
    need(document.get("schema_version") == SCHEMA_VERSION, "schema_version mismatch")
    fps = document.get("fps")
    need(fps == FPS, "fps must be 30")
    need(document.get("time_origin") == "decoded_playback_start", "time_origin mismatch")
    rounding = document.get("frame_rounding") or {}
    need(rounding.get("rule") == "half_up", "frame_rounding.rule must be half_up")
    need(rounding.get("index_base") == 0, "frame index base must be 0")

    source = document.get("source") or {}
    duration = source.get("duration_seconds")
    need(isinstance(duration, (int, float)) and duration > 0, "duration_seconds missing")
    need(isinstance(source.get("sample_rate"), int) and source["sample_rate"] > 0, "sample_rate missing")
    need(source.get("channels") == 2 or isinstance(source.get("channels"), int), "channels missing")
    need(isinstance(source.get("sample_count"), int) and source["sample_count"] > 0, "sample_count missing")
    need(isinstance(source.get("sha256"), str) and len(source.get("sha256", "")) == 64, "sha256 missing")
    if isinstance(duration, (int, float)) and isinstance(source.get("sample_rate"), int):
        expected = source["sample_count"] / float(source["sample_rate"])
        need(abs(expected - duration) < 1e-6, "duration_seconds does not match sample_count / sample_rate")

    beats = document.get("beats")
    need(isinstance(beats, list) and len(beats) >= 2, "need at least two beats")
    times = []
    if isinstance(beats, list):
        for index, beat in enumerate(beats):
            prefix = "beat[%d]" % index
            need(isinstance(beat, dict), prefix + " is not an object")
            if not isinstance(beat, dict):
                continue
            need(beat.get("beat_index") == index, prefix + " beat_index is not contiguous from 0")
            t = beat.get("time_seconds")
            need(isinstance(t, (int, float)) and math.isfinite(t), prefix + " time is not finite")
            if not isinstance(t, (int, float)) or not math.isfinite(t):
                continue
            if isinstance(duration, (int, float)):
                need(0 <= t <= duration + 1e-6, prefix + " time out of range")
            if times:
                need(t > times[-1], prefix + " time is not strictly increasing")
            times.append(float(t))
            if fps == FPS:
                expected_frame = nearest_frame(float(t), fps)
                need(beat.get("frame") == expected_frame, prefix + " frame does not match half-up rounding")
            down = beat.get("is_downbeat")
            need(down in (True, False, None), prefix + " is_downbeat must be true, false, or null")
            need(beat.get("status") in ("observed", "grid", "extrapolated"), prefix + " bad status")
            if down is None:
                need(beat.get("bar_index") is None, prefix + " bar_index set while downbeat is unresolved")
                need(beat.get("beat_in_bar") is None, prefix + " beat_in_bar set while downbeat is unresolved")
            if "mouth_index" in beat:
                errors.append(prefix + " must not assign a mouth index")

    sections = document.get("sections")
    need(isinstance(sections, list) and sections, "sections missing")
    if isinstance(sections, list) and isinstance(duration, (int, float)) and sections:
        cursor = 0.0
        for index, section in enumerate(sections):
            prefix = "section[%d]" % index
            need(isinstance(section, dict), prefix + " is not an object")
            if not isinstance(section, dict):
                continue
            start = section.get("start_seconds")
            end = section.get("end_seconds")
            need(isinstance(start, (int, float)) and isinstance(end, (int, float)), prefix + " bounds missing")
            if not isinstance(start, (int, float)) or not isinstance(end, (int, float)):
                continue
            need(start >= 0 and end > start, prefix + " invalid interval")
            need(abs(start - cursor) < 1e-4, prefix + " leaves a gap or overlap at %.6f" % cursor)
            if fps == FPS:
                need(
                    section.get("start_frame") == inclusive_start_frame(float(start), fps),
                    prefix + " start_frame mismatch",
                )
                need(
                    section.get("end_frame_exclusive") == exclusive_end_frame(float(end), fps),
                    prefix + " end_frame_exclusive mismatch",
                )
            cursor = float(end)
            if "mouth_index" in section:
                errors.append(prefix + " must not assign a mouth index")
        need(abs(cursor - float(duration)) < 1e-3, "sections do not cover the decoded duration")

    phrases = document.get("vocal_phrases")
    need(isinstance(phrases, list), "vocal_phrases missing")
    if isinstance(phrases, list):
        for index, phrase in enumerate(phrases):
            prefix = "phrase[%d]" % index
            need(isinstance(phrase, dict), prefix + " is not an object")
            if not isinstance(phrase, dict):
                continue
            start = phrase.get("start_seconds")
            end = phrase.get("end_seconds")
            need(isinstance(start, (int, float)) and isinstance(end, (int, float)) and end > start, prefix + " bad bounds")
            if isinstance(duration, (int, float)) and isinstance(start, (int, float)):
                need(0 <= start and end <= duration + 1e-3, prefix + " outside the song")
            need(phrase.get("text") is None or isinstance(phrase.get("text"), str), prefix + " text type")
            need("status" in phrase, prefix + " status missing")
            if phrase.get("text"):
                need(phrase.get("status") not in (None, ""), prefix + " text requires a status")
            need("mouth_index" not in phrase, prefix + " must not assign a mouth index")
            words = phrase.get("words")
            need(words is None or isinstance(words, list), prefix + " words must be a list or null")

    tempo = document.get("tempo") or {}
    need("status" in tempo, "tempo.status missing")
    need(tempo.get("status") in ("constant", "variable", "unresolved"), "tempo.status invalid")
    if tempo.get("status") == "constant":
        need(isinstance(tempo.get("primary_bpm"), (int, float)) and tempo["primary_bpm"] > 0, "constant tempo needs primary_bpm")
    meter = document.get("meter_segments")
    need(isinstance(meter, list) and meter, "meter_segments missing")
    return errors


def write_csv(path, rows, fieldnames):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            encoded = {}
            for key in fieldnames:
                value = row.get(key)
                if value is None:
                    encoded[key] = ""
                elif isinstance(value, bool):
                    encoded[key] = "true" if value else "false"
                else:
                    encoded[key] = value
            writer.writerow(encoded)


def export_tables(document, directory):
    """Write beats, sections, vocal phrases, and After Effects marker CSVs."""
    directory = Path(directory)
    beats = document["beats"]
    write_csv(
        directory / "beats.csv",
        beats,
        [
            "beat_index", "time_seconds", "sample_index", "frame",
            "quantization_error_seconds", "bar_index", "beat_in_bar",
            "human_bar", "is_downbeat", "confidence", "status", "evidence",
        ],
    )
    write_csv(
        directory / "sections.csv",
        document["sections"],
        [
            "id", "label", "start_seconds", "end_seconds", "start_frame",
            "end_frame_exclusive", "confidence", "repeat_group",
        ],
    )
    phrases = []
    for phrase in document["vocal_phrases"]:
        item = dict(phrase)
        item["text"] = "" if phrase.get("text") is None else phrase["text"]
        phrases.append(item)
    write_csv(
        directory / "vocal_phrases.csv",
        phrases,
        [
            "id", "start_seconds", "end_seconds", "start_frame",
            "end_frame_exclusive", "text", "status", "confidence",
        ],
    )
    markers = []
    for beat in beats:
        down = beat.get("is_downbeat")
        if down is True:
            kind = "downbeat"
        elif down is False:
            kind = "beat"
        else:
            kind = "beat_meter_unresolved"
        markers.append({
            "time_seconds": beat["time_seconds"],
            "frame": beat["frame"],
            "label": "beat %d" % beat["beat_index"],
            "type": kind,
        })
    for section in document["sections"]:
        markers.append({
            "time_seconds": section["start_seconds"],
            "frame": section["start_frame"],
            "label": section["label"],
            "type": "section",
        })
    for phrase in document["vocal_phrases"]:
        markers.append({
            "time_seconds": phrase["start_seconds"],
            "frame": phrase["start_frame"],
            "label": phrase["id"],
            "type": "vocal_phrase",
        })
    markers.sort(key=lambda item: (item["time_seconds"], item["type"], item["label"]))
    write_csv(
        directory / "ae_markers.csv",
        markers,
        ["time_seconds", "frame", "label", "type"],
    )
