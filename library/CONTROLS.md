# Blue Shark library controls

The library reuses the accepted front rig (`FACIAL_CONTROL`, `FIN_CONTROL`, `BODY_CONTROL`) and the accepted side swim puppet. It does not add anatomy. Front and side stay separate. A view change is a hard cut.

Frame rate is 30 fps. At 120 BPM one beat is 15 frames.

## Body

`BODY_CONTROL` is a guide null on the 3600×2400 body comp. `SHARK_RIG` does not collapse transformations. The anchor is `(1204, 932)`. Rest position is `[1804, 1332]`.

| Slider | Range | Notes |
| --- | --- | --- |
| `BODY_X` | −80 to 80 | Positive moves image-right. |
| `BODY_Y` | −90 to 40 | Positive moves down. |
| `BODY_ROTATION` | −12 to 12 | Positive is clockwise. |
| `BODY_SCALE` | 96 to 104 | Percent. |
| `BODY_SQUASH_AMOUNT` | −2 to 2 | Kept small. Do not push squash for performance. |
| `DANCE_INTENSITY` | 0 to 100 | Scales body offsets. 100 is the authored dance. |
| `DANCE_PHASE` | frames | Shifts body sliders only. Fins and the face do not follow it. |
| `USE_BODY_OVERRIDE` | 0 or 1 | 0 uses the keyframed dance. 1 uses the override sliders below. |
| `BODY_X_OVERRIDE`, `BODY_Y_OVERRIDE`, `BODY_ROTATION_OVERRIDE`, `BODY_SCALE_OVERRIDE`, `BODY_SQUASH_OVERRIDE` | same clamps | Held pose when the override is on. |

`USE_BODY_OVERRIDE` at 0 is the R4 expression. The neutral review must stay pixel-identical to R4.

## Face

`FACIAL_CONTROL` lives on the art comp.

| Slider | Range | Notes |
| --- | --- | --- |
| `MOUTH_INDEX` | 0–6 hold | Seven original mouths. Do not interpolate through unused indexes. |
| `EYE_LOOK_X` | −1 to 1 | Image-left is negative. |
| `EYE_LOOK_Y` | −1 to 1 | Negative is up. Downward gaze is limited by the accepted eye rig. |
| `EYE_LOOK_AMOUNT` | 0 to 100 | 100 is a full tested gaze. |
| `BLINK_BOTH`, `BLINK_LEFT`, `BLINK_RIGHT` | 0 to 100 | A blink is about five frames around the closed peak. |
| `CHEERFUL_EYES` | 0 to 100 | Crossfades the existing cheerful contours. |

Nine gaze directions are the tested pairs of X and Y in {−1, 0, 1}. The catalog actions expose left, right, up, and down. The diagonals stay on the sliders.

`CHANNEL_ROUTING` is a guide null. Its `USE_*` sliders default to 0, which returns the art slider's own keys. Playback does not need a script.

## Fins

`FIN_CONTROL` on the art comp. Dance stays near angle ±8, bend ±12, flex ±6. Do not drive bend and flex to their limits together.

| Slider | Hard range |
| --- | --- |
| `FIN_L_ANGLE`, `FIN_R_ANGLE` | −12 to 16 |
| `FIN_L_BEND`, `FIN_R_BEND` | −22 to 22 |
| `FIN_L_FLEX`, `FIN_R_FLEX` | −14 to 14 |
| `LOWER_FIN_L`, `LOWER_FIN_R` | the accepted fin-rig range |
| `DORSAL_SWAY` | the accepted fin-rig range |

`FRONT_SWIM_GENTLE` keeps the original sine expressions on those sliders. The timeline builder samples them onto the performance rig. It does not wrap the sine in another expression.

## Side swim

`SWIM_CONTROL` on the rear comp: `TAIL_AMPLITUDE`, `TAIL_DEPTH`, `SWIM_SPEED`, `BODY_SWAY`, `BODY_BOB`.

| Preset | Tail | Depth | Sway | Bob |
| --- | --- | --- | --- | --- |
| Gentle | 11 | 12 | 0.35 | 1.2 |
| Natural | 20 | 20 | 0.6 | 2 |
| Musical | 28 | 28 | 0.85 | 3 |

`ROOT_CONTROL` reads `comp("<rear name>").layer("SWIM_CONTROL")`. Duplicating a swim comp remaps that name. Do not tempo-scale the side puppet. Its safe playback rate is 1.

## Channels

The timeline builder owns these channels: `body`, `fin_left`, `fin_right`, `fin_lower`, `fin_dorsal`, `mouth`, `gaze`, `blink`, `cheerful`. `swim_deform` is catalog-only. Two events may overlap only when their channels do not.

Body, fins, and gaze can ease from the previous pose. Mouth, blink, and cheerful snap.

## Review framing

Review comps are 1920×1080. The front character uses the anchor and scale in `library/framing.json`. The master body comps stay at 3600×2400. `QA_NEUTRAL_MATCH` is not reframed. Labels and the beat pip are review-only. Transparent exports have neither.
