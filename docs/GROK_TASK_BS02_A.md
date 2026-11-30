# BS02-A — Original Song Analysis and Timing Map (Grok Build)

## Mission and stopping point

Analyze the user's exact original MP3, produce a reproducible, machine-readable song timing map suitable for BS02-B/C and the existing BS01-B02 timeline builder, and render a playable full-length timing review with the original audio. Do not merely write an investigation report. Stop after BS02-A evidence, tests, review ZIP and source-only commit/push. Do not implement lip-sync, dancing choreography, new artwork, underwater scenes, or the full music video.

## Repository and baseline

- Repository: https://github.com/alfredclyim/babyshark
- Local directory: ~/projects/babyshark
- Branch: codex/bs01-blue-shark-rig
- Implementation baseline: a9c187af40caaada474dca81f383e7c21c52625f (Build reusable Blue Shark animation library and choreography system).
- A later task-document-only commit is expected. Fetch and inspect the current remote branch and local status. Confirm the implementation baseline is an ancestor and that any intervening changes are understood. If unexpected work exists, preserve it and report conflicts rather than resetting, force-pushing, or overwriting user files.
- MacBook Pro; Adobe Illustrator and After Effects 2026; JSX, Python. Use local tooling (e.g. ffmpeg/ffprobe, NumPy/SciPy or librosa in an isolated environment). Record versions and commands. Avoid unnecessary dependency installation and extensive exploratory work.

## Exact input (private)

The user supplied `Baby shark extended 2.mp3`. Default local path: `~/Desktop/Baby shark extended 2.mp3`. An explicit `BABYSHARK_SONG` environment variable may override this path. Resolve and verify the input before processing.

Expected SHA-256:
`27aaa1c7809f69ddf8d940767d0e2ad672366cb21aa4685fad43497ee66636f0`

If missing or mismatched, stop and report the exact problem; never substitute another version, download a song, or silently use a demo track. Preserve the original MP3 byte-for-byte. Only a stereo mixed master has been supplied. Optional user-provided lyrics and stems may be read if they are clearly identified as belonging to this exact version, but are not mandatory. No audio or lyrics may be sent to a cloud transcription or separation service. Do not fetch public Baby Shark lyrics as a substitute. Local transcription/separation is optional if already practical; mark its limitations, and do not make it a blocker for beat mapping.

## Completed work and reuse

- BS01-A00/A01: original Illustrator diagnosis and side artwork preparation; BS01-A02-R3: accepted gentle, natural and musical side swimming (output/BS01-A02-R3/).
- BS01-B01-R1: seven front mouth expressions; R2-R2A: nine independent gaze directions; R2-R2B-R1: curved nine-frame blink; R2-R2C-R1: 189 facial combination tests (eef085e).
- R3: independent pectoral/lower/dorsal fin movement via CC Bend It (01482db; output/BS01-B01-R3/BlueShark_FinPerformance.aep).
- R4: nested complete-character dancing, seven dance actions (eb6f5e2; output/BS01-B01-R4/BlueShark_DancePerformance.aep).
- B02: 23 actions (8 facial, 5 front-body, 3 side swim, 7 dance), five verified 1920x1080/30 fps demonstration videos, neutral-render pixel equality, independent instances, 52/52 collected footage resolved, unchanged 11 source hashes and earlier AEPs. Artistic continuous-playback approval remains provisional.
- Reuse output/BS01-B02/BlueShark_AnimationLibrary.aep, library/action_library.json, examples/blue_shark_demo_choreography.json, examples/independent_channels.json, scripts/after_effects/instance_action.jsx, scripts/after_effects/build_timeline.jsx, scripts/after_effects/run_ae.sh and docs/BS01-B02.md. Inspect actual interfaces before designing a bridge.
- B02 currently supports front_rig, sequence, segments; beat-based events, bpm and fps, playback_rate, repeats, channels, intensity, transition_in, channel_overrides. Existing controls FACIAL_CONTROL, FIN_CONTROL, BODY_CONTROL; channels body, fin_left, fin_right, fin_lower, fin_dorsal, mouth, gaze, blink, cheerful. MOUTH_INDEX is 0–6 with hold keys. Front retiming tested at 100/120/140 BPM; blink duration remains fixed. Separate front and side rigs; no morph; side tempo retiming unvalidated. Do not modify these for this stage.

## Non-negotiable preservation/privacy

Original Illustrator artwork only; no regeneration or redesign; preserve gradients, colour, shading and proportions, no mesh-to-shape conversion. High-res transparent original PNG layers are acceptable but unnecessary here. Preserve all 11 original source SHA-256 values and previous AEP hashes; verify using existing baseline manifest/checks, before and after. Do not alter existing animation library or its baselines. Use unique private staging directories and atomic promotion of successful outputs into output/BS02-A/; never overwrite a previous run without preserving it. Keep music, lyrics, stems, derived timing data, plots, rendered media, review archives, original art, AEPs and local paths/credentials out of Git. Existing .gitignore excludes output/, assets/source/, assets/prepared/, common audio/video/AEP formats; verify staged files explicitly and add narrow ignore rules only if necessary. No Git LFS for private assets.

## Implementation requirements

### 1. Ingest and timing conventions
- Use ffprobe and decoded PCM to record SHA-256, file size, codec, channel count, sample rate, decoded sample count, container duration, decoded duration, and any encoder delay/padding or discrepancy. Keep original source untouched; local PCM derivative allowed.
- All canonical times are seconds from the beginning of decoded playback, not from first beat. Preserve leading silence, pickup and outro; do not trim, time-stretch or normalize the master. Set target animation fps to 30.
- Define frame convention explicitly (0-based nearest frame, deterministic half-up rounding); retain full-precision seconds and, where useful, sample indices. Convert from absolute time rather than summing rounded beat intervals; report quantization error. End boundaries may use an exclusive frame index; render enough frames to cover decoded duration.

### 2. Tempo, pulse, meter and downbeats
- Derive onsets/beat candidates from the actual song using at least two complementary methods (e.g. spectral flux autocorrelation/tempogram and beat tracking or low-frequency onset analysis). Compare half/double tempo and subdivisions; don't hard-code a BPM, beat zero, meter, or 4/4.
- Fit a constant tempo grid only if residuals across the entire song support it. Otherwise use a piecewise tempo/explicit beat map; flag uncertain passages. Determine first reliable beat, downbeat/bar phase, pickup, section boundaries, actual tempo changes, breaks, ending and any ambiguous meter. Distinguish observed beats from extrapolated beats across silence.
- Provide a beat timestamp for every musical beat, beat-in-bar, bar index and downbeat flag (null if unresolved), confidence/status and evidence. Define numbering (zero-based beat_index used by animation, separately human-readable bar/beat numbering). Do not invent downbeats.
- Compare against independently selected audible/transient anchor events, not just points generated by the same fitted grid. Inspect start, middle, end and each tempo/section change. Record residuals in ms and frame units; target stable regions median absolute residual <=25 ms and 95th percentile <=50 ms for clearly identifiable percussive anchors; explain exceptions and distinguish musical microtiming from drift. Require no unexplained cumulative drift. At least 12 distributed clear anchors if available; report fewer honestly if unavailable. If meter or first downbeat is ambiguous, record candidate phases and mark provisional.

### 3. Song structure and vocal phrase map
- Identify intro, vocal/instrumental sections, repeated phrases/sections, breaks and outro from actual audio; label neutrally where content is unclear. Provide contiguous nonoverlapping section intervals covering the full decoded duration, including silence. Identify repeated sections and any changes in energy/arrangement using waveform/onset/repetition evidence and local listening if actually available.
- Mark vocal-active intervals, phrase start/end, and rough word/syllable timestamps where confidently obtainable from the actual recording. Retain repetition instances separately. If local listening/transcription is unavailable or ambiguous, explicitly mark unknown text, unverified alignment and confidence. Never invent lyrics or report an automated estimate as human listening. Do not assign mouth indices yet. Supply a usable provisional vocal phrase table and clearly indicate what needs user review before BS02-B. Optional locally supplied text should be aligned, not assumed to match. Do not spend the session on source separation.

### 4. Machine-readable contract and bridge
Create output/BS02-A/song_timing.json with a versioned schema including:
- source (sha256, filename, sample_rate, channels, sample_count, duration_seconds); fps; time_origin; frame_rounding; beat_index convention; analysis methods/versions;
- tempo (primary BPM or null, alternatives, constant/variable status, tempo segments, phase origin, confidence), meter segments; beats (beat_index, time_seconds, frame, bar_index, beat_in_bar, is_downbeat, confidence, status, evidence); sections (id, label, start/end_seconds, start/end_frame_exclusive as appropriate, confidence, repeat_group); vocal_phrases (id, start/end, text or null, optional word/syllable spans with confidence, status); uncertainty flags and validation summary.
- Export beats.csv, sections.csv, vocal_phrases.csv, ae_markers.csv (time_seconds, frame, marker label/type); preserve same canonical timestamps. Supply schema and validation code with synthetic fixtures only in Git.
- Implement tested, read-only compatibility helper converting seconds <-> fractional song beats via the explicit beat timestamps (interpolation between beats); define behavior before first and after last beat (reject or explicit extrapolation flagged); separate first beat offset from absolute song time. Show an example adapter request using existing B02 event contract with synthetic data; demonstrate that song-relative time does not incorrectly assume first downbeat at zero. If actual tempo is variable, do not pretend existing fixed-bpm builder can handle it; document minimum BS02-C extension and leave it untouched. No actual character choreography in this stage.

### 5. Actual playable review (mandatory)
Render a full-length 1920x1080, 30 fps review MP4, SONG_TIMING_REVIEW.mp4, with the original soundtrack aligned to decoded time zero. Use a simple neutral timing visualization: elapsed time, bar/beat counter (unknown if unresolved), clear beat flashes, distinctive downbeat flash, current section and vocal phrase activity/status, waveform or timeline cursor. No shark redesign, no body performance, no environment. Keep it readable at normal playback speed. A separate local optional click-track version may be provided, but original-audio-only review is mandatory. Produce full-song overview PNG and detailed zoom plots around intro, middle, transitions and outro; show beat markers on onset/waveform evidence. Verify MP4 by ffprobe and decode, compare output audio onset/offset to source (account for AAC delay), and sample actual visible frame pulses against timing JSON at distributed beats. Audio offset target <=1 frame (33.33 ms); video/audio duration difference <=1 frame apart from explicitly measured encoder padding. Report measured values, not just intended settings. Do not claim playback listening if you cannot actually listen.

## Deliverables and acceptance

Private output/BS02-A/ contains song_timing.json, beats.csv, sections.csv, vocal_phrases.csv, ae_markers.csv, SONG_TIMING_REVIEW.mp4, overview.png, detailed timing plots, source/analysis metadata, QA_REPORT.md and reproducibility instructions. Include a SHA-256 manifest of deliverables. Use staged output then atomically promote on technical QA success; if unresolved, label review candidate and keep evidence without marking approved.

Acceptance:
- Exact input hash verified; source and all 11 original artwork hashes and prior AEP hashes unchanged.
- Beat map covers full song with sorted finite in-range timestamps, unique beat indices, consistent frame mapping, explicit tempo/meter uncertainties; section coverage has no overlap or unaccounted gaps; vocal phrases are valid and honestly marked.
- Beat-fit, independent anchor, timing conversion, interpolation, out-of-range, frame rounding, section coverage and synthetic regression tests executed, with actual pass/fail counts. Existing relevant B02 code tests pass; prior baseline project files unchanged.
- Full-length original-audio preview rendered and independently probed; verify actual frame flashes, audio alignment and duration. No false claims about transcription, listening, or visual approval. If unresolved issues remain, distinguish technical candidate from accepted map; do not start BS02-B.
- Create ~/Desktop/babyshark-bs02-a-review.zip containing the private timing data, plots, original-audio preview and QA report (do not include raw MP3, stems, or proprietary Illustrator/AEP files). Run unzip -t and list archive size and contents. ZIP remains local for user review, not Git.

## Commit and push

Commit only reusable analysis/validation scripts (e.g. scripts/audio/), synthetic test fixtures/schema and generic instructions (e.g. docs/BS02-A_IMPLEMENTATION.md). Do not commit song-derived timing, lyrics or media. Inspect git diff --cached and git status; check that private outputs are ignored. Commit message: "Add BS02-A reproducible song timing analysis and validation". Push to origin codex/bs01-blue-shark-rig without force. Verify remote HEAD equals the implementation commit. If push rejects, inspect remote divergence and preserve changes; do not force.

Final response must state actual input hash/duration, measured BPM and beat-zero/downbeat confidence, section and phrase counts, unresolved vocal timing, test results, measured preview sync errors, private output and review ZIP paths, commit/remote status and explicit BS02-A completion or candidate status. Stop. Wait for user/ChatGPT review before BS02-B.
