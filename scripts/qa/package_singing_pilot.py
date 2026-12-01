"""Write the BS02-B1 reports, transition sheets, checksums, and review zip.

The zip stays on the Desktop. It does not contain the project, stems, or master.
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
    seen = set()
    for event in events:
        if event["kind"] == "rest":
            continue
        frame = int(event["start_frame"])
        if frame in seen:
            continue
        seen.add(frame)
        picks.append((frame, int(event["mouth_index"]), event["viseme_class"]))
        if len(picks) == 12:
            break
    if not picks:
        return None
    x0, y0, x1, y1 = box
    crops = []
    for frame, index, label in picks:
        image = Image.open(Path(frame_dir) / ("frame_%04d.png" % frame)).convert("RGB")
        crops.append((image.crop((x0, y0, x1, y1)), index, label, frame))
    width = max(crop.size[0] for crop, _index, _label, _frame in crops)
    height = max(crop.size[1] for crop, _index, _label, _frame in crops)
    sheet = Image.new("RGB", (width * len(crops), height + 28), (233, 233, 230))
    draw = ImageDraw.Draw(sheet)
    for position, (crop, index, label, frame) in enumerate(crops):
        sheet.paste(crop, (position * width, 28))
        draw.text((position * width + 4, 4), "%d %s f%d" % (index, label, frame), fill=(20, 24, 28))
    destination = Path(destination)
    sheet.save(destination)
    return destination


def write_reports(out, qa, meta, events_doc):
    clean = qa["clean"]
    review = qa["review"]
    alignment = meta["alignment"]
    changes = events_doc["mouth_changes"]
    rests = [event for event in events_doc["events"] if event["kind"] == "rest"]
    qa_text = """# BS02-B1 singing pilot QA

Status: acoustic candidate. This is not phoneme-aligned lip-sync and it is not an artistic approval.

## Source checks

- Master SHA-256 `{master_sha}` matches the required file. Decoded samples {samples} ({decoded} s). Container duration reported by ffprobe is {container} s.
- Voices SHA-256 `{voices_sha}` matches. Decoded length matches the master.
- Stem sum versus master, five windows: median lag {lag_ms} ms ({lag_samples} samples).
- Voice stem versus master on the pilot excerpt: {voice_lag} ms. Mouth times were not shifted.
- The 11 original Illustrator files and `BlueShark_AnimationLibrary.aep` were hashed before the pilot and checked again after it. `output/BS02-A/song_timing.json` was not rewritten.

## Mouths

The seven indices were rendered at the same scale and position. Classes come from that contact sheet. Index 4 is a downturn with teeth and is unused, because the acoustic pilot has no evidence for a frown. There is no separate bilabial closure, labiodental, or tight rounded purse. Closed singing uses the neutral curve, index 0.

Mouth index changes: {changes}. Confirmed phonetic cues: 0. Every cue is an acoustic candidate. `text` and `phoneme` are null.

## Picture and sound

| File | Frames | Size | Lag vs master excerpt | Correlation |
| --- | --- | --- | --- | --- |
| SINGING_PILOT.mp4 | {clean_frames} | {clean_w}x{clean_h} @ {clean_fps} | {clean_lag} ms ({clean_samples} samples) | {clean_corr} |
| SINGING_PILOT_REVIEW.mp4 | {review_frames} | {review_w}x{review_h} @ {review_fps} | {review_lag} ms ({review_samples} samples) | {review_corr} |

The two soundtracks differ by {between} samples. Displayed-mouth samples: {matches} of {count} matched the contact still for the keyed index. Rest-pose worst whole-frame difference versus the neutral still: {rest_worst}.

One-frame mouth holds: {one_frame}. Technical gate: {gate}.
""".format(
        master_sha=meta["master"]["sha256"],
        samples=meta["master"]["samples"],
        decoded=meta["master"]["decoded_seconds"],
        container=meta["master"]["container_seconds"],
        voices_sha=meta["voices"]["sha256"],
        lag_ms=alignment["median_lag_ms"],
        lag_samples=alignment["median_lag_samples"],
        voice_lag=meta["voice_vs_master_lag_ms"],
        changes=changes,
        clean_frames=clean["frames"],
        clean_w=clean["width"],
        clean_h=clean["height"],
        clean_fps=clean["fps"],
        clean_lag=clean["lag_ms"],
        clean_samples=clean["lag_samples"],
        clean_corr=clean["correlation"],
        review_frames=review["frames"],
        review_w=review["width"],
        review_h=review["height"],
        review_fps=review["fps"],
        review_lag=review["lag_ms"],
        review_samples=review["lag_samples"],
        review_corr=review["correlation"],
        between=qa["between_renders_lag_samples"],
        matches=qa["mouths"]["matches"],
        count=qa["mouths"]["count"],
        rest_worst=qa["rests"]["worst"],
        one_frame=sum(1 for event in events_doc["events"] if event["end_frame_exclusive"] - event["start_frame"] == 1),
        gate="pass" if qa["technical_pass"] else "fail",
    )
    repro = """# BS02-B1 reproducibility

Local only. Do not upload the master, the stems, or the lyrics.

```sh
python3 scripts/audio/test_vocal_pilot.py
python3 scripts/audio/test_timing.py
python3 scripts/audio/test_refine.py
python3 scripts/qa/validate_action_library.py
```

Copy `output/BS01-B02/BlueShark_AnimationLibrary.aep` to a new file. Do not save over the library.

```sh
# pilot_request.json mode "contact" points at the copy.
scripts/after_effects/run_ae.sh scripts/after_effects/build_singing_pilot.jsx 1800
python3 scripts/audio/vocal_pilot.py mapping --stills output/BS02-B1.staging/mouth_stills --out output/BS02-B1.staging
python3 scripts/audio/vocal_pilot.py analyze --mapping output/BS02-B1.staging/mouth_shape_mapping.json --out output/BS02-B1.staging
```

Set the request mode to `render` with `mouth_keys` from `mouth_events.json` and `audio_wav` set to the generated master excerpt. Run the same JSX. Then:

```sh
python3 scripts/qa/render_singing_review.py --frames output/BS02-B1.staging/frames --events output/BS02-B1.staging/mouth_events.json --features output/BS02-B1.staging/frame_features.csv --audio output/BS02-B1.staging/audio/master_excerpt.wav --clean output/BS02-B1.staging/SINGING_PILOT.mp4 --review output/BS02-B1.staging/SINGING_PILOT_REVIEW.mp4
python3 scripts/qa/qa_singing_pilot.py --pilot output/BS02-B1.staging/SINGING_PILOT.mp4 --review output/BS02-B1.staging/SINGING_PILOT_REVIEW.mp4 --audio output/BS02-B1.staging/audio/master_excerpt.wav --frames output/BS02-B1.staging/frames --stills output/BS02-B1.staging/mouth_stills --events output/BS02-B1.staging/mouth_events.json --out output/BS02-B1.staging/preview_qa.json
```

Edited rows in `mouth_events.csv` are read by `events_from_csv`. `hold_keys` turns them into hold keys. The rig is unchanged.

The pilot is absolute decoded time [5, 30) seconds, 750 frames at 30 fps. Frame boundaries use half-up rounding from `scripts/audio/contract.py`. The soundtrack is the master excerpt, not the voice stem.
"""
    (out / "QA_REPORT.md").write_text(qa_text)
    (out / "REPRODUCIBILITY.md").write_text(repro)
    _ = rests


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", required=True)
    parser.add_argument("--zip", required=True)
    args = parser.parse_args()
    out = Path(args.out)
    qa = json.loads((out / "preview_qa.json").read_text())
    meta = json.loads((out / "analysis_meta.json").read_text())
    events_doc = json.loads((out / "mouth_events.json").read_text())
    box = qa["mouths"]["crop"]
    transition_sheet(out / "frames", events_doc["events"], out / "transition_contact_sheet.png", box)
    write_reports(out, qa, meta, events_doc)
    names = [
        "SINGING_PILOT.mp4",
        "SINGING_PILOT_REVIEW.mp4",
        "mouth_events.csv",
        "mouth_events.json",
        "mouth_shape_mapping.json",
        "vocal_activity.csv",
        "frame_features.csv",
        "mouth_contact_sheet.png",
        "mouth_contact_closeup.png",
        "transition_contact_sheet.png",
        "QA_REPORT.md",
        "REPRODUCIBILITY.md",
    ]
    lines = []
    for name in names:
        path = out / name
        if not path.is_file():
            raise SystemExit("missing " + name)
        lines.append("%s  %s" % (sha256(path), name))
    (out / "SHA256SUMS.txt").write_text("\n".join(lines) + "\n")
    zip_path = Path(args.zip)
    if zip_path.exists():
        zip_path.unlink()
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for name in names + ["SHA256SUMS.txt"]:
            archive.write(out / name, name)
    print("zip", zip_path, "files", len(names) + 1)


if __name__ == "__main__":
    main()
