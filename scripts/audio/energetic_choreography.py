"""Energetic front-rig dance on an existing beat grid.

The body shapes are the authored BS01-B02 dance actions. Fin motion uses the
basic-loop channels, with angle and timing carrying the energy and bend/flex
held inside the dance-safe curvature cap. Mouth and blink are never written.

Section loudness comes from the cue table's voice, drum, and bass levels.
Those windows are acoustic ranges for this pilot. They are not character verses.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import dance_choreography


FPS = 30
CLIP_FRAMES = 750
PROJECT_NAME = "BlueShark_EnergeticPilot.aep"
STAGE_DIRS = ("BS02-D-R1", "BS02-D-R1.staging")
PROTECTED_NAMES = (
    "BlueShark_AnimationLibrary.aep",
    "BlueShark_SingingPilot.aep",
    "BlueShark_SingingRefined.aep",
    "BlueShark_DancePilot.aep",
    "BlueShark_CombinedPilot.aep",
)
DANCE_ACTIONS = (
    "DANCE_SWAY",
    "DANCE_BOUNCE",
    "DANCE_LEAN_LEFT",
    "DANCE_LEAN_RIGHT",
    "DANCE_BASIC_LOOP",
)
FORBIDDEN_CONTROLS = (
    "MOUTH_INDEX",
    "BLINK_BOTH",
    "BLINK_LEFT",
    "BLINK_RIGHT",
)

# Expression clamps are wider than these authoring caps. Downward travel stays
# smaller than the upward travel because the rest pose sits near the lower frame.
CLAMPS = {
    "BODY_X": (-64.0, 64.0),
    "BODY_Y": (-76.0, 13.0),
    # Clockwise past 9 degrees cuts the lower fin on this framing. Counterclockwise
    # still has room, so the negative side stays at the expression ceiling.
    "BODY_ROTATION": (-12.0, 9.0),
    "BODY_SCALE": (99.0, 101.4),
    "BODY_SQUASH_AMOUNT": (-0.85, 0.95),
    "FIN_L_ANGLE": (-12.0, 13.0),
    "FIN_R_ANGLE": (-12.0, 13.0),
    "FIN_L_BEND": (-8.6, 10.0),
    "FIN_R_BEND": (-6.1, 8.6),
    "FIN_L_FLEX": (-3.3, 3.3),
    "FIN_R_FLEX": (-3.1, 3.1),
    "LOWER_FIN_L": (-3.4, 3.4),
    "LOWER_FIN_R": (-2.8, 2.8),
    "DORSAL_SWAY": (-2.5, 2.5),
    "EYE_LOOK_X": (-1.0, 1.0),
    "EYE_LOOK_Y": (-1.0, 1.0),
    "EYE_LOOK_AMOUNT": (0.0, 100.0),
    "CHEERFUL_EYES": (0.0, 40.0),
    "DANCE_INTENSITY": (0.0, 100.0),
}
COMBINED_BEND_FLEX = {"L": 12.0, "R": 11.5}
# High-profile visible targets at DANCE_INTENSITY 100. Lively scales them.
REGION_AMP = {
    "bounce": {"intro": 50.0, "vocal": 64.0, "drive": 74.0, "tag": 56.0},
    "soft_bounce": {"intro": 34.0, "vocal": 40.0, "drive": 46.0, "tag": 40.0},
    "sway": {"intro": 48.0, "vocal": 44.0, "drive": 52.0, "tag": 30.0},
    "lean": {"intro": 8.0, "vocal": 10.5, "drive": 12.0, "tag": 8.5},
    "fin": {"intro": 9.0, "vocal": 11.0, "drive": 12.5, "tag": 9.0},
}
PROFILES = {
    "high": {"travel": 1.0, "squash": 1.30},
    "lively": {"travel": 0.88, "squash": 1.12},
}
FIN_SHAPE = ((-12, -0.45), (-4, -0.12), (0, 1.0), (3, 0.90), (14, -0.55), (26, 0.0))
HOLD_OFFSET = 3
HOLD_GAIN = 0.90


def is_protected_project(path):
    candidate = Path(path)
    if candidate.name in PROTECTED_NAMES:
        return True
    return any(part in PROTECTED_NAMES for part in candidate.parts)


def assert_energetic_target(path):
    """Accept only the energetic project inside the private R1 stage."""
    candidate = Path(path)
    if candidate.suffix.lower() != ".aep":
        raise ValueError("energetic target must be an AEP")
    if is_protected_project(candidate):
        raise ValueError("refusing protected project %s" % candidate.name)
    if not any(part in STAGE_DIRS for part in candidate.parts):
        raise ValueError("refusing project outside BS02-D-R1")
    if candidate.name != PROJECT_NAME:
        raise ValueError("refusing unexpected project name %s" % candidate.name)
    return candidate


def assert_request_safe(document):
    """Mouth and blink stay out of the write list. The dance clear list is refused."""
    writes = set(document.get("writes") or [])
    forbidden = writes.intersection(FORBIDDEN_CONTROLS)
    if forbidden:
        raise ValueError("refusing write to %s" % ", ".join(sorted(forbidden)))
    cleared = document.get("clear_channels") or []
    if cleared:
        raise ValueError("clear_channels is refused")
    if document.get("rest_mouth"):
        raise ValueError("rest_mouth is refused")
    return document


def clamp(value, low, high):
    return max(low, min(high, float(value)))


def clamp_control(control, value):
    low, high = CLAMPS[control]
    return clamp(value, low, high)


def _beats(cues):
    rows = []
    for cue in cues:
        if cue.get("type") not in ("beat", "accent"):
            continue
        frame = int(cue["clip_frame"])
        if frame < 0 or frame >= CLIP_FRAMES:
            continue
        rows.append(cue)
    return sorted(rows, key=lambda cue: int(cue["clip_frame"]))


def _partial(cue):
    return bool(cue.get("partial_start") or cue.get("partial_end"))


def region_for(frame, voice):
    """Acoustic energy band. Not a character verse."""
    frame = int(frame)
    if frame < 70:
        return "intro"
    if frame >= CLIP_FRAMES - 78:
        return "tag"
    if float(voice or 0.0) >= 0.35:
        return "vocal"
    return "drive"


def _strong_vocal_beat(cue):
    if _partial(cue) or cue.get("type") == "accent":
        return False
    if float(cue.get("strength") or 0.0) < 0.74:
        return False
    bass = float(cue.get("bass_norm") or 0.0)
    drum = float(cue.get("drum_norm") or 0.0)
    return bass >= 0.90 or (drum >= 0.85 and bass >= 0.45)


def select_impacts(cues):
    """Place sway, bounce, leans, and fin leads on drum and bass cues.

    Accents are the strong drum/bass grid marks. A long gap between accents
    can take one extra strong beat so a vocal passage is not empty. Partial
    beats are never impact frames.
    """
    beats = _beats(cues)
    accents = [cue for cue in beats if cue.get("type") == "accent" and not _partial(cue)]
    accents = [cue for cue in accents if 40 <= int(cue["clip_frame"]) <= 730]
    impacts = []
    lean_sign = 1
    sway_sign = 1
    fin_sign = 1

    def add(cue, kind, scale=1.0, claimed=True):
        nonlocal lean_sign, sway_sign, fin_sign
        frame = int(cue["clip_frame"])
        region = region_for(frame, cue.get("voice_norm"))
        sign = 1
        action = "DANCE_BOUNCE"
        if kind in ("bounce", "soft_bounce"):
            sign = -1
            action = "DANCE_BOUNCE"
        elif kind == "sway":
            sign = sway_sign
            sway_sign *= -1
            action = "DANCE_SWAY"
        elif kind == "lean":
            sign = lean_sign
            lean_sign *= -1
            action = "DANCE_LEAN_RIGHT" if sign > 0 else "DANCE_LEAN_LEFT"
            kind = "lean_right" if sign > 0 else "lean_left"
        elif kind.startswith("fin"):
            sign = fin_sign
            fin_sign *= -1
            action = "DANCE_BASIC_LOOP"
        impacts.append({
            "frame": frame,
            "beat_index": cue.get("beat_index"),
            "kind": kind,
            "action_id": action,
            "region": region,
            "sign": sign,
            "scale": float(scale),
            "claimed": bool(claimed),
            "cue_type": cue.get("type"),
            "drum_norm": round(float(cue.get("drum_norm") or 0.0), 4),
            "bass_norm": round(float(cue.get("bass_norm") or 0.0), 4),
            "voice_norm": round(float(cue.get("voice_norm") or 0.0), 4),
            "strength": round(float(cue.get("strength") or 0.0), 4),
        })

    intro = [cue for cue in accents if int(cue["clip_frame"]) < 70]
    if intro:
        add(intro[0], "sway")
    body_frames = [item["frame"] for item in impacts]

    def gap_ok(frame, limit):
        return all(abs(frame - other) >= limit for other in body_frames)

    # Vocal passages have few accent marks. Fill only a wide accent gap.
    accent_frames = [int(cue["clip_frame"]) for cue in accents]
    boundaries = [40] + accent_frames + [730]
    for left, right in zip(boundaries, boundaries[1:]):
        if right - left < 70:
            continue
        fillers = [
            cue for cue in beats
            if left < int(cue["clip_frame"]) < right and _strong_vocal_beat(cue)
        ]
        cursor = left
        for cue in fillers:
            frame = int(cue["clip_frame"])
            if frame - cursor < 58 or right - frame < 40:
                continue
            if not gap_ok(frame, 58):
                continue
            add(cue, "slot")
            body_frames.append(frame)
            cursor = frame

    drive_moves = ["bounce", "fin_l", "lean", "sway", "fin_r"]
    drive = [
        cue for cue in accents
        if 280 <= int(cue["clip_frame"]) <= 460 and float(cue.get("voice_norm") or 0.0) < 0.25
    ]
    for index, cue in enumerate(drive):
        add(cue, drive_moves[index] if index < len(drive_moves) else "fin_l")
        if drive_moves[index if index < len(drive_moves) else 0] not in ("fin_l", "fin_r"):
            body_frames.append(int(cue["clip_frame"]))

    vocal_cycle = ["lean", "bounce", "lean"]
    vocal_index = 0
    last_vocal = -999
    for cue in accents:
        frame = int(cue["clip_frame"])
        if frame < 80 or (300 < frame < 450) or frame >= 680:
            continue
        if any(item["frame"] == frame for item in impacts):
            continue
        if frame - last_vocal < 58:
            add(cue, "fin_l" if vocal_index % 2 == 0 else "fin_r")
            continue
        add(cue, vocal_cycle[vocal_index % len(vocal_cycle)])
        vocal_index += 1
        last_vocal = frame
        body_frames.append(frame)

    tag_moves = ["bounce", "soft_bounce"]
    tag = [cue for cue in accents if int(cue["clip_frame"]) >= 680]
    for index, cue in enumerate(tag):
        add(cue, tag_moves[index] if index < len(tag_moves) else "fin_l")

    # Groove bounces on open drum/bass beats. They are smaller and unclaimed.
    bounce_frames = [item["frame"] for item in impacts if "bounce" in item["kind"]]
    for cue in beats:
        if _partial(cue):
            continue
        frame = int(cue["clip_frame"])
        if not 100 <= frame <= 680:
            continue
        if float(cue.get("drum_norm") or 0.0) < 0.95 or float(cue.get("bass_norm") or 0.0) < 0.60:
            continue
        if any(abs(frame - other) < 40 for other in bounce_frames):
            continue
        add(cue, "bounce", scale=0.52, claimed=False)
        bounce_frames.append(frame)

    # Off-grid bass attacks become fin flicks when they do not sit on a fin peak.
    fin_frames = [item["frame"] for item in impacts if item["kind"].startswith("fin")]
    for cue in cues:
        if cue.get("type") != "bass_attack":
            continue
        frame = int(cue["clip_frame"])
        if not 80 <= frame <= 710:
            continue
        if float(cue.get("strength") or 0.0) < 0.95:
            continue
        if any(abs(frame - other) < 18 for other in fin_frames):
            continue
        add(cue, "fin_l", scale=0.70, claimed=True)
        fin_frames.append(frame)

    impacts.sort(key=lambda item: (item["frame"], item["kind"]))
    return impacts


def _shape_of(kind):
    if kind in ("bounce", "soft_bounce"):
        keys = dance_choreography.BODY_KEYS["DANCE_BOUNCE"]["BODY_Y"]
        return "BODY_Y", 12, -44.0, keys
    if kind == "sway":
        keys = dance_choreography.BODY_KEYS["DANCE_SWAY"]["BODY_X"]
        return "BODY_X", 22, 42.0, keys
    if kind == "lean_left":
        keys = dance_choreography.BODY_KEYS["DANCE_LEAN_LEFT"]["BODY_ROTATION"]
        return "BODY_ROTATION", 22, -7.5, keys
    if kind == "lean_right":
        keys = dance_choreography.BODY_KEYS["DANCE_LEAN_RIGHT"]["BODY_ROTATION"]
        return "BODY_ROTATION", 20, 8.0, keys
    raise KeyError(kind)


def _target_amplitude(impact, profile):
    kind = impact["kind"]
    table_kind = kind
    if kind.startswith("lean"):
        table_kind = "lean"
    elif kind.startswith("fin"):
        table_kind = "fin"
    amp = REGION_AMP[table_kind][impact["region"]] * impact["sign"] * impact["scale"]
    return amp * PROFILES[profile]["travel"]


def _scaled_knots(shape, peak_source, peak_value, target, peak_frame, hold=True):
    factor = float(target) / float(peak_value)
    knots = []
    for source, value in shape:
        frame = int(round(peak_frame + (float(source) - float(peak_source))))
        knots.append((frame, float(value) * factor))
    if hold:
        knots.append((int(peak_frame) + HOLD_OFFSET, float(target) * HOLD_GAIN))
    return knots


def _add(buckets, control, knots):
    """Sum phrase contributions. The clamp is applied once, after the sum."""
    rest = 100.0 if control == "BODY_SCALE" else 0.0
    if control not in CLAMPS:
        raise KeyError(control)
    for frame, value in knots:
        if frame < 0 or frame >= CLIP_FRAMES:
            continue
        shifted = float(value) - rest
        buckets.setdefault(control, {}).setdefault(int(frame), 0.0)
        buckets[control][int(frame)] += shifted


def _suppress_adjacent(keys, rest):
    """Drop a small key that sits one or two frames from a larger one.

    Overlapping phrase ends otherwise cancel a peak on the next frame and
    read as a pop. The larger key is the intended extremum.
    """
    kept = []
    for frame, value in keys:
        if frame in (0, CLIP_FRAMES - 1):
            kept.append([frame, value])
            continue
        dominated = False
        for other_frame, other_value in keys:
            if other_frame == frame:
                continue
            other_span = abs(other_value - rest)
            value_span = abs(value - rest)
            # A 90 percent hold must stay. A near-zero key beside a peak must go.
            if abs(other_frame - frame) <= 2 and other_span > max(value_span * 2.0, value_span + 4.0):
                dominated = True
                break
        if not dominated:
            kept.append([frame, value])
    return kept


def _collapse(buckets):
    curves = {}
    for control, frames in buckets.items():
        low, high = CLAMPS[control]
        rest = 100.0 if control == "BODY_SCALE" else 0.0
        keys = []
        for frame in sorted(frames):
            value = clamp(frames[frame] + rest, low, high)
            keys.append([int(frame), round(value, 4)])
        keys = _suppress_adjacent(keys, rest)
        if keys and keys[0][0] != 0:
            keys.insert(0, [0, round(rest, 4)])
        if not keys or keys[-1][0] != CLIP_FRAMES - 1:
            keys.append([CLIP_FRAMES - 1, round(rest, 4)])
        curves[control] = keys
    return curves


def _coupling(kind, target, peak_frame):
    """Secondary controls that belong to the authored action, not a new move."""
    knots = []
    if kind == "sway":
        shape = dance_choreography.BODY_KEYS["DANCE_SWAY"]["BODY_ROTATION"]
        knots.append(("BODY_ROTATION", _scaled_knots(shape, 22, 1.6, target * (1.6 / 42.0), peak_frame, hold=False)))
    elif kind == "lean_left":
        shape = dance_choreography.BODY_KEYS["DANCE_LEAN_LEFT"]["BODY_X"]
        knots.append(("BODY_X", _scaled_knots(shape, 22, -7.5, target, peak_frame, hold=False)))
    elif kind == "lean_right":
        shape = dance_choreography.BODY_KEYS["DANCE_LEAN_RIGHT"]["BODY_X"]
        knots.append(("BODY_X", _scaled_knots(shape, 20, 8.0, target, peak_frame, hold=False)))
    elif kind in ("bounce", "soft_bounce"):
        squash = dance_choreography.BODY_KEYS["DANCE_BOUNCE"]["BODY_SQUASH_AMOUNT"]
        squash_target = target * (-0.4 / -44.0)
        knots.append(("BODY_SQUASH_AMOUNT", _scaled_knots(squash, 12, -0.4, squash_target, peak_frame, hold=False)))
        gain = abs(float(target)) / 44.0
        knots.append(("BODY_SCALE", [
            (peak_frame - 8, 100.0 - 0.55 * gain),
            (peak_frame, 100.0 + 0.70 * gain),
            (peak_frame + 10, 100.0 - 0.12 * gain),
            (peak_frame + 17, 100.0),
        ]))
    return knots


def _fin_knots(peak_frame, target):
    left = _scaled_knots(FIN_SHAPE, 0, 1.0, target, peak_frame, hold=False)
    right = _scaled_knots(FIN_SHAPE, 0, 1.0, -target * 0.78, peak_frame, hold=False)
    return left, right


def build_curves(impacts, profile):
    if profile not in PROFILES:
        raise ValueError("unknown profile %s" % profile)
    buckets = {}
    claimed = []
    for impact in impacts:
        if impact["kind"].startswith("fin"):
            target = _target_amplitude(impact, profile)
            left, right = _fin_knots(impact["frame"], target if impact["kind"] == "fin_l" else -target)
            if impact["kind"] == "fin_r":
                left, right = right, left
            _add(buckets, "FIN_L_ANGLE", left)
            _add(buckets, "FIN_R_ANGLE", right)
        elif impact["kind"] == "slot":
            continue
        else:
            control, source, authored, shape = _shape_of(impact["kind"])
            target = _target_amplitude(impact, profile)
            _add(buckets, control, _scaled_knots(shape, source, authored, target, impact["frame"]))
            for coupled_control, knots in _coupling(impact["kind"], target, impact["frame"]):
                _add(buckets, coupled_control, knots)
            if impact["claimed"] and not impact["kind"].startswith("fin"):
                flick = REGION_AMP["fin"][impact["region"]] * impact["sign"] * 0.46 * PROFILES[profile]["travel"]
                left, right = _fin_knots(impact["frame"], flick)
                _add(buckets, "FIN_L_ANGLE", left)
                _add(buckets, "FIN_R_ANGLE", right)
        if impact["kind"] == "slot":
            # Placeholder filled below once lean direction is known. Slots are
            # resolved in select_impacts by rewriting kind before build_curves.
            pass
        if impact["claimed"]:
            control_name = _claim_control(impact)
            claimed.append({
                "frame": impact["frame"],
                "beat_index": impact["beat_index"],
                "kind": impact["kind"],
                "action_id": impact["action_id"],
                "control": control_name,
                "region": impact["region"],
                "drum_norm": impact["drum_norm"],
                "bass_norm": impact["bass_norm"],
                "voice_norm": impact["voice_norm"],
                "anticipation_frame": impact["frame"] - 12,
                "hold_frame": impact["frame"] + HOLD_OFFSET,
                "follow_frame": impact["frame"] + 14,
            })
    _rewrite_slots(impacts)
    curves = _collapse(buckets)
    _derive_fin_support(curves)
    _add_face(curves, impacts, profile)
    curves["DANCE_INTENSITY"] = [[0, 100.0]]
    for item in claimed:
        values = sample_curve(curves[item["control"]])
        item["prefer"] = "min" if values[int(item["frame"])] < 0 else "max"
    return curves, claimed


def _claim_control(impact):
    kind = impact["kind"]
    if kind in ("bounce", "soft_bounce"):
        return "BODY_Y"
    if kind == "sway":
        return "BODY_X"
    if kind.startswith("lean"):
        return "BODY_ROTATION"
    if kind == "fin_r":
        return "FIN_R_ANGLE"
    return "FIN_L_ANGLE"


def _rewrite_slots(impacts):
    """Turn gap fillers into alternating leans and bounces.

    select_impacts records a slot so spacing is reserved. The kind is assigned
    here, before curves are built, by the caller. This function is a guard.
    """
    for impact in impacts:
        if impact["kind"] == "slot":
            raise ValueError("unresolved slot at frame %s" % impact["frame"])


def select_and_resolve(cues):
    impacts = select_impacts(cues)
    lean_sign = 1
    cycle = ["lean", "bounce", "lean"]
    index = 0
    resolved = []
    for impact in impacts:
        if impact["kind"] != "slot":
            if impact["kind"].startswith("lean"):
                lean_sign = -impact["sign"]
            resolved.append(impact)
            continue
        kind = cycle[index % len(cycle)]
        index += 1
        if kind == "lean":
            impact["sign"] = lean_sign
            impact["kind"] = "lean_right" if lean_sign > 0 else "lean_left"
            impact["action_id"] = "DANCE_LEAN_RIGHT" if lean_sign > 0 else "DANCE_LEAN_LEFT"
            lean_sign *= -1
        else:
            impact["kind"] = "bounce"
            impact["action_id"] = "DANCE_BOUNCE"
            impact["sign"] = -1
        resolved.append(impact)
    return resolved


def _derive_fin_support(curves):
    """Bend and flex follow the angle, with flex four frames later.

    The delay keeps the two peaks from landing together. Caps match the
    dance-safe band and the observed combined curvature limit.
    """
    for side, bend_name, flex_name, lower_name in (
        ("L", "FIN_L_BEND", "FIN_L_FLEX", "LOWER_FIN_L"),
        ("R", "FIN_R_BEND", "FIN_R_FLEX", "LOWER_FIN_R"),
    ):
        angle = curves.get("FIN_%s_ANGLE" % side) or [[0, 0.0], [CLIP_FRAMES - 1, 0.0]]
        bend = []
        flex = []
        lower = []
        for frame, value in angle:
            bend.append((frame, clamp_control(bend_name, value * 0.68)))
            flex.append((min(CLIP_FRAMES - 1, frame + 4), clamp_control(flex_name, value * 0.18)))
            lower.append((frame, clamp_control(lower_name, value * 0.26)))
        curves[bend_name] = [[frame, round(value, 4)] for frame, value in _unique(bend)]
        curves[flex_name] = [[frame, round(value, 4)] for frame, value in _unique(flex)]
        curves[lower_name] = [[frame, round(value, 4)] for frame, value in _unique(lower)]
    left = {frame: value for frame, value in curves["FIN_L_ANGLE"]}
    right = {frame: value for frame, value in curves["FIN_R_ANGLE"]}
    frames = sorted(set(left) | set(right))
    dorsal = []
    for frame in frames:
        value = (left.get(frame, 0.0) - right.get(frame, 0.0)) * 0.08
        dorsal.append((frame, clamp_control("DORSAL_SWAY", value)))
    curves["DORSAL_SWAY"] = [[frame, round(value, 4)] for frame, value in _unique(dorsal)]
    _enforce_combined(curves)


def _unique(pairs):
    buckets = {}
    for frame, value in pairs:
        buckets.setdefault(int(frame), 0.0)
        buckets[int(frame)] += float(value)
    return sorted(buckets.items())


def _enforce_combined(curves):
    for side, bend_name, flex_name in (
        ("L", "FIN_L_BEND", "FIN_L_FLEX"),
        ("R", "FIN_R_BEND", "FIN_R_FLEX"),
    ):
        bend = sample_curve(curves[bend_name])
        flex = sample_curve(curves[flex_name])
        cap = COMBINED_BEND_FLEX[side]
        worst = max(abs(bend[i]) + abs(flex[i]) for i in range(CLIP_FRAMES))
        if worst <= cap + 1e-6:
            continue
        scale = cap / worst
        curves[flex_name] = [
            [frame, round(clamp_control(flex_name, value * scale), 4)]
            for frame, value in curves[flex_name]
        ]


def _add_face(curves, impacts, profile):
    """Gaze follows leans and lifts on bounces. Cheerful rises in vocal bands.

    Blink keys are not created. Cheerful stays inside the existing crossfade.
    """
    travel = PROFILES[profile]["travel"]
    look_x = {0: 0.18}
    look_y = {0: 0.0}
    amount = {0: 48.0}
    for impact in impacts:
        if not impact["claimed"]:
            continue
        frame = impact["frame"]
        if impact["kind"].startswith("lean") or impact["kind"] == "sway":
            sign = 1.0 if impact["kind"] in ("lean_right", "sway") and impact["sign"] > 0 else -1.0
            if impact["kind"].startswith("lean"):
                sign = float(impact["sign"])
            elif impact["kind"] == "sway":
                sign = float(impact["sign"])
            look_x[frame] = clamp_control("EYE_LOOK_X", 0.70 * sign * travel)
            look_y[frame] = 0.0
            amount[frame] = 76.0
        elif "bounce" in impact["kind"] and impact["claimed"]:
            look_y[frame] = clamp_control("EYE_LOOK_Y", -0.30 * travel)
            look_x.setdefault(frame, 0.0)
            amount[frame] = 68.0
    look_x[CLIP_FRAMES - 1] = 0.0
    look_y[CLIP_FRAMES - 1] = 0.0
    amount[740] = 16.0
    amount[CLIP_FRAMES - 1] = 0.0
    curves["EYE_LOOK_X"] = _key_dict(look_x, "EYE_LOOK_X")
    curves["EYE_LOOK_Y"] = _key_dict(look_y, "EYE_LOOK_Y")
    curves["EYE_LOOK_AMOUNT"] = _key_dict(amount, "EYE_LOOK_AMOUNT")
    curves["CHEERFUL_EYES"] = _cheerful_keys(impacts)


def _key_dict(values, control):
    return [[frame, round(clamp_control(control, values[frame]), 4)] for frame in sorted(values)]


def _cheerful_keys(impacts):
    """A small cheerful crossfade while vocal bands are active. Zero at the ends."""
    vocal_frames = [item["frame"] for item in impacts if item["region"] == "vocal"]
    keys = [[0, 0.0], [36, 0.0]]
    if vocal_frames:
        start = min(vocal_frames)
        end = max(vocal_frames)
        keys.extend([
            [max(0, start - 8), 0.0],
            [start, 22.0],
            [int(round((start + end) / 2.0)), 34.0],
            [end, 20.0],
            [min(CLIP_FRAMES - 1, end + 16), 8.0],
        ])
    keys.append([CLIP_FRAMES - 1, 0.0])
    collapsed = {}
    for frame, value in keys:
        collapsed[int(frame)] = clamp_control("CHEERFUL_EYES", value)
    return [[frame, round(collapsed[frame], 4)] for frame in sorted(collapsed)]


def sample_curve(keys, frames=CLIP_FRAMES):
    """Smoothstep sampling. Zero-speed AE ease also peaks on the key."""
    if not keys:
        return [0.0] * frames
    ordered = sorted((int(frame), float(value)) for frame, value in keys)
    values = [ordered[0][1]] * frames
    for (left_frame, left_value), (right_frame, right_value) in zip(ordered, ordered[1:]):
        span = max(1, right_frame - left_frame)
        for frame in range(max(0, left_frame), min(frames, right_frame) + 1):
            t = (frame - left_frame) / float(span)
            smooth = t * t * (3.0 - 2.0 * t)
            values[frame] = left_value + (right_value - left_value) * smooth
    for frame, value in ordered:
        if 0 <= frame < frames:
            values[frame] = value
    return values


def local_extremum(values, frame, prefer, radius=10):
    start = max(1, int(frame) - int(radius))
    end = min(len(values) - 1, int(frame) + int(radius))
    best = start
    for index in range(start, end + 1):
        if prefer == "max" and values[index] > values[best]:
            best = index
        if prefer == "min" and values[index] < values[best]:
            best = index
    return best


def validate_performance(impacts, curves, claimed, min_accents=12):
    errors = []
    actions = []
    for impact in impacts:
        if impact["action_id"] not in DANCE_ACTIONS:
            errors.append("unknown action %s" % impact["action_id"])
        elif impact["action_id"] not in actions:
            actions.append(impact["action_id"])
        if _partial_frame(impact["frame"], impact):
            errors.append("impact on a caller-marked partial %s" % impact["frame"])
    if not 3 <= len(actions) <= 5:
        errors.append("action count %d" % len(actions))
    strong = [item for item in claimed if item["kind"] != "slot"]
    if len(strong) < min_accents:
        errors.append("accent count %d" % len(strong))
    for control, keys in curves.items():
        if control in FORBIDDEN_CONTROLS:
            errors.append("wrote %s" % control)
        low, high = CLAMPS.get(control, (-1e9, 1e9))
        for frame, value in keys:
            if value < low - 1e-6 or value > high + 1e-6:
                errors.append("%s %s outside %s" % (control, value, frame))
    if curves.get("DANCE_INTENSITY") != [[0, 100.0]]:
        errors.append("intensity is not a 100 hold")
    for item in strong:
        values = sample_curve(curves[item["control"]])
        found = local_extremum(values, item["frame"], item["prefer"])
        if abs(found - int(item["frame"])) > 2:
            errors.append("%s %s extremum %s" % (item["control"], item["frame"], found))
    for side, bend_name, flex_name in (
        ("L", "FIN_L_BEND", "FIN_L_FLEX"),
        ("R", "FIN_R_BEND", "FIN_R_FLEX"),
    ):
        bend = sample_curve(curves[bend_name])
        flex = sample_curve(curves[flex_name])
        worst = max(abs(bend[i]) + abs(flex[i]) for i in range(CLIP_FRAMES))
        if worst > COMBINED_BEND_FLEX[side] + 1e-6:
            errors.append("combined %s %.3f" % (side, worst))
    return errors


def _partial_frame(frame, impact):
    return bool(impact.get("partial_start") or impact.get("partial_end"))


def attach_mouth_expectation(document, events, frames=CLIP_FRAMES):
    """Copy expected hold states for the checker. This does not write mouth keys."""
    import merge_pilot
    states = merge_pilot.frames_from_events(events, frames)
    holds = merge_pilot.coalesce_holds(states)
    document["mouth_channel"] = "MOUTH_INDEX"
    document["mouth_keys"] = holds
    document["mouth_frames"] = frames
    document["mouth_policy"] = "Read and verify only. Do not clear or rewrite MOUTH_INDEX."
    return document


def build_performance(cues, profile, project_path=None):
    impacts = select_and_resolve(cues if isinstance(cues, list) else cues["cues"])
    curves, claimed = build_curves(impacts, profile)
    errors = validate_performance(impacts, curves, claimed)
    if errors:
        raise ValueError("choreography failed: " + "; ".join(errors))
    document_check = {"writes": [control for control in curves], "clear_channels": None, "rest_mouth": False}
    assert_request_safe(document_check)
    partials = []
    source = cues if isinstance(cues, dict) else {"cues": cues}
    for cue in source.get("cues") or []:
        if cue.get("type") in ("beat", "accent") and (cue.get("partial_start") or cue.get("partial_end")):
            partials.append(cue.get("beat_index"))
    channels = []
    for control, keys in curves.items():
        where, layer = _where(control)
        channels.append({
            "control": control,
            "layer": layer,
            "where": where,
            "interpolation": "hold" if control == "DANCE_INTENSITY" else "ease",
            "keys": keys,
        })
    return {
        "schema": "bs02d_r1.performance.v1",
        "profile": profile,
        "fps": FPS,
        "frames": CLIP_FRAMES,
        "project": None if project_path is None else str(project_path),
        "dance_actions": list(DANCE_ACTIONS),
        "writes": [item["control"] for item in channels],
        "forbidden": list(FORBIDDEN_CONTROLS),
        "clear_channels": None,
        "rest_mouth": False,
        "intensity_policy": "DANCE_INTENSITY is one hold at 100. Phrase energy is in the curves. DANCE_PHASE stays 0.",
        "face_policy": "Gaze follows leans and lifts on bounces. Cheerful eyes rise only in vocal acoustic bands. Blink keys are not written.",
        "fin_policy": "Angle and timing carry the larger wave. Bend and flex stay under the combined cap and do not peak together.",
        "partial_beats_preserved": partials,
        "framing": {"scale": 86, "position": [960, 616], "anchor": [1800, 1200]},
        "impacts": impacts,
        "accents": claimed,
        "channels": channels,
        "notes": [
            "Anticipation is the authored counter-key before each action peak.",
            "A short hold is the peak value at 90 percent, three frames later.",
            "Follow-through is the authored decay, including the sway's opposite lobe.",
            "Downward BODY_Y is capped lower than the upward gain so the lower frame stays clear.",
            "Clockwise lean is capped at 9 degrees because a wider lean cuts the lower fin. Counterclockwise lean keeps the larger travel.",
            "Acoustic vocal and instrumental bands are not character verses.",
        ],
    }


def _where(control):
    if control.startswith("FIN_") or control.startswith("LOWER_") or control == "DORSAL_SWAY":
        return "art", "FIN_CONTROL"
    if control.startswith("EYE_") or control == "CHEERFUL_EYES":
        return "art", "FACIAL_CONTROL"
    return "body", "BODY_CONTROL"


def recommend_profile(measurements):
    """Pick a candidate from render measurements. This is not user approval."""
    high_clear = int(measurements.get("high_clip_frames") or 0) == 0 and float(measurements.get("high_min_margin") or 0) >= 8
    lively_clear = int(measurements.get("lively_clip_frames") or 0) == 0 and float(measurements.get("lively_min_margin") or 0) >= 8
    if high_clear:
        return "high"
    if lively_clear:
        return "lively"
    return "lively"


def build_candidates(cues, project_path=None):
    high = build_performance(cues, "high", project_path)
    lively = build_performance(cues, "lively", project_path)
    high_frames = [item["frame"] for item in high["accents"]]
    lively_frames = [item["frame"] for item in lively["accents"]]
    if high_frames != lively_frames:
        raise ValueError("candidate timing diverged")
    return {"high": high, "lively": lively, "recommended_rule": "high when its preview stays in frame with 8px margin, otherwise lively"}


def main():
    parser = argparse.ArgumentParser(description="Write an energetic dance performance request")
    parser.add_argument("--cues", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--profile", default="high", choices=sorted(PROFILES))
    parser.add_argument("--project", default=None)
    parser.add_argument("--mouth-events", default=None)
    args = parser.parse_args()
    cues = json.loads(Path(args.cues).read_text(encoding="utf-8"))
    performance = build_performance(cues, args.profile, args.project)
    if args.mouth_events:
        events = json.loads(Path(args.mouth_events).read_text(encoding="utf-8"))
        attach_mouth_expectation(performance, events["events"])
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / ("performance_%s.json" % args.profile)).write_text(json.dumps(performance, indent=2) + "\n", encoding="utf-8")
    summary = {
        "profile": args.profile,
        "impacts": len(performance["impacts"]),
        "accents": [
            "%s %s frame %s" % (item["kind"], item["control"], item["frame"])
            for item in performance["accents"]
        ],
    }
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
