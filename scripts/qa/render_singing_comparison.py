"""Clean B2 movie and a 25-second B1/B2 side-by-side.

Both movies are 1920x1080, 30 fps, 750 frames. Each carries one copy of the
master excerpt. The comparison does not mix or concatenate the soundtracks.
Panels keep the full frame at half scale. The lower half shows the voice
envelope and both mouth-index strips.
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
sys.path.insert(0, str(Path(__file__).resolve().parent))
import qa_singing_pilot
import render_singing_review
import vocal_pilot


WIDTH = 1920
HEIGHT = 1080
FPS = 30
PANEL_W = 960
PANEL_H = 540
PANEL_Y = 32
FRAME_BYTES = WIDTH * HEIGHT * 3
PALETTE = (
    (176, 176, 170),
    (214, 96, 40),
    (36, 99, 168),
    (40, 130, 90),
    (160, 50, 60),
    (196, 150, 40),
    (120, 70, 160),
)


def resample():
    try:
        return Image.Resampling.BOX
    except AttributeError:
        return Image.BOX


def load_font(size):
    for path in (
        "/System/Library/Fonts/Supplemental/Arial.ttf",
        "/Library/Fonts/Arial.ttf",
        "/System/Library/Fonts/Helvetica.ttc",
    ):
        if Path(path).is_file():
            try:
                return ImageFont.truetype(path, size)
            except OSError:
                continue
    return ImageFont.load_default()


def indexes(events):
    values = np.zeros(vocal_pilot.PILOT_FRAMES, dtype=np.int16)
    for event in events:
        values[int(event["start_frame"]):int(event["end_frame_exclusive"])] = int(event["mouth_index"])
    return values


def envelope(path):
    rows = []
    with open(path, "r", encoding="utf-8") as handle:
        next(handle)
        for line in handle:
            parts = line.strip().split(",")
            if len(parts) < 4:
                continue
            rows.append(float(parts[3]))
    values = np.asarray(rows, dtype=np.float64)
    if values.size != vocal_pilot.PILOT_FRAMES:
        raise RuntimeError("envelope frames %d" % values.size)
    peak = float(values.max()) if values.size else 1.0
    if peak <= 0:
        peak = 1.0
    return values / peak


def labels():
    return [item["viseme_classes"][0] for item in vocal_pilot.OBSERVED_MOUTHS]


def base_canvas(level, b1_index, b2_index, font, small):
    """Static labels, envelope, and index strips. Playheads are drawn per frame."""
    canvas = Image.new("RGB", (WIDTH, HEIGHT), (233, 233, 230))
    draw = ImageDraw.Draw(canvas)
    draw.text((16, 6), "B1 acoustic", font=font, fill=(20, 24, 28))
    draw.text((976, 6), "B2 phrase-aware", font=font, fill=(20, 24, 28))
    plot = (80, 624, 1840, 790)
    draw.rectangle(plot, outline=(40, 48, 56))
    span = plot[2] - plot[0] - 2
    for column in range(span):
        sample = min(len(level) - 1, int(column / float(span) * len(level)))
        height = int(np.clip(level[sample], 0.0, 1.0) * (plot[3] - plot[1] - 2))
        x = plot[0] + 1 + column
        draw.line((x, plot[3] - 1, x, plot[3] - 1 - height), fill=(30, 90, 140))
    draw.text((80, 798), "voice envelope", font=small, fill=(20, 24, 28))
    draw_strip(draw, 830, "B1", b1_index, small)
    draw_strip(draw, 882, "B2", b2_index, small)
    names = labels()
    cursor = 80
    for index, name in enumerate(names):
        draw.rectangle((cursor, 960, cursor + 18, 978), fill=PALETTE[index])
        text = "%d %s" % (index, name)
        draw.text((cursor + 24, 960), text, font=small, fill=(20, 24, 28))
        cursor += 24 + max(70, 8 * len(text))
    return canvas


def compose(base, b1, b2, frame, b1_index, b2_index, font):
    canvas = base.copy()
    canvas.paste(b1.resize((PANEL_W, PANEL_H), resample()), (0, PANEL_Y))
    canvas.paste(b2.resize((PANEL_W, PANEL_H), resample()), (PANEL_W, PANEL_Y))
    draw = ImageDraw.Draw(canvas)
    draw.line((PANEL_W, PANEL_Y, PANEL_W, PANEL_Y + PANEL_H), fill=(20, 24, 28), width=2)
    absolute = vocal_pilot.PILOT_START + frame / float(FPS)
    minutes = int(absolute // 60)
    seconds = absolute - minutes * 60
    draw.rectangle((0, 576, WIDTH, 618), fill=(233, 233, 230))
    draw.text((16, 582), "%02d:%06.3f    frame %03d    shared master audio" % (minutes, seconds, frame), font=font, fill=(20, 24, 28))
    draw.text((1180, 582), "B1 mouth %d   B2 mouth %d" % (int(b1_index[frame]), int(b2_index[frame])), font=font, fill=(20, 24, 28))
    play = 81 + int(frame / float(max(1, vocal_pilot.PILOT_FRAMES - 1)) * 1758)
    draw.line((play, 624, play, 790), fill=(160, 40, 40))
    for top in (830, 882):
        mark = 80 + int(frame * 1760 / vocal_pilot.PILOT_FRAMES)
        draw.line((mark, top - 4, mark, top + 32), fill=(160, 40, 40))
    return canvas


def draw_strip(draw, top, name, values, font):
    draw.text((16, top + 6), name, font=font, fill=(20, 24, 28))
    left = 80
    width = 1760
    total = len(values)
    bottom = top + 28
    for index, value in enumerate(values):
        x0 = left + int(index * width / total)
        x1 = left + int((index + 1) * width / total)
        draw.rectangle((x0, top, max(x0 + 1, x1), bottom), fill=PALETTE[int(value)])


def self_check_compose():
    font = load_font(18)
    small = load_font(14)
    b1 = Image.new("RGB", (WIDTH, HEIGHT), (255, 0, 0))
    b2 = Image.new("RGB", (WIDTH, HEIGHT), (0, 0, 255))
    level = np.linspace(0.0, 1.0, vocal_pilot.PILOT_FRAMES)
    left = np.zeros(vocal_pilot.PILOT_FRAMES, dtype=np.int16)
    right = np.ones(vocal_pilot.PILOT_FRAMES, dtype=np.int16)
    image = compose(base_canvas(level, left, right, font, small), b1, b2, 10, left, right, font)
    if image.size != (WIDTH, HEIGHT):
        raise RuntimeError("compose size %s" % (image.size,))
    pixels = image.load()
    if pixels[10, 4] == (255, 0, 0):
        raise RuntimeError("panel covered the label row")
    if pixels[20, PANEL_Y + 20] != (255, 0, 0) or pixels[PANEL_W + 20, PANEL_Y + 20] != (0, 0, 255):
        raise RuntimeError("panels are not the source frames")
    if pixels[20, PANEL_Y + PANEL_H + 8] == (255, 0, 0):
        raise RuntimeError("panel extended into the cue area")


def choose_examples(b1_events, b2_events):
    picks = []

    def add(frame, reason):
        frame = int(frame)
        if frame < 0 or frame >= vocal_pilot.PILOT_FRAMES:
            return
        if any(item[0] == frame for item in picks):
            return
        picks.append((frame, reason))

    holds = [event for event in b2_events if event["kind"] == "hold" and event["end_frame_exclusive"] - event["start_frame"] >= 20]
    if holds:
        add(holds[0]["start_frame"], "phrase onset")
        length = holds[0]["end_frame_exclusive"] - holds[0]["start_frame"]
        add(holds[0]["start_frame"] + length // 2, "held vowel")
    late = [event for event in holds if event["start_frame"] >= 400]
    if late:
        add(late[0]["start_frame"] + 2, "second phrase")
        add(min(vocal_pilot.PILOT_FRAMES - 1, late[-1]["start_frame"] + 4), "late vowel")
    closures = [event for event in b2_events if event["kind"] == "closure"]
    if closures:
        add(closures[len(closures) // 2]["start_frame"], "closure")
    articulated = [event for event in b2_events if event["kind"] == "articulation"]
    if articulated:
        add(articulated[0]["start_frame"], "articulation")
    rests = [event for event in b2_events if event["kind"] == "rest" and event["end_frame_exclusive"] - event["start_frame"] > 60]
    if len(rests) >= 2:
        mid = rests[1]
        add(mid["start_frame"] + (mid["end_frame_exclusive"] - mid["start_frame"]) // 2, "instrumental rest")
    b1_index = indexes(b1_events)
    b2_index = indexes(b2_events)
    for frame in range(0, vocal_pilot.PILOT_FRAMES, 5):
        if int(b1_index[frame]) != int(b2_index[frame]):
            add(frame, "index changed")
            break
    return picks[:8]


def save_pairs(pairs, box, destination):
    if not pairs:
        return None
    x0, y0, x1, y1 = box
    crops = []
    for frame, reason, b1, b2, b1_index, b2_index in pairs:
        crops.append((b1.crop((x0, y0, x1, y1)), b2.crop((x0, y0, x1, y1)), frame, reason, b1_index, b2_index))
    crop_w, crop_h = crops[0][0].size
    caption = 36
    sheet = Image.new("RGB", (crop_w * len(crops), caption + crop_h * 2), (233, 233, 230))
    draw = ImageDraw.Draw(sheet)
    for position, (left, right, frame, reason, b1_index, b2_index) in enumerate(crops):
        x = position * crop_w
        draw.text((x + 4, 2), "f%d %s" % (frame, reason), fill=(20, 24, 28))
        draw.text((x + 4, 18), "B1 %d   B2 %d" % (b1_index, b2_index), fill=(20, 24, 28))
        sheet.paste(left, (x, caption))
        sheet.paste(right, (x, caption + crop_h))
    destination = Path(destination)
    sheet.save(destination)
    return destination


class B1Stream:
    def __init__(self, path):
        self.path = str(path)
        self.proc = None
        self.next_index = 0

    def close(self):
        if self.proc is None:
            return
        self.proc.kill()
        self.proc.wait()
        self.proc = None

    def frame(self, index):
        if index == 0 or self.proc is None:
            self.close()
            self.proc = subprocess.Popen(
                ["ffmpeg", "-v", "error", "-i", self.path, "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
            )
            self.next_index = 0
        if index != self.next_index:
            raise RuntimeError("B1 frame order %d expected %d" % (index, self.next_index))
        raw = self.proc.stdout.read(FRAME_BYTES)
        if len(raw) != FRAME_BYTES:
            raise RuntimeError("short B1 frame %d" % index)
        self.next_index += 1
        return Image.frombytes("RGB", (WIDTH, HEIGHT), raw)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--b1-video", required=True)
    parser.add_argument("--b1-events", required=True)
    parser.add_argument("--b2-frames", required=True)
    parser.add_argument("--b2-events", required=True)
    parser.add_argument("--features", required=True)
    parser.add_argument("--audio", required=True)
    parser.add_argument("--stills", required=True)
    parser.add_argument("--clean", required=True)
    parser.add_argument("--comparison", required=True)
    parser.add_argument("--sheet", required=True)
    args = parser.parse_args()
    self_check_compose()
    b2_document = json.loads(Path(args.b2_events).read_text())
    b1_document = json.loads(Path(args.b1_events).read_text())
    b2_events = b2_document["events"]
    b1_events = b1_document["events"]
    b2_index = indexes(b2_events)
    b1_index = indexes(b1_events)
    level = envelope(args.features)
    frames = [Path(args.b2_frames) / ("frame_%04d.png" % index) for index in range(vocal_pilot.PILOT_FRAMES)]
    missing = [path for path in frames if not path.is_file()]
    if missing:
        raise SystemExit("missing %d frames, first %s" % (len(missing), missing[0]))
    described = subprocess.check_output(
        ["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height,nb_frames,r_frame_rate", "-of", "json", args.b1_video],
        text=True,
    )
    video = json.loads(described)["streams"][0]
    counted = int(video.get("nb_frames") or 0)
    if counted != vocal_pilot.PILOT_FRAMES or int(video.get("width") or 0) != WIDTH or int(video.get("height") or 0) != HEIGHT:
        raise SystemExit("B1 video is not 1920x1080 x 750 (%s)" % video)
    audio = vocal_pilot.decode_pcm(args.audio)
    if audio.shape[0] != vocal_pilot.PILOT_FRAMES * (vocal_pilot.SR // FPS):
        raise SystemExit("audio samples %d" % audio.shape[0])
    font = load_font(20)
    small = load_font(16)
    base = base_canvas(level, b1_index, b2_index, font, small)
    stills = [qa_singing_pilot.load_rgb(Path(args.stills) / ("mouth_%d.png" % index)) for index in range(7)]
    box = qa_singing_pilot.crop_box(stills)
    wanted = {frame: reason for frame, reason in choose_examples(b1_events, b2_events)}
    collected = []
    stream = B1Stream(args.b1_video)
    seen = {"done": False}

    def paint(image, index, _stream=stream):
        b1 = _stream.frame(index)
        if image.size != (WIDTH, HEIGHT):
            raise RuntimeError("B2 frame size %s" % (image.size,))
        if index in wanted and not seen["done"]:
            collected.append((index, wanted[index], b1.copy(), image.copy(), int(b1_index[index]), int(b2_index[index])))
        if index == vocal_pilot.PILOT_FRAMES - 1:
            seen["done"] = True
        return compose(base, b1, image, index, b1_index, b2_index, font)

    try:
        clean_lag = render_singing_review.corrected_audio(audio, args.audio, args.clean, frames, None)
        comparison_lag = render_singing_review.corrected_audio(audio, args.audio, args.comparison, frames, paint)
    finally:
        stream.close()
    save_pairs(collected, box, args.sheet)
    print("clean_lag %d comparison_lag %d pairs %d" % (clean_lag, comparison_lag, len(collected)))


if __name__ == "__main__":
    main()
