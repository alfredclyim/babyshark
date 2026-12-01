"""Build the clean and annotated BS02-B1 review movies from AE frames.

The annotated movie uses the same frames as the clean movie. Burn-in is a
bottom caption: timecode, mouth index, approximate viseme, and the voice
envelope. Beat ticks use the existing constant grid and are not downbeats.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "audio"))
import qa_preview
import vocal_pilot


WIDTH = 1920
HEIGHT = 1080
FPS = 30
SR = 44100


def event_at(events, frame):
    for event in events:
        if event["start_frame"] <= frame < event["end_frame_exclusive"]:
            return event
    return events[-1]


def load_envelope(path):
    rows = []
    with open(path, "r", encoding="utf-8") as handle:
        next(handle)
        for line in handle:
            parts = line.strip().split(",")
            if len(parts) < 4:
                continue
            rows.append(float(parts[3]))
    values = np.asarray(rows, dtype=np.float64)
    peak = float(values.max()) if values.size else 1.0
    if peak <= 0:
        peak = 1.0
    return values / peak


def draw_review(image, frame, event, envelope, beats):
    frame_image = image.copy()
    draw = ImageDraw.Draw(frame_image)
    bar_top = HEIGHT - 78
    draw.rectangle((0, bar_top, WIDTH, HEIGHT), fill=(233, 233, 230))
    absolute = 5.0 + frame / float(FPS)
    minutes = int(absolute // 60)
    seconds = absolute - minutes * 60
    timecode = "%02d:%06.3f  frame %03d" % (minutes, seconds, frame)
    label = "MOUTH %d  %s  %s" % (event["mouth_index"], event["viseme_class"], event["status"])
    draw.text((24, bar_top + 8), timecode, fill=(20, 24, 28))
    draw.text((24, bar_top + 32), label, fill=(20, 24, 28))
    plot_left = 620
    plot_right = WIDTH - 24
    plot_top = bar_top + 14
    plot_bottom = HEIGHT - 14
    draw.rectangle((plot_left, plot_top, plot_right, plot_bottom), outline=(40, 48, 56))
    if envelope.size:
        step = max(1, len(envelope) // max(1, plot_right - plot_left))
        sampled = envelope[::step]
        span = plot_right - plot_left - 2
        for index, value in enumerate(sampled):
            x = plot_left + 1 + int(index / max(1, len(sampled) - 1) * span)
            y = plot_bottom - 1 - int(np.clip(value, 0.0, 1.0) * (plot_bottom - plot_top - 2))
            draw.line((x, plot_bottom - 1, x, y), fill=(30, 90, 140))
        playhead = plot_left + 1 + int(frame / max(1, len(envelope) - 1) * span)
        draw.line((playhead, plot_top, playhead, plot_bottom), fill=(160, 40, 40))
        for beat in beats:
            if 0 <= beat < len(envelope):
                x = plot_left + 1 + int(beat / max(1, len(envelope) - 1) * span)
                draw.line((x, plot_top, x, plot_top + 6), fill=(90, 90, 90))
    draw.text((plot_left, bar_top - 2), "voice envelope  |  gray ticks = timing grid, meter unresolved", fill=(20, 24, 28))
    return frame_image


def beat_frames(pilot_start, pilot_end, bpm, phase):
    frames = []
    beat = 0
    while True:
        time = phase + beat * 60.0 / bpm
        if time >= pilot_end:
            break
        if time >= pilot_start:
            frames.append(int(round((time - pilot_start) * FPS)))
        beat += 1
    return frames


def encode(frame_paths, audio, destination, paint=None):
    destination = Path(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    pcm = destination.with_suffix(".f32le")
    np.asarray(audio, dtype=np.float32).tofile(pcm)
    command = [
        "ffmpeg", "-y", "-v", "error",
        "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", "%dx%d" % (WIDTH, HEIGHT), "-r", str(FPS),
        "-i", "pipe:0",
        "-f", "f32le", "-ar", str(SR), "-ac", "2", "-i", str(pcm),
        "-map", "0:v:0", "-map", "1:a:0",
        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "18", "-preset", "veryfast",
        "-c:a", "aac", "-b:a", "192k", "-ar", str(SR),
        "-muxdelay", "0", "-muxpreload", "0",
        "-movflags", "+faststart",
        str(destination),
    ]
    process = subprocess.Popen(command, stdin=subprocess.PIPE, stderr=subprocess.PIPE)
    try:
        for index, path in enumerate(frame_paths):
            image = Image.open(path).convert("RGB")
            if image.size != (WIDTH, HEIGHT):
                raise RuntimeError("frame size %s" % (image.size,))
            if paint is not None:
                image = paint(image, index)
            process.stdin.write(np.asarray(image, dtype=np.uint8).tobytes())
        process.stdin.close()
        error = process.stderr.read().decode("utf-8", "replace")
        code = process.wait()
        if code != 0:
            raise RuntimeError(error[-2000:])
    finally:
        if process.poll() is None:
            process.kill()
        pcm.unlink(missing_ok=True)


def corrected_audio(audio, reference_wav, destination, frame_paths, paint=None):
    """Encode once. If AAC priming shifts the song, shift the original PCM and encode again."""
    audio = np.asarray(audio, dtype=np.float32)
    encode(frame_paths, audio, destination, paint)
    reference = vocal_pilot.decode_pcm(reference_wav)[:, 0]
    limit = 44100 // 30 * 4

    def measure():
        rendered = vocal_pilot.decode_pcm(destination)[:, 0]
        return qa_preview.lag_samples(reference, rendered, limit)

    lag = measure()
    # One frame is 1470 samples. Leave a smaller encoder offset untouched.
    if abs(lag) <= 44100 // 30:
        return lag
    shifted = audio
    if lag > 0:
        # Output is late by `lag` samples. Start the source that many samples earlier
        # by removing them from the front and padding the end, so the file stays the
        # same length and the song samples land on the reference.
        tail = np.zeros((lag, audio.shape[1]), dtype=np.float32)
        shifted = np.concatenate([audio[lag:], tail], axis=0)
    else:
        head = np.zeros((-lag, audio.shape[1]), dtype=np.float32)
        shifted = np.concatenate([head, audio], axis=0)[:audio.shape[0]]
    encode(frame_paths, shifted, destination, paint)
    return measure()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--frames", required=True)
    parser.add_argument("--events", required=True)
    parser.add_argument("--features", required=True)
    parser.add_argument("--audio", required=True)
    parser.add_argument("--clean", required=True)
    parser.add_argument("--review", required=True)
    parser.add_argument("--bpm", type=float, default=115.0016)
    parser.add_argument("--phase", type=float, default=0.006)
    args = parser.parse_args()
    document = json.loads(Path(args.events).read_text())
    events = document["events"]
    envelope = load_envelope(args.features)
    beats = beat_frames(5.0, 30.0, args.bpm, args.phase)
    frames = [Path(args.frames) / ("frame_%04d.png" % index) for index in range(750)]
    missing = [path for path in frames if not path.is_file()]
    if missing:
        raise SystemExit("missing %d frames, first %s" % (len(missing), missing[0]))
    audio = vocal_pilot.decode_pcm(args.audio)
    if audio.shape[0] != 750 * (SR // FPS):
        raise SystemExit("audio samples %d" % audio.shape[0])
    clean_lag = corrected_audio(audio, args.audio, args.clean, frames, None)
    def paint(image, index, _events=events, _envelope=envelope, _beats=beats):
        return draw_review(image, index, event_at(_events, index), _envelope, _beats)
    review_lag = corrected_audio(audio, args.audio, args.review, frames, paint)
    print("clean_lag %d review_lag %d" % (clean_lag, review_lag))


if __name__ == "__main__":
    main()
