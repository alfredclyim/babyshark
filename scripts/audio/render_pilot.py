"""Render the BS02-A-R1 pilot review, downbeat comparison, and plots.

The pilot picture uses the original soundtrack excerpt with no time stretch.
Downbeat clicks are a separate candidate comparison. They are not meter facts.
No character is drawn.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import wave
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, str(Path(__file__).resolve().parent))
import analyze
import contract


WIDTH = 1920
HEIGHT = 1080
FPS = 30
BACKGROUND = (18, 24, 32)
PANEL = (28, 36, 48)
INK = (236, 232, 220)
MUTED = (170, 176, 186)
FLASH = (255, 196, 40)
REVIEW = (255, 150, 70)
REST = (120, 170, 255)
HOLD = (255, 120, 180)
NONVOCAL = (120, 128, 140)
QA_BEAT_ON = (255, 0, 0)
QA_BEAT_OFF = (0, 0, 0)
QA_VOCAL_ON = (0, 255, 0)
QA_VOCAL_REST = (0, 0, 255)
QA_NONVOCAL = (40, 40, 40)
QA_REVIEW_ON = (255, 0, 255)
QA_SYLLABLE_A = (255, 255, 0)
QA_SYLLABLE_B = (0, 255, 255)
QA_BEAT_BOX = (12, 1040, 36, 1064)
QA_VOCAL_BOX = (48, 1040, 72, 1064)
QA_REVIEW_BOX = (84, 1040, 108, 1064)
QA_SYLLABLE_BOX = (120, 1040, 144, 1064)
FONT_PATH = "/System/Library/Fonts/Supplemental/Arial.ttf"
FONT_BOLD = "/System/Library/Fonts/Supplemental/Arial Bold.ttf"
KIND_COLOR = {
    "syllable": (80, 220, 140),
    "sung_hold": HOLD,
    "consonant_transition": (220, 190, 90),
    "vocal_rest": REST,
    "non_vocal": NONVOCAL,
    "vocal_energy": (240, 160, 80),
    "overlapping_voice": (190, 140, 255),
}


def font(size, bold=False):
    path = FONT_BOLD if bold else FONT_PATH
    try:
        return ImageFont.truetype(path, size)
    except OSError:
        return ImageFont.load_default()


def _paste(frame, origin, lines, width=1680):
    height = 16 + sum(size + 8 for _text, size, _bold, _fill in lines)
    overlay = Image.new("RGB", (width, height), PANEL)
    draw = ImageDraw.Draw(overlay)
    y = 8
    for text, size, bold, fill in lines:
        draw.text((16, y), text, fill=fill, font=font(size, bold))
        y += size + 8
    array = np.asarray(overlay)
    x, y = origin
    y1 = min(frame.shape[0], y + array.shape[0])
    x1 = min(frame.shape[1], x + array.shape[1])
    frame[y:y1, x:x1] = array[: y1 - y, : x1 - x]


def _disc(frame, cx, cy, radius, color):
    y0 = max(0, cy - radius)
    y1 = min(frame.shape[0], cy + radius + 1)
    x0 = max(0, cx - radius)
    x1 = min(frame.shape[1], cx + radius + 1)
    yy, xx = np.ogrid[y0:y1, x0:x1]
    mask = (yy - cy) ** 2 + (xx - cx) ** 2 <= radius ** 2
    frame[y0:y1, x0:x1][mask] = color


def _box(frame, box, color):
    x0, y0, x1, y1 = box
    frame[y0:y1, x0:x1] = color


def active_row(rows, time_seconds):
    for row in rows:
        if row["start_seconds"] <= time_seconds < row["end_seconds"]:
            return row
    if rows and time_seconds >= rows[-1]["start_seconds"]:
        return rows[-1]
    return None


def lead_rows(document):
    return [row for row in document["pilot_syllables"] if row.get("stream") == "lead"]


def slice_excerpt(stereo, document):
    excerpt = document["excerpt"]
    start = int(excerpt["excerpt_origin_sample"])
    frames = int(excerpt["excerpt_frame_count"])
    per = int(excerpt["samples_per_frame"])
    stop = start + frames * per
    piece = np.asarray(stereo[start:stop], dtype=np.float32)
    missing = frames * per - piece.shape[0]
    if missing > 0:
        pad = np.zeros((missing, stereo.shape[1]), dtype=np.float32)
        piece = np.concatenate([piece, pad], axis=0)
    return piece


def _encode(frames_iter, frame_count, audio, sample_rate, destination):
    destination = Path(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    pcm_path = destination.with_suffix(".pcm")
    np.asarray(audio, dtype=np.float32).tofile(pcm_path)
    process = subprocess.Popen(
        [
            "ffmpeg", "-y", "-v", "error",
            "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", "%dx%d" % (WIDTH, HEIGHT), "-r", str(FPS),
            "-i", "pipe:0",
            "-f", "f32le", "-ar", str(sample_rate), "-ac", "2", "-i", str(pcm_path),
            "-map", "0:v:0", "-map", "1:a:0",
            "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "18", "-preset", "veryfast",
            "-c:a", "aac", "-b:a", "192k", "-ar", str(sample_rate),
            "-movflags", "+faststart",
            str(destination),
        ],
        stdin=subprocess.PIPE,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
    )
    try:
        for index in range(frame_count):
            frame = frames_iter(index)
            process.stdin.write(frame.tobytes())
        process.stdin.close()
        error = process.stderr.read().decode("utf-8", "replace")
        code = process.wait()
        if code != 0:
            raise RuntimeError(error[-2000:])
    finally:
        if process.poll() is None:
            process.kill()
        pcm_path.unlink(missing_ok=True)


def render_pilot(document, stereo, destination):
    excerpt = document["excerpt"]
    rows = lead_rows(document)
    audio = slice_excerpt(stereo, document)
    sample_rate = int(document["source"]["sample_rate"])
    frame_count = int(excerpt["excerpt_frame_count"])
    origin = float(excerpt["excerpt_origin_seconds"])
    musical_start = float(excerpt["musical_start_seconds"])
    musical_end = float(excerpt["musical_end_seconds"])
    beat_frames = {}
    for beat in document["beats"]:
        beat_frames.setdefault(int(beat["frame"]), beat)
    duration = float(document["source"]["duration_seconds"])
    meter = document["meter"]["status"]
    background = np.zeros((HEIGHT, WIDTH, 3), dtype=np.uint8)
    background[:] = BACKGROUND
    # Timeline of the excerpt.
    left, right = 80, WIDTH - 80
    span = max(1e-6, musical_end - origin)
    for row in rows:
        x0 = left + int((row["start_seconds"] - origin) / span * (right - left))
        x1 = left + int((row["end_seconds"] - origin) / span * (right - left))
        x0 = min(right - 1, max(left, x0))
        x1 = min(right, max(x0 + 1, x1))
        background[860:910, x0:x1] = KIND_COLOR.get(row["kind"], NONVOCAL)
    for beat in document["beats"]:
        if origin <= beat["time_seconds"] < origin + frame_count / float(FPS):
            x = left + int((beat["time_seconds"] - origin) / span * (right - left))
            if left <= x < right:
                background[848:858, x:x + 2] = FLASH

    def draw(index):
        absolute = origin + index / float(FPS)
        frame = background.copy()
        beat = beat_frames.get(int(round(absolute * FPS)))
        # nearest_frame is the beat's stored frame; compare absolute frame index.
        absolute_frame = excerpt["excerpt_origin_frame"] + index
        beat = beat_frames.get(absolute_frame)
        if beat is not None:
            _disc(frame, 1700, 250, 78, FLASH)
        else:
            _disc(frame, 1700, 250, 78, (40, 46, 58))
        row = active_row(rows, absolute)
        x = left + int(np.clip((absolute - origin) / span, 0, 1) * (right - left))
        x = min(right - 2, max(left, x))
        frame[820:940, x:x + 3] = (240, 240, 240)
        minutes = int(absolute // 60)
        seconds = absolute - minutes * 60
        local = absolute - origin
        kind = row["kind"] if row else "—"
        text = row.get("text") if row and row.get("text") else "(text unknown)"
        status = row["status"] if row else "needs_human_review"
        beat_line = "BEAT —" if beat is None else "BEAT %03d" % beat["beat_index"]
        lines = [
            ("PILOT VOCAL TIMING REVIEW", 28, True, INK),
            ("HUMAN REVIEW CANDIDATE    meter %s    not approved" % meter, 24, True, REVIEW),
            ("absolute %02d:%06.3f    frame %d    local %06.3f" % (minutes, seconds, absolute_frame, local), 32, True, INK),
            (beat_line + "     downbeat not shown as fact", 30, True, FLASH if beat else INK),
            ("phrase  %s" % (row["id"] if row else "—"), 26, True, INK),
            ("%s    %s    %s" % (kind, status, text), 28, True, KIND_COLOR.get(kind, INK)),
            ("uncertainty: lyric text unconfirmed, no listening, beat grid unchanged", 22, False, REVIEW),
        ]
        _paste(frame, (40, 28), lines)
        vocal_color = QA_NONVOCAL
        if row and row["kind"] in ("syllable", "sung_hold", "vocal_energy"):
            vocal_color = QA_VOCAL_ON
        elif row and row["kind"] in ("vocal_rest", "consonant_transition"):
            vocal_color = QA_VOCAL_REST
        _box(frame, QA_BEAT_BOX, QA_BEAT_ON if beat else QA_BEAT_OFF)
        _box(frame, QA_VOCAL_BOX, vocal_color)
        _box(frame, QA_REVIEW_BOX, QA_REVIEW_ON if status != "confirmed" else (255, 255, 255))
        parity = 0 if row is None else (int(row["id"].rsplit("_", 1)[-1]) % 2)
        _box(frame, QA_SYLLABLE_BOX, QA_SYLLABLE_A if parity == 0 else QA_SYLLABLE_B)
        return frame

    _encode(draw, frame_count, audio, sample_rate, destination)
    print("rendered %s frames %d" % (destination, frame_count))


def _click(count, sample_rate, moments, origin, frequency):
    click = np.zeros(count, dtype=np.float64)
    length = int(0.018 * sample_rate)
    t = np.arange(length) / float(sample_rate)
    burst = np.sin(2 * np.pi * frequency * t) * np.exp(-t * 180.0)
    for moment in moments:
        start = int(round((moment - origin) * sample_rate))
        if start < 0 or start >= count:
            continue
        stop = min(count, start + length)
        click[start:stop] += burst[: stop - start]
    return click


def render_downbeat_comparison(document, stereo, destination):
    """Three passes of the same 10 s excerpt with different candidate clicks."""
    excerpt = document["excerpt"]
    sample_rate = int(document["source"]["sample_rate"])
    origin = float(excerpt["excerpt_origin_seconds"])
    musical_end = min(origin + 10.0, float(document["source"]["duration_seconds"]))
    frames_each = int(round((musical_end - origin) * FPS))
    frames_each -= frames_each % 1
    per = int(excerpt["samples_per_frame"])
    start = int(excerpt["excerpt_origin_sample"])
    piece = np.asarray(stereo[start:start + frames_each * per], dtype=np.float64)
    if piece.shape[0] < frames_each * per:
        piece = np.pad(piece, ((0, frames_each * per - piece.shape[0]), (0, 0)))
    candidates = []
    seen = set()
    for row in json_meter_rows(document):
        if row.get("scope") != "full_song":
            continue
        if row["beats_per_bar"] not in (2, 4):
            continue
        key = (row["beats_per_bar"], row["downbeat_phase_beat_index"])
        if key in seen:
            continue
        seen.add(key)
        candidates.append(row)
    # Always offer the phase-1 four-beat alternative when phase 0 was the accent winner,
    # so a tied intro hypothesis can be heard.
    if not any(item["beats_per_bar"] == 4 and item["downbeat_phase_beat_index"] == 1 for item in candidates):
        candidates.append({
            "beats_per_bar": 4,
            "downbeat_phase_beat_index": 1,
            "accent_margin": None,
            "scope": "alternative",
        })
    candidates = candidates[:3]
    frequencies = (1760.0, 880.0, 1320.0)
    chunks = []
    labels = []
    for candidate, frequency in zip(candidates, frequencies):
        moments = []
        for beat in document["beats"]:
            if beat["time_seconds"] < origin or beat["time_seconds"] >= origin + frames_each / float(FPS):
                continue
            if beat["beat_index"] % int(candidate["beats_per_bar"]) == int(candidate["downbeat_phase_beat_index"]):
                moments.append(beat["time_seconds"])
        click = _click(piece.shape[0], sample_rate, moments, origin, frequency)
        mixed = piece * 0.82
        mixed[:, 0] += click * 0.38
        mixed[:, 1] += click * 0.38
        mixed = np.clip(mixed, -1.0, 1.0)
        chunks.append(mixed.astype(np.float32))
        labels.append(candidate)
    audio = np.concatenate(chunks, axis=0)
    frame_count = frames_each * len(chunks)

    def draw(index):
        part = min(len(labels) - 1, index // frames_each)
        local_index = index - part * frames_each
        absolute = origin + local_index / float(FPS)
        candidate = labels[part]
        frame = np.zeros((HEIGHT, WIDTH, 3), dtype=np.uint8)
        frame[:] = BACKGROUND
        lines = [
            ("DOWNBEAT CANDIDATE COMPARISON", 32, True, INK),
            ("NOT A FACT    meter is %s" % document["meter"]["status"], 28, True, REVIEW),
            ("pass %d of %d" % (part + 1, len(labels)), 26, False, MUTED),
            (
                "hypothesis  %d beats/bar    phase %s    click on those beats only"
                % (candidate["beats_per_bar"], candidate["downbeat_phase_beat_index"]),
                30,
                True,
                FLASH,
            ),
            ("absolute %07.3f    excerpt-local %06.3f" % (absolute, absolute - origin), 28, False, INK),
            ("original mix ducked under the click; soundtrack is not the clean pilot", 22, False, MUTED),
        ]
        _paste(frame, (60, 180), lines, width=1700)
        return frame

    _encode(draw, frame_count, audio, sample_rate, destination)
    print("rendered %s" % destination)


def json_meter_rows(document):
    return document.get("meter_candidates") or []


def write_plots(document, directory):
    directory = Path(directory)
    curve = document["feature_curve"]["vocal_score"]
    hop = float(document["feature_curve"]["hop_seconds"])
    _plot_overview(document, curve, hop, directory / "vocal_score_overview.png")
    _plot_pilot(document, directory / "pilot_syllables.png")
    _plot_meter(document, directory / "meter_windows.png")


def _plot_overview(document, curve, hop, destination):
    image = Image.new("RGB", (1600, 480), (16, 20, 28))
    draw = ImageDraw.Draw(image)
    draw.text((24, 16), "Vocal score (machine candidate, not confirmed singing)", fill=INK, font=font(22, True))
    left, top, width, height = 40, 70, 1520, 340
    draw.rectangle((left, top, left + width, top + height), outline=(70, 80, 96))
    if curve:
        peak = max(1e-6, max(curve))
        points = []
        for index, value in enumerate(curve):
            x = left + int(index / max(1, len(curve) - 1) * width)
            y = top + height - int((value / peak) * (height - 8))
            points.append((x, y))
        if len(points) > 1:
            draw.line(points, fill=(80, 200, 150), width=2)
    start = document["pilot"]["musical_start_seconds"]
    end = document["pilot"]["musical_end_seconds"]
    duration = document["source"]["duration_seconds"]
    x0 = left + int(start / duration * width)
    x1 = left + int(end / duration * width)
    draw.rectangle((x0, top, x1, top + height), outline=(255, 180, 70))
    draw.text((x0 + 6, top + 8), "pilot", fill=REVIEW, font=font(18, True))
    image.save(destination)


def _plot_pilot(document, destination):
    image = Image.new("RGB", (1600, 420), (16, 20, 28))
    draw = ImageDraw.Draw(image)
    draw.text((24, 16), "Pilot lead stream", fill=INK, font=font(22, True))
    origin = document["excerpt"]["excerpt_origin_seconds"]
    end = document["excerpt"]["musical_end_seconds"]
    span = max(1e-6, end - origin)
    left, top, width = 40, 80, 1520
    for row in lead_rows(document):
        x0 = left + int((row["start_seconds"] - origin) / span * width)
        x1 = left + int((row["end_seconds"] - origin) / span * width)
        draw.rectangle((x0, top, max(x0 + 1, x1), top + 80), fill=KIND_COLOR.get(row["kind"], NONVOCAL))
    for beat in document["beats"]:
        if origin <= beat["time_seconds"] <= end:
            x = left + int((beat["time_seconds"] - origin) / span * width)
            draw.line((x, top + 90, x, top + 130), fill=FLASH)
    draw.text((40, 240), "green syllable   pink hold   gold transition   blue rest   grey non-vocal   gold ticks = preserved beats", fill=MUTED, font=font(18))
    draw.text((40, 280), "text is blank where ASR was rejected or absent", fill=REVIEW, font=font(18))
    image.save(destination)


def _plot_meter(document, destination):
    image = Image.new("RGB", (1600, 520), (16, 20, 28))
    draw = ImageDraw.Draw(image)
    draw.text((24, 16), "Low-band accent margin by window (candidate, not a downbeat fact)", fill=INK, font=font(22, True))
    rows = [row for row in document.get("meter_candidates") or [] if str(row.get("scope", "")).startswith("window_")]
    y = 70
    for row in rows:
        if row["beats_per_bar"] not in (2, 4):
            continue
        label = "%s  %d/4-phase %s  margin %.3f" % (
            row["scope"],
            row["beats_per_bar"],
            row["downbeat_phase_beat_index"],
            float(row["accent_margin"] or 0),
        )
        draw.text((40, y), label, fill=INK, font=font(16))
        bar = int(min(1.0, float(row["accent_margin"] or 0) / 0.4) * 600)
        draw.rectangle((620, y + 4, 620 + bar, y + 18), fill=(90, 170, 220) if row["beats_per_bar"] == 4 else (240, 180, 70))
        y += 22
        if y > 480:
            break
    image.save(destination)


def write_vocal_snippet(document, stereo, destination):
    """Short mid bandpass of the pilot. This is not a separated stem."""
    excerpt = document["excerpt"]
    sample_rate = int(document["source"]["sample_rate"])
    start = int(excerpt["excerpt_origin_sample"])
    stop = int(excerpt["excerpt_end_sample_exclusive"])
    mid = stereo[start:stop].mean(axis=1)
    from refine_structure import bandpass
    emphasized = bandpass(mid, sample_rate, 300.0, 3400.0)
    peak = float(np.max(np.abs(emphasized))) or 1.0
    scaled = np.clip(emphasized / peak * 0.7, -1.0, 1.0)
    pcm = (scaled * 32767.0).astype(np.int16)
    destination = Path(destination)
    with wave.open(str(destination), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(sample_rate)
        handle.writeframes(pcm.tobytes())
    note = destination.with_suffix(".txt")
    note.write_text(
        "Pilot vocal emphasis, not a stem.\n"
        "Mono bandpass 300–3400 Hz of the mid channel, peak-scaled for review.\n"
        "The master was not modified. Do not treat this file as isolated vocals.\n"
    )


def attach_meter_candidates(document, base_path):
    """Meter candidate rows live in downbeat_candidates.csv. Reload them for plots."""
    csv_path = Path(base_path).parent / "downbeat_candidates.csv"
    if not csv_path.is_file():
        document["meter_candidates"] = []
        return document
    import csv
    rows = []
    with csv_path.open() as handle:
        for row in csv.DictReader(handle):
            if row["candidate_id"] == "meter_decision":
                continue
            row["beats_per_bar"] = int(row["beats_per_bar"])
            row["downbeat_phase_beat_index"] = int(row["downbeat_phase_beat_index"])
            row["accent_margin"] = float(row["accent_margin"]) if row["accent_margin"] else 0.0
            rows.append(row)
    document["meter_candidates"] = rows
    return document


def main(argv=None):
    parser = argparse.ArgumentParser(description="Render the BS02-A-R1 pilot review.")
    parser.add_argument("--timing", required=True)
    parser.add_argument("--song", required=True)
    parser.add_argument("--out", required=True)
    args = parser.parse_args(argv)
    document = json.loads(Path(args.timing).read_text())
    document = attach_meter_candidates(document, args.timing)
    song = Path(args.song)
    digest = analyze.sha256_file(song)
    if digest != document["source"]["sha256"]:
        print("song hash does not match the refined document", file=sys.stderr)
        return 2
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    stereo = analyze.decode_pcm(song)
    render_pilot(document, stereo, out / "PILOT_VOCAL_TIMING_REVIEW.mp4")
    render_downbeat_comparison(document, stereo, out / "DOWNBEAT_CANDIDATES_REVIEW.mp4")
    write_plots(document, out)
    write_vocal_snippet(document, stereo, out / "PILOT_VOCAL_EMPHASIS.wav")
    return 0


if __name__ == "__main__":
    sys.exit(main())
