"""Encode the energetic pilot and the D/R1 side-by-side.

The soundtrack is one excerpt of the hashed master, from 5.000 s inclusive
to 30.000 s exclusive. The comparison scales both pictures by the same amount
and does not mix a second music track.
"""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "audio"))
import qa_preview
import render_dance_review as review
import vocal_pilot


WIDTH = 1920
HEIGHT = 1080
FPS = 30
FONT_CANDIDATES = (
    "/System/Library/Fonts/Supplemental/Arial.ttf",
    "/Library/Fonts/Arial.ttf",
    "/System/Library/Fonts/Helvetica.ttc",
)


def font_path():
    for candidate in FONT_CANDIDATES:
        if Path(candidate).is_file():
            return candidate
    return None


def frame_paths(folder, count, start=0):
    paths = [Path(folder) / ("frame_%04d.png" % index) for index in range(start, start + count)]
    missing = [path for path in paths if not path.is_file()]
    if missing:
        raise SystemExit("missing %d frames, first %s" % (len(missing), missing[0]))
    return paths


def _encode_clean(paths, audio, destination):
    """Use the dance review encoder, which corrects AAC priming above one frame."""
    wav = Path(destination).with_name("_encode_reference.wav")
    _write_wav(wav, audio)
    try:
        lag = review.corrected_audio(audio, wav, destination, paths, None)
    finally:
        if wav.is_file():
            wav.unlink()
    return lag


def _write_wav(path, audio):
    import wave
    samples = np.asarray(audio, dtype=np.float32)
    if samples.ndim == 1:
        samples = samples[:, None]
    pcm = np.clip(samples, -1.0, 1.0)
    pcm = (pcm * 32767.0).astype(np.int16)
    with wave.open(str(path), "wb") as handle:
        handle.setnchannels(pcm.shape[1])
        handle.setsampwidth(2)
        handle.setframerate(vocal_pilot.SR)
        handle.writeframes(pcm.tobytes())


def _run(command):
    process = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False)
    if process.returncode != 0:
        raise RuntimeError(process.stderr.decode("utf-8", "replace")[-2000:])


def _label_card(path, left_label, right_label):
    """Burn the two names as a transparent card. This ffmpeg build has no drawtext."""
    from PIL import Image, ImageDraw
    image = Image.new("RGBA", (WIDTH, HEIGHT), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    font = review.load_font(28)
    for text, x in ((left_label, 24), (right_label, 984)):
        draw.rectangle((x, 16, x + 28 + 18 * len(text), 58), fill=(0, 0, 0, 150))
        draw.text((x + 12, 22), text, fill=(255, 255, 255, 255), font=font)
    image.save(path)


def side_by_side(left, right, audio, destination, left_label, right_label, width=WIDTH, height=HEIGHT):
    """Stack two 1920x1080 pictures at half scale into one 1920x1080 frame."""
    label = Path(destination).with_name("_compare_labels.png")
    _label_card(label, left_label, right_label)
    graph = (
        "[0:v]scale=960:540:flags=lanczos,setsar=1[left];"
        "[1:v]scale=960:540:flags=lanczos,setsar=1[right];"
        "[left][right]hstack=inputs=2,pad=1920:1080:(ow-iw)/2:(oh-ih)/2:color=0xE9E9E6[stacked];"
        "[stacked][3:v]overlay=0:0[v]"
    )
    wav = Path(destination).with_name("_compare_reference.wav")
    _write_wav(wav, audio)
    command = [
        "ffmpeg", "-y", "-i", str(left), "-i", str(right), "-i", str(wav), "-i", str(label),
        "-filter_complex", graph,
        "-map", "[v]", "-map", "2:a:0",
        "-r", str(FPS), "-frames:v", "750",
        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "18",
        "-c:a", "aac", "-b:a", "192k", "-ar", str(vocal_pilot.SR),
        "-movflags", "+faststart",
        str(destination),
    ]
    try:
        _run(command)
        rendered = vocal_pilot.decode_pcm(destination)[:, 0]
        reference = np.asarray(audio[:, 0], dtype=np.float64)
        lag = qa_preview.lag_samples(reference, rendered, vocal_pilot.SR // FPS * 4)
        if abs(lag) > vocal_pilot.SR // FPS:
            shifted = _shift(audio, lag)
            _write_wav(wav, shifted)
            _run(command)
            rendered = vocal_pilot.decode_pcm(destination)[:, 0]
            lag = qa_preview.lag_samples(reference, rendered, vocal_pilot.SR // FPS * 4)
    finally:
        if wav.is_file():
            wav.unlink()
        if label.is_file():
            label.unlink()
    return int(lag)


def _shift(audio, lag):
    audio = np.asarray(audio, dtype=np.float32)
    if lag > 0:
        tail = np.zeros((lag, audio.shape[1]), dtype=np.float32)
        return np.concatenate([audio[lag:], tail], axis=0)
    head = np.zeros((-lag, audio.shape[1]), dtype=np.float32)
    return np.concatenate([head, audio], axis=0)[:audio.shape[0]]


def candidate_preview(lively_dir, high_dir, audio, destination, start, count):
    lively = frame_paths(lively_dir, count, start)
    high = frame_paths(high_dir, count, start)
    folder = Path(destination).parent / "_candidate_frames"
    folder.mkdir(parents=True, exist_ok=True)
    from PIL import Image, ImageDraw
    font = review.load_font(28)
    composed = []
    for index, (left, right) in enumerate(zip(lively, high)):
        image = Image.new("RGB", (WIDTH, HEIGHT), (233, 233, 230))
        image.paste(Image.open(left).convert("RGB").resize((960, 540), Image.Resampling.LANCZOS), (0, 270))
        image.paste(Image.open(right).convert("RGB").resize((960, 540), Image.Resampling.LANCZOS), (960, 270))
        draw = ImageDraw.Draw(image)
        draw.text((24, 24), "LIVELY", fill=(20, 24, 28), font=font)
        draw.text((984, 24), "HIGH", fill=(20, 24, 28), font=font)
        path = folder / ("frame_%04d.png" % index)
        image.save(path)
        composed.append(path)
    clip = np.asarray(audio[start * (vocal_pilot.SR // FPS):(start + count) * (vocal_pilot.SR // FPS)], dtype=np.float32)
    lag = _encode_clean(composed, clip, destination)
    for path in composed:
        path.unlink()
    folder.rmdir()
    return lag


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--frames", required=True)
    parser.add_argument("--audio", required=True)
    parser.add_argument("--clean", required=True)
    parser.add_argument("--baseline", required=True)
    parser.add_argument("--comparison", required=True)
    parser.add_argument("--candidates", default="")
    parser.add_argument("--lively-frames", default="")
    parser.add_argument("--high-frames", default="")
    parser.add_argument("--preview-start", type=int, default=304)
    parser.add_argument("--preview-count", type=int, default=240)
    args = parser.parse_args()
    audio = vocal_pilot.decode_pcm(args.audio)
    expected = 750 * (vocal_pilot.SR // FPS)
    if audio.shape[0] != expected:
        raise SystemExit("audio samples %d" % audio.shape[0])
    clean_lag = _encode_clean(frame_paths(args.frames, 750), audio, Path(args.clean))
    compare_lag = side_by_side(args.baseline, args.clean, audio, Path(args.comparison), "D", "R1")
    candidate_lag = None
    if args.candidates and args.lively_frames and args.high_frames:
        candidate_lag = candidate_preview(
            args.lively_frames, args.high_frames, audio, Path(args.candidates),
            args.preview_start, args.preview_count,
        )
    print("clean_lag %s compare_lag %s candidate_lag %s" % (clean_lag, compare_lag, candidate_lag))


if __name__ == "__main__":
    main()
