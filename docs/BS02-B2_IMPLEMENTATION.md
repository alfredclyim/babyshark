# BS02-B2 phrase-aware singing

This stage refines the BS02-B1 acoustic mouth pilot. It keeps the same front-view pose, framing, and master-excerpt soundtrack. It changes mouth hold keys only. It does not dance, redesign the character, or add artwork.

The result is a phrase-aware acoustic candidate. `text` and `phoneme` stay null unless a person supplies lyrics. Local transcription from the earlier review was not adopted, and this stage does not fetch a lyric sheet. Confirmed phonetic cues stay at zero until a person marks them.

## Timing

`scripts/audio/refine_phrasing.py` reads the isolated voice stem and writes hold keys for the existing mouth indices. The picture is not driven by the voice stem. The master excerpt stays on the absolute decoded clock. Visible speech may begin up to two frames early. The audio file is not shifted.

The phrase mask is separate from the BS02-B1 voiced flag. Both start from the vocal-band envelope. The phrase mask uses a higher floor, a lower release, drops blips shorter than 90 ms, and fills holes shorter than 180 ms. A long gap stays outside the phrase and becomes the closed rest shape.

Inside a phrase, a dip of at least three frames below the closure level is a real closure on the closed mouth. A two-frame dip is a short articulation on the narrow mouth, not a new rest. A one-frame dip stays with the surrounding vowel. A quiet blip separated from the next note by a gap does not open the mouth. Anticipation may then open the real note by one frame, or by two frames when the note starts from rest and the rise is sharp.

A short note uses one class, taken from its louder half. A note near an openness boundary can keep the previous vowel instead of flickering. A longer note is median-filtered, then short class runs are absorbed. The class that stays is the one with the highest product of mean energy and length. A quieter stretch with different brightness does not replace that vowel. A later crest can change the shape only when it is louder, lasts several frames, and is a clearly more open class. A short narrow approach before an open vowel can remain an attack. Nothing in this rule forces the widest mouth into the timeline for variety. The downturn index stays unused without frown evidence.

Adjacent events with the same index and kind become one hold. One-frame events are absorbed. Every frame of the 750-frame pilot is covered. Keys are integer indices with hold interpolation.

`cue_changes.csv` records, for each B1 cue, whether B2 kept it, replaced it, or split it, and why. An editable `mouth_events.csv` round-trips through the same fields. Synthetic tests cover hysteresis, phrase gaps, one-frame and two-frame dips, short approaches, long holds, anticipation limits, the quiet-tail case, key conversion, and the CSV edit.

## Picture

`scripts/qa/prepare_singing_refined.py` copies the accepted B1 project to a new file and writes the key list. `scripts/after_effects/build_singing_refined.jsx` opens only that copy. It replaces `MOUTH_INDEX`, relinks the master excerpt to `output/BS02-B2/audio/master_excerpt.wav`, and renders 1920x1080 PNG frames. It does not save the library project or the B1 project. Body, fin, gaze, and blink controls are checked before the save.

`scripts/qa/render_singing_comparison.py` encodes `SINGING_REFINED.mp4` and `B1_B2_COMPARISON.mp4`. Both are 1920x1080, 30 fps, and 750 frames. The comparison places B1 and B2 at half scale in one frame, draws the voice envelope and both index strips, and carries one master excerpt. It does not concatenate the two soundtracks.

`scripts/qa/qa_singing_refined.py` classifies all 750 lossless frames against the seven mouth stills, compares the area outside the mouth with the neutral still, and checks soundtrack lag by decoded correlation. `scripts/qa/package_singing_refined.py` writes the reports and the Desktop review zip. The zip has no project file and no audio master.

There is no optional blink, gaze, or body pass in this package. Those controls stay at the B1 still pose so the comparison is the mouth.
