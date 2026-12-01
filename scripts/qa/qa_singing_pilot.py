"""Technical QA for the BS02-B1 singing pilot renders.

Compares decoded audio to the master excerpt and compares displayed mouths
to the contact stills. It does not listen and it does not approve the performance.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "audio"))
import analyze
import qa_preview
import vocal_pilot


FRAME_SAMPLES = 44100 // 30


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


def video_report(path, reference_audio):
    info = probe(path)
    video = stream(info, "video")
    audio = stream(info, "audio")
    rendered = analyze.decode_pcm(path)
    reference = np.asarray(reference_audio[:, 0], dtype=np.float64)
    candidate = rendered[:, 0].astype(np.float64)
    max_lag = FRAME_SAMPLES * 4
    lag = qa_preview.lag_samples(reference, candidate, max_lag)
    score = qa_preview.correlation_at_lag(reference, candidate, lag)
    frames = video.get("nb_read_frames") or video.get("nb_frames")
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
        "lag_ms": round(lag / 44100.0 * 1000.0, 3),
        "correlation": None if score is None else round(score, 5),
        "within_one_frame": abs(lag) <= FRAME_SAMPLES and score is not None and score > 0.98,
    }


def crop_box(images):
    base = images[0].astype(np.int16)
    diff = np.zeros(base.shape[:2], dtype=np.int32)
    for image in images[1:]:
        delta = np.abs(image.astype(np.int16) - base).sum(axis=2)
        diff += (delta > 30).astype(np.int32)
    ys, xs = np.where(diff > 0)
    pad = 6
    return (
        max(0, int(xs.min()) - pad),
        max(0, int(ys.min()) - pad),
        min(base.shape[1], int(xs.max()) + pad),
        min(base.shape[0], int(ys.max()) + pad),
    )


def mean_abs(left, right):
    return float(np.abs(left.astype(np.int16) - right.astype(np.int16)).mean())


def load_rgb(path):
    return np.asarray(Image.open(path).convert("RGB"))


def sample_events(events, minimum):
    """Pick events across both sung sections, the long rests, and the short transitions."""
    chosen = []
    seen = set()

    def add(event):
        start = int(event["start_frame"])
        end = int(event["end_frame_exclusive"])
        frame = start + max(0, (end - start) // 2)
        if frame in seen:
            return
        chosen.append((frame, event))
        seen.add(frame)

    def spread(items, count):
        if not items or count <= 0:
            return
        if len(items) <= count:
            for event in items:
                add(event)
            return
        for index in range(count):
            add(items[int(round(index * (len(items) - 1) / float(count - 1)))])

    for event in events:
        length = int(event["end_frame_exclusive"]) - int(event["start_frame"])
        if event["kind"] == "rest" and length >= 30:
            add(event)
        elif event["kind"] in ("attack", "phrase_tail", "closure"):
            add(event)
    holds = [event for event in events if event["kind"] == "hold"]
    spread([event for event in holds if int(event["start_frame"]) < 300], 8)
    spread([event for event in holds if int(event["start_frame"]) >= 440], 8)
    shorts = [event for event in events if event["kind"] == "rest" and int(event["end_frame_exclusive"]) - int(event["start_frame"]) < 30]
    if shorts:
        add(shorts[len(shorts) // 2])
    if len(chosen) < minimum:
        for event in events:
            add(event)
            if len(chosen) >= minimum:
                break
    return chosen


def compare_frames(frame_dir, stills, events, minimum):
    references = [load_rgb(path) for path in stills]
    box = crop_box(references)
    x0, y0, x1, y1 = box
    ref_crops = [image[y0:y1, x0:x1] for image in references]
    chosen = sample_events(events, minimum)
    rows = []
    matches = 0
    for frame, event in chosen[:max(minimum, len(chosen))]:
        path = Path(frame_dir) / ("frame_%04d.png" % frame)
        image = load_rgb(path)
        crop = image[y0:y1, x0:x1]
        distances = [mean_abs(crop, ref) for ref in ref_crops]
        best = int(np.argmin(distances))
        expected = int(event["mouth_index"])
        ok = best == expected and distances[expected] + 0.5 < min(distances[i] for i in range(7) if i != expected)
        if distances[expected] < 1.5 and best == expected:
            ok = True
        if ok:
            matches += 1
        rows.append({
            "frame": frame,
            "expected": expected,
            "best": best,
            "distance": round(distances[expected], 3),
            "distances": [round(value, 3) for value in distances],
            "kind": event["kind"],
            "match": ok,
        })
    return {"crop": list(box), "samples": rows, "matches": matches, "count": len(rows)}


def rest_motion(frame_dir, stills, events):
    reference = load_rgb(stills[0])
    rest_index = 0
    samples = []
    for event in events:
        if int(event["mouth_index"]) != rest_index or event["kind"] not in ("rest", "breath"):
            continue
        length = event["end_frame_exclusive"] - event["start_frame"]
        if length < 6:
            continue
        frame = event["start_frame"] + length // 2
        image = load_rgb(Path(frame_dir) / ("frame_%04d.png" % frame))
        samples.append({
            "frame": frame,
            "mean_abs": round(mean_abs(image, reference), 4),
        })
        if len(samples) >= 4:
            break
    worst = max((item["mean_abs"] for item in samples), default=None)
    return {"samples": samples, "worst": worst, "stable": worst is not None and worst < 1.0}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--pilot", required=True)
    parser.add_argument("--review", required=True)
    parser.add_argument("--audio", required=True)
    parser.add_argument("--frames", required=True)
    parser.add_argument("--stills", required=True)
    parser.add_argument("--events", required=True)
    parser.add_argument("--out", required=True)
    args = parser.parse_args()
    qa_preview.self_check_lag()
    audio = vocal_pilot.decode_pcm(args.audio)
    clean = video_report(args.pilot, audio)
    review = video_report(args.review, audio)
    between = qa_preview.lag_samples(
        analyze.decode_pcm(args.pilot)[:, 0],
        analyze.decode_pcm(args.review)[:, 0],
        FRAME_SAMPLES * 4,
    )
    document = json.loads(Path(args.events).read_text())
    events = document["events"]
    stills = [str(Path(args.stills) / ("mouth_%d.png" % index)) for index in range(7)]
    mouths = compare_frames(args.frames, stills, events, 20)
    rests = rest_motion(args.frames, stills, events)
    errors = []
    for label, item in (("clean", clean), ("review", review)):
        if item["width"] != 1920 or item["height"] != 1080:
            errors.append("%s size" % label)
        if item["frames"] != 750:
            errors.append("%s frames %s" % (label, item["frames"]))
        if item["fps"] not in ("30/1", "30"):
            errors.append("%s fps" % label)
        if not item["within_one_frame"]:
            errors.append("%s sync" % label)
    if between != 0:
        errors.append("clean and review audio differ by %d samples" % between)
    if mouths["matches"] < 20 or mouths["count"] < 20:
        errors.append("mouth matches %d of %d" % (mouths["matches"], mouths["count"]))
    sample_frames = [row["frame"] for row in mouths["samples"]]
    sample_kinds = set(row["kind"] for row in mouths["samples"])
    if not any(frame < 300 for frame in sample_frames) or not any(frame >= 440 for frame in sample_frames):
        errors.append("mouth samples do not span both vocal sections")
    if "rest" not in sample_kinds or "hold" not in sample_kinds:
        errors.append("mouth samples miss a rest or a hold")
    if not rests["stable"]:
        errors.append("rest pose moved")
    report = {
        "clean": clean,
        "review": review,
        "between_renders_lag_samples": int(between),
        "mouths": mouths,
        "rests": rests,
        "errors": errors,
        "technical_pass": not errors,
    }
    destination = Path(args.out)
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps({"technical_pass": report["technical_pass"], "errors": errors, "matches": mouths["matches"], "clean_lag_ms": clean["lag_ms"], "review_lag_ms": review["lag_ms"]}, indent=2))
    if errors:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
