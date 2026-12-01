"""Technical QA for the BS02-D combined singing and dance pilot.

Compares the approved mouth timeline with the merged project, compares the
dance controls with the dance pilot, and classifies registered mouth crops.
It does not listen, and it does not approve the dance or the singing.
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "audio"))
import merge_pilot
import mouth_register
import qa_dance_pilot as qa_dance
import qa_singing_pilot
import vocal_pilot


FRAMES = merge_pilot.CLIP_FRAMES
BG = np.array([233, 233, 230], dtype=np.int16)
FRAMING = {
    "CHAR_X": 960.0,
    "CHAR_Y": 616.0,
    "CHAR_ROT": 0.0,
    "CHAR_SX": 86.0,
    "CHAR_SY": 86.0,
    "CHAR_AX": 1800.0,
    "CHAR_AY": 1200.0,
}
BLINK_FRAMES = (18, 300, 650)


def rel(path):
    candidate = Path(path).resolve()
    try:
        return str(candidate.relative_to(Path.cwd().resolve()))
    except ValueError:
        return candidate.name


def load_rows(path):
    with open(path, "r", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def column(rows, name):
    return [float(row[name]) for row in rows]


def pose_from_row(row):
    shark_anchor_x = row.get("SHARK_AX")
    shark_anchor_y = row.get("SHARK_AY")
    if shark_anchor_x in (None, "") or shark_anchor_y in (None, ""):
        anchor = mouth_register.REST_SHARK["anchor"]
    else:
        anchor = (float(shark_anchor_x), float(shark_anchor_y))
    character = {
        "anchor": (float(row["CHAR_AX"]), float(row["CHAR_AY"])),
        "position": (float(row["CHAR_X"]), float(row["CHAR_Y"])),
        "scale": (float(row["CHAR_SX"]), float(row["CHAR_SY"])),
        "rotation": float(row["CHAR_ROT"]),
    }
    shark = {
        "anchor": anchor,
        "position": (float(row["SHARK_X"]), float(row["SHARK_Y"])),
        "scale": (float(row["SHARK_SX"]), float(row["SHARK_SY"])),
        "rotation": float(row["SHARK_ROT"]),
    }
    return character, shark


def flatten_keys(document):
    rows = []
    for group in list(document.get("controls") or []) + list(document.get("transforms") or []):
        for key in group.get("keys") or []:
            row = dict(key)
            row["comp"] = group.get("comp")
            row["layer"] = group.get("layer")
            row["control"] = group.get("control")
            rows.append(row)
    return rows


def expression_rows(document):
    found = []
    for group in list(document.get("controls") or []) + list(document.get("transforms") or []):
        found.append({
            "comp": group.get("comp"),
            "layer": group.get("layer"),
            "control": group.get("control"),
            "expression": group.get("expression") or "",
            "expressionEnabled": bool(group.get("expressionEnabled")),
        })
    return found


def expression_mismatches(left, right):
    index = {(row["comp"], row["layer"], row["control"]): row for row in left}
    other = {(row["comp"], row["layer"], row["control"]): row for row in right}
    mismatches = []
    for name in sorted(set(index) | set(other)):
        a = index.get(name)
        b = other.get(name)
        if a is None or b is None or a["expression"] != b["expression"] or a["expressionEnabled"] != b["expressionEnabled"]:
            mismatches.append({
                "comp": name[0],
                "layer": name[1],
                "control": name[2],
                "c_enabled": None if a is None else a["expressionEnabled"],
                "d_enabled": None if b is None else b["expressionEnabled"],
            })
    return mismatches


def mouth_key_problems(document):
    problems = []
    groups = [group for group in document.get("controls") or [] if group.get("control") == "MOUTH_INDEX"]
    if len(groups) != 1:
        return [{"problem": "count", "groups": len(groups)}]
    group = groups[0]
    for key in group.get("keys") or []:
        frame = float(key["time"]) * merge_pilot.FPS
        nearest = round(frame)
        if abs(frame - nearest) > 1e-4:
            problems.append({"problem": "time", "time": key["time"], "frame": frame})
        if key.get("inInterp") != "hold" or key.get("outInterp") != "hold":
            problems.append({"problem": "interp", "time": key["time"], "out": key.get("outInterp")})
        value = key.get("value")
        if isinstance(value, (list, tuple)) or abs(float(value) - round(float(value))) > 1e-4:
            problems.append({"problem": "value", "time": key["time"], "value": value})
        elif not merge_pilot.MOUTH_MIN <= int(round(float(value))) <= merge_pilot.MOUTH_MAX:
            problems.append({"problem": "range", "time": key["time"], "value": value})
    return problems


def column_worst(left_rows, right_rows, names):
    worst = {}
    for name in names:
        delta = 0.0
        for left, right in zip(left_rows, right_rows):
            delta = max(delta, abs(float(left[name]) - float(right[name])))
        worst[name] = delta
    return worst


def peak_agreement(request, c_series, d_series):
    rows = []
    for event in request["events"]:
        impact = event.get("impact") or {}
        if "control" not in impact:
            continue
        control = impact["control"]
        if control not in d_series or control not in c_series:
            continue
        start = int(event["start_frame"])
        end = start + int(event["duration_frames"])
        target = int(round(float(impact["target_frame"])))
        authored = impact.get("authored_value")
        prefer = "min" if authored is not None and float(authored) < 0 else "max"
        c_frame = merge_pilot.extremum_frame(c_series[control], start, end, target, prefer)
        d_frame = merge_pilot.extremum_frame(d_series[control], start, end, target, prefer)
        rows.append({
            "label": event["label"],
            "control": control,
            "target_frame": target,
            "c_frame": int(c_frame),
            "d_frame": int(d_frame),
            "c_error": int(c_frame) - target,
            "d_error": int(d_frame) - target,
            "delta": int(d_frame) - int(c_frame),
        })
    return rows


def _add_sheet(items, frame, label):
    frame = int(frame)
    if frame < 0 or frame >= FRAMES:
        return
    for item in items:
        if item["frame"] == frame:
            return
    items.append({"frame": frame, "label": label[:48]})


def select_sheet(mouth, impacts, series):
    """Frames spread across rests, changes, blinks, and body or fin peaks."""
    items = []
    for frame in merge_pilot.blink_peak_frames(series["BLINK_BOTH"]):
        _add_sheet(items, frame, "blink %d" % frame)
    for row in impacts:
        _add_sheet(items, row["d_frame"], "%s %s" % (row["label"], row["control"]))
    start = 0
    runs = []
    for frame in range(1, len(mouth) + 1):
        if frame == len(mouth) or int(mouth[frame]) != int(mouth[start]):
            runs.append((start, frame, int(mouth[start])))
            start = frame
    closed = [run for run in runs if run[2] == 0 and (run[1] - run[0]) >= 40]
    closed.sort(key=lambda run: run[1] - run[0], reverse=True)
    for run in closed[:2]:
        _add_sheet(items, (run[0] + run[1]) // 2, "closed gap")
        _add_sheet(items, run[0], "gap edge")
        if run[1] < len(mouth):
            _add_sheet(items, run[1], "gap edge")
    wide = [frame for frame, value in enumerate(mouth) if int(value) >= 5]
    for row in impacts:
        if "FIN" not in row["control"] or not wide:
            continue
        nearest = min(wide, key=lambda frame: abs(frame - row["d_frame"]))
        _add_sheet(items, nearest, "open mouth near fin")
    changes = [run[0] for run in runs if run[0] > 0]
    if changes:
        picks = 6 if len(changes) >= 6 else len(changes)
        for index in range(picks):
            frame = changes[int(round(index * (len(changes) - 1) / float(max(1, picks - 1))))]
            previous = int(mouth[frame - 1])
            _add_sheet(items, frame, "mouth %d to %d" % (previous, int(mouth[frame])))
    _add_sheet(items, 0, "start")
    _add_sheet(items, len(mouth) // 2, "middle")
    _add_sheet(items, len(mouth) - 1, "end")
    for frame in changes + wide:
        if len(items) >= 24:
            break
        _add_sheet(items, frame, "mouth %d" % int(mouth[frame]))
    items.sort(key=lambda item: item["frame"])
    return items


def component_count(mask):
    small = np.asarray(mask[::8, ::8], dtype=bool)
    try:
        from scipy import ndimage
        _labels, count = ndimage.label(small)
        return int(count)
    except Exception:
        height, width = small.shape
        seen = np.zeros(small.shape, dtype=bool)
        count = 0
        ys, xs = np.where(small)
        for y, x in zip(ys.tolist(), xs.tolist()):
            if seen[y, x]:
                continue
            count += 1
            stack = [(int(y), int(x))]
            seen[y, x] = True
            while stack:
                cy, cx = stack.pop()
                for ny, nx in ((cy - 1, cx), (cy + 1, cx), (cy, cx - 1), (cy, cx + 1)):
                    if ny < 0 or nx < 0 or ny >= height or nx >= width:
                        continue
                    if small[ny, nx] and not seen[ny, nx]:
                        seen[ny, nx] = True
                        stack.append((ny, nx))
        return int(count)


def still_separation(crops):
    worst = None
    for left in range(len(crops)):
        for right in range(left + 1, len(crops)):
            distance = qa_singing_pilot.mean_abs(crops[left], crops[right])
            if worst is None or distance < worst:
                worst = distance
    return 0.0 if worst is None else float(worst)


def classify_crop(sampled, valid, ref_crops):
    fraction = float(np.mean(valid)) if valid.size else 0.0
    if fraction < 0.5:
        return [], fraction
    distances = []
    for ref in ref_crops:
        delta = np.abs(sampled.astype(np.float32) - ref.astype(np.float32)).mean(axis=2)
        distances.append(float(delta[valid].mean()) if np.any(valid) else 999.0)
    return distances, fraction


def classify_label(distances, expected, separation):
    if len(distances) < 2:
        return "unknown", None, None, None
    order = sorted(range(len(distances)), key=lambda index: distances[index])
    best = int(order[0])
    second = int(order[1])
    gap = float(distances[second] - distances[best])
    floor = max(1.5, 0.25 * float(separation))
    confident = gap >= floor and distances[best] <= max(8.0, 0.55 * float(separation))
    if not confident:
        return "unknown", best, second, gap
    if best == int(expected):
        return "match", best, second, gap
    return "mismatch", best, second, gap


def inspect_pictures(frame_dir, rows, mouth, still_dir, sheet_frames, crop_dir):
    stills = [qa_singing_pilot.load_rgb(Path(still_dir) / ("mouth_%d.png" % index)) for index in range(7)]
    box = qa_singing_pilot.crop_box(stills)
    x0, y0, x1, y1 = box
    ref_crops = [image[y0:y1, x0:x1] for image in stills]
    separation = still_separation(ref_crops)
    crop_dir = Path(crop_dir)
    crop_dir.mkdir(parents=True, exist_ok=True)
    wanted = set(item["frame"] for item in sheet_frames)
    records = []
    clip_frames = []
    areas = []
    components = []
    missing = []
    for frame, row in enumerate(rows):
        path = Path(frame_dir) / ("frame_%04d.png" % frame)
        if not path.is_file():
            missing.append(frame)
            continue
        image = qa_singing_pilot.load_rgb(path)
        if image.shape[0] != 1080 or image.shape[1] != 1920:
            missing.append(frame)
            continue
        delta = np.abs(image.astype(np.int16) - BG).sum(axis=2)
        mask = delta > 36
        border = np.zeros(mask.shape, dtype=bool)
        border[:6, :] = True
        border[-6:, :] = True
        border[:, :6] = True
        border[:, -6:] = True
        clipped = int(np.count_nonzero(mask & border))
        if clipped:
            clip_frames.append({"frame": frame, "pixels": clipped})
        area = int(np.count_nonzero(mask))
        areas.append(area)
        count = component_count(mask)
        components.append(count)
        character, shark = pose_from_row(row)
        sampled, valid = mouth_register.sample_registered(image, box, character, shark)
        distances, fraction = classify_crop(sampled, valid, ref_crops)
        label, best, second, gap = classify_label(distances, mouth[frame], separation)
        if fraction < 0.98:
            label = "unknown"
        record = {
            "frame": frame,
            "expected": int(mouth[frame]),
            "label": label,
            "best": best,
            "second": second,
            "gap": None if gap is None else round(gap, 4),
            "valid_fraction": round(fraction, 5),
            "area": area,
            "components": count,
        }
        for index, distance in enumerate(distances):
            record["d%d" % index] = round(distance, 4)
        records.append(record)
        if frame in wanted:
            Image.fromarray(np.clip(sampled, 0, 255).astype(np.uint8)).save(crop_dir / ("frame_%04d.png" % frame))
        if frame % 150 == 0:
            print("classified %d" % frame, flush=True)
    labels = [record["label"] for record in records]
    area_values = np.asarray(areas, dtype=np.float64) if areas else np.asarray([0.0])
    median_area = float(np.median(area_values))
    odd_area = [record["frame"] for record in records if median_area and (record["area"] > median_area * 1.35 or record["area"] < median_area * 0.7)]
    median_components = float(np.median(components)) if components else 0.0
    odd_components = [record["frame"] for record in records if record["components"] > median_components + 4]
    return {
        "crop": list(box),
        "still_separation": round(separation, 4),
        "frames": len(records),
        "missing": missing[:20],
        "missing_count": len(missing),
        "matches": labels.count("match"),
        "unknowns": labels.count("unknown"),
        "mismatches": labels.count("mismatch"),
        "mismatch_frames": [record["frame"] for record in records if record["label"] == "mismatch"][:40],
        "unknown_frames": [record["frame"] for record in records if record["label"] == "unknown"][:40],
        "clipping_count": len(clip_frames),
        "clipping_frames": clip_frames[:20],
        "area_min": int(min(areas)) if areas else 0,
        "area_max": int(max(areas)) if areas else 0,
        "area_median": round(median_area, 1),
        "odd_area_frames": odd_area[:20],
        "component_median": median_components,
        "odd_component_frames": odd_components[:20],
        "empty_frames": int(sum(1 for area in areas if area < 1000)),
        "records": records,
    }


def stream_counts(path):
    info = qa_dance.probe(path)
    streams = info.get("streams") or []
    return {
        "video": sum(1 for item in streams if item.get("codec_type") == "video"),
        "audio": sum(1 for item in streams if item.get("codec_type") == "audio"),
    }


def write_frame_csv(path, b1_json, b1_aep, d_rows, c_rows, names):
    path = Path(path)
    header = ["frame", "b1_json", "b1_aep", "d_mouth"]
    for name in names:
        header.append("c_%s" % name)
        header.append("d_%s" % name)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(header)
        for frame in range(len(d_rows)):
            row = [frame, int(b1_json[frame]), b1_aep[frame], d_rows[frame]["MOUTH_INDEX"]]
            for name in names:
                row.append(c_rows[frame][name])
                row.append(d_rows[frame][name])
            writer.writerow(row)


def write_classify_csv(path, records):
    path = Path(path)
    if not records:
        path.write_text("frame\n", encoding="utf-8")
        return
    fieldnames = list(records[0].keys())
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(records)


def check(name, ok, detail):
    return {"name": name, "ok": bool(ok), "detail": detail}


def line(ok):
    return "PASS" if ok else "FAIL"


def write_report(path, report):
    lines = ["# BS02-D technical QA", ""]
    lines.append("Technical checks only. This is not a listening test and not an artistic approval.")
    lines.append("The mouth timeline is the approved B1 hold sequence. It is not a phoneme transcription.")
    lines.append("The dance energy remains a candidate for human review.")
    lines.append("")
    lines.append("Status: %s" % report["status"])
    lines.append("")
    lines.append("## Results")
    lines.append("")
    for item in report["checks"]:
        lines.append("- %s: %s — %s" % (line(item["ok"]), item["name"], item["detail"]))
    lines.append("")
    lines.append("## Mouth and dance controls")
    lines.append("")
    lines.append("- Mouth frames compared: %s" % report["mouth"]["frames"])
    lines.append("- Mouth mismatches: %s. Worst absolute delta: %s." % (report["mouth"]["mismatches"], report["mouth"]["worst"]))
    lines.append("- B1 JSON versus B1 project mismatches: %s." % report["mouth"]["b1_project_mismatches"])
    lines.append("- Non-mouth controls compared: %s. Controls outside tolerance: %s. Worst delta: %s." % (
        report["controls"]["compared"], report["controls"]["mismatch_controls"], report["controls"]["worst"],
    ))
    lines.append("- Non-mouth key mismatches: %s." % report["keys"]["mismatches"])
    lines.append("- Expression mismatches: %s." % report["expressions"]["mismatches"])
    lines.append("- Time-remap or stretch hits: %s. Layers scanned: %s." % (
        report["time_remap"]["hits"], report["time_remap"]["scanned"],
    ))
    lines.append("- Sample tolerance: %s. Archived dance CSV tolerance: %s." % (
        report["tolerance"]["samples"], report["tolerance"]["archive"],
    ))
    lines.append("")
    lines.append("## Accent peaks")
    lines.append("")
    for row in report["peaks"]:
        lines.append("- %s %s target %s C %s D %s D-C %s target error %s" % (
            row["label"], row["control"], row["target_frame"], row["c_frame"], row["d_frame"], row["delta"], row["d_error"],
        ))
    lines.append("")
    lines.append("## Picture")
    lines.append("")
    picture = report.get("picture") or {}
    lines.append("- Classifier frames %s matches %s unknowns %s mismatches %s." % (
        picture.get("frames"), picture.get("matches"), picture.get("unknowns"), picture.get("mismatches"),
    ))
    lines.append("- Mouth crop %s. Still separation %s." % (picture.get("crop"), picture.get("still_separation")))
    lines.append("- Border pixels %s. Empty frames %s. Area %s .. %s." % (
        picture.get("clipping_count"), picture.get("empty_frames"), picture.get("area_min"), picture.get("area_max"),
    ))
    lines.append("- Contact sheet frames: %s." % report.get("sheet_frames"))
    if picture.get("mismatch_frames"):
        lines.append("- Classifier mismatch frames: %s." % picture["mismatch_frames"])
    if picture.get("unknown_frames"):
        lines.append("- First unknown frames: %s." % picture["unknown_frames"])
    lines.append("")
    lines.append("## Audio")
    lines.append("")
    for video in report.get("videos") or []:
        lines.append("- `%s` frames %s %sx%s fps %s audio streams %s lag %s samples (%s ms) correlation %s" % (
            Path(video["path"]).name, video.get("frames"), video.get("width"), video.get("height"),
            video.get("fps"), video.get("audio_streams"), video.get("lag_samples"), video.get("lag_ms"), video.get("correlation"),
        ))
        for window in video.get("windows") or []:
            lines.append("  - t=%.1fs lag %d samples (%.3f frame, %s ms) correlation %s" % (
                window["start_seconds"], window["lag_samples"], window["lag_frames"],
                round(window["lag_samples"] / 44.1, 3), window["correlation"],
            ))
    flash = report.get("flash") or {}
    if flash:
        lines.append("- Beat flash dark %s of %s. Quiet samples clear %s of %s." % (
            flash.get("flash_frames_dark"), flash.get("flash_frames_expected"),
            flash.get("quiet_samples_clear"), flash.get("quiet_samples"),
        ))
    lines.append("")
    lines.append("## Protected files")
    lines.append("")
    for row in report.get("hashes") or []:
        lines.append("- %s %s" % (line(row.get("ok")), rel(row.get("path"))))
    lines.append("")
    path = Path(path)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def write_reproducibility(path, report):
    text = """# BS02-D reproducibility

The combined pilot is a copy of the dance project plus the approved mouth holds. The dance is not rebuilt. `clear_channels` and `rest_mouth` are refused. Protected project filenames cannot be saved.

1. Copy the dance project to `output/BS02-D.staging/BlueShark_CombinedPilot.aep`.
2. Sample the singing project and the dance project read-only with `scripts/after_effects/merge_singing_dance.jsx` modes `sample_b1` and `sample_c`. Both modes close without saving.
3. Build the merge request with `scripts/audio/merge_pilot.py` from the singing mouth events. Apply it with mode `merge`.
4. Render mode writes `output/BS02-D.staging/frames/frame_NNNN.png`.
5. Encode with `scripts/qa/render_combined_review.py`. The soundtrack is one master excerpt, absolute decoded seconds 5.000 inclusive to 30.000 exclusive, from the file resolved by `vocal_pilot.find_audio` and checked against `vocal_pilot.MASTER_SHA256`.
6. Run `scripts/qa/qa_combined_pilot.py`.

Mouth indices are integers 0 through 6 at exact frame times, with hold interpolation. No phoneme alignment is claimed. Registered mouth crops use the inverse of the character placement and the shark transform. After Effects rotation is clockwise in a y-down frame.

Synthetic checks: `python3 scripts/audio/test_merge_pilot.py` and `python3 scripts/qa/test_mouth_register.py`.

Measured status: %s
Mouth mismatches: %s
Non-mouth worst delta: %s
""" % (report["status"], report["mouth"]["mismatches"], report["controls"]["worst"])
    Path(path).write_text(text, encoding="utf-8")


def write_sums(directory):
    directory = Path(directory)
    rows = []
    for path in sorted(directory.iterdir()):
        if not path.is_file() or path.name == "SHA256SUMS.txt":
            continue
        rows.append((qa_dance.sha256_file(path), path.name))
    text = "".join("%s  %s\n" % (digest, name) for digest, name in rows)
    (directory / "SHA256SUMS.txt").write_text(text, encoding="utf-8")
    return len(rows)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--stage", default="output/BS02-D.staging")
    parser.add_argument("--out", default="output/BS02-D")
    parser.add_argument("--events", default="output/BS02-B1/mouth_events.json")
    parser.add_argument("--stills", default="output/BS02-B1/mouth_stills")
    parser.add_argument("--cues", default="output/BS02-C/musical_cues.json")
    parser.add_argument("--choreography", default="output/BS02-C/choreography_request.json")
    parser.add_argument("--audio", default="output/BS02-D/master_excerpt.wav")
    parser.add_argument("--c-excerpt", default="output/BS02-C/master_excerpt.wav")
    parser.add_argument("--archive-samples", default="output/BS02-C/control_samples.csv")
    parser.add_argument("--protected", default="")
    parser.add_argument("--phase", choices=("compare", "full"), default="full")
    args = parser.parse_args()

    stage = Path(args.stage)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    events = json.loads(Path(args.events).read_text(encoding="utf-8"))
    b1_json = merge_pilot.frames_from_events(events["events"], FRAMES)
    b1_rows = load_rows(stage / "b1_mouth_samples.csv")
    c_rows = load_rows(stage / "c_control_samples.csv")
    d_rows = load_rows(stage / "d_control_samples.csv")
    if not (len(b1_rows) == len(c_rows) == len(d_rows) == FRAMES):
        raise SystemExit("sample length b1 %d c %d d %d" % (len(b1_rows), len(c_rows), len(d_rows)))
    b1_aep = column(b1_rows, "MOUTH_INDEX")
    b1_mismatches, b1_worst = merge_pilot.compare_mouth(b1_json, b1_aep)
    d_mouth = column(d_rows, "MOUTH_INDEX")
    mouth_mismatches, mouth_worst = merge_pilot.compare_mouth(b1_json, d_mouth)
    shared = [name for name in c_rows[0].keys() if name != "frame" and name in d_rows[0] and name != "MOUTH_INDEX"]
    control_mismatches, control_worst = merge_pilot.compare_columns(c_rows, d_rows, shared)
    worst_by_column = column_worst(c_rows, d_rows, shared)
    c_keys = json.loads((stage / "c_keys.json").read_text(encoding="utf-8"))
    d_keys = json.loads((stage / "d_keys.json").read_text(encoding="utf-8"))
    key_mismatches = merge_pilot.compare_key_props(flatten_keys(c_keys), flatten_keys(d_keys))
    expressions = expression_mismatches(expression_rows(c_keys), expression_rows(d_keys))
    mouth_keys = mouth_key_problems(d_keys)
    remap = d_keys.get("timeRemap") or {}
    c_series = {name: np.asarray(column(c_rows, name), dtype=np.float64) for name in c_rows[0] if name != "frame"}
    d_series = {name: np.asarray(column(d_rows, name), dtype=np.float64) for name in d_rows[0] if name != "frame"}
    choreography = json.loads(Path(args.choreography).read_text(encoding="utf-8"))
    peaks = peak_agreement(choreography, c_series, d_series)
    body_peaks = [row for row in peaks if row["control"] != "BLINK_BOTH"]
    blinks = merge_pilot.blink_peak_frames(d_series["BLINK_BOTH"])
    c_blinks = merge_pilot.blink_peak_frames(c_series["BLINK_BOTH"])
    use_mouth = float(np.max(d_series["USE_MOUTH"])) if "USE_MOUTH" in d_series else 1.0
    phase_worst = float(np.max(np.abs(d_series["DANCE_PHASE"]))) if "DANCE_PHASE" in d_series else 999.0
    intensity = d_series["DANCE_INTENSITY"]
    framing_worst = 0.0
    for name, expected in FRAMING.items():
        if name in d_series:
            framing_worst = max(framing_worst, float(np.max(np.abs(d_series[name] - expected))))
    archive_worst = None
    archive_path = Path(args.archive_samples)
    if archive_path.is_file():
        archived = load_rows(archive_path)
        overlap = [name for name in shared if name in archived[0] and len(archived) == FRAMES]
        if overlap:
            _ignored, archive_worst = merge_pilot.compare_columns(archived, d_rows, overlap, tolerance=1.0)
            archive_worst = column_worst(archived, d_rows, overlap)
            archive_worst = max(archive_worst.values()) if archive_worst else None
    write_frame_csv(out / "frame_comparison.csv", b1_json, b1_aep, d_rows, c_rows, shared)
    sheet = select_sheet(b1_json, peaks, d_series)
    picture = None
    videos = []
    flash = {}
    excerpt_delta = None
    if args.phase == "full":
        picture = inspect_pictures(
            stage / "frames", d_rows, b1_json, args.stills, sheet, stage / "mouth_crops",
        )
        write_classify_csv(out / "mouth_classify.csv", picture.pop("records"))
        qa_dance.contact_sheet(stage / "frames", sheet, out / "contact_sheet.png")
        audio = vocal_pilot.decode_pcm(args.audio)
        for name in ("COMBINED_PILOT.mp4", "COMBINED_PILOT_REVIEW.mp4"):
            video_path = out / name
            item = qa_dance.video_report(video_path, audio[:, 0])
            counts = stream_counts(video_path)
            item["video_streams"] = counts["video"]
            item["audio_streams"] = counts["audio"]
            item["lag_ms"] = round(item["lag_samples"] / 44.1, 3)
            videos.append(item)
        flashes = [int(frame) for frame in choreography["beat_flash_frames"]]
        flash = qa_dance.flash_report(out / "COMBINED_PILOT_REVIEW.mp4", set(flashes))
        flash["expected_count"] = len(flashes)
        if Path(args.c_excerpt).is_file():
            other = vocal_pilot.decode_pcm(args.c_excerpt)
            if other.shape == audio.shape:
                excerpt_delta = float(np.max(np.abs(other.astype(np.float64) - audio.astype(np.float64))))
            else:
                excerpt_delta = -1
    hashes = qa_dance.hash_report(args.protected) if args.protected else []
    mismatch_controls = sorted(set(item["control"] for item in control_mismatches))
    checks = [
        check("B1 project matches B1 events", not b1_mismatches, "mismatches %d worst %s" % (len(b1_mismatches), b1_worst)),
        check("merged mouth matches B1 on every frame", not mouth_mismatches, "mismatches %d worst %s" % (len(mouth_mismatches), mouth_worst)),
        check("non-mouth samples match within 1e-5", not control_mismatches, "worst %s controls %s" % (control_worst, mismatch_controls[:8])),
        check("non-mouth keys, ease, and interpolation match", not key_mismatches, "mismatches %d" % len(key_mismatches)),
        check("expressions match", not expressions, "mismatches %d" % len(expressions)),
        check("mouth keys are integer holds on frame times", not mouth_keys, "problems %d" % len(mouth_keys)),
        check("no time remap or stretch override", not remap.get("hits"), "hits %s scanned %s" % (len(remap.get("hits") or []), remap.get("scanned"))),
        check("USE_MOUTH stays off", use_mouth < 0.5, "max %s" % use_mouth),
        check("DANCE_PHASE stays 0", phase_worst <= merge_pilot.SAMPLE_TOLERANCE, "worst %s" % phase_worst),
        check("DANCE_INTENSITY stays 60 to 100", float(intensity.min()) >= 60 - 1e-4 and float(intensity.max()) <= 100 + 1e-4, "%s .. %s" % (float(intensity.min()), float(intensity.max()))),
        check("framing matches the dance placement", framing_worst <= 1e-4, "worst %s" % framing_worst),
        check("fifteen body and fin peaks stay within one frame of C and of the cue", len(body_peaks) == 15 and all(abs(row["delta"]) <= 1 and abs(row["d_error"]) <= 1 for row in body_peaks), "peaks %d" % len(body_peaks)),
        check("blink peaks are 18, 300, and 650", blinks == list(BLINK_FRAMES) and c_blinks == list(BLINK_FRAMES), "D %s C %s" % (blinks, c_blinks)),
        check("one MASTER_EXCERPT audio layer", d_keys.get("audioLayers") == ["MASTER_EXCERPT"], str(d_keys.get("audioLayers"))),
        check("combined comp is 1920x1080, 30 fps, 750 frames", d_keys.get("width") == 1920 and d_keys.get("height") == 1080 and abs(float(d_keys.get("fps") or 0) - 30) < 0.001 and int(d_keys.get("frames") or 0) == 750, "%sx%s fps %s frames %s" % (d_keys.get("width"), d_keys.get("height"), d_keys.get("fps"), d_keys.get("frames"))),
    ]
    if archive_worst is not None:
        checks.append(check("archived dance CSV agrees within 6e-4", archive_worst <= 6e-4, "worst %s" % archive_worst))
    if hashes:
        checks.append(check("protected hashes unchanged", all(row.get("ok") for row in hashes), "%d files" % len(hashes)))
    if args.phase == "full":
        checks.append(check("classifier ran on 750 frames", picture["frames"] == FRAMES and picture["missing_count"] == 0, "frames %s missing %s" % (picture["frames"], picture["missing_count"])))
        checks.append(check("no confident mouth mismatch", picture["mismatches"] == 0, "mismatches %s unknowns %s" % (picture["mismatches"], picture["unknowns"])))
        checks.append(check("at least 24 contact frames", len(sheet) >= 24, "frames %d" % len(sheet)))
        checks.append(check("no empty frame and no border clip", picture["empty_frames"] == 0 and picture["clipping_count"] == 0, "empty %s clip %s" % (picture["empty_frames"], picture["clipping_count"])))
        for video in videos:
            checks.append(check(
                "%s is one 750-frame picture with one soundtrack" % Path(video["path"]).name,
                video["frames"] == 750 and video["width"] == 1920 and video["height"] == 1080 and video["fps"] in ("30/1", "30") and video["video_streams"] == 1 and video["audio_streams"] == 1 and video["within_one_frame"],
                "frames %s lag %s samples (%s ms) audio %s" % (video["frames"], video["lag_samples"], video["lag_ms"], video["audio_streams"]),
            ))
        checks.append(check("review beat flash", flash.get("pass") and flash.get("expected_count") == 48, "dark %s of %s count %s" % (flash.get("flash_frames_dark"), flash.get("flash_frames_expected"), flash.get("expected_count"))))
        if excerpt_delta is not None:
            checks.append(check("excerpt matches the dance excerpt", excerpt_delta >= 0 and excerpt_delta <= (1.0 / 32768.0) + 1e-6, "max abs %s" % excerpt_delta))
    status = "pass" if all(item["ok"] for item in checks) else "partial"
    validation = {
        "schema": "bs02d.merge_validation.v1",
        "status": status,
        "phase": args.phase,
        "phoneme_alignment": False,
        "artistic_approval": False,
        "listening_review": False,
        "tolerance": {"samples": merge_pilot.SAMPLE_TOLERANCE, "archive": 6e-4},
        "mouth": {
            "frames": FRAMES,
            "mismatches": len(mouth_mismatches),
            "worst": mouth_worst,
            "b1_project_mismatches": len(b1_mismatches),
            "b1_project_worst": b1_worst,
            "mismatch_rows": mouth_mismatches[:30],
        },
        "controls": {
            "compared": len(shared),
            "mismatch_count": len(control_mismatches),
            "mismatch_controls": mismatch_controls,
            "worst": control_worst,
            "worst_by_column": {name: worst_by_column[name] for name in sorted(worst_by_column)},
            "mismatch_rows": control_mismatches[:30],
        },
        "keys": {"mismatches": len(key_mismatches), "rows": key_mismatches[:30]},
        "expressions": {"mismatches": len(expressions), "rows": expressions[:20]},
        "mouth_keys": mouth_keys[:20],
        "time_remap": {"hits": remap.get("hits") or [], "scanned": remap.get("scanned")},
        "peaks": peaks,
        "blinks": {"c": c_blinks, "d": blinks},
        "use_mouth_max": use_mouth,
        "dance_phase_worst": phase_worst,
        "intensity": {"min": float(intensity.min()), "max": float(intensity.max())},
        "framing_worst": framing_worst,
        "archive_worst": archive_worst,
        "picture": None if picture is None else {key: value for key, value in picture.items()},
        "sheet": sheet,
        "videos": videos,
        "flash": flash,
        "excerpt_delta": excerpt_delta,
        "hashes": hashes,
        "checks": checks,
        "comp": {"name": d_keys.get("comp"), "body": d_keys.get("body"), "art": d_keys.get("art"), "audio": d_keys.get("audioLayers")},
    }
    (out / "merge_validation.json").write_text(json.dumps(validation, indent=2) + "\n", encoding="utf-8")
    report = {
        "status": status,
        "checks": checks,
        "mouth": validation["mouth"],
        "controls": validation["controls"],
        "keys": validation["keys"],
        "expressions": validation["expressions"],
        "time_remap": validation["time_remap"],
        "tolerance": validation["tolerance"],
        "peaks": peaks,
        "picture": picture,
        "sheet_frames": len(sheet),
        "videos": videos,
        "flash": flash,
        "hashes": hashes,
    }
    write_report(out / "QA_REPORT.md", report)
    write_reproducibility(out / "REPRODUCIBILITY.md", report)
    counted = write_sums(out)
    print(json.dumps({"status": status, "phase": args.phase, "checks": len(checks), "failed": [item["name"] for item in checks if not item["ok"]], "sums": counted}, indent=2))
    if status != "pass":
        raise SystemExit(1)


if __name__ == "__main__":
    main()
