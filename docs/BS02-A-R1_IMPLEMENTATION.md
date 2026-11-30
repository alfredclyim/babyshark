# BS02-A-R1 vocal timing and musical structure

This stage checks bar phase and vocal timing against a local master. It keeps the BS02-A beat grid. It does not assign mouth shapes, retarget a rig, or start choreography.

## What it does not assume

Beat 0 is not a downbeat. 4/4 is not the default meter. Pitch strength from BS02-A is not a vocal map. Automatic transcription is not a lyric sheet and cannot set `status` to `confirmed`. The tools do not listen and do not upload audio.

## Clock

Canonical time is still the first decoded sample. The frame rate is 30. Nearest frame is half-up. A section or syllable start uses `floor`, so an exact boundary belongs to the later interval. An end uses `ceil` and is exclusive.

The pilot picture starts on the inclusive frame of the musical start. Local picture time is absolute time minus that frame time. At 44100 Hz and 30 fps the frame length is 1470 samples, so a frame boundary is also a sample boundary. The soundtrack is those original samples. It is not time-stretched.

## Meter

`scripts/audio/refine_structure.py` scores low-band energy, high-band energy, and a beat-to-beat motif correlation in separate 16-second windows. A bar length is written only when one phase repeats across those windows and, for a 4-beat reading, the proposed downbeat is stronger than the opposite even beat. Equal accents on both even beats stay unresolved, because that pattern is both 2 and 4. Unresolved beats keep `is_downbeat`, `bar_index`, and `beat_in_bar` null.

`DOWNBEAT_CANDIDATES_REVIEW.mp4` plays the same short excerpt once per hypothesis with a click. That mix is not the clean pilot.

## Vocals

The vocal score uses the mid 300–3400 Hz level, how centered that band is, and amplitude modulation between 2.5 and 8 Hz. Regions above the threshold are syllabic-centered candidates. They still need a person when the question is whether a human voice, rather than a centered instrument, is present.

Syllable times inside the pilot come from vocal-band spectral-flux peaks, with a refractory of 0.18 s, then an envelope attack and release. The lead rows partition the pilot: syllable or sung hold, short consonant transition, vocal rest, or non-vocal. A wide side image can add an overlapping row. A centered double is not separated.

If a local ASR JSON is passed, a word is attached only when its segment no-speech probability is below 0.75, its log probability is at least -0.55, and the word itself has a usable duration and probability of at least 0.45. The row status stays `needs_human_review`. High no-speech text is stored as a rejected hypothesis and is not copied onto the syllable.

`scripts/audio/transcribe_local.py` runs faster-whisper offline (`HF_HUB_OFFLINE=1`, `local_files_only`). It is optional. Without it, syllable text stays empty.

## Files

Private output, not for Git:

- `song_timing_refined.json`
- `musical_structure.csv`, `downbeat_candidates.csv`, `vocal_intervals.csv`, `pilot_syllables.csv`
- `pilot_review.json`
- `PILOT_VOCAL_TIMING_REVIEW.mp4`
- `DOWNBEAT_CANDIDATES_REVIEW.mp4`
- `PILOT_VOCAL_EMPHASIS.wav` (bandpass preview, not a stem)
- plots, `QA_REPORT.md`, `HUMAN_REVIEW.md`, `REPRODUCIBILITY.md`

The editable correction file is `pilot_syllables.csv`. Set `confirmed` only after listening.

## Checks

```sh
python3 scripts/audio/test_timing.py
python3 scripts/audio/test_refine.py
python3 scripts/qa/validate_action_library.py
```

`qa_pilot.py` checks the lead partition, beat equality with BS02-A, the absence of mouth indices and automatic confirmation, audio lag against the excerpt (target one frame, 33.33 ms), and the marker pixels at beat flashes and vocal transitions.
