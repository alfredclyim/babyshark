"""Technical QA for the BS02-D-R1 energetic pilot.

Compares the approved mouth timeline, the preserved blink, and the D dance
travel with the energetic render. It does not listen and it does not approve
the performance.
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
import energetic_choreography as dance
import merge_pilot
import mouth_register
import qa_combined_pilot as combined
import qa_dance_pilot as qa_dance
import vocal_pilot


FRAMES = 750
BG = np.array([233, 233, 230], dtype=np.int16)
BLINKS = (18, 300, 650)
FRAMING = combined.FRAMING


def load_rows(path):
    with open(path, "r", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def column(rows, name):
    return np.asarray([float(row[name]) for row in rows], dtype=np.float64)


def check(name, ok, detail):
    return {"name": name, "ok": bool(ok), "detail": detail}


def offsets(x, y, rotation, rest_x, rest_y):
    dx = x - rest_x
    dy = y - rest_y
    step = np.hypot(np.diff(x), np.diff(y))
    return {
        "x_min": round(float(dx.min()), 3),
        "x_max": round(float(dx.max()), 3),
        "y_min": round(float(dy.min()), 3),
        "y_max": round(float(dy.max()), 3),
        "rot_min": round(float(rotation.min()), 3),
        "rot_max": round(float(rotation.max()), 3),
        "x_ptp": round(float(dx.max() - dx.min()), 3),
        "y_ptp": round(float(dy.max() - dy.min()), 3),
        "rot_ptp": round(float(rotation.max() - rotation.min()), 3),
        "x_rms": round(float(np.sqrt(np.mean(dx * dx))), 3),
        "y_rms": round(float(np.sqrt(np.mean(dy * dy))), 3),
        "rot_rms": round(float(np.sqrt(np.mean(rotation * rotation))), 3),
        "step_max": round(float(step.max()), 3),
    }


def ratio(new, old):
    if abs(old) < 1e-6:
        return None
    return round(float(new) / float(old), 3)


def accent_rows(performance, series):
    rows = []
    for item in performance["accents"]:
        control = item["control"]
        values = series[control]
        target = int(item["frame"])
        prefer = item["prefer"]
        found = qa_dance.closest_extremum(values, target - 10, target + 11, target, prefer)
        shark_name = {"BODY_X": "SHARK_X", "BODY_Y": "SHARK_Y", "BODY_ROTATION": "SHARK_ROT"}.get(control)
        shark_frame = None
        if shark_name:
            shark_frame = int(qa_dance.closest_extremum(series[shark_name], target - 10, target + 11, target, prefer))
        anticipate = item.get("anticipation_frame")
        rows.append({
            "frame": target,
            "kind": item["kind"],
            "control": control,
            "region": item["region"],
            "curve_frame": int(found),
            "curve_error": int(found) - target,
            "curve_value": round(float(values[found]), 3),
            "shark_frame": shark_frame,
            "shark_error": None if shark_frame is None else shark_frame - target,
            "anticipation_frame": anticipate,
            "anticipation_value": None if anticipate is None or not 0 <= anticipate < len(values) else round(float(values[int(anticipate)]), 3),
            "drum_norm": item.get("drum_norm"),
            "bass_norm": item.get("bass_norm"),
        })
    return rows


def margin_report(frame_dir):
    worst = None
    worst_margin = 9999
    empty = 0
    for frame in range(FRAMES):
        path = Path(frame_dir) / ("frame_%04d.png" % frame)
        image = np.asarray(Image.open(path).convert("RGB"), dtype=np.int16)
        mask = np.abs(image - BG).sum(axis=2) > 36
        ys, xs = np.where(mask)
        if len(xs) == 0:
            empty += 1
            continue
        margins = (int(xs.min()), int(1919 - xs.max()), int(ys.min()), int(1079 - ys.max()))
        margin = min(margins)
        if margin < worst_margin:
            worst_margin = margin
            worst = {"frame": frame, "left": margins[0], "right": margins[1], "top": margins[2], "bottom": margins[3]}
    return {"min_margin": worst_margin, "worst": worst, "empty": empty}


def sheet_items(performance, mouth):
    items = [{"frame": 0, "label": "open"}, {"frame": 749, "label": "settle"}]
    seen = {0, 749}
    for frame in BLINKS:
        items.append({"frame": frame, "label": "blink %d" % frame})
        seen.add(frame)
    for item in performance["accents"]:
        if item["frame"] in seen:
            continue
        items.append({"frame": item["frame"], "label": "%s %d" % (item["kind"], item["frame"])})
        seen.add(item["frame"])
    changes = [index for index in range(1, FRAMES) if mouth[index] != mouth[index - 1]]
    for frame in changes[:: max(1, len(changes) // 4)]:
        if frame not in seen and len(items) < 32:
            items.append({"frame": frame, "label": "mouth %d" % mouth[frame]})
            seen.add(frame)
    return items[:32]


def write_frame_comparison(path, expected, rows, d_rows):
    """B1 mouth against R1, plus the D and R1 controls used for the movement check."""
    controls = (
        "CHEERFUL_EYES", "BLINK_BOTH", "BLINK_LEFT", "BLINK_RIGHT",
        "EYE_LOOK_X", "EYE_LOOK_Y", "EYE_LOOK_AMOUNT",
        "FIN_L_ANGLE", "FIN_L_BEND", "FIN_L_FLEX", "FIN_R_ANGLE", "FIN_R_BEND", "FIN_R_FLEX",
        "LOWER_FIN_L", "LOWER_FIN_R", "DORSAL_SWAY", "USE_MOUTH",
        "BODY_X", "BODY_Y", "BODY_ROTATION", "BODY_SCALE", "BODY_SQUASH_AMOUNT",
        "DANCE_INTENSITY", "DANCE_PHASE",
        "SHARK_X", "SHARK_Y", "SHARK_ROT", "CHAR_X", "CHAR_Y", "CHAR_ROT", "CHAR_SX", "CHAR_SY",
    )
    header = ["frame", "b1_mouth", "r1_mouth", "mouth_equal"]
    for name in controls:
        header.append("d_%s" % name)
        header.append("r1_%s" % name)
    with Path(path).open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(header)
        for frame, row in enumerate(rows):
            d_row = d_rows[frame]
            cells = [frame, int(expected[frame]), int(round(float(row["MOUTH_INDEX"]))), int(round(float(row["MOUTH_INDEX"]))) == int(expected[frame])]
            for name in controls:
                cells.append(d_row["d_%s" % name])
                cells.append(row[name])
            writer.writerow(cells)


def write_report(path, report):
    lines = [
        "# BS02-D-R1 technical QA",
        "",
        "Technical checks only. This is not a listening test and not an artistic approval.",
        "The mouth timeline is the approved B1 hold sequence. It is not a phoneme transcription.",
        "R1 is a more energetic candidate. D remains the comparison baseline.",
        "",
        "Status: %s" % report["status"],
        "Recommended profile: %s" % report["profile"],
        "",
        "## Results",
        "",
    ]
    for item in report["checks"]:
        lines.append("- %s: %s — %s" % ("PASS" if item["ok"] else "FAIL", item["name"], item["detail"]))
    lines.extend(["", "## Movement", ""])
    movement = report["movement"]
    lines.append("- D shark offset X %(x_min)s .. %(x_max)s ptp %(x_ptp)s rms %(x_rms)s" % movement["d"])
    lines.append("- R1 shark offset X %(x_min)s .. %(x_max)s ptp %(x_ptp)s rms %(x_rms)s" % movement["r1"])
    lines.append("- D shark offset Y %(y_min)s .. %(y_max)s ptp %(y_ptp)s rms %(y_rms)s rotation %(rot_min)s .. %(rot_max)s" % movement["d"])
    lines.append("- R1 shark offset Y %(y_min)s .. %(y_max)s ptp %(y_ptp)s rms %(y_rms)s rotation %(rot_min)s .. %(rot_max)s" % movement["r1"])
    lines.append("- Peak-to-peak ratios R1/D: X %s, Y %s, rotation %s." % (
        movement["ratios"]["x_ptp"], movement["ratios"]["y_ptp"], movement["ratios"]["rot_ptp"],
    ))
    lines.append("- RMS ratios R1/D: X %s, Y %s, rotation %s." % (
        movement["ratios"]["x_rms"], movement["ratios"]["y_rms"], movement["ratios"]["rot_rms"],
    ))
    lines.append("- Largest frame step: D %s px, R1 %s px." % (movement["d"]["step_max"], movement["r1"]["step_max"]))
    lines.append("- Material increase: %s. %s" % (movement["material"], movement["material_reason"]))
    lines.extend(["", "## Accents", ""])
    for row in report["accents"]:
        lines.append("- frame %s %s %s curve %s error %s value %s shark %s anticipation %s" % (
            row["frame"], row["kind"], row["control"], row["curve_frame"], row["curve_error"],
            row["curve_value"], row["shark_frame"], row["anticipation_value"],
        ))
    lines.extend(["", "## Picture", ""])
    picture = report["picture"]
    lines.append("- Classifier frames %s matches %s unknowns %s mismatches %s." % (
        picture.get("frames"), picture.get("matches"), picture.get("unknowns"), picture.get("mismatches"),
    ))
    lines.append("- Border clip frames %s. Empty %s. Area %s .. %s." % (
        picture.get("clipping_count"), picture.get("empty_frames"), picture.get("area_min"), picture.get("area_max"),
    ))
    lines.append("- Minimum silhouette margin %s px at frame %s." % (
        report["margin"]["min_margin"], (report["margin"].get("worst") or {}).get("frame"),
    ))
    lines.append("- Margin at the tightest frame: %s." % report["margin"].get("worst"))
    if picture.get("mismatch_frames"):
        lines.append("- Classifier mismatch frames: %s." % picture["mismatch_frames"])
    if picture.get("unknown_frames"):
        lines.append("- First unknown frames: %s." % picture["unknown_frames"])
    lines.extend(["", "## Audio", ""])
    for video in report["videos"]:
        lines.append("- `%s` frames %s %sx%s fps %s audio streams %s lag %s samples (%s ms) correlation %s" % (
            Path(video["path"]).name, video.get("frames"), video.get("width"), video.get("height"),
            video.get("fps"), video.get("audio_streams"), video.get("lag_samples"), video.get("lag_ms"), video.get("correlation"),
        ))
        for window in video.get("windows") or []:
            lines.append("  - t=%.1fs lag %d samples (%.3f frame, %s ms) correlation %s" % (
                window["start_seconds"], window["lag_samples"], window["lag_frames"],
                round(window["lag_samples"] / 44.1, 3), window["correlation"],
            ))
    lines.extend(["", "## Protected files", ""])
    for row in report["hashes"]:
        lines.append("- %s %s" % ("PASS" if row.get("ok") else "FAIL", row.get("path")))
    lines.extend(["", "## Notes", ""])
    for note in report["notes"]:
        lines.append("- %s" % note)
    Path(path).write_text("\n".join(lines) + "\n", encoding="utf-8")


def write_reproducibility(path, report):
    text = """# BS02-D-R1 reproducibility

The energetic pilot is a private copy of the BS02-D combined project. The mouth holds and the blink keys are not rewritten. Body, fin, gaze, and cheerful keys are replaced from `scripts/audio/energetic_choreography.py`. `clear_channels` and `rest_mouth` are refused. Protected project filenames cannot be saved.

1. Copy `output/BS02-D/BlueShark_CombinedPilot.aep` to `output/BS02-D-R1.staging/BlueShark_EnergeticPilot.aep`. Do not save the D project.
2. Build the performance JSON from the local cue table. The script does not embed the song's beat map.
3. Apply it with `scripts/after_effects/apply_energetic_dance.jsx` mode `apply`. The script checks all 750 mouth frames and the frozen blink, routing, and phase keys before it saves.
4. Render mode writes PNG frames. Encode with `scripts/qa/render_energetic_review.py`. The soundtrack is one master excerpt, absolute decoded seconds 5.000 inclusive to 30.000 exclusive.
5. Run `scripts/qa/qa_energetic_pilot.py`.

Two amplitude profiles, lively and high, share one timing plan. The full render uses the profile named below. That choice is a geometry recommendation, not user approval.

Profile: %s
Status: %s
Mouth mismatches: %s
""" % (report["profile"], report["status"], report["mouth_mismatches"])
    Path(path).write_text(text, encoding="utf-8")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--stage", default="output/BS02-D-R1.staging")
    parser.add_argument("--out", default="output/BS02-D-R1")
    parser.add_argument("--performance", required=True)
    parser.add_argument("--events", default="output/BS02-B1/mouth_events.json")
    parser.add_argument("--stills", default="output/BS02-B1/mouth_stills")
    parser.add_argument("--d-csv", default="output/BS02-D/frame_comparison.csv")
    parser.add_argument("--audio", required=True)
    parser.add_argument("--baseline-hashes", required=True)
    parser.add_argument("--profile", required=True)
    args = parser.parse_args()
    stage = Path(args.stage)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    performance = json.loads(Path(args.performance).read_text(encoding="utf-8"))
    events = json.loads(Path(args.events).read_text(encoding="utf-8"))
    expected = merge_pilot.frames_from_events(events["events"], FRAMES)
    rows = load_rows(stage / "control_samples.csv")
    d_rows = load_rows(args.d_csv)
    if len(rows) != FRAMES or len(d_rows) != FRAMES:
        raise SystemExit("sample length r1 %d d %d" % (len(rows), len(d_rows)))
    series = {name: column(rows, name) for name in rows[0] if name != "frame"}
    mouth = series["MOUTH_INDEX"]
    mismatches, mouth_worst = merge_pilot.compare_mouth(expected, mouth)
    blink_equal = True
    blink_worst = 0.0
    for name in ("BLINK_BOTH", "BLINK_LEFT", "BLINK_RIGHT"):
        delta = np.max(np.abs(series[name] - column(d_rows, "d_" + name)))
        blink_worst = max(blink_worst, float(delta))
        if delta > 1e-3:
            blink_equal = False
    blinks = merge_pilot.blink_peak_frames(series["BLINK_BOTH"])
    accents = accent_rows(performance, series)
    accent_miss = [row for row in accents if abs(row["curve_error"]) > 2]
    shark_miss = [row for row in accents if row["shark_error"] is not None and abs(row["shark_error"]) > 2]
    d_move = offsets(column(d_rows, "d_SHARK_X"), column(d_rows, "d_SHARK_Y"), column(d_rows, "d_SHARK_ROT"), column(d_rows, "d_SHARK_X")[0], column(d_rows, "d_SHARK_Y")[0])
    r_move = offsets(series["SHARK_X"], series["SHARK_Y"], series["SHARK_ROT"], series["SHARK_X"][0], series["SHARK_Y"][0])
    ratios = {
        "x_ptp": ratio(r_move["x_ptp"], d_move["x_ptp"]),
        "y_ptp": ratio(r_move["y_ptp"], d_move["y_ptp"]),
        "rot_ptp": ratio(r_move["rot_ptp"], d_move["rot_ptp"]),
        "x_rms": ratio(r_move["x_rms"], d_move["x_rms"]),
        "y_rms": ratio(r_move["y_rms"], d_move["y_rms"]),
        "rot_rms": ratio(r_move["rot_rms"], d_move["rot_rms"]),
    }
    raised = [name for name in ("x_ptp", "y_ptp", "rot_ptp") if ratios[name] and ratios[name] >= 1.25]
    rms_gain = (ratios["x_rms"] or 0) >= 1.25 or (ratios["y_rms"] or 0) >= 1.25
    material = len(raised) >= 2 and rms_gain
    material_reason = "ptp raised on %s; rms x %s y %s" % (raised, ratios["x_rms"], ratios["y_rms"])
    ranges = []
    range_ok = True
    for control, (low, high) in dance.CLAMPS.items():
        if control not in series:
            continue
        values = series[control]
        inside = bool(values.min() >= low - 1e-3 and values.max() <= high + 1e-3)
        # Slider samples can sit on the expression clamp. Authoring caps are the pass limit
        # for channels this pass writes. Intensity is exactly 100.
        ranges.append({"control": control, "min": round(float(values.min()), 3), "max": round(float(values.max()), 3), "inside": inside})
        if not inside:
            range_ok = False
    combined_ok = True
    combined_detail = []
    for side, bend_name, flex_name, cap in (
        ("L", "FIN_L_BEND", "FIN_L_FLEX", dance.COMBINED_BEND_FLEX["L"]),
        ("R", "FIN_R_BEND", "FIN_R_FLEX", dance.COMBINED_BEND_FLEX["R"]),
    ):
        total = np.abs(series[bend_name]) + np.abs(series[flex_name])
        side_peak = float(total.max())
        combined_detail.append("%s %.3f" % (side, side_peak))
        if side_peak > cap + 0.05:
            combined_ok = False
    framing_worst = 0.0
    for name, value in FRAMING.items():
        if name in series:
            framing_worst = max(framing_worst, float(np.max(np.abs(series[name] - value))))
    phase_worst = float(np.max(np.abs(series["DANCE_PHASE"])))
    intensity_min = float(series["DANCE_INTENSITY"].min())
    intensity_max = float(series["DANCE_INTENSITY"].max())
    use_mouth = float(np.max(np.abs(series["USE_MOUTH"])))
    picture = combined.inspect_pictures(stage / "frames", rows, expected, args.stills, [], stage / "mouth_crops")
    combined.write_classify_csv(out / "mouth_classify.csv", picture.pop("records"))
    margin = margin_report(stage / "frames")
    qa_dance.contact_sheet(stage / "frames", sheet_items(performance, expected), out / "contact_sheet.png")
    audio = vocal_pilot.decode_pcm(args.audio)[:, 0]
    videos = []
    for name in ("ENERGETIC_PILOT.mp4", "D_R1_COMPARISON.mp4"):
        path = out / name
        item = qa_dance.video_report(path, audio)
        counts = combined.stream_counts(path)
        item["video_streams"] = counts["video"]
        item["audio_streams"] = counts["audio"]
        item["lag_ms"] = round(item["lag_samples"] / 44.1, 3)
        videos.append(item)
    hashes = qa_dance.hash_report(args.baseline_hashes)
    checks = [
        check("B1 mouth matches on every frame", len(mismatches) == 0, "mismatches %d worst %.4f" % (len(mismatches), mouth_worst)),
        check("blink samples match D", blink_equal and blinks == list(BLINKS), "worst %.4f peaks %s" % (blink_worst, blinks)),
        check("mouth keys stay holds and USE_MOUTH stays off", use_mouth == 0.0, "use_mouth %s" % use_mouth),
        check("DANCE_PHASE stays 0 and intensity stays 100", phase_worst == 0.0 and intensity_min == 100.0 and intensity_max == 100.0, "phase %.4f intensity %.1f..%.1f" % (phase_worst, intensity_min, intensity_max)),
        check("framing matches D", framing_worst < 1e-3, "worst %.4f" % framing_worst),
        check("at least 12 accents land within 2 frames", len(accents) >= 12 and not accent_miss, "accents %d misses %s" % (len(accents), [row["frame"] for row in accent_miss])),
        check("body accents match the rendered shark extrema", not shark_miss, "misses %s" % [row["frame"] for row in shark_miss]),
        check("controls stay inside authoring caps", range_ok, "; ".join("%s %s..%s" % (item["control"], item["min"], item["max"]) for item in ranges if not item["inside"]) or "all inside"),
        check("fin bend plus flex stays under the cap", combined_ok, " ".join(combined_detail)),
        check("classifier covers 750 frames without a confident mismatch", picture["frames"] == 750 and picture["missing_count"] == 0 and picture["mismatches"] == 0, "matches %s unknowns %s mismatches %s" % (picture["matches"], picture["unknowns"], picture["mismatches"])),
        check("silhouette stays inside the frame", picture["clipping_count"] == 0 and picture["empty_frames"] == 0 and margin["min_margin"] >= 8, "clip %s empty %s margin %s" % (picture["clipping_count"], picture["empty_frames"], margin["min_margin"])),
        check("movement is materially larger than D", material, material_reason),
        check("both videos are 750 frames with one soundtrack inside one frame", all(item.get("frames") == 750 and item.get("width") == 1920 and item.get("height") == 1080 and item.get("audio_streams") == 1 and item.get("within_one_frame") for item in videos), "lags %s" % [item.get("lag_samples") for item in videos]),
        check("protected hashes unchanged", all(item.get("ok") for item in hashes), "files %d" % len(hashes)),
    ]
    status = "pass" if all(item["ok"] for item in checks) else "fail"
    notes = list(performance.get("notes") or [])
    notes.append("Gaze follows the lean and lifts on bounces. Cheerful eyes rise in vocal acoustic bands. Blink keys were not written.")
    notes.append("Profile %s is the geometry recommendation from the short previews. It is not user approval." % args.profile)
    report = {
        "status": status,
        "profile": args.profile,
        "checks": checks,
        "movement": {"d": d_move, "r1": r_move, "ratios": ratios, "material": material, "material_reason": material_reason},
        "accents": accents,
        "picture": picture,
        "margin": margin,
        "videos": videos,
        "hashes": hashes,
        "notes": notes,
        "mouth_mismatches": len(mismatches),
        "ranges": ranges,
    }
    write_frame_comparison(out / "frame_comparison.csv", expected, rows, d_rows)
    write_report(out / "QA_REPORT.md", report)
    write_reproducibility(out / "REPRODUCIBILITY.md", report)
    (out / "movement.json").write_text(json.dumps(report["movement"], indent=2) + "\n", encoding="utf-8")
    (out / "accent_check.json").write_text(json.dumps(accents, indent=2) + "\n", encoding="utf-8")
    print("status %s mouth %d accents %d margin %s" % (status, len(mismatches), len(accents), margin["min_margin"]))
    if status != "pass":
        for item in checks:
            if not item["ok"]:
                print("FAIL %s — %s" % (item["name"], item["detail"]))
        raise SystemExit(1)


if __name__ == "__main__":
    main()
