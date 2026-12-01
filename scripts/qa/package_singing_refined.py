"""Write the BS02-B2 reports, contact sheets, checksums, and review zip.

The zip stays on the Desktop. It does not contain the project, the master,
or the stems.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import zipfile
from pathlib import Path

from PIL import Image, ImageDraw


def sha256(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def transition_sheet(frame_dir, events, destination, box):
    picks = []
    for event in events:
        length = int(event["end_frame_exclusive"]) - int(event["start_frame"])
        if event["kind"] == "hold" and length >= 20:
            picks.append(event)
        elif event["kind"] in ("closure", "articulation") and len([item for item in picks if item["kind"] == event["kind"]]) < 2:
            picks.append(event)
    rests = [event for event in events if event["kind"] == "rest" and event["end_frame_exclusive"] - event["start_frame"] > 60]
    if len(rests) >= 2:
        picks.append(rests[1])
    picks = picks[:10]
    x0, y0, x1, y1 = box
    crops = []
    for event in picks:
        frame = int(event["start_frame"]) + max(0, (int(event["end_frame_exclusive"]) - int(event["start_frame"])) // 5)
        image = Image.open(Path(frame_dir) / ("frame_%04d.png" % frame)).convert("RGB")
        crops.append((image.crop((x0, y0, x1, y1)), int(event["mouth_index"]), event["kind"], frame))
    width = max(crop.size[0] for crop, _index, _kind, _frame in crops)
    height = max(crop.size[1] for crop, _index, _kind, _frame in crops)
    sheet = Image.new("RGB", (width * len(crops), height + 28), (233, 233, 230))
    draw = ImageDraw.Draw(sheet)
    for position, (crop, index, kind, frame) in enumerate(crops):
        sheet.paste(crop, (position * width, 28))
        draw.text((position * width + 4, 4), "%d %s f%d" % (index, kind, frame), fill=(20, 24, 28))
    destination = Path(destination)
    sheet.save(destination)
    return destination


def write_reports(out, qa, meta):
    clean = qa["audio"]["clean"]
    comparison = qa["audio"]["comparison"]
    events = qa["events"]
    mouths = qa["mouths"]
    versus = qa["comparison"]
    examples = "\n".join(
        "- %s %s: B1 index %s, B2 index %s. %s" % (
            item["decision"], item["b1_id"], item["b1_mouth_index"], item["b2_mouth_index"], item["justification"],
        )
        for item in versus["cue_examples"]
    )
    onset_lines = "\n".join(
        "- Phrase starting at frame %d: sustained energy at frame %d (%s s), visible vowel at frame %d (%s s), anticipation %s frames." % (
            item["phrase_start_frame"],
            item["energy_onset_frame"],
            item["absolute_energy_seconds"],
            item["visible_onset_frame"],
            item["absolute_visible_seconds"],
            item["anticipation_frames"],
        )
        for item in versus["onsets"]
    )
    rests = "\n".join(
        "- %s–%s s, frames %d–%d." % (
            item["absolute_start_seconds"], item["absolute_end_seconds"], item["start_frame"], item["end_frame_exclusive"],
        )
        for item in events["long_rests"]
    )
    tests = qa.get("tests") or {}
    test_lines = "\n".join(
        "- %s: passed %s, failed %s, exit %s." % (item["name"], item["passed"], item["failed"], item["exit"])
        for item in tests.get("suites") or []
    ) or "- Test counts were not attached to this QA file."
    gate = "pass" if qa["technical_pass"] else "fail"
    qa_text = """# BS02-B2 singing refinement QA

Status: phrase-aware acoustic candidate. Confirmed phonetic cues: 0. `text` and `phoneme` are null. This is not phoneme-aligned lip-sync.

Technical gate: {gate}. Human artistic approval: not granted. The side-by-side is the review.

## Source checks

- Master SHA-256 `{master_sha}` matches the required file. Decoded samples {samples} ({decoded} s). The file was left where it was found.
- Voices SHA-256 `{voices_sha}` matches. Decoded length matches the master.
- Stem alignment median lag {lag_ms} ms. Voice excerpt versus master excerpt {voice_lag} ms. Mouth times were not shifted to chase that offset.
- Illustrator sources checked: {source_count}, all match the recorded hashes: {sources_match}.
- Library AEP `{library}` unchanged. Timing map `{timing}` unchanged. B1 project `{b1}` unchanged.
- B2 footage items {footage_total}, missing {footage_missing}. Character placement scale {scale}, position {pos_x}, {pos_y}.

## Timing

B2 events: {rows}. Mouth-index changes: {changes}. B1 events: {b1_rows}. B1 mouth-index changes: {b1_changes}. One-frame holds: {one_frame}. Non-rest rows of 2–4 frames: B2 {short}, B1 {b1_short}.

Cue decisions against B1: kept {kept}, changed {changed}, split {split}, of {baseline} B1 cues.

Index frame counts: {index_frames}. Downturn index 4 is unused. Wide index 1 was not forced in for variety.

Long instrumental rests:

{rests}

{examples}

Onset check: a phrase onset is the first two consecutive frames at or above the phrase high threshold. A one-frame blip is not the note.

{onset_lines}

The phrase mask and the B1 voiced flag share the vocal-band envelope and use different thresholds. They disagree on {disagree} frames. B1 voiced frames: {b1_voiced}. Phrase-mask frames: {phrase_frames}. B2 rest on a B1-voiced frame: {rest_voiced}. B2 vowel on a B1-unvoiced frame: {vowel_unvoiced}. Those counts are detector disagreement, not confirmed vocal truth.

Frames where the B1 and B2 mouth indices differ: {differ} of 750.

Anticipation samples applied inside the refiner: {anticipation}. The absolute audio was not moved.

## Picture and sound

| File | Frames | Size | Lag vs master excerpt | Correlation |
| --- | --- | --- | --- | --- |
| SINGING_REFINED.mp4 | {clean_frames} | {clean_w}x{clean_h} @ {clean_fps} | {clean_lag} ms ({clean_samples} samples) | {clean_corr} |
| B1_B2_COMPARISON.mp4 | {comparison_frames} | {comparison_w}x{comparison_h} @ {comparison_fps} | {comparison_lag} ms ({comparison_samples} samples) | {comparison_corr} |

Displayed mouths classified on the lossless frames: {matches} of {count}. Mismatches: {mismatch_count}. Maximum distance to the expected still: {max_distance}. Crop: {crop}.

Pose outside that crop versus the neutral still: worst mean absolute difference {outside_worst} at frame {outside_frame}, median {outside_median}. Rest frames versus the whole neutral still: worst {rest_worst} across {rest_count} frames.

The comparison is one 1920x1080 picture with both performances at half scale and one master-excerpt soundtrack. It is not two soundtracks laid end to end.

## Tests

{test_lines}

## What this candidate does

The mouth follows the louder sustained part of a note, keeps short syllables, and keeps the long instrumental gaps. It opens up to two frames before a sharp rise. It does not claim that a shape is a particular phoneme. Wide and downturn shapes stay unused when the spectrum does not call for them.
""".format(
        gate=gate,
        master_sha=meta["master"]["sha256"],
        samples=meta["master"]["samples"],
        decoded=meta["master"]["decoded_seconds"],
        voices_sha=meta["voices"]["sha256"],
        lag_ms=(meta.get("alignment") or {}).get("median_lag_ms"),
        voice_lag=meta.get("voice_vs_master_lag_ms"),
        source_count=qa["hashes"]["source_count"],
        sources_match=qa["hashes"]["sources_match"],
        library=qa["hashes"]["current"]["library"],
        timing=qa["hashes"]["current"]["timing"],
        b1=qa["hashes"]["current"]["b1_project"],
        footage_total=(qa.get("footage") or {}).get("total"),
        footage_missing=(qa.get("footage") or {}).get("missing"),
        scale=qa["placement"].get("sx"),
        pos_x=qa["placement"].get("x"),
        pos_y=qa["placement"].get("y"),
        rows=events["rows"],
        changes=events["mouth_changes"],
        b1_rows=events["b1_rows"],
        b1_changes=events["b1_mouth_changes"],
        one_frame=events["one_frame"],
        short=events["short_nonrest"],
        b1_short=events["b1_short_nonrest"],
        kept=events["cue_decisions"]["kept"],
        changed=events["cue_decisions"]["changed"],
        split=events["cue_decisions"]["split"],
        baseline=events["cue_decisions"]["baseline_cues"],
        index_frames=events["index_frames"],
        rests=rests,
        examples=examples,
        onset_lines=onset_lines,
        disagree=versus["detector_frames_disagree"],
        b1_voiced=versus["b1_voiced_frames"],
        phrase_frames=versus["phrase_frames"],
        rest_voiced=versus["b2_rest_on_b1_voiced"],
        vowel_unvoiced=versus["b2_vowel_on_b1_unvoiced"],
        differ=versus["frames_index_differ"],
        anticipation=events["anticipation_frames"],
        clean_frames=clean["frames"],
        clean_w=clean["width"],
        clean_h=clean["height"],
        clean_fps=clean["fps"],
        clean_lag=clean["lag_ms"],
        clean_samples=clean["lag_samples"],
        clean_corr=clean["correlation"],
        comparison_frames=comparison["frames"],
        comparison_w=comparison["width"],
        comparison_h=comparison["height"],
        comparison_fps=comparison["fps"],
        comparison_lag=comparison["lag_ms"],
        comparison_samples=comparison["lag_samples"],
        comparison_corr=comparison["correlation"],
        matches=mouths["matches"],
        count=mouths["count"],
        mismatch_count=mouths["mismatch_count"],
        max_distance=mouths["max_expected_distance"],
        crop=mouths["crop"],
        outside_worst=mouths["outside_worst"],
        outside_frame=mouths["outside_worst_frame"],
        outside_median=mouths["outside_median"],
        rest_worst=mouths["rest_full_worst"],
        rest_count=mouths["rest_full_count"],
        test_lines=test_lines,
    )
    repro = """# BS02-B2 reproducibility

Local only. Do not upload the master, the stems, or any lyric text.

The phrase refiner reads the voice stem and writes mouth events. The picture uses the master excerpt. Pass the private master and, if needed, the voices file. The script checks the SHA-256 values stored in `scripts/audio/vocal_pilot.py`.

```sh
python3 scripts/audio/test_vocal_pilot.py
python3 scripts/audio/test_timing.py
python3 scripts/audio/test_refine.py
python3 scripts/qa/validate_action_library.py
python3 scripts/audio/test_refine_phrasing.py
python3 scripts/audio/refine_phrasing.py --master "{master}" --mapping output/BS02-B1/mouth_shape_mapping.json --baseline output/BS02-B1/mouth_events.json --out output/BS02-B2.staging
python3 scripts/qa/prepare_singing_refined.py
scripts/after_effects/run_ae.sh scripts/after_effects/build_singing_refined.jsx 2400
python3 scripts/qa/render_singing_comparison.py --b1-video output/BS02-B1/SINGING_PILOT.mp4 --b1-events output/BS02-B1/mouth_events.json --b2-frames output/BS02-B2.staging/frames --b2-events output/BS02-B2.staging/mouth_events.json --features output/BS02-B2.staging/frame_features.csv --audio output/BS02-B2/audio/master_excerpt.wav --stills output/BS02-B1/mouth_stills --clean output/BS02-B2.staging/SINGING_REFINED.mp4 --comparison output/BS02-B2.staging/B1_B2_COMPARISON.mp4 --sheet output/BS02-B2.staging/before_after_contact_sheet.png
python3 scripts/qa/qa_singing_refined.py --stage output/BS02-B2.staging --stills output/BS02-B1/mouth_stills --b1-events output/BS02-B1/mouth_events.json --out output/BS02-B2.staging/preview_qa.json
python3 scripts/qa/package_singing_refined.py --out output/BS02-B2.staging --zip "$HOME/Desktop/babyshark-bs02-b2-review.zip"
```

`prepare_singing_refined.py` copies `output/BS02-B1/BlueShark_SingingPilot.aep` to `output/BS02-B2.staging/BlueShark_SingingRefined.aep` and refuses to let the JSX save the library or the B1 project. The JSX replaces `MOUTH_INDEX` hold keys only. Body, fin, gaze, and blink key counts are checked before the save.

The pilot is absolute decoded time [5, 30) seconds, 750 frames at 30 fps. Frame boundaries use half-up rounding from `scripts/audio/contract.py`. Edited rows in `mouth_events.csv` are read by `vocal_pilot.events_from_csv`. `hold_keys` turns them into hold keys. There is no separate expressive blink or body pass in this package.
""".format(master=meta["master"]["path"])
    (out / "QA_REPORT.md").write_text(qa_text)
    (out / "REPRODUCIBILITY.md").write_text(repro)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", required=True)
    parser.add_argument("--zip", required=True)
    args = parser.parse_args()
    out = Path(args.out)
    qa = json.loads((out / "preview_qa.json").read_text())
    if not qa["technical_pass"]:
        raise SystemExit("refusing to package a failed technical gate")
    meta = json.loads((out / "analysis_meta.json").read_text())
    tests_path = out / "test_results.json"
    if tests_path.is_file():
        qa["tests"] = json.loads(tests_path.read_text())
    events = json.loads((out / "mouth_events.json").read_text())["events"]
    transition_sheet(out / "frames", events, out / "transition_contact_sheet.png", qa["mouths"]["crop"])
    write_reports(out, qa, meta)
    names = [
        "SINGING_REFINED.mp4",
        "B1_B2_COMPARISON.mp4",
        "mouth_events.csv",
        "mouth_events.json",
        "cue_changes.csv",
        "vocal_activity.csv",
        "frame_features.csv",
        "transition_contact_sheet.png",
        "before_after_contact_sheet.png",
        "QA_REPORT.md",
        "REPRODUCIBILITY.md",
    ]
    lines = []
    manifest = []
    for name in names:
        path = out / name
        if not path.is_file():
            raise SystemExit("missing " + name)
        lines.append("%s  %s" % (sha256(path), name))
        manifest.append("%s  %d" % (name, path.stat().st_size))
    (out / "SHA256SUMS.txt").write_text("\n".join(lines) + "\n")
    manifest.append("SHA256SUMS.txt  %d" % (out / "SHA256SUMS.txt").stat().st_size)
    (out / "MANIFEST.txt").write_text("\n".join(manifest) + "\n")
    zip_path = Path(args.zip)
    if zip_path.exists():
        zip_path.unlink()
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for name in names + ["SHA256SUMS.txt", "MANIFEST.txt"]:
            archive.write(out / name, name)
    print("zip", zip_path, "bytes", zip_path.stat().st_size, "files", len(names) + 2)


if __name__ == "__main__":
    main()
