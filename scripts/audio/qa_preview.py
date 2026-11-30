"""Probe a BS02-A timing review without listening to it.

Checks container duration, audio lag against the decoded master, and the
machine-readable pixels written by render_review.py. Exits 0 when the
measured offset and the sampled flashes agree with the timing document.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
import analyze
import contract
import render_review


FRAME_TOLERANCE_MS = 1000.0 / 30.0


def probe(path):
    output = subprocess.check_output(
        ["ffprobe", "-v", "error", "-print_format", "json", "-show_format", "-show_streams", str(path)],
        text=True,
    )
    return json.loads(output)


def decode_audio(path):
    return analyze.decode_pcm(path)


def stream(probe_doc, kind):
    for item in probe_doc.get("streams") or []:
        if item.get("codec_type") == kind:
            return item
    return {}


def lag_samples(reference, candidate, max_lag):
    """Positive when candidate is late: candidate[i] ~= reference[i - lag]."""
    length = min(len(reference), len(candidate))
    reference = np.asarray(reference[:length], dtype=np.float64)
    candidate = np.asarray(candidate[:length], dtype=np.float64)
    reference = reference - reference.mean()
    candidate = candidate - candidate.mean()
    corr = np.fft.irfft(np.fft.rfft(candidate) * np.conj(np.fft.rfft(reference)), n=length)
    lags = np.concatenate([
        np.arange(0, max_lag + 1),
        np.arange(-max_lag, 0),
    ])
    scores = np.array([corr[lag % length] for lag in lags])
    return int(lags[int(np.argmax(scores))])


def correlation_at_lag(reference, candidate, lag):
    reference = np.asarray(reference, dtype=np.float64)
    candidate = np.asarray(candidate, dtype=np.float64)
    if lag >= 0:
        left = reference[:len(reference) - lag] if lag else reference
        right = candidate[lag:lag + len(left)]
    else:
        right = candidate[:len(candidate) + lag]
        left = reference[-lag:-lag + len(right)]
    count = min(len(left), len(right))
    if count < 1000:
        return None
    left = left[:count] - left[:count].mean()
    right = right[:count] - right[:count].mean()
    denom = float(np.linalg.norm(left) * np.linalg.norm(right))
    if denom == 0:
        return None
    return float(np.dot(left, right) / denom)


def self_check_lag():
    sr = 8000
    reference = np.random.RandomState(0).randn(sr).astype(np.float64)
    candidate = np.zeros_like(reference)
    candidate[80:] = reference[:-80]
    lag = lag_samples(reference, candidate, 200)
    if lag != 80:
        raise RuntimeError("lag self-check returned %s" % lag)


def mean_rgb(image, box):
    x0, y0, x1, y1 = box
    crop = np.asarray(image)[y0 + 4:y1 - 4, x0 + 4:x1 - 4]
    return [round(float(value), 2) for value in crop.reshape(-1, crop.shape[-1])[:, :3].mean(axis=0)]


def near(actual, expected, tolerance):
    return all(abs(a - b) <= tolerance for a, b in zip(actual, expected))


def extract_frames(video, frame_numbers, directory):
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    ordered = sorted(set(int(frame) for frame in frame_numbers))
    expression = "+".join("eq(n\\,%d)" % frame for frame in ordered)
    pattern = str(directory / "frame_%03d.png")
    subprocess.check_call([
        "ffmpeg", "-y", "-v", "error",
        "-i", str(video),
        "-vf", "select='%s'" % expression,
        "-fps_mode", "vfr",
        pattern,
    ])
    paths = {}
    for index, frame in enumerate(ordered, start=1):
        paths[frame] = directory / ("frame_%03d.png" % index)
        if not paths[frame].is_file():
            raise RuntimeError("missing extracted frame %s" % frame)
    return paths


def choose_frames(document):
    beats = document["beats"]
    picks = [0, len(beats) // 5, 2 * len(beats) // 5, 3 * len(beats) // 5, 4 * len(beats) // 5, len(beats) - 1]
    selected = []
    seen = set()
    for index in picks:
        beat = beats[max(0, min(len(beats) - 1, index))]
        frame = int(beat["frame"])
        if frame not in seen:
            selected.append(frame)
            seen.add(frame)
        off = frame + 8
        if off not in seen:
            selected.append(off)
            seen.add(off)
    # A phrase frame and a gap, when both exist.
    phrases = document["vocal_phrases"]
    if phrases:
        phrase_frame = int(round((phrases[0]["start_seconds"] + phrases[0]["end_seconds"]) / 2.0 * 30))
        if phrase_frame not in seen:
            selected.append(phrase_frame)
    gap = None
    for phrase, nxt in zip(phrases, phrases[1:]):
        if nxt["start_seconds"] - phrase["end_seconds"] > 0.4:
            gap = int(round((phrase["end_seconds"] + nxt["start_seconds"]) / 2.0 * 30))
            break
    if gap is not None and gap not in seen:
        selected.append(gap)
    limit = contract.exclusive_end_frame(document["source"]["duration_seconds"])
    return [frame for frame in selected if 0 <= frame < limit]


def measure(document, song, video):
    self_check_lag()
    info = probe(video)
    video_stream = stream(info, "video")
    audio_stream = stream(info, "audio")
    source = decode_audio(song)
    rendered = decode_audio(video)
    sr = int(document["source"]["sample_rate"])
    if source.shape[0] != document["source"]["sample_count"]:
        raise RuntimeError("source decode does not match the timing document")
    if int(source.shape[1]) != 2 or int(rendered.shape[1]) != 2:
        raise RuntimeError("expected stereo")
    max_lag = int(0.20 * sr)
    windows = []
    duration = document["source"]["duration_seconds"]
    for start in (1.0, duration * 0.35, duration * 0.70):
        a0 = int(start * sr)
        a1 = min(source.shape[0] - max_lag - 1, a0 + 8 * sr)
        if a1 - a0 < sr:
            continue
        lag = lag_samples(source[a0:a1, 0], rendered[a0:a1, 0], max_lag)
        score = correlation_at_lag(source[a0:a1, 0], rendered[a0:a1, 0], lag)
        windows.append({
            "start_seconds": round(start, 3),
            "lag_samples": lag,
            "lag_ms": round(lag / float(sr) * 1000.0, 3),
            "correlation": None if score is None else round(score, 4),
        })
    lags = [item["lag_ms"] for item in windows]
    median_lag = float(np.median(lags)) if lags else None
    video_frames = int(video_stream.get("nb_frames") or 0)
    video_rate = video_stream.get("r_frame_rate") or video_stream.get("avg_frame_rate")
    expected_frames = contract.exclusive_end_frame(duration)
    source_samples = int(source.shape[0])
    rendered_samples = int(rendered.shape[0])
    pad_samples = int(round(expected_frames / 30.0 * sr)) - source_samples
    video_duration = float(video_stream.get("duration") or 0)
    audio_duration = float(audio_stream.get("duration") or 0)
    format_duration = float((info.get("format") or {}).get("duration") or 0)
    frames = choose_frames(document)
    beat_by_frame = {int(beat["frame"]): beat for beat in document["beats"]}
    pixel_rows = []
    with tempfile.TemporaryDirectory(prefix="bs02a-frames-") as temporary:
        paths = extract_frames(video, frames, temporary)
        for frame_number in frames:
            image = Image.open(paths[frame_number]).convert("RGB")
            beat = beat_by_frame.get(frame_number)
            time_seconds = frame_number / 30.0
            phrase = None
            for item in document["vocal_phrases"]:
                if item["start_seconds"] <= time_seconds < item["end_seconds"]:
                    phrase = item
                    break
            section_index = 0
            for index, section in enumerate(document["sections"]):
                end = section["end_seconds"]
                if index == len(document["sections"]) - 1:
                    end = max(end, duration)
                if section["start_seconds"] <= time_seconds < end or (
                    index == len(document["sections"]) - 1 and time_seconds >= section["start_seconds"]
                ):
                    section_index = index
                    break
            beat_rgb = mean_rgb(image, render_review.QA_BEAT_BOX)
            vocal_rgb = mean_rgb(image, render_review.QA_VOCAL_BOX)
            down_rgb = mean_rgb(image, render_review.QA_DOWNBEAT_BOX)
            section_rgb = mean_rgb(image, (
                render_review.QA_SECTION_PIXEL[0],
                render_review.QA_SECTION_PIXEL[1],
                render_review.QA_SECTION_PIXEL[0] + 16,
                render_review.QA_SECTION_PIXEL[1] + 16,
            ))
            disc = np.asarray(image)[render_review.DISC_CENTER[1], render_review.DISC_CENTER[0]]
            ring = np.asarray(image)[render_review.RING_SAMPLE[1], render_review.RING_SAMPLE[0]]
            expect_beat = beat is not None
            expect_vocal = phrase is not None
            if beat is None or beat.get("is_downbeat") is False:
                expect_down = render_review.QA_DOWNBEAT_OFF
            elif beat.get("is_downbeat") is True:
                expect_down = render_review.QA_DOWNBEAT_ON
            else:
                expect_down = render_review.QA_DOWNBEAT_UNRESOLVED
            beat_ok = near(beat_rgb, render_review.QA_BEAT_ON if expect_beat else render_review.QA_BEAT_OFF, 18)
            vocal_ok = near(vocal_rgb, render_review.QA_VOCAL_ON if expect_vocal else render_review.QA_VOCAL_OFF, 18)
            down_ok = near(down_rgb, expect_down, 18)
            section_ok = near(section_rgb, render_review.section_color(section_index), 40)
            if expect_beat and beat.get("is_downbeat") is True:
                flash_ok = int(disc[0]) > 180 and int(ring[1]) > 140 and int(ring[2]) > 140
            elif expect_beat:
                flash_ok = int(disc[0]) > 180 and int(ring[0]) < 80
            else:
                flash_ok = int(disc[0]) < 160
            pixel_rows.append({
                "frame": frame_number,
                "time_seconds": round(time_seconds, 3),
                "beat_index": None if beat is None else beat["beat_index"],
                "beat_ok": beat_ok,
                "vocal_ok": vocal_ok,
                "downbeat_ok": down_ok,
                "section_ok": section_ok,
                "visible_flash_ok": flash_ok,
                "beat_rgb": beat_rgb,
                "vocal_rgb": vocal_rgb,
                "downbeat_rgb": down_rgb,
                "section_rgb": section_rgb,
                "disc_rgb": [int(value) for value in disc[:3]],
                "ring_rgb": [int(value) for value in ring[:3]],
            })
    audio_lag_ok = median_lag is not None and abs(median_lag) <= FRAME_TOLERANCE_MS and all(
        item["correlation"] is not None and item["correlation"] >= 0.9 for item in windows
    )
    duration_delta_ms = abs(video_duration - audio_duration) * 1000.0
    # The intentional silence pad, plus AAC priming that the edit list may hide.
    explained_pad_ms = max(0, pad_samples) / float(sr) * 1000.0
    source_vs_video_ms = abs(video_duration - duration) * 1000.0
    duration_ok = (
        video_frames == expected_frames
        and duration_delta_ms <= FRAME_TOLERANCE_MS
        and source_vs_video_ms <= FRAME_TOLERANCE_MS + explained_pad_ms + 5.0
    )
    pixels_ok = all(
        row["beat_ok"] and row["vocal_ok"] and row["downbeat_ok"] and row["section_ok"] and row["visible_flash_ok"]
        for row in pixel_rows
    )
    return {
        "video": {
            "width": int(video_stream.get("width") or 0),
            "height": int(video_stream.get("height") or 0),
            "codec": video_stream.get("codec_name"),
            "frames": video_frames,
            "expected_frames": expected_frames,
            "rate": video_rate,
            "duration_seconds": video_duration,
            "start_time_seconds": float(video_stream.get("start_time") or 0),
        },
        "audio": {
            "codec": audio_stream.get("codec_name"),
            "sample_rate": audio_stream.get("sample_rate"),
            "duration_seconds": audio_duration,
            "start_time_seconds": float(audio_stream.get("start_time") or 0),
            "rendered_samples": rendered_samples,
            "source_samples": source_samples,
            "intentional_silence_pad_samples": pad_samples,
            "intentional_silence_pad_ms": round(explained_pad_ms, 3),
        },
        "format_duration_seconds": format_duration,
        "windows": windows,
        "median_audio_lag_ms": None if median_lag is None else round(median_lag, 3),
        "video_audio_duration_delta_ms": round(duration_delta_ms, 3),
        "source_vs_video_ms": round(source_vs_video_ms, 3),
        "pixels": pixel_rows,
        "audio_lag_ok": audio_lag_ok,
        "duration_ok": duration_ok,
        "pixels_ok": pixels_ok,
        "pass": bool(audio_lag_ok and duration_ok and pixels_ok and video_stream.get("width") == 1920 and video_stream.get("height") == 1080),
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description="Measure BS02-A preview sync.")
    parser.add_argument("--timing", required=True)
    parser.add_argument("--song", required=True)
    parser.add_argument("--video", required=True)
    parser.add_argument("--report", required=True)
    args = parser.parse_args(argv)
    document = json.loads(Path(args.timing).read_text())
    report = measure(document, args.song, args.video)
    Path(args.report).write_text(json.dumps(report, indent=2) + "\n")
    print("median_audio_lag_ms %s" % report["median_audio_lag_ms"])
    print("video_audio_duration_delta_ms %s" % report["video_audio_duration_delta_ms"])
    print("frames %s expected %s" % (report["video"]["frames"], report["video"]["expected_frames"]))
    print("pixels_ok %s audio_lag_ok %s duration_ok %s pass %s" % (
        report["pixels_ok"], report["audio_lag_ok"], report["duration_ok"], report["pass"],
    ))
    return 0 if report["pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
