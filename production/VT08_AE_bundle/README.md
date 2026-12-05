# VT08-AE-01 — transparent character animation assembly

The new pipeline is **video-derived motion + editable AE composition**, not legacy After Effects rigging. This source bundle contains the seven Mommy clips, original soundtrack, the approved F2 timing and tracking, mouth sprite generator, an editable AE builder, and the approved comparison previews. All paths are relative to this bundle. Keep it together permanently. Original source media is not tracked in Git.

1. Extract the ZIP into `~/projects/babyshark/production/`.
2. Have local Mac Codex execute `CODEX_TASK.md` in the extracted `VT08_AE_bundle` directory. It runs `tools/prepare_media.py` to create ProRes 4444 straight-alpha footage, then `build_sharks.jsx` in an empty AE project. The output is `BabyShark_VT08_AE01.aep`.
3. Open `MUSIC_VIDEO_MASTER | add background below sharks`. The two character layers are transparent; add final backgrounds/bubbles below them only when ready. The full master includes the original song once, with the prepared first-two-character work area. Daddy/Grandma/Grandpa are not implemented.

## Important status
- Python manifest generation checked 399 F2 source frame selections, original mouth states, positions and scales with zero difference. The review JPEG is the Python reconstruction over a checkerboard, not an AE render. A separate 12-frame ProRes 4444 sample was encoded and decoded successfully: alpha range 0–255, mean absolute 8-bit alpha error 0.000169. See `qa/alpha_encoder_sample_test.json`.
- `qa/prepare_report.json` initially records a manifest-only run: the local media encoding and AE build/reopen/render still need to be executed. The generated alpha video assets are intentionally not duplicated in this source ZIP; `tools/prepare_media.py` creates them locally.
- Yellow is an approximate matte extraction from the flattened approved VT06 reference. Raw Yellow videos and VT06 source maps were not available here. It has baked mouth movement/scene positioning and potential edge contamination; replace with independently keyed original source shots before production. No extra Grok generation is needed if source assets can be recovered.
- The previously approved F2 mouth timing is preserved but is provisional beat-grid lip-sync, not measured individual phonemes. AE color/alpha processing and character handoff require actual local render QA.

## Directory contents
`source/` originals, original song, reference MP4s; `data/` approved frame maps, tracking, AE manifest; `tools/` deterministic Python media preparation; `media/` editable mouth PNG sprites and locally generated alpha videos; `qa/` preparation report and checkerboard review; `build_sharks.jsx` AE builder; `CODEX_TASK.md` local execution/validation instructions.
