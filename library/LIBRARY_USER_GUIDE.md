# Blue Shark animation library

The project file is `output/BS01-B02/BlueShark_AnimationLibrary.aep`. Open it in After Effects 2026 and press play. Playback does not need Python or JSX.

The catalog is `library/action_library.json` (the same file is copied to `output/BS01-B02/`). Twenty-three actions are included: eight face actions, five front body actions, three accepted side swims, and seven dance actions. Front and side are different rigs. Do not morph one into the other.

## Pick an action

Action comps live in folders `02_FACIAL_ACTIONS` through `05_DANCE_ACTIONS`. Nest the action comp in a 1920×1080 review comp. For a front action, set the layer anchor to the framing anchor, the position to the framing position, and the scale to the framing scale. Do not collapse transformations. For a side action, center the layer and scale it so the character is about 70 percent of the frame width, and cap the displayed height near 980 pixels.

Dance loops and the side swims keep moving on the last displayed frame, so that frame is not a copy of frame 0. `FRONT_SWIM_GENTLE` is the exception. Its accepted sine cycle returns to the start on the last frame, so frame 239 matches frame 0. Loop that action as frames 0–238, or let the timeline builder sample it inside a beat window.

## Make an independent copy

Duplicating only the body comp leaves the nested art shared. Use the instancing script:

1. Write `output/BS01-B02/instance_request.json`:

```json
{"action_id": "DANCE_BASIC_LOOP", "name": "SHOW_A"}
```

2. Run:

```bash
scripts/after_effects/run_ae.sh scripts/after_effects/instance_action.jsx
```

The new comp is saved into the library project. Edit its mouth, gaze, body, or fin sliders. The other instance and the original action stay unchanged. Footage items stay shared. Only the control comps are duplicated.

## Build a performance from JSON

1. Copy a choreography file onto `output/BS01-B02/choreography_request.json`. Start from `examples/blue_shark_demo_choreography.json`.
2. Run:

```bash
scripts/after_effects/run_ae.sh scripts/after_effects/build_timeline.jsx
```

The script opens the library, builds one editable composition, and saves the project. It copies and scales the source keys onto a private rig. It does not ask you to paste keyframes.

`mode` is `front_rig`, `sequence`, or `segments`.

- `front_rig` bakes every event onto one front rig. Same-view transitions use `control_blend`. Set `transition_beats` for the ease length. Mouth, blink, and cheerful snap.
- `sequence` nests the source comps in order. Use it for a montage or for a front/side cut. Cuts are hard cuts.
- `segments` builds one front rig per tempo and stacks those reviews. Use it for 100 / 120 / 140 BPM comparisons.

Each event can set `action_id`, `start_beat`, `duration_beats`, `playback_rate`, `repeats`, `channels`, `intensity`, `transition_in`, and `channel_overrides`.

Beat frames are `round(beat * fps * 60 / bpm)`. At 120 BPM that is exactly 15 frames, so 64 beats is 960 frames and 32.0 seconds.

## Retiming

Front dance actions were authored at 120 BPM. The tested playback-rate window is about 0.83 to 1.17, which is 100 to 140 BPM.

- 100 BPM, 8 beats: 144 frames, rate `120/144`.
- 120 BPM, 8 beats: 120 frames, rate 1.
- 140 BPM, 8 beats: 103 frames, rate `120/103`. The 102.857 frame count rounds to 103.

Blink pulses keep their original frame length. The peak moves with the beat. Mouth keys stay on hold. Side swim is not retimed.

## Channels

A dance event can own `body` and the fin channels while another event owns `mouth`, `gaze`, `blink`, or `cheerful`. Overlapping events must use different channels. See `examples/independent_channels.json`. Review labels for overlapping events stack on separate lines so the names stay readable.

## What this library does not do

It does not sync the proprietary song, build an underwater scene, add characters, or turn the front rig into the side rig. Those wait for a later review.
