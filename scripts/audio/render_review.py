"""Render the BS02-A timing review and the onset plots.

The picture is a neutral timing display. It does not draw a character.
Audio is the decoded master, aligned to decoded time zero.
"""

from __future__ import annotations

import argparse
import bisect
import json
import subprocess
import sys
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
QA_BEAT_ON = (255, 0, 0)
QA_BEAT_OFF = (0, 0, 0)
QA_VOCAL_ON = (0, 255, 0)
QA_VOCAL_OFF = (0, 0, 255)
QA_DOWNBEAT_ON = (255, 255, 255)
QA_DOWNBEAT_OFF = (0, 0, 0)
QA_DOWNBEAT_UNRESOLVED = (255, 0, 255)
QA_BEAT_BOX = (12, 1040, 36, 1064)
QA_VOCAL_BOX = (48, 1040, 72, 1064)
QA_DOWNBEAT_BOX = (84, 1040, 108, 1064)
QA_SECTION_PIXEL = (120, 1048)
DISC_CENTER = (1680, 250)
DISC_RADIUS = 78
DOWNBEAT_RING_RADIUS = 96
RING_SAMPLE = (1680, 154)
PALETTE = (
    (64, 138, 196),
    (72, 168, 128),
    (196, 146, 72),
    (156, 104, 176),
    (64, 156, 168),
    (184, 96, 96),
    (132, 156, 84),
    (104, 116, 184),
)
FONT_PATH = "/System/Library/Fonts/Supplemental/Arial.ttf"
FONT_BOLD = "/System/Library/Fonts/Supplemental/Arial Bold.ttf"


def font(size, bold=False):
    path = FONT_BOLD if bold else FONT_PATH
    try:
        return ImageFont.truetype(path, size)
    except OSError:
        return ImageFont.load_default()


def meter_status(document):
    segments = document.get("meter_segments") or []
    if not segments:
        return "unresolved"
    return segments[0].get("status") or "unresolved"


def review_is_candidate(document):
    flags = set(document.get("uncertainty") or [])
    return bool(flags & {
        "meter_and_downbeat_unresolved",
        "vocal_text_unknown",
        "vocal_not_confirmed_by_listening",
        "independent_anchor_tolerance_not_met",
        "tempo_not_constant",
    })


def section_color(index):
    return PALETTE[index % len(PALETTE)]


def frame_count(duration):
    return contract.exclusive_end_frame(duration, FPS)


def active_phrase(phrases, time_seconds):
    for phrase in phrases:
        if phrase["start_seconds"] <= time_seconds < phrase["end_seconds"]:
            return phrase
    return None


def active_section(sections, time_seconds, duration):
    for index, section in enumerate(sections):
        end = section["end_seconds"]
        if index == len(sections) - 1:
            end = max(end, duration)
        if section["start_seconds"] <= time_seconds < end or (
            index == len(sections) - 1 and time_seconds >= section["start_seconds"]
        ):
            return index, section
    return 0, sections[0]


def decode_stereo(path):
    return analyze.decode_pcm(path)


def waveform_columns(mono, width):
    count = len(mono)
    edges = np.linspace(0, count, width + 1).astype(int)
    lows = np.zeros(width)
    highs = np.zeros(width)
    for index in range(width):
        segment = mono[edges[index]:edges[index + 1]]
        if len(segment) == 0:
            continue
        lows[index] = float(segment.min())
        highs[index] = float(segment.max())
    return lows, highs


def draw_overview(document, mono, destination):
    duration = document["source"]["duration_seconds"]
    width, height = 1600, 1120
    image = Image.new("RGB", (width, height), (16, 20, 28))
    draw = ImageDraw.Draw(image)
    title = font(28, True)
    small = font(18)
    draw.text((40, 24), "Full-song timing overview", fill=INK, font=title)
    bpm = document["tempo"].get("primary_bpm")
    phase = document["tempo"].get("phase_origin_seconds")
    draw.text(
        (40, 64),
        "tempo %s BPM   phase %s s   meter %s   beats %d   %s"
        % (
            bpm if bpm is not None else "variable",
            "%.3f" % phase if isinstance(phase, (int, float)) else "—",
            meter_status(document),
            len(document["beats"]),
            "review candidate" if review_is_candidate(document) else "map",
        ),
        fill=MUTED,
        font=small,
    )
    left, right, top, bottom = 40, width - 40, 140, 520
    plot_w = right - left
    lows, highs = waveform_columns(mono, plot_w)
    peak = max(1e-6, float(np.max(np.abs(np.concatenate([lows, highs])))))
    mid = (top + bottom) / 2
    scale = (bottom - top) * 0.45 / peak
    for index in range(plot_w):
        y0 = mid - highs[index] * scale
        y1 = mid - lows[index] * scale
        draw.line((left + index, y0, left + index, y1), fill=(120, 170, 190))
    for section_index, section in enumerate(document["sections"]):
        x0 = left + int(section["start_seconds"] / duration * plot_w)
        x1 = left + int(section["end_seconds"] / duration * plot_w)
        color = section_color(section_index)
        draw.rectangle((x0, 560, max(x0 + 2, x1), 590), fill=color)
        if x1 - x0 > 80:
            draw.text((x0 + 4, 596), section["label"], fill=color, font=small)
    for beat in document["beats"]:
        x = left + int(beat["time_seconds"] / duration * plot_w)
        color = (255, 196, 40) if beat["status"] == "observed" else (
            (90, 90, 100) if beat["status"] == "extrapolated" else (180, 140, 60)
        )
        draw.line((x, top, x, bottom), fill=color)
    anchors = document["validation_summary"].get("anchor_times_seconds") or []
    for time_seconds in anchors[:: max(1, len(anchors) // 80)]:
        x = left + int(time_seconds / duration * plot_w)
        draw.ellipse((x - 3, 120, x + 3, 126), fill=(240, 80, 80))
    draw.text((40, 640), "Yellow ticks: observed beats. Dim ticks: grid or silence. Red dots: independent anchors.", fill=MUTED, font=small)
    y = 690
    for section in document["sections"]:
        draw.text(
            (40, y),
            "%s  %6.2f–%6.2f  %s" % (section["id"], section["start_seconds"], section["end_seconds"], section["label"]),
            fill=INK,
            font=small,
        )
        y += 22
        if y > height - 30:
            break
    image.save(destination)


def draw_onset(draw, onset_times, onset, start, end, left, top, bottom, plot_w):
    if onset_times is None or len(onset_times) < 2:
        return
    mask = (onset_times >= start) & (onset_times <= end)
    times = onset_times[mask]
    values = onset[mask]
    if len(times) < 2:
        return
    peak = float(np.max(values)) or 1.0
    span = max(1e-6, end - start)
    points = []
    for time_seconds, value in zip(times, values):
        x = left + int((float(time_seconds) - start) / span * plot_w)
        y = bottom - (float(value) / peak) * (bottom - top) * 0.85
        points.append((x, y))
    draw.line(points, fill=(150, 170, 110), width=1)


def draw_detail(document, mono, sr, start, end, title, destination, onset_times=None, onset=None):
    width, height = 1600, 520
    image = Image.new("RGB", (width, height), (16, 20, 28))
    draw = ImageDraw.Draw(image)
    draw.text((24, 16), title, fill=INK, font=font(24, True))
    left, right, top, bottom = 24, width - 24, 70, height - 40
    plot_w = right - left
    a = max(0, int(start * sr))
    b = min(len(mono), int(end * sr))
    segment = mono[a:b]
    if len(segment) < 2:
        image.save(destination)
        return
    lows, highs = waveform_columns(segment, plot_w)
    peak = max(1e-6, float(np.max(np.abs(np.concatenate([lows, highs])))))
    mid = (top + bottom) / 2
    scale = (bottom - top) * 0.46 / peak
    for index in range(plot_w):
        draw.line(
            (left + index, mid - highs[index] * scale, left + index, mid - lows[index] * scale),
            fill=(110, 168, 188),
        )
    draw_onset(draw, onset_times, onset, start, end, left, top, bottom, plot_w)
    span = max(1e-6, end - start)
    for beat in document["beats"]:
        if beat["time_seconds"] < start or beat["time_seconds"] > end:
            continue
        x = left + int((beat["time_seconds"] - start) / span * plot_w)
        draw.line((x, top, x, bottom), fill=(255, 196, 40))
    for time_seconds in document["validation_summary"].get("anchor_times_seconds") or []:
        if start <= time_seconds <= end:
            x = left + int((time_seconds - start) / span * plot_w)
            draw.line((x, bottom - 18, x, bottom), fill=(230, 70, 70))
    image.save(destination)


def write_plots(document, mono, sr, directory):
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    onset_times, onset, _rms = analyze.low_band_onset(mono, sr)
    draw_overview(document, mono, directory / "overview.png")
    duration = document["source"]["duration_seconds"]
    draw_detail(document, mono, sr, 0, 12, "Intro, 0–12 s", directory / "detail_intro.png", onset_times, onset)
    middle = duration / 2
    draw_detail(
        document, mono, sr, middle - 6, middle + 6,
        "Middle, %.1f–%.1f s" % (middle - 6, middle + 6),
        directory / "detail_middle.png",
        onset_times, onset,
    )
    draw_detail(
        document, mono, sr, max(0, duration - 14), duration,
        "Outro, last 14 s",
        directory / "detail_outro.png",
        onset_times, onset,
    )
    sections = document["sections"]
    boundaries = []
    for index in range(len(sections) - 1):
        boundaries.append(sections[index + 1]["start_seconds"])
    # Pick three boundaries spread across the song.
    if boundaries:
        picks = [boundaries[0]]
        picks.append(boundaries[len(boundaries) // 2])
        picks.append(boundaries[(3 * len(boundaries)) // 4])
        seen = set()
        number = 1
        for boundary in picks:
            key = round(boundary, 3)
            if key in seen:
                continue
            seen.add(key)
            draw_detail(
                document, mono, sr, max(0, boundary - 3), min(duration, boundary + 3),
                "Transition around %.2f s" % boundary,
                directory / ("detail_transition_%02d.png" % number),
                onset_times, onset,
            )
            number += 1


def _paste_text(frame, origin, lines):
    width = 1500
    height = 40 + 46 * len(lines)
    overlay = Image.new("RGB", (width, height), PANEL)
    draw = ImageDraw.Draw(overlay)
    y = 8
    for text, size, bold, fill in lines:
        face = font(size, bold)
        draw.text((16, y), text, fill=fill, font=face)
        y += size + 10
    array = np.asarray(overlay)
    x, y = origin
    frame[y:y + height, x:x + width] = array


def render_video(document, stereo, destination):
    duration = document["source"]["duration_seconds"]
    frames = frame_count(duration)
    sr = document["source"]["sample_rate"]
    mono = stereo.mean(axis=1)
    beat_frames = {}
    for beat in document["beats"]:
        beat_frames.setdefault(int(beat["frame"]), beat)
    sections = document["sections"]
    phrases = document["vocal_phrases"]
    lows, highs = waveform_columns(mono, WIDTH - 160)
    peak = max(1e-6, float(np.max(np.abs(np.concatenate([lows, highs])))))
    background = np.zeros((HEIGHT, WIDTH, 3), dtype=np.uint8)
    background[:] = BACKGROUND
    background[460:1000, 40:WIDTH - 40] = (14, 18, 26)
    # Static waveform.
    mid = 730
    scale = 180 / peak
    for index, (low, high) in enumerate(zip(lows, highs)):
        x = 80 + index
        if x >= WIDTH - 40:
            break
        y0 = int(np.clip(mid - high * scale, 480, 980))
        y1 = int(np.clip(mid - low * scale, 480, 980))
        if y1 < y0:
            y0, y1 = y1, y0
        background[y0:y1 + 1, x] = (90, 140, 160)
    # Section strip.
    for index, section in enumerate(sections):
        x0 = 80 + int(section["start_seconds"] / duration * (WIDTH - 160))
        x1 = 80 + int(section["end_seconds"] / duration * (WIDTH - 160))
        background[1000:1024, x0:max(x0 + 1, x1)] = section_color(index)
    # Pad with silence so the video frame count covers the decoded duration.
    # The pad is after the master. The master samples are not trimmed.
    target_samples = int(round(frames / float(FPS) * sr))
    mux = np.asarray(stereo, dtype=np.float32)
    pad_samples = max(0, target_samples - mux.shape[0])
    if pad_samples:
        mux = np.concatenate([mux, np.zeros((pad_samples, mux.shape[1]), dtype=np.float32)], axis=0)
    pcm_path = Path(destination).with_suffix(".pcm")
    mux.tofile(pcm_path)
    print("audio pad samples %d (%.3f ms) to cover %d frames" % (pad_samples, pad_samples / float(sr) * 1000.0, frames), flush=True)
    process = subprocess.Popen(
        [
            "ffmpeg", "-y", "-v", "error",
            "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", "%dx%d" % (WIDTH, HEIGHT), "-r", str(FPS),
            "-i", "pipe:0",
            "-f", "f32le", "-ar", str(sr), "-ac", "2", "-i", str(pcm_path),
            "-map", "0:v:0", "-map", "1:a:0",
            "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "18", "-preset", "veryfast",
            "-c:a", "aac", "-b:a", "192k", "-ar", str(sr),
            "-movflags", "+faststart",
            str(destination),
        ],
        stdin=subprocess.PIPE,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
    )
    bpm = document["tempo"].get("primary_bpm")
    phase = document["tempo"].get("phase_origin_seconds")
    resolved = meter_status(document) == "resolved"
    candidate = review_is_candidate(document)
    beat_times = [beat["time_seconds"] for beat in document["beats"]]
    try:
        for index in range(frames):
            time_seconds = index / float(FPS)
            frame = background.copy()
            beat = beat_frames.get(index)
            previous_index = bisect.bisect_right(beat_times, time_seconds) - 1
            previous = document["beats"][previous_index] if previous_index >= 0 else None
            x = 80 + int(min(1.0, time_seconds / duration) * (WIDTH - 160))
            x = min(WIDTH - 2, max(80, x))
            frame[470:990, x:x + 2] = (240, 240, 240)
            held = beat_frames.get(index - 1)
            if beat is not None and beat.get("is_downbeat") is True:
                _disc(frame, DISC_CENTER[0], DISC_CENTER[1], DOWNBEAT_RING_RADIUS, (80, 220, 255))
                _disc(frame, DISC_CENTER[0], DISC_CENTER[1], DISC_RADIUS, FLASH)
            elif beat is not None:
                _disc(frame, DISC_CENTER[0], DISC_CENTER[1], DISC_RADIUS, FLASH)
            elif held is not None:
                _disc(frame, DISC_CENTER[0], DISC_CENTER[1], DISC_RADIUS, (120, 90, 30))
            else:
                _disc(frame, DISC_CENTER[0], DISC_CENTER[1], DISC_RADIUS, (40, 46, 58))
            x0, y0, x1, y1 = QA_BEAT_BOX
            frame[y0:y1, x0:x1] = QA_BEAT_ON if beat is not None else QA_BEAT_OFF
            if beat is None or beat.get("is_downbeat") is False:
                down_color = QA_DOWNBEAT_OFF
            elif beat.get("is_downbeat") is True:
                down_color = QA_DOWNBEAT_ON
            else:
                down_color = QA_DOWNBEAT_UNRESOLVED
            dx0, dy0, dx1, dy1 = QA_DOWNBEAT_BOX
            frame[dy0:dy1, dx0:dx1] = down_color
            section_index, section = active_section(sections, time_seconds, duration)
            phrase = active_phrase(phrases, time_seconds)
            vx0, vy0, vx1, vy1 = QA_VOCAL_BOX
            frame[vy0:vy1, vx0:vx1] = QA_VOCAL_ON if phrase else QA_VOCAL_OFF
            sx, sy = QA_SECTION_PIXEL
            frame[sy:sy + 16, sx:sx + 16] = section_color(section_index)
            minutes = int(time_seconds // 60)
            seconds = time_seconds - minutes * 60
            shown = beat if beat is not None else previous
            if shown is None:
                beat_line = "BEAT —"
            else:
                beat_line = "BEAT %03d" % shown["beat_index"]
            if resolved and shown is not None and shown.get("bar_index") is not None:
                bar_line = "BAR %d  BEAT %d" % (shown["human_bar"], shown["beat_in_bar"])
            else:
                bar_line = "BAR —  BEAT —"
            if not resolved:
                down_line = "downbeat unresolved"
            elif beat is not None and beat.get("is_downbeat") is True:
                down_line = "DOWNBEAT"
            else:
                down_line = "downbeat"
            lines = [
                ("SONG TIMING REVIEW", 28, True, INK),
                ("REVIEW CANDIDATE" if candidate else "TIMING MAP", 22, True, (220, 150, 70) if candidate else MUTED),
                ("%02d:%06.3f    frame %d" % (minutes, seconds, index), 36, True, INK),
                (beat_line + "     " + bar_line, 36, True, FLASH if beat is not None else INK),
                (down_line, 28, False, (80, 220, 255) if down_line == "DOWNBEAT" else (220, 150, 70)),
                ("section  " + section["label"], 28, True, section_color(section_index)),
                (
                    "vocal  " + (phrase["id"] + "  unverified, text unknown" if phrase else "no phrase candidate"),
                    24,
                    False,
                    (40, 210, 120) if phrase else MUTED,
                ),
                (
                    "tempo %s BPM   first beat %s s   meter %s   30 fps" % (
                        bpm if bpm is not None else "variable",
                        phase,
                        meter_status(document),
                    ),
                    22,
                    False,
                    MUTED,
                ),
            ]
            _paste_text(frame, (40, 24), lines)
            process.stdin.write(frame.tobytes())
            if index % 500 == 0:
                print("frame %d / %d" % (index, frames), flush=True)
        process.stdin.close()
        stderr = process.stderr.read().decode("utf-8", "replace")
        code = process.wait()
        if code != 0:
            raise RuntimeError(stderr[-2000:])
    finally:
        if process.poll() is None:
            process.kill()
        pcm_path.unlink(missing_ok=True)
    print("rendered %s frames %d" % (destination, frames))


def _disc(frame, cx, cy, radius, color):
    y0 = max(0, cy - radius)
    y1 = min(frame.shape[0], cy + radius + 1)
    x0 = max(0, cx - radius)
    x1 = min(frame.shape[1], cx + radius + 1)
    yy, xx = np.ogrid[y0:y1, x0:x1]
    mask = (yy - cy) ** 2 + (xx - cx) ** 2 <= radius ** 2
    frame[y0:y1, x0:x1][mask] = color


def main(argv=None):
    parser = argparse.ArgumentParser(description="Render the BS02-A timing review.")
    parser.add_argument("--timing", required=True)
    parser.add_argument("--song", help="Decoded from this file. Defaults to the timing document path.")
    parser.add_argument("--out", required=True)
    args = parser.parse_args(argv)
    document = json.loads(Path(args.timing).read_text())
    song = Path(args.song or document["analysis"]["local_input_path"])
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    stereo = decode_stereo(song)
    mono = stereo.mean(axis=1)
    sr = int(document["source"]["sample_rate"])
    if len(mono) != document["source"]["sample_count"]:
        raise RuntimeError("decoded length does not match the timing document")
    write_plots(document, mono, sr, out)
    render_video(document, stereo, out / "SONG_TIMING_REVIEW.mp4")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
