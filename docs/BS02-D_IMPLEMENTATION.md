# BS02-D combined singing and dance

This stage places the approved BS02-B1 mouth holds on a private copy of the BS02-C dance. The dance keys, expressions, gaze, blinks, and fin motion stay as they are. Nothing in this stage rebuilds the choreography, designs new art, or retimes the mouth.

B1 is the mouth source. B2 is not read. The mouth indices are acoustic holds, not confirmed phonemes. The dance remains a technical candidate whose energy is still for a person to judge.

## Merge

`scripts/audio/merge_pilot.py` expands the mouth event table to one integer index per frame, then keeps a hold only where the index changes. Replaying those holds must reproduce every frame. The request writes `MOUTH_INDEX` only. A request that sets `clear_channels` or `rest_mouth` is rejected, because the dance builder's clear list includes the mouth.

The writable project must be named `BlueShark_CombinedPilot.aep` and must sit in `output/BS02-D` or `output/BS02-D.staging`. These filenames are refused even inside that directory:

- `BlueShark_AnimationLibrary.aep`
- `BlueShark_SingingPilot.aep`
- `BlueShark_SingingRefined.aep`
- `BlueShark_DancePilot.aep`

`scripts/after_effects/merge_singing_dance.jsx` is the only After Effects entry. `sample_b1` and `sample_c` open the singing and dance projects, write samples, and close without saving. `merge` opens the private copy, checks that footage is present, writes hold keys at frame/30, and checks that every other sampled control still has the same keys, ease, and expression. `render` writes PNG frames and does not save.

`USE_MOUTH` stays off, so the displayed mouth is the `MOUTH_INDEX` slider. The routing expression is left in place. The script records any time remap or non-100% stretch instead of removing it.

## Picture and sound

`scripts/qa/mouth_register.py` maps a rest-pose crop through the current shark transform and the character placement. After Effects rotation is clockwise in a y-down frame. The classifier compares that registered crop with the seven mouth stills. A frame with a small gap between the nearest stills stays unknown. It is not forced into a class.

`scripts/qa/render_combined_review.py` encodes the clean movie and one review movie from the same frames. The review draws the clip frame, the absolute song time, the mouth index, the active dance labels, and the dance beat flash. The soundtrack is one excerpt of the master resolved by `vocal_pilot.find_audio`, checked against `vocal_pilot.MASTER_SHA256`. The excerpt is absolute decoded time from 5.000 seconds inclusive to 30.000 seconds exclusive: 1,102,500 samples per channel at 44100 Hz. It is not time-stretched, and the voice stem is not mixed in.

`scripts/qa/qa_combined_pilot.py` compares all 750 frames. Mouth values must match B1. Non-mouth samples and key ease must match the fresh dance sample within 1e-5. The archived dance CSV is only a 3-decimal cross-check.

## Tests

`python3 scripts/audio/test_merge_pilot.py` covers protected paths, discrete holds, a full 750-frame replay, mouth writes that leave other channels alone, independent non-mouth values, the clear-channel guard, and the excerpt sample bounds.

`python3 scripts/qa/test_mouth_register.py` covers the rest-pose round trip.

Technical passage of those checks is not artistic approval.
