# BS02-A song timing

This stage builds a machine-readable timing map from one local master and a full-length review picture with that audio. It does not choreograph a character, assign mouth shapes, separate stems, or call a network transcription service.

## Input

`scripts/audio/analyze.py` reads `--song`, then `BABYSHARK_SONG`, then `~/Desktop/Baby shark extended 2.mp3`. The file must match the SHA-256 constant in that script. A missing or different file stops the run. Do not substitute another recording.

The master is decoded to float PCM and is not trimmed, normalized, or time-stretched. Time zero is the first decoded sample. Container start time, encoder padding, and chapter titles are recorded. Chapter titles are not the tempo measurement.

## Clock and frames

The animation rate is 30 fps. Frame 0 is time 0. The frame index is `floor(time_seconds * 30 + 0.5)`, with values within `1e-8` of an exact half snapped onto that half. A section start uses `floor`, so an exact boundary belongs to the later section. A section end and the review length use `ceil(duration * 30)` as an exclusive frame. Conversion uses absolute timestamps, not a running sum of rounded intervals. Helpers live in `scripts/audio/contract.py`.

## Tempo and beats

Two onset families are measured: positive spectral flux, and a 40–160 Hz onset. Each family proposes tempo and phase candidates. The tactus prefers 70–160 BPM when that candidate scores at least 0.75 of the best score. A half-period phase shift is kept only when the low-band energy halfway between pulses is clearly stronger.

A constant grid is kept when regional windows, after promoting obvious subdivisions and folding octaves into the tactus band, stay within 8 percent. Otherwise the map is piecewise, `primary_bpm` is null, and `tempo.status` is `variable`. Beats that fall in silence with no nearby transient are `extrapolated`. Beats near an independent transient are `observed`. The rest are `grid`.

`beat_index` is zero-based and is the animation index. It is not song time zero. `bar_index`, `beat_in_bar`, `human_bar`, and `is_downbeat` stay null unless one meter phase wins every third of the file with margin at least 0.12. The candidates are still stored. Do not invent a downbeat.

## Anchors

Anchors come from the onset family that did not set the grid, so they are not the same points as the fitted grid. The stable-region target is at least 12 anchors, median absolute residual at most 25 ms, 95th percentile at most 50 ms, and no unexplained slope steeper than 0.20 ms per second. A miss sets `independent_anchor_tolerance_not_met`. It does not rewrite the tempo.

## Sections and vocals

Sections are contiguous, non-overlapping, and cover the decoded duration, including silence. Labels describe energy. A repeat group is assigned only when band energies match closely.

Vocal rows are pitch-strength intervals in 90–900 Hz. `text` is null, status is `unverified_acoustic_candidate`, and confidence stays low. The analyzer does not listen and does not transcribe. Do not treat those rows as lyric alignment or as mouth indices.

## Files

Private output, written outside Git:

- `song_timing.json`
- `beats.csv`, `sections.csv`, `vocal_phrases.csv`, `ae_markers.csv`
- `overview.png` and `detail_*.png`
- `SONG_TIMING_REVIEW.mp4`

Schema and the synthetic fixture are in `scripts/audio/schema/` and `scripts/audio/fixtures/`. The example in `examples/bs02a_synthetic_adapter.json` shows that BS01-B02 beat 0 is composition time 0, while a song beat map may place beat 0 later.

## BS01-B02

Leave `scripts/after_effects/library_support.jsx` and the action library unchanged. `beatFrame(beat, bpm, fps)` assumes beat 0 at time 0 and one constant BPM. When the map is constant, that formula can only approximate it if the first beat is at time 0. When the map is variable, the formula cannot represent it. BS02-C should place events from `beats[].time_seconds` and leave the action comps, channels, and blink width alone.

`seconds_to_song_beat` and `song_beat_to_seconds` interpolate the explicit timestamps. Times before the first beat and beats past the last beat are rejected unless `extrapolate=True`, which is flagged and uses only the edge interval.

## Review and checks

```sh
python3 scripts/audio/analyze.py --song "/path/to/master.mp3" --out output/BS02-A.staging
python3 scripts/audio/render_review.py --timing output/BS02-A.staging/song_timing.json --song "/path/to/master.mp3" --out output/BS02-A.staging
python3 scripts/audio/qa_preview.py --timing output/BS02-A.staging/song_timing.json --song "/path/to/master.mp3" --video output/BS02-A.staging/SONG_TIMING_REVIEW.mp4 --report output/BS02-A.staging/preview_qa.json
python3 scripts/audio/test_timing.py
```

The review is 1920×1080 at 30 fps. The soundtrack is the decoded master, padded with silence only if that is required to cover the last partial frame. The picture shows elapsed time, the beat counter, bar and beat or an unresolved marker, a beat flash, a cyan downbeat ring only when a downbeat was resolved, the section, and vocal-candidate activity. It does not draw a character or a set. Corner squares are for the probe, not for performance.

`qa_preview.py` measures audio lag by correlation, container duration, and those squares. It does not listen. The audio-offset target is one frame, 33.33 ms. Promote the staging directory to `output/BS02-A/` only after the technical checks pass. If meter or vocal text is still unresolved, label the package a review candidate and do not mark it approved.

## Privacy

`output/` is gitignored. Do not commit the master, stems, timing JSON, CSVs, plots, the review movie, or artwork. Tests use synthetic clicks and the synthetic fixture only.
