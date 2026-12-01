"""Technical QA for the BS02-C dance pilot.

Checks source hashes, audio lag, frame count, beat-flash pixels, control
curves, and rendered framing. It does not listen and it does not approve
the dance.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import subprocess
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "audio"))
import qa_preview
import vocal_pilot


FPS = 30
SR = 44100
FRAME_SAMPLES = SR // FPS
BG = np.array([233, 233, 230], dtype=np.int16)
HARD_RANGES = {
    "BODY_X": (-80, 80),
    "BODY_Y": (-90, 40),
    "BODY_ROTATION": (-12, 12),
    "BODY_SCALE": (96, 104),
    "BODY_SQUASH_AMOUNT": (-2, 2),
    "FIN_L_ANGLE": (-8, 8),
    "FIN_R_ANGLE": (-8, 8),
    "FIN_L_BEND": (-12, 12),
    "FIN_R_BEND": (-12, 12),
    "FIN_L_FLEX": (-6, 6),
    "FIN_R_FLEX": (-6, 6),
}


def sha256_file(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def load_font(size):
    for path in (
        "/System/Library/Fonts/Supplemental/Arial.ttf",
        "/System/Library/Fonts/Helvetica.ttc",
    ):
        if Path(path).is_file():
            return ImageFont.truetype(path, size)
    return ImageFont.load_default()


def probe(path):
    output = subprocess.check_output(
        ["ffprobe", "-v", "error", "-print_format", "json", "-show_format", "-show_streams", "-count_frames", str(path)],
        text=True,
    )
    return json.loads(output)


def stream(document, kind):
    for item in document.get("streams") or []:
        if item.get("codec_type") == kind:
            return item
    return {}


def load_series(path):
    with open(path, "r", encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    series = {}
    for name in rows[0].keys():
        if name == "frame":
            continue
        series[name] = np.asarray([float(row[name]) for row in rows], dtype=np.float64)
    return series


def closest_extremum(values, start, end, target, prefer):
    start = max(1, int(start))
    end = min(len(values) - 1, int(end))
    candidates = []
    for frame in range(start, end):
        left = values[frame - 1]
        here = values[frame]
        right = values[frame + 1]
        if prefer == "max" and here >= left and here >= right and (here > left or here > right):
            candidates.append(frame)
        if prefer == "min" and here <= left and here <= right and (here < left or here < right):
            candidates.append(frame)
    if not candidates:
        window = values[start:end]
        offset = int(np.argmax(window) if prefer == "max" else np.argmin(window))
        return start + offset
    return min(candidates, key=lambda frame: (abs(frame - target), -abs(values[frame]), frame))


def window_lag(reference, candidate, start_seconds, length_seconds=2.0):
    start = int(round(start_seconds * SR))
    length = int(round(length_seconds * SR))
    ref = np.asarray(reference[start:start + length], dtype=np.float64)
    cand = np.asarray(candidate[start:start + length], dtype=np.float64)
    lag = qa_preview.lag_samples(ref, cand, FRAME_SAMPLES * 4)
    score = qa_preview.correlation_at_lag(ref, cand, lag)
    return {
        "start_seconds": start_seconds,
        "lag_samples": int(lag),
        "lag_frames": round(lag / float(FRAME_SAMPLES), 3),
        "correlation": None if score is None else round(score, 5),
        "within_one_frame": abs(lag) <= FRAME_SAMPLES and score is not None and score > 0.98,
    }


def video_report(path, reference):
    info = probe(path)
    video = stream(info, "video")
    audio = stream(info, "audio")
    rendered = vocal_pilot.decode_pcm(path)[:, 0]
    ref = np.asarray(reference, dtype=np.float64)
    lag = qa_preview.lag_samples(ref, rendered, FRAME_SAMPLES * 4)
    score = qa_preview.correlation_at_lag(ref, rendered, lag)
    frames = video.get("nb_read_frames") or video.get("nb_frames")
    windows = [window_lag(ref, rendered, start) for start in (0.5, 5.0, 12.0, 18.0, 23.0)]
    return {
        "path": str(path),
        "width": int(video.get("width") or 0),
        "height": int(video.get("height") or 0),
        "fps": video.get("r_frame_rate"),
        "frames": int(frames) if frames not in (None, "N/A") else None,
        "audio_codec": audio.get("codec_name"),
        "sample_rate": int(audio.get("sample_rate") or 0),
        "channels": int(audio.get("channels") or 0),
        "lag_samples": int(lag),
        "correlation": None if score is None else round(score, 5),
        "windows": windows,
        "within_one_frame": abs(lag) <= FRAME_SAMPLES and score is not None and score > 0.98 and all(item["within_one_frame"] for item in windows),
    }


def crop_video_region(path, crop):
    process = subprocess.run(
        [
            "ffmpeg", "-v", "error", "-i", str(path),
            "-vf", "crop=%d:%d:%d:%d,fps=30" % crop,
            "-f", "rawvideo", "-pix_fmt", "rgb24", "pipe:1",
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )
    if process.returncode != 0:
        raise RuntimeError(process.stderr.decode("utf-8", "replace")[-1000:])
    width, height = crop[0], crop[1]
    frame_bytes = width * height * 3
    raw = process.stdout
    count = len(raw) // frame_bytes
    return np.frombuffer(raw[:count * frame_bytes], dtype=np.uint8).reshape(count, height, width, 3)


def flash_report(review_path, flash_frames):
    region = crop_video_region(review_path, (8, 8, 32, 116))
    present = []
    absent = []
    for frame in range(region.shape[0]):
        center = region[frame].astype(np.int16)
        distance = float(np.abs(center - np.array([38, 51, 71])).mean())
        background = float(np.abs(center - BG).mean())
        is_flash = frame in flash_frames or (frame - 1) in flash_frames
        if is_flash:
            present.append(background > 40)
        elif frame % 17 == 0:
            absent.append(distance > 25 and background < 20)
    return {
        "frames_read": int(region.shape[0]),
        "flash_frames_dark": int(sum(present)),
        "flash_frames_expected": len(present),
        "quiet_samples_clear": int(sum(absent)),
        "quiet_samples": len(absent),
        "pass": sum(present) == len(present) and present and all(absent),
    }


def image_report(frame_dir, series):
    frame_dir = Path(frame_dir)
    paths = [frame_dir / ("frame_%04d.png" % index) for index in range(750)]
    missing = [path.name for path in paths if not path.is_file()]
    if missing:
        return {"missing": len(missing)}
    clip_frames = []
    areas = []
    for index, path in enumerate(paths):
        image = np.asarray(Image.open(path).convert("RGB"), dtype=np.int16)
        if image.shape[0] != 1080 or image.shape[1] != 1920:
            raise RuntimeError("bad frame size %s" % path.name)
        delta = np.abs(image - BG).sum(axis=2)
        mask = delta > 36
        border = np.zeros(mask.shape, dtype=bool)
        border[:6, :] = True
        border[-6:, :] = True
        border[:, :6] = True
        border[:, -6:] = True
        clipped = int(np.count_nonzero(mask & border))
        if clipped:
            clip_frames.append({"frame": index, "pixels": clipped})
        ys, xs = np.where(mask)
        if len(xs) == 0:
            areas.append(0)
            continue
        areas.append(int(len(xs)))
    return {
        "frames": 750,
        "clipping_frames": clip_frames[:20],
        "clipping_count": len(clip_frames),
        "area_min": int(min(areas)),
        "area_max": int(max(areas)),
        "empty_frames": int(sum(1 for area in areas if area < 1000)),
    }


def contact_sheet(frame_dir, frames, destination):
    font = load_font(18)
    thumb_w, thumb_h = 384, 216
    columns = 5
    rows = (len(frames) + columns - 1) // columns
    sheet = Image.new("RGB", (columns * thumb_w, rows * (thumb_h + 28)), (233, 233, 230))
    draw = ImageDraw.Draw(sheet)
    for index, item in enumerate(frames):
        image = Image.open(Path(frame_dir) / ("frame_%04d.png" % item["frame"])).convert("RGB")
        image = image.resize((thumb_w, thumb_h), Image.Resampling.LANCZOS)
        column = index % columns
        row = index // columns
        x = column * thumb_w
        y = row * (thumb_h + 28) + 28
        sheet.paste(image, (x, y))
        draw.text((x + 6, y - 24), item["label"], fill=(20, 24, 28), font=font)
    destination = Path(destination)
    sheet.save(destination)
    return str(destination)


def impact_rows(request, series):
    rows = []
    for event in request["events"]:
        impact = event.get("impact")
        if not impact or "control" not in impact:
            continue
        control = impact["control"]
        column = {"BLINK_BOTH": "BLINK_BOTH", "FIN_L_ANGLE": "FIN_L_ANGLE"}.get(control, control)
        if column not in series:
            continue
        start = int(event["start_frame"])
        end = start + int(event["duration_frames"])
        target = int(round(float(impact["target_frame"])))
        authored = impact.get("authored_value")
        prefer = "min" if authored is not None and float(authored) < 0 else "max"
        actual = closest_extremum(series[column], start, end, target, prefer)
        shark_actual = None
        if control == "BODY_Y":
            shark_actual = closest_extremum(series["SHARK_Y"], start, end, target, "min" if prefer == "min" else "max")
        elif control == "BODY_X":
            shark_actual = closest_extremum(series["SHARK_X"], start, end, target, prefer)
        elif control == "BODY_ROTATION":
            shark_actual = closest_extremum(series["SHARK_ROT"], start, end, target, prefer)
        rows.append({
            "label": event["label"],
            "control": control,
            "target_frame": target,
            "planned_frame": impact.get("planned_frame"),
            "curve_frame": int(actual),
            "curve_error": int(actual) - target,
            "curve_value": round(float(series[column][actual]), 3),
            "shark_frame": None if shark_actual is None else int(shark_actual),
            "shark_error": None if shark_actual is None else int(shark_actual) - target,
        })
    return rows


def range_report(series):
    rows = []
    for name, bounds in HARD_RANGES.items():
        values = series[name]
        rows.append({
            "control": name,
            "min": round(float(values.min()), 3),
            "max": round(float(values.max()), 3),
            "inside": bool(values.min() >= bounds[0] - 1e-6 and values.max() <= bounds[1] + 1e-6),
        })
    return rows


def hash_report(baseline_path):
    baseline = json.loads(Path(baseline_path).read_text(encoding="utf-8"))
    rows = []
    for item in baseline:
        path = Path(item["path"])
        if not path.is_file():
            rows.append({"path": item["path"], "ok": False, "detail": "missing"})
            continue
        digest = sha256_file(path)
        rows.append({"path": item["path"], "ok": digest == item["sha256"], "sha256": digest})
    return rows


def check_line(ok):
    return "PASS" if ok else "FAIL"


def write_report(path, report):
    lines = ["# BS02-C technical QA", ""]
    lines.append("Technical checks only. This is not a listening test and not an artistic approval of the dance.")
    lines.append("")
    lines.append("## Results")
    lines.append("")
    for item in report["checks"]:
        lines.append("- %s: %s" % (check_line(item["ok"]), item["name"]))
    lines.append("")
    lines.append("## Audio")
    lines.append("")
    for video in report["videos"]:
        lines.append("- `%s` frames %s %sx%s fps %s lag %s samples correlation %s" % (
            Path(video["path"]).name, video["frames"], video["width"], video["height"], video["fps"], video["lag_samples"], video["correlation"],
        ))
        for window in video["windows"]:
            lines.append("  - t=%.1fs lag %d samples (%.3f frame) correlation %s" % (
                window["start_seconds"], window["lag_samples"], window["lag_frames"], window["correlation"],
            ))
    lines.append("")
    lines.append("## Accent curves")
    lines.append("")
    for row in report["impacts"]:
        lines.append("- %s %s target %s curve %s error %s shark %s" % (
            row["label"], row["control"], row["target_frame"], row["curve_frame"], row["curve_error"], row["shark_frame"],
        ))
    lines.append("")
    lines.append("## Ranges")
    lines.append("")
    for row in report["ranges"]:
        lines.append("- %s %s .. %s %s" % (row["control"], row["min"], row["max"], check_line(row["inside"])))
    lines.append("")
    lines.append("## Picture")
    lines.append("")
    lines.append("```")
    lines.append(json.dumps(report["picture"], indent=2))
    lines.append("```")
    lines.append("")
    Path(path).write_text("\n".join(lines) + "\n", encoding="utf-8")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--request", required=True)
    parser.add_argument("--samples", required=True)
    parser.add_argument("--audio", required=True)
    parser.add_argument("--clean", required=True)
    parser.add_argument("--review", required=True)
    parser.add_argument("--frames", required=True)
    parser.add_argument("--baseline", required=True)
    parser.add_argument("--report", required=True)
    parser.add_argument("--contact", required=True)
    args = parser.parse_args()
    request = json.loads(Path(args.request).read_text(encoding="utf-8"))
    series = load_series(args.samples)
    reference = vocal_pilot.decode_pcm(args.audio)[:, 0]
    hashes = hash_report(args.baseline)
    videos = [video_report(args.clean, reference), video_report(args.review, reference)]
    flashes = set(int(frame) for frame in request["beat_flash_frames"])
    flash = flash_report(args.review, flashes)
    picture = image_report(args.frames, series)
    impacts = impact_rows(request, series)
    ranges = range_report(series)
    mouth_ok = bool(np.all(np.abs(series["MOUTH_INDEX"]) < 0.001))
    phase_ok = bool(np.all(np.abs(series["DANCE_PHASE"]) < 0.001))
    cheerful_ok = bool(np.all(np.abs(series["CHEERFUL_EYES"]) < 0.001))
    curve_ok = all(abs(row["curve_error"]) <= 2 for row in impacts)
    shark_ok = all(row["shark_error"] is None or abs(row["shark_error"]) <= 2 for row in impacts)
    range_ok = all(row["inside"] for row in ranges)
    picture_ok = picture.get("clipping_count") == 0 and picture.get("empty_frames") == 0 and picture.get("frames") == 750
    hash_ok = all(row["ok"] for row in hashes)
    video_ok = all(
        item["within_one_frame"] and item["frames"] == 750 and item["width"] == 1920 and item["height"] == 1080 and item["fps"] == "30/1"
        for item in videos
    )
    labels = [{"frame": 0, "label": "start rest"}, {"frame": 749, "label": "end settle"}]
    for row in impacts:
        labels.append({"frame": int(row["curve_frame"]), "label": "%s %s" % (row["label"], row["curve_frame"])})
    for event in request["events"]:
        if "body" in event["channels"]:
            labels.append({"frame": int(event["start_frame"]), "label": "in %s" % event["label"]})
    contact = contact_sheet(args.frames, labels, args.contact)
    checks = [
        {"name": "protected hashes", "ok": hash_ok},
        {"name": "video size, frame count, and audio lag", "ok": video_ok},
        {"name": "review beat flash", "ok": flash["pass"]},
        {"name": "mouth stays at rest", "ok": mouth_ok},
        {"name": "cheerful stays off", "ok": cheerful_ok},
        {"name": "dance phase stays 0", "ok": phase_ok},
        {"name": "curve peaks within 2 frames", "ok": curve_ok},
        {"name": "visible transform peaks within 2 frames", "ok": shark_ok},
        {"name": "control ranges", "ok": range_ok},
        {"name": "no clipped or empty frames", "ok": picture_ok},
    ]
    report = {
        "checks": checks,
        "videos": videos,
        "flash": flash,
        "impacts": impacts,
        "ranges": ranges,
        "picture": picture,
        "hashes": hashes,
        "contact_sheet": contact,
        "samples": int(series["MOUTH_INDEX"].shape[0]),
    }
    write_report(args.report, report)
    json_path = Path(args.report).with_suffix(".json")
    json_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"checks": checks, "contact": contact}, indent=2))
    if not all(item["ok"] for item in checks):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
