"""Technical QA for the BS02-B2 refined singing render.

Classifies every rendered frame against the seven mouth stills, checks the
frozen pose outside the mouth, and checks that the soundtrack is the master
excerpt. It does not listen and it does not grant artistic approval.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "audio"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import qa_preview
import qa_singing_pilot
import vocal_pilot


ROOT = Path(__file__).resolve().parents[2]
FRAME_SAMPLES = 44100 // 30


def sha256(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def load_table(path):
    with open(path, "r", encoding="utf-8") as handle:
        header = handle.readline().strip().split(",")
        rows = [dict(zip(header, line.strip().split(","))) for line in handle if line.strip()]
    rms = np.asarray([float(row["rms"]) for row in rows], dtype=np.float64)
    voiced = np.asarray([row["voiced"] in ("True", "true", "1") for row in rows])
    return rms, voiced


def per_frame(events):
    index = np.zeros(vocal_pilot.PILOT_FRAMES, dtype=np.int16)
    kind = np.asarray(["missing"] * vocal_pilot.PILOT_FRAMES, dtype=object)
    for event in events:
        start = int(event["start_frame"])
        end = int(event["end_frame_exclusive"])
        index[start:end] = int(event["mouth_index"])
        kind[start:end] = event["kind"]
    return index, kind


def short_nonrest(events):
    return sum(
        1 for event in events
        if event["kind"] != "rest" and int(event["end_frame_exclusive"]) - int(event["start_frame"]) <= 4
    )


def mouth_changes(events):
    last = None
    count = 0
    for event in events:
        index = int(event["mouth_index"])
        if last is not None and index != last:
            count += 1
        last = index
    return count


def check_hashes(before):
    errors = []
    current = {
        "library": sha256(ROOT / "output" / "BS01-B02" / "BlueShark_AnimationLibrary.aep"),
        "timing": sha256(ROOT / "output" / "BS02-A" / "song_timing.json"),
        "b1_project": sha256(ROOT / "output" / "BS02-B1" / "BlueShark_SingingPilot.aep"),
    }
    for name in ("library", "timing", "b1_project"):
        if current[name] != before[name]["sha256"]:
            errors.append("%s hash changed" % name)
    sources = []
    for row in before["sources"]:
        got = sha256(ROOT / row["path"])
        sources.append({"path": row["path"], "sha256": got, "match": got == row["sha256"] == row["current"]})
        if got != row["sha256"] or got != row["current"]:
            errors.append("source hash changed %s" % row["path"])
    return {"current": current, "sources_match": all(row["match"] for row in sources), "source_count": len(sources)}, errors


def onsets(spans, rms, kinds, high):
    """Energy onset is the first pair of frames at or above the phrase high threshold.

    A one-frame blip does not count. Anticipation is that onset minus the first
    visible vowel, and the target is 0 to 2 frames.
    """
    rows = []
    for span in spans:
        start = int(span["start_frame"])
        end = int(span["end_frame_exclusive"])
        energy_frame = start
        for frame in range(start, max(start, end - 1)):
            if rms[frame] >= high and rms[frame + 1] >= high:
                energy_frame = frame
                break
        visible = None
        for frame in range(max(0, start - 2), end):
            if kinds[frame] in ("hold", "attack"):
                visible = frame
                break
        rows.append({
            "phrase_start_frame": start,
            "phrase_end_frame_exclusive": end,
            "energy_onset_frame": energy_frame,
            "visible_onset_frame": visible,
            "anticipation_frames": None if visible is None else int(energy_frame - visible),
            "absolute_visible_seconds": None if visible is None else round(vocal_pilot.PILOT_START + visible / 30.0, 3),
            "absolute_energy_seconds": round(vocal_pilot.PILOT_START + energy_frame / 30.0, 3),
        })
    return rows


def cue_examples(path):
    with open(path, "r", encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    chosen = []
    for decision in ("kept", "changed", "split"):
        for row in rows:
            if row.get("decision") == decision:
                chosen.append({
                    "decision": decision,
                    "b1_id": row.get("b1_id"),
                    "b1_mouth_index": row.get("b1_mouth_index"),
                    "b2_mouth_index": row.get("b2_mouth_index"),
                    "justification": row.get("justification"),
                })
                break
    return chosen


def classify(frame_dir, stills, expected):
    references = [qa_singing_pilot.load_rgb(path) for path in stills]
    box = qa_singing_pilot.crop_box(references)
    x0, y0, x1, y1 = box
    ref_crops = [image[y0:y1, x0:x1] for image in references]
    base = references[0].astype(np.int16)
    mask = np.ones(base.shape[:2], dtype=bool)
    mask[y0:y1, x0:x1] = False
    mismatches = []
    outside = []
    rest_full = []
    max_distance = 0.0
    for frame in range(vocal_pilot.PILOT_FRAMES):
        path = Path(frame_dir) / ("frame_%04d.png" % frame)
        image = qa_singing_pilot.load_rgb(path)
        if image.shape[1] != 1920 or image.shape[0] != 1080:
            mismatches.append({"frame": frame, "error": "size %s" % (image.shape,)})
            continue
        crop = image[y0:y1, x0:x1]
        distances = [qa_singing_pilot.mean_abs(crop, ref) for ref in ref_crops]
        best = int(np.argmin(distances))
        want = int(expected[frame])
        distance = float(distances[want])
        max_distance = max(max_distance, distance)
        if best != want:
            mismatches.append({
                "frame": frame,
                "expected": want,
                "best": best,
                "distance": round(distance, 3),
                "distances": [round(value, 3) for value in distances],
            })
        delta = np.abs(image.astype(np.int16) - base).sum(axis=2)
        outside.append(float(delta[mask].mean()))
        if want == 0:
            rest_full.append(float(np.abs(image.astype(np.int16) - base).mean()))
        if frame % 150 == 0:
            print("classified", frame, flush=True)
    outside_values = np.asarray(outside, dtype=np.float64)
    rest_values = np.asarray(rest_full, dtype=np.float64)
    return {
        "crop": list(box),
        "matches": vocal_pilot.PILOT_FRAMES - len(mismatches),
        "count": vocal_pilot.PILOT_FRAMES,
        "mismatches": mismatches[:25],
        "mismatch_count": len(mismatches),
        "max_expected_distance": round(max_distance, 4),
        "outside_worst": None if outside_values.size == 0 else round(float(outside_values.max()), 4),
        "outside_median": None if outside_values.size == 0 else round(float(np.median(outside_values)), 4),
        "outside_worst_frame": None if outside_values.size == 0 else int(np.argmax(outside_values)),
        "rest_full_worst": None if rest_values.size == 0 else round(float(rest_values.max()), 4),
        "rest_full_count": int(rest_values.size),
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--stage", required=True)
    parser.add_argument("--stills", required=True)
    parser.add_argument("--b1-events", required=True)
    parser.add_argument("--out", required=True)
    args = parser.parse_args()
    qa_preview.self_check_lag()
    stage = Path(args.stage)
    document = json.loads((stage / "mouth_events.json").read_text())
    events = document["events"]
    b1_events = json.loads(Path(args.b1_events).read_text())["events"]
    render = json.loads((stage / "render_result.json").read_text())
    before = json.loads((stage / "hashes_before.json").read_text())
    meta = json.loads((stage / "analysis_meta.json").read_text())
    rms, voiced = load_table(stage / "frame_features.csv")
    errors = list(vocal_pilot.coverage_errors(events, vocal_pilot.PILOT_FRAMES))
    hashes, hash_errors = check_hashes(before)
    errors.extend(hash_errors)
    if render.get("footage", {}).get("missing", 1) != 0:
        errors.append("missing footage")
    placement = render.get("placement") or {}
    framing = json.loads((ROOT / "library" / "framing.json").read_text())
    if abs(float(placement.get("sx", 0)) - framing["front_scale"]) > 0.05 or abs(float(placement.get("x", 0)) - framing["front_position"][0]) > 0.05 or abs(float(placement.get("y", 0)) - framing["front_position"][1]) > 0.05:
        errors.append("framing moved")
    if render.get("comp") != "SINGING_REFINED" or int(render.get("frames") or 0) != 750:
        errors.append("render result comp")
    if render.get("expression_enabled"):
        errors.append("mouth expression enabled")
    dumped = render.get("keys") or []
    got_keys = [[int(round(row["frame"])), int(round(row["value"]))] for row in dumped]
    if got_keys != document["keys"]:
        errors.append("rendered keys differ from the timing file")
    if any(not row.get("hold") for row in dumped):
        errors.append("a mouth key is not hold")
    for row in render.get("untouched_keys") or []:
        if int(row.get("keys") or 0) != 0:
            errors.append("animated control %s" % row.get("control"))
    b2_index, b2_kind = per_frame(events)
    b1_index, _b1_kind = per_frame(b1_events)
    if int((b2_index == 4).sum()) != 0:
        errors.append("downturn frames present")
    rests = [event for event in events if event["kind"] == "rest" and event["end_frame_exclusive"] - event["start_frame"] >= 60]
    if len(rests) != 3:
        errors.append("expected three long rests, found %d" % len(rests))
    if len(rests) == 3 and not (rests[0]["start_frame"] < 250 <= rests[1]["start_frame"] < 500 <= rests[2]["start_frame"]):
        errors.append("long rests are not in the early, middle, and late thirds")
    stills = [str(Path(args.stills) / ("mouth_%d.png" % index)) for index in range(7)]
    mouths = classify(stage / "frames", stills, b2_index)
    if mouths["mismatch_count"]:
        errors.append("mouth mismatches %d" % mouths["mismatch_count"])
    if mouths["outside_worst"] is None or mouths["outside_worst"] >= 1.0:
        errors.append("pose outside the mouth moved")
    if mouths["rest_full_worst"] is None or mouths["rest_full_worst"] >= 1.0:
        errors.append("rest frame differs from the neutral still")
    audio = vocal_pilot.decode_pcm(stage / "audio" / "master_excerpt.wav")
    clean = qa_singing_pilot.video_report(stage / "SINGING_REFINED.mp4", audio)
    comparison = qa_singing_pilot.video_report(stage / "B1_B2_COMPARISON.mp4", audio)
    for label, item in (("clean", clean), ("comparison", comparison)):
        if item["width"] != 1920 or item["height"] != 1080 or item["frames"] != 750 or item["fps"] not in ("30/1", "30"):
            errors.append("%s picture" % label)
        if not item["within_one_frame"]:
            errors.append("%s sync" % label)
    phrase = np.zeros(vocal_pilot.PILOT_FRAMES, dtype=bool)
    for span in document["detector"]["phrase_spans"]:
        phrase[int(span["start_frame"]):int(span["end_frame_exclusive"])] = True
    high = float(document["detector"]["thresholds"]["high"])
    openings = onsets(document["detector"]["phrase_spans"], rms, b2_kind, high)
    for opening in openings:
        if opening["anticipation_frames"] is None or not 0 <= opening["anticipation_frames"] <= 2:
            errors.append("anticipation outside 0-2 frames")
    report = {
        "technical_pass": not errors,
        "artistic_approval": False,
        "status": document["status"],
        "confirmed_phonetic_cues": 0,
        "text": None,
        "phoneme": None,
        "errors": errors,
        "hashes": hashes,
        "footage": render.get("footage"),
        "placement": placement,
        "events": {
            "rows": len(events),
            "mouth_changes": document["mouth_changes"],
            "b1_rows": len(b1_events),
            "b1_mouth_changes": mouth_changes(b1_events),
            "one_frame": sum(1 for event in events if event["end_frame_exclusive"] - event["start_frame"] == 1),
            "short_nonrest": short_nonrest(events),
            "b1_short_nonrest": short_nonrest(b1_events),
            "index_frames": document["detector"]["index_frames"],
            "cue_decisions": document["cue_decisions"],
            "anticipation_frames": document["detector"]["anticipation_frames"],
            "long_rests": [
                {
                    "start_frame": event["start_frame"],
                    "end_frame_exclusive": event["end_frame_exclusive"],
                    "absolute_start_seconds": event["absolute_start_seconds"],
                    "absolute_end_seconds": event["absolute_end_seconds"],
                }
                for event in rests
            ],
        },
        "mouths": mouths,
        "audio": {"clean": clean, "comparison": comparison},
        "comparison": {
            "frames_index_differ": int((b1_index != b2_index).sum()),
            "b1_voiced_frames": int(voiced.sum()),
            "phrase_frames": int(phrase.sum()),
            "detector_frames_disagree": int((phrase != voiced).sum()),
            "b2_rest_on_b1_voiced": int(((b2_kind == "rest") & voiced).sum()),
            "b2_vowel_on_b1_unvoiced": int((np.isin(b2_kind, ["hold", "attack"]) & ~voiced).sum()),
            "detector_note": document["detector"]["detector_note"],
            "onsets": openings,
            "cue_examples": cue_examples(stage / "cue_changes.csv"),
            "voice_vs_master_lag_ms": meta.get("voice_vs_master_lag_ms"),
            "alignment_median_lag_ms": (meta.get("alignment") or {}).get("median_lag_ms"),
        },
    }
    destination = Path(args.out)
    destination.write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps({
        "technical_pass": report["technical_pass"],
        "errors": errors,
        "matches": mouths["matches"],
        "outside_worst": mouths["outside_worst"],
        "rest_full_worst": mouths["rest_full_worst"],
        "clean_lag_ms": clean["lag_ms"],
        "comparison_lag_ms": comparison["lag_ms"],
        "frames_index_differ": report["comparison"]["frames_index_differ"],
    }, indent=2))
    if errors:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
