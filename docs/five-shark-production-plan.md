# Five-shark production plan

This note records the user's song sequence and the rig rules for a later production pass. It does not contain measured section times or lyrics. The Blue Shark clip in BS02-D-R1 is a development prototype on the existing front rig. It is not Daddy Shark's verse, and it does not assign the other four characters.

## User-assigned sequence

The order and colors are assigned by the user. They are roles, not timestamps.

| Order | Character | Color | Character id |
| --- | --- | --- | --- |
| 1 | Baby Shark | yellow | `baby_shark` |
| 2 | Mommy Shark | purple | `mommy_shark` |
| 3 | Daddy Shark | blue | `daddy_shark` |
| 4 | Grandma Shark | orange | `grandma_shark` |
| 5 | Grandpa Shark | green | `grandpa_shark` |
| 6 | All together | all five | every id above |

Blue Shark is Daddy Shark when the full song is produced. The present Blue Shark artwork stays the prototype. Do not recolor it to stand in for another character. The other four characters need their own original art. That inventory is a later milestone. Do not build those rigs in this pass.

## Performance rules

Each shark sings its own part. A shark who is on screen but not assigned to sing that section keeps an independent body, fin, gaze, and blink, and a resting mouth. A backing vocal is an explicit assignment on that section. It is not implied by a loud band in the mix.

The finale can have all five singing together. Dance timing stays individual even when the singing is coordinated. Do not copy one body's keys onto the other four.

A future song-role map has to name the section, the lead and backing singer ids, and the absolute start and end. Those times have to be measured and checked. Do not divide the song into six equal parts. Do not treat a window of acoustic energy as a character's verse. Do not invent lyrics.

Mouth, body, fin, gaze, and blink are separate tracks. A mouth hold never writes the body, and a dance pass never clears the mouth.

## Schema

`examples/five_shark_role_assignment.example.json` is a synthetic document. Its clock starts at 0 and is labeled `timing_source: synthetic_example`. `scripts/audio/production_roles.py` checks the character order, the singer ids, the resting mouth for a visible non-singer, backing vocals, the five independent tracks, and one finale where all five lead and the dance stays individual.

The checker rejects stored lyrics and any document that claims `song_timestamps: true`. Real measured times stay outside Git until a later milestone says otherwise.
