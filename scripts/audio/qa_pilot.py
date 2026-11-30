"""Validate a BS02-A-R1 pilot review and write the private reports.

The probe measures audio lag and the marker pixels. It does not listen.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "qa"))
import analyze
import contract
import qa_preview
import refine_structure
import render_pilot
import review_animation_library


ROOT = Path(__file__).resolve().parents[2]
FRAME_MS = 1000.0 / 30.0


def sha256(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def preservation_errors():
    errors = []
    listing = ROOT / "output" / "source_sha256.txt"
    if not listing.is_file():
        errors.append("source_sha256.txt missing")
    else:
        for line in listing.read_text().splitlines():
            if not line.strip():
                continue
            digest, relative = line.split(None, 1)
            path = ROOT / relative
            if not path.is_file() or sha256(path) != digest:
                errors.append("artwork hash changed: %s" % relative)
    for relative, digest in review_animation_library.BASELINE_AEP.items():
        path = ROOT / relative
        if not path.is_file() or sha256(path) != digest:
            errors.append("AEP hash changed: %s" % relative)
    manifest = ROOT / "output" / "BS02-A" / "SHA256SUMS.txt"
    base = ROOT / "output" / "BS02-A"
    if not manifest.is_file():
        errors.append("BS02-A manifest missing")
    else:
        for line in manifest.read_text().splitlines():
            if not line.strip():
                continue
            digest, name = line.split(None, 1)
            path = base / name
            if not path.is_file() or sha256(path) != digest:
                errors.append("BS02-A output changed: %s" % name)
    library = ROOT / "output" / "BS01-B02" / "BlueShark_AnimationLibrary.aep"
    if library.is_file():
        current = sha256(library)
        if not current.startswith("ec36161584559c3a"):
            errors.append("animation library AEP prefix changed")
    else:
        errors.append("animation library AEP missing")
    return errors


def mean_rgb(image, box):
    x0, y0, x1, y1 = box
    crop = np.asarray(image)[y0 + 4:y1 - 4, x0 + 4:x1 - 4]
    return [round(float(value), 1) for value in crop.reshape(-1, crop.shape[-1])[:, :3].mean(axis=0)]


def near(actual, expected, tolerance=12):
    return all(abs(a - b) <= tolerance for a, b in zip(actual, expected))


def measure_preview(document, song, video):
    qa_preview.self_check_lag()
    info = qa_preview.probe(video)
    video_stream = qa_preview.stream(info, "video")
    audio_stream = qa_preview.stream(info, "audio")
    source = analyze.decode_pcm(song)
    rendered = analyze.decode_pcm(video)
    sample_rate = int(document["source"]["sample_rate"])
    excerpt = document["excerpt"]
    start = int(excerpt["excerpt_origin_sample"])
    expected = int(excerpt["excerpt_frame_count"]) * int(excerpt["samples_per_frame"])
    reference = source[start:start + expected, 0]
    candidate = rendered[:, 0]
    max_lag = int(0.20 * sample_rate)
    windows = []
    length = min(len(reference), len(candidate))
    for offset in (0.4, max(0.4, length / sample_rate * 0.45), max(0.4, length / sample_rate * 0.75)):
        a0 = int(offset * sample_rate)
        a1 = min(length - max_lag - 1, a0 + 4 * sample_rate)
        if a1 - a0 < sample_rate:
            continue
        lag = qa_preview.lag_samples(reference[a0:a1], candidate[a0:a1], max_lag)
        score = qa_preview.correlation_at_lag(reference[a0:a1], candidate[a0:a1], lag)
        windows.append({
            "local_start_seconds": round(offset, 3),
            "lag_samples": int(lag),
            "lag_ms": round(lag / float(sample_rate) * 1000.0, 3),
            "correlation": None if score is None else round(score, 4),
        })
    lags = [item["lag_ms"] for item in windows]
    median_lag = float(np.median(lags)) if lags else None
    frame_count = int(video_stream.get("nb_frames") or 0)
    return {
        "width": int(video_stream.get("width") or 0),
        "height": int(video_stream.get("height") or 0),
        "fps": video_stream.get("r_frame_rate"),
        "video_frames": frame_count,
        "expected_frames": int(excerpt["excerpt_frame_count"]),
        "audio_codec": audio_stream.get("codec_name"),
        "audio_sample_rate": int(audio_stream.get("sample_rate") or 0),
        "rendered_samples": int(rendered.shape[0]),
        "expected_samples": expected,
        "sample_delta": int(rendered.shape[0] - expected),
        "windows": windows,
        "median_lag_ms": None if median_lag is None else round(median_lag, 3),
        "lag_within_one_frame": median_lag is not None and abs(median_lag) <= FRAME_MS,
    }


def marker_samples(document, video, directory):
    rows = [row for row in document["pilot_syllables"] if row.get("stream") == "lead"]
    origin = int(document["excerpt"]["excerpt_origin_frame"])
    limit = int(document["excerpt"]["excerpt_frame_count"])
    wanted = []
    notes = []
    # Beat flash and a later off-beat inside the excerpt.
    for beat in document["beats"]:
        local = int(beat["frame"]) - origin
        if 2 <= local < limit - 8:
            wanted.extend([local, local + 5])
            notes.append(("beat", local, beat["beat_index"]))
            break
    def frame_inside(row):
        """A video frame whose timestamp falls inside the row, if one exists."""
        start_frame = contract.inclusive_start_frame(row["start_seconds"])
        end_frame = contract.exclusive_end_frame(row["end_seconds"])
        for frame in range(start_frame, end_frame):
            moment = frame / float(contract.FPS)
            if row["start_seconds"] <= moment < row["end_seconds"]:
                return frame - origin
        return None

    transitions = []
    for left, right in zip(rows, rows[1:]):
        if left["kind"] in ("syllable", "sung_hold") and right["kind"] in ("vocal_rest", "non_vocal", "consonant_transition"):
            local = frame_inside(left)
            other = frame_inside(right)
            if local is None or other is None:
                continue
            if 0 <= local < limit and 0 <= other < limit and local != other:
                transitions.append((local, other, left["id"], right["id"]))
            if len(transitions) >= 3:
                break
    for local, other, _left_id, _right_id in transitions:
        wanted.extend([local, other])
    paths = qa_preview.extract_frames(video, wanted, directory)
    checks = []
    beat_local = notes[0][1] if notes else None
    if beat_local is not None:
        on = mean_rgb(Image.open(paths[beat_local]), render_pilot.QA_BEAT_BOX)
        off = mean_rgb(Image.open(paths[beat_local + 5]), render_pilot.QA_BEAT_BOX)
        checks.append({
            "name": "beat_flash",
            "on": on,
            "off": off,
            "pass": near(on, render_pilot.QA_BEAT_ON) and near(off, render_pilot.QA_BEAT_OFF),
        })
    vocal_passes = 0
    for local, other, left_id, right_id in transitions:
        left_color = mean_rgb(Image.open(paths[local]), render_pilot.QA_VOCAL_BOX)
        right_color = mean_rgb(Image.open(paths[other]), render_pilot.QA_VOCAL_BOX)
        left_mark = mean_rgb(Image.open(paths[local]), render_pilot.QA_SYLLABLE_BOX)
        right_mark = mean_rgb(Image.open(paths[other]), render_pilot.QA_SYLLABLE_BOX)
        review = mean_rgb(Image.open(paths[local]), render_pilot.QA_REVIEW_BOX)
        vocal_ok = near(left_color, render_pilot.QA_VOCAL_ON) and (
            near(right_color, render_pilot.QA_VOCAL_REST) or near(right_color, render_pilot.QA_NONVOCAL)
        )
        changed = not near(left_mark, right_mark, tolerance=8)
        uncertain = near(review, render_pilot.QA_REVIEW_ON)
        if vocal_ok and changed and uncertain:
            vocal_passes += 1
        checks.append({
            "name": "transition_%s_%s" % (left_id, right_id),
            "vocal_on": left_color,
            "following": right_color,
            "marker_changed": changed,
            "uncertainty_pixel": review,
            "pass": bool(vocal_ok and changed and uncertain),
        })
    return {
        "transitions_requested": len(transitions),
        "transitions_passed": vocal_passes,
        "checks": checks,
        "pass": vocal_passes >= 1 and any(item["name"] == "beat_flash" and item["pass"] for item in checks),
    }


def write_checksums(directory):
    directory = Path(directory)
    lines = []
    for path in sorted(directory.iterdir()):
        if path.name == "SHA256SUMS.txt" or path.name.startswith("."):
            continue
        if path.is_file():
            lines.append("%s  %s" % (sha256(path), path.name))
    text = "\n".join(lines) + "\n"
    (directory / "SHA256SUMS.txt").write_text(text)
    return text


def write_reports(directory, document, preview, markers, preservation, tests):
    directory = Path(directory)
    pilot = document["pilot"]
    counts = document["pilot_counts"]
    meter = document["meter"]
    excerpt = document["excerpt"]
    asr = document["asr"]
    lag = preview.get("median_lag_ms")
    technical = (
        preview.get("lag_within_one_frame")
        and preview.get("width") == 1920
        and preview.get("height") == 1080
        and preview.get("video_frames") == excerpt["excerpt_frame_count"]
        and markers.get("pass")
        and not preservation
    )
    qa = f"""# BS02-A-R1 QA report

Status: **human-review candidate**. {"Technical preview checks passed." if technical else "Technical preview checks need attention."} Musical meter and vocal text are not approved. Do not start BS02-B from this package.

This probe did not listen to the recording. Nothing in this stage was sent to a remote transcription or separation service.

## Input

- File name: `{document["source"]["filename"]}`
- SHA-256: `{document["source"]["sha256"]}`
- Decoded duration: {document["source"]["duration_seconds"]} s
- Sample rate: {document["source"]["sample_rate"]} Hz
- Channels: {document["source"]["channels"]}
- Decoded samples per channel: {document["source"]["sample_count"]}
- Beat grid: preserved from BS02-A. BPM {document["beat_grid"]["primary_bpm"]}, phase {document["beat_grid"]["phase_origin_seconds"]} s, {document["beat_grid"]["beat_count"]} beats, first {document["beat_grid"]["first_time_seconds"]} s, last {document["beat_grid"]["last_time_seconds"]} s.
- Beat timestamps were compared to the BS02-A document and were not rewritten.

## Meter

- Status: `{meter["status"]}`
- Confidence: {meter["confidence"]}
- Selected downbeat: {json.dumps(meter["selected"])}
- Reason: {meter["reason"]}
- Nested 2-beat and 4-beat accents: {meter["nested_two_and_four"]}
- Four-beat internal contrast (proposed downbeat versus the opposite even beat): {meter["four_beat_internal_contrast"]}
- `is_downbeat` remains null on every beat. The comparison video is a hypothesis, not a fact.

## Vocal evidence

- Method: mid/side 300–3400 Hz level, 2.5–8 Hz syllabic modulation, and center ratio. Pitch strength from BS02-A was not reused as a vocal map.
- Source separation model: not installed. `PILOT_VOCAL_EMPHASIS.wav` is a bandpass of the pilot mid channel, not a stem.
- Local ASR: {asr.get("tool")} {asr.get("tool_version")}, model {asr.get("model_name")} snapshot {asr.get("model_snapshot")}, license {asr.get("license")}, offline {asr.get("offline")}.
- Language guess: {asr.get("language")} probability {asr.get("language_probability")}. A weak probability means the language call is itself uncertain.
- Adopted ASR words: {asr.get("adopted_word_count", 0)}. Rejected segments: {asr.get("rejected_segment_count", 0)}. Adopted words still have status `needs_human_review`.
- Centered double-tracks cannot be separated by the side channel. Overlap rows appear only when the side image is wide.

## Pilot

- Selection: {pilot["selection_status"]}
- Musical range: {pilot["musical_start_seconds"]} s to {pilot["musical_end_seconds"]} s ({pilot["duration_seconds"]} s)
- Beat indices at the ends: {pilot["beat_index_at_start"]} to {pilot["beat_index_at_end"]}
- Reason: {pilot["reason"]}
- Excerpt origin: {excerpt["excerpt_origin_seconds"]} s, frame {excerpt["excerpt_origin_frame"]}, sample {excerpt["excerpt_origin_sample"]}
- Excerpt frames: {excerpt["excerpt_frame_count"]} at 30 fps. Samples per frame: {excerpt["samples_per_frame"]}.
- Local time is absolute time minus the excerpt origin. The soundtrack is the original decoded samples for those frames, with no time stretch.

## Syllable rows

- Confirmed: {counts["confirmed"]}
- Machine candidate: {counts["machine_candidate"]}
- Needs human review: {counts["needs_human_review"]}
- Lead syllables: {counts["syllable_rows"]}
- Sung holds: {counts["sung_hold_rows"]}
- Vocal rests: {counts["vocal_rest_rows"]}
- Consonant transitions: {counts["consonant_transition_rows"]}
- Non-vocal spans: {counts["non_vocal_rows"]}
- Overlap rows: {counts["overlap_rows"]}
- Rows that carry ASR text: {counts["rows_with_text"]}

No row is `confirmed`. Text is null where the ASR segment failed the no-speech or timing gate.

## Preview

- File: `PILOT_VOCAL_TIMING_REVIEW.mp4`
- Picture: {preview.get("width")}×{preview.get("height")} {preview.get("fps")} frames {preview.get("video_frames")} (expected {preview.get("expected_frames")})
- Audio codec: {preview.get("audio_codec")} at {preview.get("audio_sample_rate")} Hz
- Decoded review samples: {preview.get("rendered_samples")} expected {preview.get("expected_samples")} delta {preview.get("sample_delta")}
- Median audio lag: {lag} ms. One frame is {FRAME_MS:.2f} ms. Within one frame: {preview.get("lag_within_one_frame")}.
- Windows: {json.dumps(preview.get("windows"))}
- Marker samples passed: {markers.get("pass")}. Vocal transitions passed {markers.get("transitions_passed")} of {markers.get("transitions_requested")}.

## Preservation

{("No preservation errors." if not preservation else "Preservation errors: " + "; ".join(preservation))}

## Tests

{tests}

## Approval

Technical beat-grid preservation is separate from musical and vocal approval. This package is a human-review candidate. Meter may stay unresolved. Vocal syllables are not an accepted lyric timing. Do not start BS02-B until a person reviews `HUMAN_REVIEW.md` and the pilot picture.
"""
    human = f"""# Human review — BS02-A-R1

Listen to `PILOT_VOCAL_TIMING_REVIEW.mp4`. The picture is a timing display. The sound is the original excerpt, aligned so local time 0 is absolute {excerpt["excerpt_origin_seconds"]} s.

The musical window under review is {pilot["musical_start_seconds"]} s to {pilot["musical_end_seconds"]} s (beats {pilot["beat_index_at_start"]}–{pilot["beat_index_at_end"]}).

## What is not decided

- No downbeat was written onto the beat grid. Status: {meter["status"]}. {meter["reason"]}
- Hear the alternatives in `DOWNBEAT_CANDIDATES_REVIEW.mp4`. Each pass is the same excerpt with a click on one candidate phase. The click mix is not the clean pilot.
- Syllable text is provisional or empty. Confirmed rows: {counts["confirmed"]}. Rows with any ASR text: {counts["rows_with_text"]}.
- `PILOT_VOCAL_EMPHASIS.wav` is a bandpass, not an isolated vocal stem.
- The tool did not listen.

## How to correct `pilot_syllables.csv`

Edit only this copy. Columns that matter: `text`, `phonetic`, `start_seconds`, `end_seconds`, `kind`, `status`, `confidence`.

- `start_seconds` and `end_seconds` are absolute seconds from the start of decoded playback.
- `local_start_seconds` is absolute time minus {excerpt["excerpt_origin_seconds"]}.
- Leave `text` empty when the word is not known. Do not fill it from memory of another recording.
- Set `status` to `confirmed` only for an interval you have heard.
- Keep lead rows (`stream` = `lead`) contiguous and non-overlapping. They should cover the pilot from {pilot["musical_start_seconds"]} to {pilot["musical_end_seconds"]}.
- Put a second voice on `stream` = `overlap` instead of moving the lead row.
- Kinds: `syllable`, `sung_hold`, `consonant_transition`, `vocal_rest`, `non_vocal`, `overlapping_voice`.

## What would make the next stage reliable

- A listen/pass on this pilot, with corrected text and any moved boundaries.
- Optional: a vocal stem of this exact master, or a lyric sheet the editor knows matches this recording.
- Optional: a chosen downbeat phase from the comparison video. Until then the grid stays unlabeled.

Do not start mouth animation or choreography from the unconfirmed rows.
"""
    repro = f"""# BS02-A-R1 reproducibility

Local processing only. Do not upload the master, a stem, or a lyric sheet.

The beat grid is the BS02-A document. This stage does not refit tempo.

```sh
python3 scripts/audio/transcribe_local.py --song "$SONG" --model "$ASR_MODEL" --out output/BS02-A-R1.staging/asr_raw.json
python3 scripts/audio/refine_structure.py --song "$SONG" --base output/BS02-A/song_timing.json --asr-json output/BS02-A-R1.staging/asr_raw.json --out output/BS02-A-R1.staging
python3 scripts/audio/render_pilot.py --timing output/BS02-A-R1.staging/song_timing_refined.json --song "$SONG" --out output/BS02-A-R1.staging
python3 scripts/audio/qa_pilot.py --timing output/BS02-A-R1.staging/song_timing_refined.json --base output/BS02-A/song_timing.json --song "$SONG" --video output/BS02-A-R1.staging/PILOT_VOCAL_TIMING_REVIEW.mp4 --out output/BS02-A-R1.staging
python3 scripts/audio/test_timing.py
python3 scripts/audio/test_refine.py
python3 scripts/qa/validate_action_library.py
```

`transcribe_local.py` sets `HF_HUB_OFFLINE=1` and loads weights with `local_files_only`. Skipping `--asr-json` leaves every vocal text null.

Recorded ASR metadata: {asr.get("tool")} {asr.get("tool_version")}, {asr.get("engine")} {asr.get("engine_version")}, model {asr.get("model_name")} snapshot `{asr.get("model_snapshot")}`, weight SHA-256 `{asr.get("model_sha256")}`, license {asr.get("license")}.

Frame rule: 30 fps, half-up nearest frame, inclusive start floor, exclusive end ceil. At 44100 Hz there are {excerpt.get("samples_per_frame")} samples in one frame, so an excerpt that starts on a frame also starts on a sample boundary.

Promote `output/BS02-A-R1.staging` to `output/BS02-A-R1` only after the QA script reports the lag and marker checks. Keep `output/BS02-A` unchanged.
"""
    (directory / "QA_REPORT.md").write_text(qa)
    (directory / "HUMAN_REVIEW.md").write_text(human)
    (directory / "REPRODUCIBILITY.md").write_text(repro)
    (directory / "preview_qa.json").write_text(json.dumps({
        "technical_preview_pass": bool(technical),
        "preview": preview,
        "markers": markers,
        "preservation_errors": preservation,
        "listening_performed": False,
    }, indent=1) + "\n")


def main(argv=None):
    parser = argparse.ArgumentParser(description="QA the BS02-A-R1 pilot.")
    parser.add_argument("--timing", required=True)
    parser.add_argument("--base", required=True)
    parser.add_argument("--song", required=True)
    parser.add_argument("--video", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--tests", default="")
    args = parser.parse_args(argv)
    document = json.loads(Path(args.timing).read_text())
    base = json.loads(Path(args.base).read_text())
    errors = refine_structure.validate_refined(document, base)
    digest = analyze.sha256_file(args.song)
    if digest != analyze.EXPECTED_SHA256 or digest != document["source"]["sha256"]:
        errors.append("master sha256 mismatch")
    preservation = preservation_errors()
    errors.extend(preservation)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    preview = measure_preview(document, args.song, args.video)
    if not preview["lag_within_one_frame"]:
        errors.append("audio lag exceeds one frame")
    if preview["width"] != 1920 or preview["height"] != 1080:
        errors.append("picture size is not 1920x1080")
    if preview["video_frames"] != document["excerpt"]["excerpt_frame_count"]:
        errors.append("frame count mismatch")
    if abs(preview["sample_delta"]) > int(document["source"]["sample_rate"] / 30.0):
        errors.append("decoded review length is more than one frame from the excerpt")
    with tempfile.TemporaryDirectory(prefix="bs02a-r1-frames-") as temporary:
        markers = marker_samples(document, args.video, temporary)
    if not markers["pass"]:
        errors.append("marker probe failed")
    write_reports(out, document, preview, markers, preservation, args.tests or "see the test command output")
    write_checksums(out)
    print("median lag ms %s frames %s marker_pass %s errors %d" % (
        preview["median_lag_ms"], preview["video_frames"], markers["pass"], len(errors),
    ))
    for error in errors:
        print("ERROR " + error)
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
