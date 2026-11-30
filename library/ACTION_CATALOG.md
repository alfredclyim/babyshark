# Blue Shark action catalog

Library BS01-B02. 30 fps. Baseline 120 BPM (15 frames per beat).

Front and side are separate rigs. Same-view transitions may blend rig controls. A view change is a hard cut.

| ID | View | Category | Comp | Frames | Seconds | Timing | BPM | Entry | Exit | Mouth | Rate |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `FACE_NEUTRAL` | front | facial | `FACE_NEUTRAL` | 30 | 1 | loop | 120 | neutral | neutral | no | 0.83–1.17 |
| `FACE_BLINK` | front | facial | `FACE_BLINK` | 15 | 0.5 | one_shot | 120 | neutral | neutral | no | 0.83–1.17 |
| `FACE_CHEERFUL` | front | facial | `FACE_CHEERFUL` | 30 | 1 | loop | 120 | mid_pose | mid_pose | yes | 0.83–1.17 |
| `FACE_GAZE_LEFT` | front | facial | `FACE_GAZE_LEFT` | 20 | 0.667 | loop | 120 | mid_pose | mid_pose | no | 0.83–1.17 |
| `FACE_GAZE_RIGHT` | front | facial | `FACE_GAZE_RIGHT` | 20 | 0.667 | loop | 120 | mid_pose | mid_pose | no | 0.83–1.17 |
| `FACE_GAZE_UP` | front | facial | `FACE_GAZE_UP` | 20 | 0.667 | loop | 120 | mid_pose | mid_pose | no | 0.83–1.17 |
| `FACE_GAZE_DOWN` | front | facial | `FACE_GAZE_DOWN` | 20 | 0.667 | loop | 120 | mid_pose | mid_pose | no | 0.83–1.17 |
| `FACE_SINGING_LOOP` | front | facial | `FACE_SINGING_LOOP` | 240 | 8 | loop | 120 | neutral | neutral | yes | 0.83–1.17 |
| `FRONT_IDLE` | front | swimming | `FRONT_IDLE_2` | 60 | 2 | loop | 120 | neutral | neutral | no | 0.83–1.17 |
| `FRONT_SWIM_GENTLE` | front | swimming | `FRONT_SWIM_GENTLE` | 240 | 8 | loop | 120 | neutral | neutral | no | 0.83–1.17 |
| `FRONT_FIN_GREETING` | front | fin | `FRONT_FIN_GREETING` | 180 | 6 | one_shot | — | neutral | neutral | yes | 0.83–1.17 |
| `FRONT_FIN_LIFT_LEFT` | front | fin | `FRONT_FIN_LIFT_LEFT` | 45 | 1.5 | one_shot | 120 | neutral | neutral | no | 0.83–1.17 |
| `FRONT_FIN_LIFT_RIGHT` | front | fin | `FRONT_FIN_LIFT_RIGHT` | 45 | 1.5 | one_shot | 120 | neutral | neutral | no | 0.83–1.17 |
| `SIDE_SWIM_GENTLE` | side | swimming | `GENTLE_SWIM` | 60 | 2 | loop | — | neutral | neutral | no | 1–1 |
| `SIDE_SWIM_NATURAL` | side | swimming | `NATURAL_SWIM` | 60 | 2 | loop | — | neutral | neutral | no | 1–1 |
| `SIDE_SWIM_MUSICAL` | side | swimming | `MUSICAL_SWIM` | 60 | 2 | loop | — | neutral | neutral | no | 1–1 |
| `DANCE_BOUNCE` | front | dance | `DANCE_BOUNCE` | 30 | 1 | one_shot | 120 | neutral | neutral | no | 0.83–1.17 |
| `DANCE_SWAY` | front | dance | `DANCE_SWAY` | 60 | 2 | one_shot | 120 | neutral | neutral | no | 0.83–1.17 |
| `DANCE_LEAN_LEFT` | front | dance | `DANCE_LEAN_LEFT` | 45 | 1.5 | one_shot | 120 | neutral | neutral | no | 0.83–1.17 |
| `DANCE_LEAN_RIGHT` | front | dance | `DANCE_LEAN_RIGHT` | 45 | 1.5 | one_shot | 120 | neutral | neutral | no | 0.83–1.17 |
| `DANCE_FIN_GREETING` | front | dance | `DANCE_FIN_GREETING` | 90 | 3 | one_shot | 120 | neutral | neutral | yes | 0.83–1.17 |
| `DANCE_BASIC_LOOP` | front | dance | `DANCE_BASIC_LOOP` | 240 | 8 | loop | 120 | mid_pose | mid_pose | no | 0.83–1.17 |
| `DANCE_SINGING_LOOP` | front | dance | `DANCE_SINGING_LOOP` | 240 | 8 | loop | 120 | mid_pose | mid_pose | yes | 0.83–1.17 |

## Notes

### FACE_NEUTRAL

Neutral face. Channels: mouth, gaze, blink, cheerful.
Transitions: control_blend, hard_cut.
- Holds the tested neutral face. The other five gaze diagonals remain on EYE_LOOK_X and EYE_LOOK_Y.

### FACE_BLINK

Blink. Channels: blink.
Transitions: control_blend, hard_cut.
- Uses the dance blink shape, about five frames around the closed peak. Not stretched when retimed.

### FACE_CHEERFUL

Cheerful face. Channels: mouth, cheerful.
Transitions: control_blend, hard_cut.
- Mouth index 5 is the smile used by the tested greeting. Cheerful eyes use the existing contour crossfade.

### FACE_GAZE_LEFT

Gaze left. Channels: gaze.
Transitions: control_blend, hard_cut.
- Tested gaze preset X=-1, Y=0. Downward gaze still clips the iris.

### FACE_GAZE_RIGHT

Gaze right. Channels: gaze.
Transitions: control_blend, hard_cut.
- Tested gaze preset X=1, Y=0.

### FACE_GAZE_UP

Gaze up. Channels: gaze.
Transitions: control_blend, hard_cut.
- Tested gaze preset X=0, Y=-1.

### FACE_GAZE_DOWN

Gaze down. Channels: gaze.
Transitions: control_blend, hard_cut.
- Tested gaze preset X=0, Y=1. Iris-boundary contact remains.

### FACE_SINGING_LOOP

Singing face loop. Channels: mouth, gaze, blink, cheerful.
Transitions: control_blend, hard_cut.
- Face channels copied from DANCE_SINGING_LOOP. Body and fins stay neutral so this can ride another action.

### FRONT_IDLE

Front idle. Channels: body, fin_left, fin_right, fin_lower, fin_dorsal, mouth, gaze, blink, cheerful.
Transitions: control_blend, hard_cut.
- Neutral body, fins and face. Used to recognise the audience and to settle.

### FRONT_SWIM_GENTLE

Front gentle swim. Channels: body, fin_left, fin_right, fin_lower, fin_dorsal, mouth, gaze, blink, cheerful.
Transitions: control_blend, hard_cut.
- The accepted front fin-swim cycle. Fins are expression-driven and are resampled when baked. No body travel and no tail.

### FRONT_FIN_GREETING

Front fin greeting. Channels: body, fin_left, fin_right, fin_lower, fin_dorsal, mouth, gaze, blink, cheerful.
Transitions: control_blend, hard_cut.
- The accepted six-second greeting, wrapped in the body rig. Starts and ends neutral.

### FRONT_FIN_LIFT_LEFT

Lift image-left fin. Channels: body, fin_left, fin_right, fin_lower, fin_dorsal, mouth, gaze, blink, cheerful.
Transitions: control_blend, hard_cut.
- Isolated image-left fin wave inside the greeting's tested angle, bend and flex. Other fins hold neutral.

### FRONT_FIN_LIFT_RIGHT

Lift image-right fin. Channels: body, fin_left, fin_right, fin_lower, fin_dorsal, mouth, gaze, blink, cheerful.
Transitions: control_blend, hard_cut.
- Image-right lift with its own timing, not a mirror. Stays inside the tested fin ranges.

### SIDE_SWIM_GENTLE

Side gentle swim. Channels: swim_deform.
Transitions: hard_cut.
- Accepted side-view puppet swim. Not a turn into the front rig.
- Tempo comparison was not run on the side puppet.
- Instancing duplicates the rear chain and rewrites comp() expressions.

### SIDE_SWIM_NATURAL

Side natural swim. Channels: swim_deform.
Transitions: hard_cut.
- Accepted side-view puppet swim. Not a turn into the front rig.
- Tempo comparison was not run on the side puppet.
- Instancing duplicates the rear chain and rewrites comp() expressions.

### SIDE_SWIM_MUSICAL

Side musical swim. Channels: swim_deform.
Transitions: hard_cut.
- Accepted side-view puppet swim. Not a turn into the front rig.
- Tempo comparison was not run on the side puppet.
- Instancing duplicates the rear chain and rewrites comp() expressions.

### DANCE_BOUNCE

Bounce. Channels: body, fin_left, fin_right, fin_lower, fin_dorsal, mouth, gaze, blink, cheerful.
Transitions: control_blend, hard_cut.
- Safe musical retiming is 100 to 140 BPM against the 120 BPM native timing.
- Blink pulses keep their authored frame length when the tempo changes.
- Mouth indexes are hold keys and do not blend.
- No front-view tail.
- Starts and ends on the neutral pose.

### DANCE_SWAY

Sway. Channels: body, fin_left, fin_right, fin_lower, fin_dorsal, mouth, gaze, blink, cheerful.
Transitions: control_blend, hard_cut.
- Safe musical retiming is 100 to 140 BPM against the 120 BPM native timing.
- Blink pulses keep their authored frame length when the tempo changes.
- Mouth indexes are hold keys and do not blend.
- No front-view tail.
- Four-beat sway. Starts and ends neutral.

### DANCE_LEAN_LEFT

Lean left. Channels: body, fin_left, fin_right, fin_lower, fin_dorsal, mouth, gaze, blink, cheerful.
Transitions: control_blend, hard_cut.
- Safe musical retiming is 100 to 140 BPM against the 120 BPM native timing.
- Blink pulses keep their authored frame length when the tempo changes.
- Mouth indexes are hold keys and do not blend.
- No front-view tail.
- Image-left lean. Not a mirror of the right lean.

### DANCE_LEAN_RIGHT

Lean right. Channels: body, fin_left, fin_right, fin_lower, fin_dorsal, mouth, gaze, blink, cheerful.
Transitions: control_blend, hard_cut.
- Safe musical retiming is 100 to 140 BPM against the 120 BPM native timing.
- Blink pulses keep their authored frame length when the tempo changes.
- Mouth indexes are hold keys and do not blend.
- No front-view tail.
- Different timing from the left lean.

### DANCE_FIN_GREETING

Dance fin greeting. Channels: body, fin_left, fin_right, fin_lower, fin_dorsal, mouth, gaze, blink, cheerful.
Transitions: control_blend, hard_cut.
- Safe musical retiming is 100 to 140 BPM against the 120 BPM native timing.
- Blink pulses keep their authored frame length when the tempo changes.
- Mouth indexes are hold keys and do not blend.
- No front-view tail.
- Image-left fin wave, small smile, one blink. Returns to neutral.

### DANCE_BASIC_LOOP

Basic dance loop. Channels: body, fin_left, fin_right, fin_lower, fin_dorsal, mouth, gaze, blink, cheerful.
Transitions: control_blend, hard_cut.
- Safe musical retiming is 100 to 140 BPM against the 120 BPM native timing.
- Blink pulses keep their authored frame length when the tempo changes.
- Mouth indexes are hold keys and do not blend.
- No front-view tail.
- 16 beats. The closing key is at 8.0 seconds so the last displayed frame keeps moving into frame 0.

### DANCE_SINGING_LOOP

Singing dance loop. Channels: body, fin_left, fin_right, fin_lower, fin_dorsal, mouth, gaze, blink, cheerful.
Transitions: control_blend, hard_cut.
- Safe musical retiming is 100 to 140 BPM against the 120 BPM native timing.
- Blink pulses keep their authored frame length when the tempo changes.
- Mouth indexes are hold keys and do not blend.
- No front-view tail.
- Uses all seven mouth indexes. Loop point matches the R4 singing loop.

## Library limits

- Front and side rigs stay separate. A view change is a hard cut.
- Mouth selection is discrete.
- DANCE_PHASE shifts body controls only.
- Blink timing is preserved across 100, 120 and 140 BPM instead of being stretched.
- Safe front retiming is playback rate 0.83 to 1.17.
- Closed-gaze residual, iris contact, fin-root edges and combined bend-plus-flex curvature remain from the accepted rigs.
