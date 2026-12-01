"""Encode the BS02-D clean and review movies from rendered frames.

The review picture is the clean frame with a timecode, the B1 mouth index,
the active C dance labels, and the C beat flash. It does not create cues.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "audio"))
import merge_pilot
import render_dance_review as review
import vocal_pilot


WIDTH = 1920
HEIGHT = 1080


def draw_review(image, frame, events, flashes, accents, mouth_index):
    frame_image = image.copy()
    draw = ImageDraw.Draw(frame_image)
    if frame in flashes or (frame - 1) in flashes:
        draw.rectangle(review.PIP_BOX, fill=review.PIP_COLOR)
    font = draw_review.font
    small = draw_review.small
    absolute = 5.0 + frame / 30.0
    minutes = int(absolute // 60)
    seconds = absolute - minutes * 60
    timecode = "%02d:%06.3f   frame %03d   song %.3fs" % (minutes, seconds, frame, absolute)
    body = " / ".join(review.active_labels(events, frame, {"body"})) or "body rest"
    fins = " / ".join(review.active_labels(events, frame, {"fin_left", "fin_right", "fin_lower", "fin_dorsal"})) or "fins rest"
    draw.rectangle((0, HEIGHT - 118, WIDTH, HEIGHT), fill=(233, 233, 230))
    draw.text((24, HEIGHT - 108), timecode, fill=(20, 24, 28), font=font)
    draw.text((24, HEIGHT - 70), "BODY  " + body, fill=(20, 24, 28), font=small)
    draw.text((720, HEIGHT - 70), "FINS  " + fins, fill=(20, 24, 28), font=small)
    draw.text((1380, HEIGHT - 70), "MOUTH  %d" % int(mouth_index), fill=(20, 24, 28), font=small)
    accent = None
    for cue in accents:
        if abs(frame - int(cue["clip_frame"])) <= 1:
            accent = cue
            break
    if accent is not None:
        draw.text((24, 24), "ACCENT  beat %s   strength %.2f" % (accent["beat_index"], float(accent["strength"])), fill=(20, 24, 28), font=font)
    return frame_image


draw_review.font = review.load_font(28)
draw_review.small = review.load_font(22)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--frames", required=True)
    parser.add_argument("--cues", required=True)
    parser.add_argument("--choreography", required=True)
    parser.add_argument("--merge-request", required=True)
    parser.add_argument("--audio", required=True)
    parser.add_argument("--clean", required=True)
    parser.add_argument("--review", required=True)
    args = parser.parse_args()
    cues = json.loads(Path(args.cues).read_text(encoding="utf-8"))
    choreography = json.loads(Path(args.choreography).read_text(encoding="utf-8"))
    merge_request = json.loads(Path(args.merge_request).read_text(encoding="utf-8"))
    flashes = set(int(frame) for frame in choreography["beat_flash_frames"])
    accents = [cue for cue in cues["cues"] if cue["type"] == "accent"]
    states = merge_pilot.replay_holds(merge_request["mouth_keys"], merge_request["frames"])
    frames = [Path(args.frames) / ("frame_%04d.png" % index) for index in range(len(states))]
    missing = [path for path in frames if not path.is_file()]
    if missing:
        raise SystemExit("missing %d frames, first %s" % (len(missing), missing[0]))
    audio = vocal_pilot.decode_pcm(args.audio)
    expected = len(states) * (vocal_pilot.SR // 30)
    if audio.shape[0] != expected:
        raise SystemExit("audio samples %d" % audio.shape[0])
    clean_lag = review.corrected_audio(audio, args.audio, args.clean, frames, None)

    def paint(image, index, _events=choreography["events"], _flashes=flashes, _accents=accents, _states=states):
        return draw_review(image, index, _events, _flashes, _accents, _states[index])

    review_lag = review.corrected_audio(audio, args.audio, args.review, frames, paint)
    print("clean_lag %d review_lag %d flashes %d" % (clean_lag, review_lag, len(flashes)))


if __name__ == "__main__":
    main()
