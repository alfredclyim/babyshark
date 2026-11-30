# BS01-B01 — preliminary evidence; visual review gate not ready

B01 is incomplete and has not passed QA. The front master and preliminary AE project are local working artifacts, not an approved performance rig. No BS02 work was started.

## Artwork

Illustrator 28.7.1 reopened `BlueShark_Front_Master.ai`: one 600 × 400 pt artboard, 14 layers, 139 page items, zero inventory errors or depth truncations. It retains seven matched original body/mouth pairs, with only the neutral smile pair visible. The original source was not intentionally saved. The seven independent 2400 × 1600 transparent body and mouth PNG pairs use a shared canvas.

At 4×, compositing each exported mouth over its matching body produced exactly the same alpha as the corresponding Illustrator prepared composite; 194–343 pixels differed in RGB by at most one channel value. Comparison against source exports found 55,984–207,788 changed pixels and 5,325–9,439 changed alpha pixels; the maximum source/prepared channel differences have not been investigated. These are not pixel-identical and do not establish mesh-point equivalence. See `artwork_metrics.json` and `original_prepared_comparison.png`.

## AE prototype

`BS01-B01_BlueShark_Front.aep` is an editable, preliminary AE 2026 project with separate original mouth layers and matched body variants, `MOUTH_INDEX`, `BODY_BOB`, `BODY_TILT`, `DANCE_SPEED`, `DANCE_AMPLITUDE`, and `ROOT_POSITION`. Idle, singing, and preliminary dance and happy compositions were rendered at 600 × 400, 30 fps. The dance and happy tests use whole-character movement; they do not implement fin performance or a verified return to neutral. The preliminary animation does not include breathing.

**QA failure:** the matched source body copies have different dimensions. The singing animation switches entire bodies with the mouths; this visibly changes the head/eyes and outline. Adjacent-frame differences above 25 channel values peaked at 18,905 pixels at frame 18, corresponding to a mouth/body switch. This fails no-body-flicker and stable facial registration. Do not use it as an approved mouth rig.

All 390 rendered test frames were scanned at alpha > 128. A binary hole-fill test found no fully enclosed alpha holes at that threshold; this does not test open-edge cracks, antialiased pinholes, compositing seams, or prove visual quality. No full-speed playback assessment or verified loop-boundary assessment was completed. The idle and dance expressions are periodic in principle but their boundaries were not independently verified.

Eye and pupil extraction, reversible blink, fin isolation and gap tests, eye look, fin gestures, FRONT_LOOK, FRONT_BLINK, FRONT_HELLO, the finished performance, 1080p rendering and full visual QA remain incomplete. No independent eye, blink or fin controls are exposed in the prototype. Original front-view inventory lists separate candidate meshes and paths but does not prove that they can move without exposing gaps. No gradient meshes were intentionally cut or rebuilt.

## Preservation and next work

The 11 original Illustrator source SHA-256 checks matched `output/source_sha256.txt`; the R3 AEP SHA-256 matched its pre-work copy. AI/AEP/media outputs remain ignored by Git. Finish by testing a single stable body with geometrically registered original mouths, testing fin/eye isolation and derived blink treatment, then build and evaluate the missing animations, 1080p performance, and every-frame visual QA before requesting B01 visual review.
