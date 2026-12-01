"""Place existing front-rig actions on an absolute beat grid.

Beat 0 of the BS01-B02 builder is composition time 0. Song beats are not.
This adapter converts absolute beat timestamps to clip frames with signed
half-up rounding, then asks the builder for those frames directly. Playback
is retimed from 120 BPM by one constant rate. Blink actions stay at rate 1.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import contract
import dance_cues


NATIVE_BPM = 120.0
TARGET_BPM = 115.0016
RATE_MIN = 0.83
RATE_MAX = 1.17
CLIP_FRAMES = 750
BLEND_FRAMES = 6
FIN_CHANNELS = ["fin_left", "fin_right", "fin_lower", "fin_dorsal"]
BODY_CHANNELS = ["body"]

# Impact keys copied from the authored dance actions. The peak is the key,
# because those keys use zero-speed ease.
IMPACTS = {
    "DANCE_BOUNCE": {"source_frame": 12, "duration_frames": 30, "control": "BODY_Y", "value": -44.0},
    "DANCE_SWAY": {"source_frame": 22, "duration_frames": 60, "control": "BODY_X", "value": 42.0},
    "DANCE_LEAN_LEFT": {"source_frame": 22, "duration_frames": 45, "control": "BODY_ROTATION", "value": -7.5},
    "DANCE_LEAN_RIGHT": {"source_frame": 20, "duration_frames": 45, "control": "BODY_ROTATION", "value": 8.0},
}

BODY_KEYS = {
    "DANCE_BOUNCE": {
        "BODY_Y": [(0, 0.0), (4, 10.0), (12, -44.0), (22, 4.0), (29, 0.0)],
        "BODY_SQUASH_AMOUNT": [(0, 0.0), (4, 0.6), (12, -0.4), (22, 0.25), (29, 0.0)],
        "BODY_SCALE": [(0, 100.0), (4, 99.3), (12, 100.8), (22, 99.8), (29, 100.0)],
    },
    "DANCE_SWAY": {
        "BODY_X": [(0, 0.0), (6, -10.0), (22, 42.0), (30, 8.0), (38, -40.0), (54, 8.0), (59, 0.0)],
        "BODY_ROTATION": [(0, 0.0), (22, 1.6), (38, -1.4), (59, 0.0)],
    },
    "DANCE_LEAN_LEFT": {
        "BODY_ROTATION": [(0, 0.0), (8, 1.8), (22, -7.5), (32, -6.2), (44, 0.0)],
        "BODY_X": [(0, 0.0), (8, 6.0), (24, -16.0), (34, -12.0), (44, 0.0)],
    },
    "DANCE_LEAN_RIGHT": {
        "BODY_ROTATION": [(0, 0.0), (6, -1.2), (20, 8.0), (34, 5.5), (44, 0.0)],
        "BODY_X": [(0, 0.0), (6, -4.0), (22, 18.0), (36, 10.0), (44, 0.0)],
    },
}

# Body phrases. The beat index is looked up in the cue table; frames are not
# hardcoded. Five dance/body/fin actions: sway, bounce, both leans, basic loop.
BODY_PLAN = [
    ("Intro sway", "DANCE_SWAY", 13, 75),
    ("Vocal lean right", "DANCE_LEAN_RIGHT", 18, 85),
    ("Vocal bounce", "DANCE_BOUNCE", 22, 85),
    ("Vocal lean left", "DANCE_LEAN_LEFT", 26, 85),
    ("Drive bounce", "DANCE_BOUNCE", 30, 100),
    ("Drive lean left", "DANCE_LEAN_LEFT", 35, 100),
    ("Phrase lean right", "DANCE_LEAN_RIGHT", 40, 90),
    ("Phrase bounce", "DANCE_BOUNCE", 44, 90),
    ("Phrase lean left", "DANCE_LEAN_LEFT", 48, 90),
    ("Tag bounce", "DANCE_BOUNCE", 54, 80),
    ("Soft bounce", "DANCE_BOUNCE", 56, 60),
]

# Fin phrases use DANCE_BASIC_LOOP at two different source entries so the
# waves are not the same loop restart. Rests write the neutral fin pose.
FIN_PLAN = [
    {"label": "Vocal fins", "source_frame": 0, "anchor_source": 40, "beat_index": 23, "end_frame": 334},
    {"label": "Drive fins", "source_frame": 160, "anchor_source": 192, "beat_index": 33, "end_frame": 418},
    {"label": "Fin rest", "rest": True, "start_frame": 418, "end_frame": 491},
    {"label": "Second vocal fins", "source_frame": 88, "anchor_source": 104, "beat_index": 42, "end_frame": 616},
    {"label": "Late fins", "source_frame": 176, "anchor_source": 192, "beat_index": 50, "end_frame": 683},
    {"label": "Fin settle", "rest": True, "start_frame": 683, "end_frame": 750},
]

BLINKS = [
    {"label": "Blink", "peak_frame": 18},
    {"label": "Blink", "peak_frame": 300},
    {"label": "Blink", "peak_frame": 650},
]


def playback_rate(target_bpm=TARGET_BPM, native_bpm=NATIVE_BPM):
    rate = float(target_bpm) / float(native_bpm)
    if rate < RATE_MIN or rate > RATE_MAX:
        raise contract.TimingError("playback rate %.4f is outside %.2f-%.2f" % (rate, RATE_MIN, RATE_MAX))
    return rate


def round_half_up(value):
    return dance_cues.signed_half_up_frame(value, 1)


def dest_frame(start_frame, source_frame, rate, source_offset=0):
    """Destination frame of one action key. None when the key is before the offset."""
    if float(source_frame) + 0.01 < float(source_offset):
        return None
    return float(start_frame) + (float(source_frame) - float(source_offset)) / float(rate)


def align_start(target_frame, source_frame, rate, source_offset=0):
    offset = (float(source_frame) - float(source_offset)) / float(rate)
    return round_half_up(float(target_frame) - offset)


def action_duration(source_frames, rate, source_offset=0):
    span = float(source_frames) - float(source_offset)
    if span <= 0:
        raise contract.TimingError("empty source span")
    return int(math.ceil(span / float(rate) - 1e-9))


def blend_frame_count(event, fps=30):
    """Match library_support.jsx blendEvent, including the untouched legacy path."""
    if event.get("transition_frames") is not None:
        frames = int(round(float(event["transition_frames"])))
        return max(1, frames)
    beats = event.get("transition_beats") or 1
    bpm = float(event["bpm"])
    return max(4, int(round(float(beats) * fps * 60.0 / bpm)))


def selected_channels(requested, action_channels):
    """Channels an event may write. Mouth is omitted unless the request asks."""
    chosen = []
    allowed = set(action_channels)
    for name in requested:
        if name in allowed and name not in chosen:
            chosen.append(name)
    return chosen


def cue_by_beat(document, beat_index, kinds=("beat", "accent")):
    for cue in document["cues"]:
        if cue["type"] in kinds and cue["beat_index"] == beat_index:
            return cue
    raise contract.TimingError("missing beat %s" % beat_index)


def _event(action_id, label, start, duration, channels, rate, **extra):
    event = {
        "action_id": action_id,
        "label": label,
        "start_frame": int(start),
        "duration_frames": int(duration),
        "playback_rate": rate,
        "repeats": 1,
        "source_frame": int(extra.pop("source_frame", 0)),
        "channels": list(channels),
        "transition_in": extra.pop("transition_in", "control_blend"),
        "transition_frames": extra.pop("transition_frames", BLEND_FRAMES),
    }
    event.update(extra)
    return event


def body_events(document, rate):
    events = []
    for label, action_id, beat_index, intensity in BODY_PLAN:
        cue = cue_by_beat(document, beat_index)
        impact = IMPACTS[action_id]
        start = align_start(cue["clip_frame"], impact["source_frame"], rate)
        duration = action_duration(impact["duration_frames"], rate)
        peak = dest_frame(start, impact["source_frame"], rate)
        events.append(_event(
            action_id, label, start, duration, BODY_CHANNELS, rate,
            intensity=intensity,
            impact={
                "beat_index": beat_index,
                "control": impact["control"],
                "source_frame": impact["source_frame"],
                "authored_value": impact["value"],
                "intensity": intensity,
                "visible_value": round(impact["value"] * intensity / 100.0, 4),
                "target_frame": cue["clip_frame"],
                "planned_frame": round(peak, 4),
                "error_frames": round(peak - cue["clip_frame"], 4),
            },
        ))
    return events


def fin_events(document, rate):
    events = []
    for item in FIN_PLAN:
        if item.get("rest"):
            events.append(_event(
                "DANCE_SWAY", item["label"], item["start_frame"],
                item["end_frame"] - item["start_frame"], FIN_CHANNELS, 1.0,
                source_frame=0,
                note="No fin keys on this action, so the channel settles to rest.",
            ))
            continue
        cue = cue_by_beat(document, item["beat_index"])
        start = align_start(cue["clip_frame"], item["anchor_source"], rate, item["source_frame"])
        end = int(item["end_frame"])
        if end <= start:
            raise contract.TimingError("fin phrase ends before it starts: %s" % item["label"])
        peak = dest_frame(start, item["anchor_source"], rate, item["source_frame"])
        events.append(_event(
            "DANCE_BASIC_LOOP", item["label"], start, end - start, FIN_CHANNELS, rate,
            source_frame=item["source_frame"],
            impact={
                "beat_index": item["beat_index"],
                "control": "FIN_L_ANGLE",
                "source_frame": item["anchor_source"],
                "target_frame": cue["clip_frame"],
                "planned_frame": round(peak, 4),
                "error_frames": round(peak - cue["clip_frame"], 4),
            },
        ))
    return events


def blink_events():
    events = []
    for item in BLINKS:
        start = int(item["peak_frame"]) - 7
        events.append(_event(
            "FACE_BLINK", item["label"], start, 15, ["blink"], 1.0,
            transition_in="hard_cut",
            transition_frames=None,
            impact={
                "control": "BLINK_BOTH",
                "source_frame": 7,
                "target_frame": item["peak_frame"],
                "planned_frame": start + 7,
                "error_frames": 0,
                "tempo_stretched": False,
            },
        ))
    for event in events:
        event.pop("transition_frames", None)
    return events


def gaze_event():
    return _event(
        "FRONT_IDLE", "Gentle gaze", 0, CLIP_FRAMES, ["gaze"], 1.0,
        transition_in="hard_cut",
        channel_overrides={
            "gaze": {
                "interp": "ease",
                "keys": [
                    [0, {"EYE_LOOK_X": 0.25, "EYE_LOOK_Y": 0.0, "EYE_LOOK_AMOUNT": 70}],
                    [90, {"EYE_LOOK_X": 0.05, "EYE_LOOK_Y": -0.1, "EYE_LOOK_AMOUNT": 80}],
                    [300, {"EYE_LOOK_X": -0.3, "EYE_LOOK_Y": 0.0, "EYE_LOOK_AMOUNT": 70}],
                    [470, {"EYE_LOOK_X": 0.2, "EYE_LOOK_Y": -0.15, "EYE_LOOK_AMOUNT": 80}],
                    [700, {"EYE_LOOK_X": 0.0, "EYE_LOOK_Y": 0.0, "EYE_LOOK_AMOUNT": 40}],
                    [740, {"EYE_LOOK_X": 0.0, "EYE_LOOK_Y": 0.0, "EYE_LOOK_AMOUNT": 0}],
                ],
            }
        },
    )


def beat_flash_frames(document, clip_frames=CLIP_FRAMES):
    frames = []
    for cue in document["cues"]:
        if cue["type"] not in ("beat", "accent"):
            continue
        frame = int(cue["clip_frame"])
        if 0 <= frame < clip_frames:
            frames.append(frame)
    return frames


def validate_events(events, catalog_channels, clip_frames=CLIP_FRAMES):
    """Return a list of error strings. Empty means the phrase plan can be built."""
    errors = []
    spans = []
    dance_actions = []
    for event in events:
        action_id = event["action_id"]
        if action_id not in catalog_channels:
            errors.append("unknown action %s" % action_id)
            continue
        written = selected_channels(event.get("channels") or [], catalog_channels[action_id])
        if "mouth" in written or "cheerful" in written:
            errors.append("%s writes a mouth channel" % action_id)
        if action_id == "DANCE_SINGING_LOOP" and "mouth" in (event.get("channels") or []):
            errors.append("singing loop mouth was not filtered")
        rate = float(event["playback_rate"])
        if action_id == "FACE_BLINK" and abs(rate - 1.0) > 1e-6:
            errors.append("blink is tempo-stretched")
        if action_id != "FACE_BLINK" and event.get("channels") == BODY_CHANNELS:
            if rate < RATE_MIN or rate > RATE_MAX:
                errors.append("body rate out of range")
        start = int(event["start_frame"])
        end = start + int(event["duration_frames"])
        if end <= start:
            errors.append("empty %s" % action_id)
        if end > clip_frames:
            errors.append("%s ends at %d" % (action_id, end))
        impact = event.get("impact")
        if impact and abs(float(impact["error_frames"])) > 0.51:
            errors.append("%s peak error %.3f" % (event["label"], impact["error_frames"]))
        if impact and impact.get("planned_frame") is not None and event.get("transition_frames"):
            if float(impact["planned_frame"]) < start + float(event["transition_frames"]):
                errors.append("%s peak falls inside the blend" % event["label"])
        for channel in written:
            spans.append((channel, start, end, event["label"]))
        if action_id.startswith("DANCE_") or action_id.startswith("FRONT_FIN_"):
            if action_id not in dance_actions:
                dance_actions.append(action_id)
    for index, left in enumerate(spans):
        for right in spans[index + 1:]:
            if left[0] != right[0]:
                continue
            if left[2] <= right[1] or right[2] <= left[1]:
                continue
            errors.append("overlap %s %s / %s" % (left[0], left[3], right[3]))
    if not 3 <= len(dance_actions) <= 5:
        errors.append("dance action count %d %s" % (len(dance_actions), dance_actions))
    return errors


def catalog_channels(library_document):
    return {action["id"]: action["channels"] for action in library_document["actions"]}


def build_request(document, library_document, project_path=None):
    rate = playback_rate(document["tempo"]["bpm"], NATIVE_BPM)
    events = []
    events.extend(body_events(document, rate))
    events.extend(fin_events(document, rate))
    events.append(gaze_event())
    events.extend(blink_events())
    errors = validate_events(events, catalog_channels(library_document))
    if errors:
        raise contract.TimingError("choreography failed: " + "; ".join(errors))
    flashes = beat_flash_frames(document)
    partial = [
        cue["beat_index"] for cue in document["cues"]
        if cue["type"] in ("beat", "accent") and (cue["partial_start"] or cue["partial_end"])
    ]
    return {
        "id": "BS02C_DANCE_PILOT",
        "mode": "front_rig",
        "fps": 30,
        "bpm": document["tempo"]["bpm"],
        "native_bpm": NATIVE_BPM,
        "playback_rate": rate,
        "duration_frames": CLIP_FRAMES,
        "review_labels": True,
        "beat_pip": True,
        "beat_flash_frames": flashes,
        "rest_mouth": True,
        "clear_channels": [
            "body", "fin_left", "fin_right", "fin_lower", "fin_dorsal",
            "gaze", "blink", "mouth", "cheerful",
        ],
        "project": project_path,
        "framing": {"scale": 86, "position": [960, 616], "anchor": [1800, 1200]},
        "clip": document["clip"],
        "partial_beats_preserved": partial,
        "dance_actions": ["DANCE_SWAY", "DANCE_BOUNCE", "DANCE_LEAN_LEFT", "DANCE_LEAN_RIGHT", "DANCE_BASIC_LOOP"],
        "mouth_policy": "MOUTH_INDEX stays at rest 0. No mouth channel is written. DANCE_SINGING_LOOP is not used.",
        "blink_policy": "FACE_BLINK plays at rate 1 so the closed peak keeps its authored width.",
        "phase_policy": "Events use clip frames from absolute beat timestamps. The builder's beat-zero-at-time-zero formula is not used for placement.",
        "bs02d_contract": {
            "apply_channels": ["body", "fin_left", "fin_right", "fin_lower", "fin_dorsal"],
            "optional_channels": ["gaze", "blink"],
            "do_not_change": ["MOUTH_INDEX"],
            "source": "This request plus scripts/after_effects/library_support.jsx. Replay it on a copy of the B1 rig and do not write mouth keys.",
        },
        "events": events,
    }


def preblend_keys(request):
    """Body and fin keys before the builder's blend pass. Blend adds transition keys."""
    rate = float(request["playback_rate"])
    rows = []
    for event in request["events"]:
        if event["action_id"] not in BODY_KEYS:
            continue
        if "body" not in event["channels"]:
            continue
        for control, keys in BODY_KEYS[event["action_id"]].items():
            for source_frame, value in keys:
                frame = dest_frame(event["start_frame"], source_frame, rate, event.get("source_frame") or 0)
                if frame is None or frame < -0.0005 or frame > event["start_frame"] + event["duration_frames"] + 0.05:
                    continue
                rows.append({
                    "channel": "body",
                    "control": control,
                    "clip_frame": round(frame, 4),
                    "clip_seconds": round(frame / 30.0, 6),
                    "value": value,
                    "interpolation": "ease",
                    "event": event["label"],
                    "blend": "not_yet_applied",
                })
    return rows


def main():
    parser = argparse.ArgumentParser(description="Write the BS02-C choreography request")
    parser.add_argument("--cues", required=True)
    parser.add_argument("--library", default="library/action_library.json")
    parser.add_argument("--out", required=True)
    parser.add_argument("--project", default=None)
    args = parser.parse_args()
    cues = json.loads(Path(args.cues).read_text(encoding="utf-8"))
    library = json.loads(Path(args.library).read_text(encoding="utf-8"))
    request = build_request(cues, library, args.project)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / "choreography_request.json").write_text(json.dumps(request, indent=2) + "\n", encoding="utf-8")
    (out / "planned_controls.json").write_text(
        json.dumps({"keys": preblend_keys(request), "note": "Pre-blend body keys. The After Effects builder adds blend keys and copies fin keys from the rig."}, indent=2) + "\n",
        encoding="utf-8",
    )
    impacts = [event["impact"] for event in request["events"] if event.get("impact")]
    print(json.dumps({"events": len(request["events"]), "impacts": impacts, "flashes": len(request["beat_flash_frames"])}, indent=2))


if __name__ == "__main__":
    main()
