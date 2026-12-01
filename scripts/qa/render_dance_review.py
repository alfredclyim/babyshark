"""Encode the BS02-C clean and review movies from rendered frames.

The review movie uses the same pictures as the clean movie. Burn-in is a
timecode, the active body and fin actions, and an accent tag. Beat flashes
use the cue table's clip frames. They are not a phase-reset grid and they
are not downbeats.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "audio"))
import qa_preview
import vocal_pilot


WIDTH = 1920
HEIGHT = 1080
FPS = 30
SR = 44100
PIP_BOX = (23, 107, 49, 133)
PIP_COLOR = (38, 51, 71)


def load_font(size):
    for path in (
        "/System/Library/Fonts/Supplemental/Arial.ttf",
        "/Library/Fonts/Arial.ttf",
        "/System/Library/Fonts/Helvetica.ttc",
    ):
        if Path(path).is_file():
            return ImageFont.truetype(path, size)
    return ImageFont.load_default()


def active_labels(events, frame, wanted):
    labels = []
    for event in events:
        start = int(event["start_frame"])
        end = start + int(event["duration_frames"])
        if not (start <= frame < end):
            continue
        channels = event.get("channels") or []
        if any(channel in wanted for channel in channels):
            labels.append(event["label"])
    return labels


def draw_review(image, frame, events, flashes, accents):
    frame_image = image.copy()
    draw = ImageDraw.Draw(frame_image)
    if frame in flashes or (frame - 1) in flashes:
        draw.rectangle(PIP_BOX, fill=PIP_COLOR)
    font = draw_review.font
    small = draw_review.small
    absolute = 5.0 + frame / float(FPS)
    minutes = int(absolute // 60)
    seconds = absolute - minutes * 60
    timecode = "%02d:%06.3f   frame %03d   song %.3fs" % (minutes, seconds, frame, absolute)
    body = " / ".join(active_labels(events, frame, {"body"})) or "body rest"
    fins = " / ".join(active_labels(events, frame, {"fin_left", "fin_right", "fin_lower", "fin_dorsal"})) or "fins rest"
    draw.rectangle((0, HEIGHT - 96, WIDTH, HEIGHT), fill=(233, 233, 230))
    draw.text((24, HEIGHT - 88), timecode, fill=(20, 24, 28), font=font)
    draw.text((24, HEIGHT - 52), "BODY  " + body, fill=(20, 24, 28), font=small)
    draw.text((720, HEIGHT - 52), "FINS  " + fins, fill=(20, 24, 28), font=small)
    accent = None
    for cue in accents:
        if abs(frame - int(cue["clip_frame"])) <= 1:
            accent = cue
            break
    if accent is not None:
        draw.text((24, 24), "ACCENT  beat %s   strength %.2f" % (accent["beat_index"], float(accent["strength"])), fill=(20, 24, 28), font=font)
    return frame_image


draw_review.font = load_font(28)
draw_review.small = load_font(22)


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
        try:
            pcm.unlink()
        except OSError:
            pass


def corrected_audio(audio, reference_wav, destination, frame_paths, paint=None):
    """Encode once. If AAC priming shifts the song by more than one frame, shift and encode again."""
    audio = np.asarray(audio, dtype=np.float32)
    encode(frame_paths, audio, destination, paint)
    reference = vocal_pilot.decode_pcm(reference_wav)[:, 0]
    limit = 44100 // 30 * 4

    def measure():
        rendered = vocal_pilot.decode_pcm(destination)[:, 0]
        return qa_preview.lag_samples(reference, rendered, limit)

    lag = measure()
    if abs(lag) <= 44100 // 30:
        return lag
    if lag > 0:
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
    parser.add_argument("--cues", required=True)
    parser.add_argument("--request", required=True)
    parser.add_argument("--audio", required=True)
    parser.add_argument("--clean", required=True)
    parser.add_argument("--review", required=True)
    args = parser.parse_args()
    cues = json.loads(Path(args.cues).read_text(encoding="utf-8"))
    request = json.loads(Path(args.request).read_text(encoding="utf-8"))
    flashes = set(int(frame) for frame in request["beat_flash_frames"])
    accents = [cue for cue in cues["cues"] if cue["type"] == "accent"]
    frames = [Path(args.frames) / ("frame_%04d.png" % index) for index in range(750)]
    missing = [path for path in frames if not path.is_file()]
    if missing:
        raise SystemExit("missing %d frames, first %s" % (len(missing), missing[0]))
    audio = vocal_pilot.decode_pcm(args.audio)
    if audio.shape[0] != 750 * (SR // FPS):
        raise SystemExit("audio samples %d" % audio.shape[0])
    clean_lag = corrected_audio(audio, args.audio, args.clean, frames, None)

    def paint(image, index, _events=request["events"], _flashes=flashes, _accents=accents):
        return draw_review(image, index, _events, _flashes, _accents)

    review_lag = corrected_audio(audio, args.audio, args.review, frames, paint)
    print("clean_lag %d review_lag %d flashes %d" % (clean_lag, review_lag, len(flashes)))


if __name__ == "__main__":
    main()
