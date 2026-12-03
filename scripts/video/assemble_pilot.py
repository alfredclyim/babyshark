"""Assemble a VP01 music-video pilot from a shot plan.

The song clock is the BS02-A beat grid. Mouth indices come from the BS02-B1
acoustic selector and the Yellow role map. The tool does not confirm lyrics.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts" / "audio"))
import contract  # noqa: E402
import vocal_pilot  # noqa: E402


FPS = 30
WIDTH = 1920
HEIGHT = 1080
SR = 44100
HOP = SR // FPS
BPM = 115.0016
PHASE = 0.006
MAPPING = Path(__file__).with_name("yellow_mouth_roles.json")
JSX = ROOT / "scripts" / "after_effects" / "render_vp01_performance.jsx"
RUN_AE = ROOT / "scripts" / "after_effects" / "run_ae.sh"

RANGES = {
    "FIN_L_ANGLE": (-10.0, 16.0),
    "FIN_R_ANGLE": (-10.0, 16.0),
    "DORSAL_SWAY": (-8.0, 8.0),
    "BODY_X": (-22.0, 22.0),
    "BODY_Y": (-34.0, 16.0),
    "BODY_ROTATION": (-6.0, 6.0),
    "BODY_SCALE": (98.0, 103.0),
    "BODY_SQUASH_AMOUNT": (0.0, 3.0),
}

SOURCE_ASSETS = (
    {"file": "yellow front-view swimming loop.mp4", "in": 0.25, "max_h": 0.78, "max_w": 0.90},
    {"file": "yellow front-to-side turn.mp4", "in": 0.30, "max_h": 0.76, "max_w": 0.90},
    {"file": "yellow Side-view swimming loop.mp4", "in": 0.40, "max_h": 0.62, "max_w": 0.88},
    {"file": "yellow happy reaction.mp4", "in": 0.85, "max_h": 0.72, "max_w": 0.88},
)
HAPPY = SOURCE_ASSETS[-1]

# Scales apply to the 1920 plate. Close-up 1.32 fills about three quarters of the frame.
PLATE_FRAMING = {
    "close_up": {"scale": 1.32, "focus_y": 0.44},
    "medium": {"scale": 1.0, "focus_y": 0.50},
    "wide": {"scale": 0.86, "focus_y": 0.50},
}
EYE_RANGES = {
    "EYE_LOOK_X": (-1.0, 1.0),
    "EYE_LOOK_Y": (-1.0, 1.0),
    "EYE_LOOK_AMOUNT": (0.0, 100.0),
    "BLINK_BOTH": (0.0, 100.0),
    "BLINK_LEFT": (0.0, 100.0),
    "BLINK_RIGHT": (0.0, 100.0),
}
B2_AEP = ROOT / "output" / "Y01-B2" / "YellowBabyShark_EyeRig.aep"
B1_AEP = ROOT / "output" / "Y01-B1-R1" / "YellowBabyShark_MouthRig_R1.aep"

LYRIC_KEYS = {"text", "lyric", "lyrics", "phoneme", "words"}
PROTECTED_RELATIVE = (
    "output/Y01-B2/YellowBabyShark_EyeRig.aep",
    "output/Y01-B1-R1/YellowBabyShark_MouthRig_R1.aep",
    "output/Y01-B1/YellowBabyShark_MouthRig.aep",
    "output/Y01-A-R2/YellowBabyShark_FrontRig_R2.aep",
    "output/BS02-A/song_timing.json",
)


def sha256_file(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def write_json(path, payload):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def git_sha():
    try:
        return subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=str(ROOT), text=True).strip()
    except (subprocess.CalledProcessError, OSError):
        return ""


def _contains_lyric_key(value):
    if isinstance(value, dict):
        for key, item in value.items():
            if str(key).lower() in LYRIC_KEYS:
                return True
            if _contains_lyric_key(item):
                return True
    elif isinstance(value, list):
        return any(_contains_lyric_key(item) for item in value)
    return False


def validate_plan(plan):
    """Return a list of errors. An empty list is a valid plan."""
    errors = []
    if not isinstance(plan, dict):
        return ["plan is not an object"]
    if _contains_lyric_key(plan):
        errors.append("plan stores lyric or phoneme text")
    if plan.get("schema") != "vp01.shot_plan.v1":
        errors.append("schema")
    if plan.get("fps") != FPS or plan.get("width") != WIDTH or plan.get("height") != HEIGHT:
        errors.append("frame format")
    source = plan.get("timing_source")
    if source not in ("synthetic_example", "measured_provisional"):
        errors.append("timing_source")
    if source == "measured_provisional":
        section = plan.get("section") or {}
        if section.get("status") != "provisional":
            errors.append("measured section must stay provisional")
    audio = plan.get("audio") or {}
    if audio.get("tempo_alteration") is not False:
        errors.append("tempo alteration")
    try:
        start = int(audio["start_frame"])
        end = int(audio["end_frame_exclusive"])
    except (KeyError, TypeError, ValueError):
        return errors + ["audio frames"]
    if end <= start:
        errors.append("audio span")
    shots = plan.get("shots")
    if not isinstance(shots, list) or not shots:
        return errors + ["shots"]
    total = 0
    cursor = 0
    for shot in shots:
        try:
            frames = int(shot["duration_frames"])
        except (KeyError, TypeError, ValueError):
            errors.append("duration")
            continue
        if frames <= 0:
            errors.append("empty shot")
        total += frames
        if int(shot.get("timeline_start_frame", cursor)) != cursor:
            errors.append("timeline gap at %d" % cursor)
        cursor += frames
        mode = shot.get("animation_mode")
        if mode not in ("ae_singing", "source_clip"):
            errors.append("animation_mode")
        if shot.get("transition") != "cut":
            errors.append("transition")
        if mode == "ae_singing" and shot.get("background") != "underwater_layers":
            errors.append("singing shots use the underwater plate")
        if mode == "source_clip" and not shot.get("asset"):
            errors.append("source asset")
        if shot.get("background") not in ("underwater_layers", "source_intact"):
            errors.append("background")
        if not shot.get("lead_performer"):
            errors.append("lead")
    if total != end - start:
        errors.append("shot durations do not match the audio span")
    span_seconds = (end - start) / float(FPS)
    if source == "measured_provisional":
        if not 20.0 <= span_seconds <= 30.0:
            errors.append("pilot duration")
        if not 5 <= len(shots) <= 8:
            errors.append("shot count")
    return errors


def beat_table(bpm, phase, fps, last_time):
    period = 60.0 / float(bpm)
    rows = []
    index = 0
    while index < 100000:
        stamp = float(phase) + index * period
        if stamp > last_time + period:
            break
        if stamp >= -1e-9:
            rows.append((index, contract.nearest_frame(max(0.0, stamp), fps), stamp))
        index += 1
    return rows


def latest_beat_at_or_before(beats, seconds):
    chosen = None
    for row in beats:
        if row[2] <= seconds + 1e-9:
            chosen = row
        else:
            break
    if chosen is None:
        raise RuntimeError("no beat at or before %.3f" % seconds)
    return chosen


def earliest_beat_at_or_after(beats, seconds):
    for row in beats:
        if row[2] >= seconds - 1e-9:
            return row
    raise RuntimeError("no beat at or after %.3f" % seconds)


def smooth(values, width):
    width = int(width)
    if width <= 2:
        return np.asarray(values, dtype=np.float64)
    kernel = np.hanning(width)
    kernel /= kernel.sum()
    return np.convolve(np.asarray(values, dtype=np.float64), kernel, mode="same")


def frame_rms(mono, sr=SR, fps=FPS):
    hop = int(sr // fps)
    count = int(len(mono) // hop)
    chunk = np.asarray(mono[:count * hop], dtype=np.float64).reshape(count, hop)
    return np.sqrt(np.mean(chunk * chunk, axis=1))


def vocal_blocks(rms, fps=FPS, merge_gap_seconds=0.9, min_run_frames=6, min_block_seconds=3.0):
    """Group voice-stem energy. Labels are acoustic, not lyric lines."""
    smoothed = smooth(rms, 7)
    active = smoothed[smoothed > 0.005]
    if active.size == 0:
        return [], smoothed, 0.0
    threshold = max(0.015, float(np.quantile(active, 0.55)) * 0.45)
    cap = float(np.quantile(smoothed, 0.90)) * 0.55
    if cap > 0:
        threshold = min(threshold, cap)
    mask = smoothed > threshold
    runs = []
    start = None
    for index, hot in enumerate(mask):
        if hot and start is None:
            start = index
        elif not hot and start is not None:
            if index - start >= min_run_frames:
                runs.append([start, index])
            start = None
    if start is not None and len(mask) - start >= min_run_frames:
        runs.append([start, len(mask)])
    if not runs:
        return [], smoothed, threshold
    gap = int(round(merge_gap_seconds * fps))
    merged = [runs[0]]
    for run in runs[1:]:
        if run[0] - merged[-1][1] <= gap:
            merged[-1][1] = run[1]
        else:
            merged.append(run)
    blocks = []
    for run in merged:
        if (run[1] - run[0]) / float(fps) >= min_block_seconds:
            blocks.append((run[0] / float(fps), run[1] / float(fps)))
    return blocks, smoothed, float(threshold)


def choose_window(rms, bpm=BPM, phase=PHASE, fps=FPS):
    """A contiguous 20–30s window that contains the first voice block.

    The next block is included when it follows within 8 seconds and the
    padded window still ends before a third block. Status stays provisional.
    """
    blocks, _smoothed, threshold = vocal_blocks(rms, fps)
    if not blocks:
        raise RuntimeError("voice stem has no sustained block")
    included = [blocks[0]]
    if len(blocks) > 1 and (blocks[1][0] - blocks[0][1]) < 8.0:
        included.append(blocks[1])
    region_start = included[0][0]
    region_end = included[-1][1]
    later = blocks[len(included)][0] if len(blocks) > len(included) else None
    desired_start = max(0.0, region_start - 1.45)
    desired_end = region_end + 1.55
    if later is not None:
        desired_end = min(desired_end, later - 0.35)
    horizon = max(desired_end, region_end) + 12.0
    beats = beat_table(bpm, phase, fps, horizon)
    start = latest_beat_at_or_before(beats, desired_start)
    end = earliest_beat_at_or_after(beats, desired_end)

    def previous_beat(frame):
        prior = [row for row in beats if row[1] < frame]
        return prior[-1] if prior else None

    def next_beat(frame):
        return next((row for row in beats if row[1] > frame), None)

    guard = 0
    while end[1] - start[1] > 30 * fps and guard < 40:
        guard += 1
        earlier = previous_beat(end[1])
        if earlier is None or earlier[2] < region_end:
            break
        end = earlier
    guard = 0
    while end[1] - start[1] < 20 * fps and guard < 40:
        guard += 1
        nxt = next_beat(end[1])
        if nxt is not None and (later is None or nxt[2] < later - 0.2):
            end = nxt
            continue
        prev = previous_beat(start[1])
        if prev is None:
            break
        start = prev
    if not 20 * fps <= (end[1] - start[1]) <= 30 * fps:
        raise RuntimeError("window %s..%s is outside 20-30s" % (start[1], end[1]))
    if not (start[2] <= region_start and end[2] >= region_end):
        raise RuntimeError("window does not contain the first voice region")
    return {
        "status": "provisional",
        "threshold": threshold,
        "blocks": [{"start_seconds": round(a, 4), "end_seconds": round(b, 4)} for a, b in blocks],
        "included_blocks": [{"start_seconds": round(a, 4), "end_seconds": round(b, 4)} for a, b in included],
        "start_frame": int(start[1]),
        "end_frame_exclusive": int(end[1]),
        "start_seconds": round(start[1] / float(fps), 6),
        "end_seconds": round(end[1] / float(fps), 6),
        "start_beat_index": int(start[0]),
        "end_beat_index": int(end[0]),
        "duration_frames": int(end[1] - start[1]),
        "bpm": bpm,
        "phase_seconds": phase,
    }


def _interior_beat(beat_frames, left, right):
    inside = [frame for frame in beat_frames if left < frame < right]
    if not inside:
        return None
    mid = (left + right) / 2.0
    return min(inside, key=lambda frame: abs(frame - mid))


def _shot_shell(start, end, origin, fps, mode):
    return {
        "timeline_start_frame": int(start - origin),
        "absolute_start_frame": int(start),
        "duration_frames": int(end - start),
        "duration_seconds": round((end - start) / float(fps), 6),
        "absolute_start_seconds": round(start / float(fps), 6),
        "animation_mode": mode,
        "lead_performer": "baby_shark",
        "transition": "cut",
    }


def editorial_shots(origin, end, beat_frames, vocal_intervals, fps=FPS):
    """Cover vocal intervals with singing shots and gaps with source clips.

    Every cut is a beat frame. The first vocal shot includes the pickup.
    """
    beat_frames = [frame for frame in beat_frames if origin <= frame <= end]
    covered = []
    for start, stop in vocal_intervals:
        f0 = contract.nearest_frame(float(start), fps)
        f1 = contract.nearest_frame(float(stop), fps)
        f0 = min(end, max(origin, f0))
        f1 = min(end, max(origin, f1))
        if f1 <= f0:
            continue
        before = [frame for frame in beat_frames if frame <= f0]
        after = [frame for frame in beat_frames if frame >= f1]
        left = before[-1] if before else origin
        right = after[0] if after else end
        if covered and left <= covered[-1][1]:
            covered[-1] = (covered[-1][0], max(covered[-1][1], right))
        else:
            covered.append((left, right))
    if covered:
        covered[0] = (origin, covered[0][1])
    pieces = []
    cursor = origin
    for left, right in covered:
        if left > cursor:
            pieces.append(("gap", cursor, left))
        pieces.append(("vocal", left, right))
        cursor = right
    if cursor < end:
        pieces.append(("gap", cursor, end))

    min_shot = int(round(1.4 * fps))
    shots = []
    ae_count = 0
    source_count = 0
    for kind, left, right in pieces:
        if right - left < min_shot and shots:
            shots[-1]["absolute_end"] = right
            continue
        cuts = [left, right]
        span = right - left
        if kind == "vocal" and span >= int(6 * fps):
            mid = _interior_beat(beat_frames, left + min_shot, right - min_shot)
            if mid:
                cuts = [left, mid, right]
        if kind == "gap" and span >= int(round(3.6 * fps)):
            mid = _interior_beat(beat_frames, left + min_shot, right - min_shot)
            if mid:
                cuts = [left, mid, right]
        final_piece = right == end and kind == "gap"
        for index, (a, b) in enumerate(zip(cuts, cuts[1:])):
            if b <= a:
                continue
            last_piece = final_piece and index == len(cuts) - 2
            if kind == "vocal":
                framing = "close_up" if ae_count % 2 == 0 else "medium"
                plate = PLATE_FRAMING[framing]
                shot = _shot_shell(a, b, origin, fps, "ae_singing")
                shot.update({
                    "framing": framing,
                    "background": "underwater_layers",
                    "plate_scale": plate["scale"],
                    "plate_focus_y": plate["focus_y"],
                })
                ae_count += 1
            else:
                asset = HAPPY if last_piece else SOURCE_ASSETS[source_count % (len(SOURCE_ASSETS) - 1)]
                shot = _shot_shell(a, b, origin, fps, "source_clip")
                shot.update({
                    "framing": "source",
                    "background": "underwater_layers",
                    "asset": asset["file"],
                    "source_in_seconds": asset["in"],
                    "max_h": asset["max_h"],
                    "max_w": asset["max_w"],
                    "key": "green_dominance",
                })
                source_count += 1
            shot["absolute_end"] = b
            shots.append(shot)
    for index, shot in enumerate(shots):
        shot["id"] = "s%02d" % (index + 1)
        shot["duration_frames"] = int(shot["absolute_end"] - shot["absolute_start_frame"])
        shot["duration_seconds"] = round(shot["duration_frames"] / float(fps), 6)
        shot["timeline_start_frame"] = int(shot["absolute_start_frame"] - origin)
        cues = []
        for frame in beat_frames:
            if shot["absolute_start_frame"] <= frame < shot["absolute_end"]:
                cues.append(round(frame / float(fps), 6))
        shot["beat_cues"] = cues
        del shot["absolute_end"]
    return shots


def pose_at(index):
    lift = index % 2 == 0
    return {
        "FIN_L_ANGLE": 14.0 if lift else -8.0,
        "FIN_R_ANGLE": -8.0 if lift else 14.0,
        "DORSAL_SWAY": 7.0 if lift else -7.0,
        "BODY_X": 18.0 if lift else -16.0,
        "BODY_Y": -30.0 if lift else 12.0,
        "BODY_ROTATION": 5.0 if lift else -4.0,
        "BODY_SCALE": 102.0 if index % 4 == 0 else 100.0,
        "BODY_SQUASH_AMOUNT": 3.0 if index % 4 == 0 else 0.0,
    }


def motion_in_range(values):
    for name, value in values.items():
        low, high = RANGES[name]
        if value < low - 1e-6 or value > high + 1e-6:
            return False
    return True


def motion_keys(total_frames, beat_frames):
    series = {name: {} for name in RANGES}
    beats = [frame for frame in beat_frames if 0 <= frame < total_frames]
    for index, frame in enumerate(beats):
        values = pose_at(index)
        if not motion_in_range(values):
            raise RuntimeError("pose out of range")
        for name, value in values.items():
            series[name][int(frame)] = value
        if index + 1 >= len(beats):
            continue
        nxt = beats[index + 1]
        mid = frame + max(1, int(round((nxt - frame) * 0.42)))
        if not frame < mid < nxt or mid >= total_frames:
            continue
        for name, value in values.items():
            rest = 100.0 if name == "BODY_SCALE" else 0.0
            series[name][int(mid)] = round(rest + (value - rest) * 0.38, 3)
    document = []
    for name in RANGES:
        layer = "BODY_CONTROL"
        if name in ("FIN_L_ANGLE", "FIN_R_ANGLE", "DORSAL_SWAY"):
            layer = "FIN_CONTROL"
        pairs = [[frame, series[name][frame]] for frame in sorted(series[name])]
        for _frame, value in pairs:
            low, high = RANGES[name]
            if value < low or value > high:
                raise RuntimeError("key %s=%s outside %s" % (name, value, RANGES[name]))
        document.append({
            "layer": layer,
            "slider": name,
            "interpolation": "ease",
            "keys": pairs,
        })
    return document


def default_rig():
    if B2_AEP.is_file():
        return B2_AEP
    return B1_AEP


def rig_record(path):
    """Use the eye rig when its project is the one opened. Blink art stays off."""
    text = str(path)
    if "Y01-B2" in text or Path(text).name == "YellowBabyShark_EyeRig.aep":
        return {
            "id": "Y01-B2",
            "project": "output/Y01-B2/YellowBabyShark_EyeRig.aep",
            "eye_controls": "available",
            "gaze": "animated",
            "blink_policy": "held_at_zero",
            "blink_reason": "The verified blink drawing is a flat skin-colored patch. Gaze sliders move. Blink sliders stay at 0.",
            "mouth_selector": "bs02_b1_acoustic",
            "mouth_roles": "scripts/video/yellow_mouth_roles.json",
        }
    return {
        "id": "Y01-B1-R1",
        "project": "output/Y01-B1-R1/YellowBabyShark_MouthRig_R1.aep",
        "eye_controls": "unavailable",
        "gaze": "unavailable",
        "blink_policy": "unavailable",
        "mouth_selector": "bs02_b1_acoustic",
        "mouth_roles": "scripts/video/yellow_mouth_roles.json",
    }


def singing_ranges(plan):
    ranges = []
    cursor = 0
    for shot in plan["shots"]:
        end = cursor + int(shot["duration_frames"])
        if shot.get("animation_mode") == "ae_singing":
            if ranges and ranges[-1][1] == cursor:
                ranges[-1][1] = end
            else:
                ranges.append([cursor, end])
        cursor = end
    return ranges


def eye_keys(total_frames, beat_frames):
    """Gaze follows the body lean. look_y is negative when the gaze is up."""
    beats = [frame for frame in beat_frames if 0 <= frame < total_frames]
    if not beats:
        beats = [0]
    series = {name: {} for name in EYE_RANGES}
    for index, frame in enumerate(beats):
        look_x = 0.8 if index % 2 == 0 else -0.7
        look_y = -0.35 if index % 2 == 0 else 0.2
        values = {
            "EYE_LOOK_X": look_x,
            "EYE_LOOK_Y": look_y,
            "EYE_LOOK_AMOUNT": 100.0,
            "BLINK_BOTH": 0.0,
            "BLINK_LEFT": 0.0,
            "BLINK_RIGHT": 0.0,
        }
        for name, value in values.items():
            low, high = EYE_RANGES[name]
            if value < low or value > high:
                raise RuntimeError("eye key %s=%s outside %s" % (name, value, EYE_RANGES[name]))
            series[name][int(frame)] = value
        nxt = beats[index + 1] if index + 1 < len(beats) else None
        if nxt is None:
            continue
        mid = frame + max(1, int(round((nxt - frame) * 0.45)))
        if frame < mid < nxt and mid < total_frames:
            series["EYE_LOOK_X"][int(mid)] = round(look_x * 0.35, 3)
            series["EYE_LOOK_Y"][int(mid)] = round(look_y * 0.35, 3)
            series["EYE_LOOK_AMOUNT"][int(mid)] = 100.0
    document = []
    for name in ("EYE_LOOK_X", "EYE_LOOK_Y", "EYE_LOOK_AMOUNT", "BLINK_BOTH", "BLINK_LEFT", "BLINK_RIGHT"):
        pairs = [[frame, series[name][frame]] for frame in sorted(series[name])]
        if not pairs:
            pairs = [[0, 0]]
        document.append({
            "layer": "FACIAL_CONTROL",
            "slider": name,
            "interpolation": "hold" if name.startswith("BLINK") else "ease",
            "keys": pairs,
        })
    return document


def build_measured_plan(window, beat_rows, base_sha, rig):
    origin = int(window["start_frame"])
    end = int(window["end_frame_exclusive"])
    beat_frames = [row[1] for row in beat_rows]
    vocals = [(block["start_seconds"], block["end_seconds"]) for block in window["included_blocks"]]
    shots = editorial_shots(origin, end, beat_frames, vocals, FPS)
    plan = {
        "schema": "vp01.shot_plan.v1",
        "timing_source": "measured_provisional",
        "fps": FPS,
        "width": WIDTH,
        "height": HEIGHT,
        "lead_performer": "baby_shark",
        "base_sha": base_sha,
        "rig": rig,
        "section": {
            "status": "provisional",
            "label": "first_sustained_voice_after_opening",
            "start_seconds": window["included_blocks"][0]["start_seconds"],
            "end_seconds": window["included_blocks"][-1]["end_seconds"],
            "excerpt_start_seconds": window["start_seconds"],
            "excerpt_end_seconds": window["end_seconds"],
            "note": "The excerpt contains the first sustained voice-stem block after the quiet opening, plus the next block when it follows within 8 seconds. Lyric text is not confirmed.",
        },
        "audio": {
            "start_frame": origin,
            "end_frame_exclusive": end,
            "start_seconds": window["start_seconds"],
            "end_seconds": window["end_seconds"],
            "tempo_alteration": False,
            "bpm": window["bpm"],
            "phase_seconds": window["phase_seconds"],
        },
        "shots": shots,
    }
    errors = validate_plan(plan)
    if errors:
        raise RuntimeError("generated plan is invalid: " + "; ".join(errors))
    return plan


def load_timing(path):
    document = read_json(path)
    bpm = float(document["tempo"]["primary_bpm"])
    phase = float(document["tempo"]["phase_origin_seconds"])
    if abs(bpm - BPM) > 1e-6 or abs(phase - PHASE) > 1e-9:
        raise RuntimeError("song timing bpm/phase does not match the BS02-A constants")
    return document, bpm, phase


def locate_audio(audio_dir):
    master, voices, _stems = vocal_pilot.find_audio(None, None, audio_dir)
    vocal_pilot.verify_hash(master, vocal_pilot.MASTER_SHA256, "master")
    vocal_pilot.verify_hash(voices, vocal_pilot.VOICES_SHA256, "voices")
    return master, voices


def protected_hashes():
    found = {}
    for relative in PROTECTED_RELATIVE:
        path = ROOT / relative
        if path.is_file():
            found[relative] = sha256_file(path)
    return found


def key_bgr(bgr):
    """Separate a flat green screen by green dominance. Yellow is not keyed."""
    image = bgr.astype(np.float32)
    blue = image[:, :, 0]
    green = image[:, :, 1]
    red = image[:, :, 2]
    dominance = green - np.maximum(red, blue)
    alpha = np.clip((46.0 - dominance) / 30.0, 0.0, 1.0)
    spill = np.clip((dominance - 6.0) / 36.0, 0.0, 1.0)
    green_out = green * (1.0 - spill) + np.minimum(green, np.maximum(red, blue) + 8.0) * spill
    out = np.zeros(bgr.shape[:2] + (4,), np.uint8)
    out[:, :, 0] = np.clip(blue, 0, 255).astype(np.uint8)
    out[:, :, 1] = np.clip(green_out, 0, 255).astype(np.uint8)
    out[:, :, 2] = np.clip(red, 0, 255).astype(np.uint8)
    out[:, :, 3] = np.clip(alpha * 255.0, 0, 255).astype(np.uint8)
    return out


def _gradient():
    height = np.linspace(0.0, 1.0, HEIGHT, dtype=np.float32)[:, None]
    top = np.array([108.0, 86.0, 28.0], np.float32)
    bottom = np.array([42.0, 32.0, 12.0], np.float32)
    column = top * (1.0 - height) + bottom * height
    return np.repeat(column[:, None, :], WIDTH, axis=1)


_GRADIENT = None
_YY = None
_XX = None
_BUBBLES = None


def _bubbles():
    global _BUBBLES
    if _BUBBLES is None:
        rng = np.random.RandomState(19)
        _BUBBLES = [
            (
                int(rng.randint(30, WIDTH - 30)),
                int(rng.randint(5, 16)),
                28 + (bubble % 6) * 18,
                int(rng.randint(0, HEIGHT)),
                bubble % 2,
            )
            for bubble in range(22)
        ]
    return _BUBBLES


def background_frame(index):
    """Sand, caustics and bubbles move at different speeds."""
    global _GRADIENT, _YY, _XX
    if _GRADIENT is None:
        _GRADIENT = _gradient()
        _YY = np.linspace(0.0, 1.0, HEIGHT, dtype=np.float32)[:, None]
        _XX = np.linspace(0.0, 1.0, WIDTH, dtype=np.float32)[None, :]
    import cv2
    phase = index / float(FPS)
    far = 0.5 + 0.5 * np.sin(((_XX * 2.4) + phase * 0.10) * np.pi)
    sand = np.clip((_YY - 0.80) / 0.20, 0.0, 1.0) * (0.55 + 0.45 * far)
    mid = 0.5 + 0.5 * np.sin(((_YY * 10.0) + (_XX * 1.7) - phase * 0.42) * np.pi)
    mid_b = 0.5 + 0.5 * np.sin(((_YY * 6.0) - phase * 0.20) * np.pi)
    light = (mid * 0.62 + mid_b * 0.38)[..., None]
    sand_rgb = sand[..., None] * np.array([8.0, 16.0, 26.0], np.float32)
    frame = np.clip(_GRADIENT + light * np.array([16.0, 24.0, 8.0], np.float32) + sand_rgb, 0, 255).astype(np.uint8)
    for x0, size, speed, y0, kind in _bubbles():
        y = int((y0 - phase * speed) % (HEIGHT + 80) - 30)
        x = int((x0 + phase * (8 if kind else -6)) % WIDTH)
        color = (230, 214, 186) if kind else (200, 176, 140)
        cv2.circle(frame, (x, y), size, color, -1, lineType=cv2.LINE_AA)
    xx = np.linspace(-1.0, 1.0, WIDTH, dtype=np.float32)[None, :]
    vignette = np.clip(1.0 - 0.18 * (xx * xx) - 0.14 * ((_YY - 0.42) ** 2), 0.82, 1.0)
    return np.clip(frame.astype(np.float32) * vignette[..., None], 0, 255).astype(np.uint8)


def probe(path):
    output = subprocess.check_output([
        "ffprobe", "-v", "error", "-show_entries",
        "stream=index,codec_type,codec_name,width,height,r_frame_rate,nb_frames,sample_rate,channels",
        "-show_entries", "format=duration", "-of", "json", str(path),
    ], text=True)
    return json.loads(output)


def run_ffmpeg(command):
    proc = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if proc.returncode != 0:
        raise RuntimeError(proc.stderr.decode("utf-8", "replace")[-2000:])
    return proc


def decode_bgr_sequence(path, start, frame_count, fps=FPS):
    import cv2
    info = probe(path)
    video = next(stream for stream in info["streams"] if stream["codec_type"] == "video")
    width = int(video["width"])
    height = int(video["height"])
    duration = frame_count / float(fps)
    proc = subprocess.run([
        "ffmpeg", "-v", "error", "-ss", str(start), "-i", str(path),
        "-an", "-t", "%.6f" % duration, "-vf", "fps=%d" % fps,
        "-frames:v", str(frame_count), "-f", "rawvideo", "-pix_fmt", "bgr24", "pipe:1",
    ], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if proc.returncode != 0:
        raise RuntimeError(proc.stderr.decode("utf-8", "replace")[-1500:])
    raw = np.frombuffer(proc.stdout, dtype=np.uint8)
    expect = frame_count * height * width * 3
    if raw.size < expect:
        raise RuntimeError("short decode %s got %d bytes expected %d" % (path, raw.size, expect))
    frames = raw[:expect].reshape(frame_count, height, width, 3)
    return frames


def fit_scale(frames, max_h, max_w):
    sample = frames[::max(1, len(frames) // 6)]
    heights = []
    widths = []
    for frame in sample:
        alpha = key_bgr(frame)[:, :, 3]
        ys, xs = np.where(alpha > 24)
        if xs.size == 0:
            continue
        heights.append(int(ys.max() - ys.min() + 1))
        widths.append(int(xs.max() - xs.min() + 1))
    if not heights:
        return 1.0
    return float(min((HEIGHT * max_h) / float(np.median(heights)), (WIDTH * max_w) / float(np.median(widths))))


def paste_center(base, sprite):
    import cv2
    sh, sw = sprite.shape[:2]
    if sw < 2 or sh < 2:
        return base
    x = (WIDTH - sw) // 2
    y = (HEIGHT - sh) // 2
    x0 = max(0, x)
    y0 = max(0, y)
    x1 = min(WIDTH, x + sw)
    y1 = min(HEIGHT, y + sh)
    sx0 = x0 - x
    sy0 = y0 - y
    crop = sprite[sy0:sy0 + (y1 - y0), sx0:sx0 + (x1 - x0)]
    if crop.size == 0:
        return base
    alpha = crop[:, :, 3:4].astype(np.float32) / 255.0
    patch = base[y0:y1, x0:x1].astype(np.float32)
    mixed = crop[:, :, :3].astype(np.float32) * alpha + patch * (1.0 - alpha)
    base[y0:y1, x0:x1] = np.clip(mixed, 0, 255).astype(np.uint8)
    return base


def cover_frame(bgr):
    import cv2
    height, width = bgr.shape[:2]
    scale = max(WIDTH / float(width), HEIGHT / float(height))
    resized = cv2.resize(bgr, (int(round(width * scale)), int(round(height * scale))), interpolation=cv2.INTER_AREA)
    y = max(0, (resized.shape[0] - HEIGHT) // 2)
    x = max(0, (resized.shape[1] - WIDTH) // 2)
    return resized[y:y + HEIGHT, x:x + WIDTH].copy()


def plate_frame(directory, frame):
    import cv2
    folder = Path(directory)
    for name in ("frame_%04d.png" % frame, "frame_%05d.png" % frame):
        path = folder / name
        if path.is_file():
            image = cv2.imread(str(path), cv2.IMREAD_UNCHANGED)
            if image is None:
                raise RuntimeError("unreadable plate %s" % path)
            return image
    raise RuntimeError("missing plate frame %s" % frame)


def frame_plate(image, scale, focus_y):
    import cv2
    if image.ndim == 2:
        raise RuntimeError("plate has no color")
    if image.shape[2] == 3:
        alpha = np.full(image.shape[:2] + (1,), 255, np.uint8)
        image = np.concatenate([image, alpha], axis=2)
    height, width = image.shape[:2]
    resized = cv2.resize(
        image,
        (max(1, int(round(width * scale))), max(1, int(round(height * scale)))),
        interpolation=cv2.INTER_LANCZOS4 if scale >= 1 else cv2.INTER_AREA,
    )
    sh, sw = resized.shape[:2]
    cx = sw / 2.0
    cy = sh * float(focus_y)
    x0 = int(round(cx - WIDTH / 2.0))
    y0 = int(round(cy - HEIGHT / 2.0))
    canvas = np.zeros((HEIGHT, WIDTH, 4), np.uint8)
    src_x0 = max(0, x0)
    src_y0 = max(0, y0)
    dst_x0 = max(0, -x0)
    dst_y0 = max(0, -y0)
    copy_w = min(sw - src_x0, WIDTH - dst_x0)
    copy_h = min(sh - src_y0, HEIGHT - dst_y0)
    if copy_w > 0 and copy_h > 0:
        canvas[dst_y0:dst_y0 + copy_h, dst_x0:dst_x0 + copy_w] = resized[src_y0:src_y0 + copy_h, src_x0:src_x0 + copy_w]
    return canvas


def compose_movie(plan, source_dir, plate_dir, wav_path, destination):
    import cv2
    errors = validate_plan(plan)
    if errors:
        raise RuntimeError("refusing to assemble an invalid plan: " + "; ".join(errors))
    total = plan["audio"]["end_frame_exclusive"] - plan["audio"]["start_frame"]
    prepared = []
    cursor = 0
    for shot in plan["shots"]:
        item = dict(shot)
        item["start"] = cursor
        item["end"] = cursor + int(shot["duration_frames"])
        if shot["animation_mode"] == "source_clip":
            path = Path(source_dir) / shot["asset"]
            if not path.is_file():
                raise RuntimeError("missing source clip %s" % path)
            frames = decode_bgr_sequence(path, float(shot.get("source_in_seconds") or 0.0), int(shot["duration_frames"]))
            item["frames"] = frames
            if shot["background"] == "underwater_layers":
                item["scale"] = fit_scale(frames, float(shot.get("max_h") or 0.75), float(shot.get("max_w") or 0.88))
        prepared.append(item)
        cursor = item["end"]
    if cursor != total:
        raise RuntimeError("timeline length %d" % cursor)
    destination = Path(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    command = [
        "ffmpeg", "-y", "-v", "error",
        "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", "%dx%d" % (WIDTH, HEIGHT), "-r", str(FPS),
        "-i", "pipe:0",
        "-i", str(wav_path),
        "-map", "0:v:0", "-map", "1:a:0",
        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "18", "-preset", "veryfast",
        "-c:a", "aac", "-b:a", "192k", "-ar", str(SR),
        "-movflags", "+faststart",
        str(destination),
    ]
    proc = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    try:
        for frame in range(total):
            shot = next(item for item in prepared if item["start"] <= frame < item["end"])
            base = background_frame(frame)
            local = frame - shot["start"]
            if shot["animation_mode"] == "ae_singing":
                sprite = frame_plate(
                    plate_frame(plate_dir, frame),
                    float(shot.get("plate_scale") or 1.0),
                    float(shot.get("plate_focus_y") or 0.5),
                )
                paste_center(base, sprite)
            elif shot["background"] == "source_intact":
                base = cover_frame(shot["frames"][local])
            else:
                keyed = key_bgr(shot["frames"][local])
                scale = float(shot["scale"])
                resized = cv2.resize(
                    keyed,
                    (max(1, int(round(keyed.shape[1] * scale))), max(1, int(round(keyed.shape[0] * scale)))),
                    interpolation=cv2.INTER_LANCZOS4 if scale >= 1 else cv2.INTER_AREA,
                )
                paste_center(base, resized)
            rgb = base[:, :, ::-1]
            proc.stdin.write(rgb.tobytes())
    finally:
        if proc.stdin:
            proc.stdin.close()
    stderr = proc.stderr.read().decode("utf-8", "replace")
    code = proc.wait()
    if code != 0 or not destination.is_file():
        raise RuntimeError("ffmpeg assemble failed: " + stderr[-2000:])
    return destination


def write_excerpt(master_pcm, start_frame, end_frame, path):
    excerpt = master_pcm[start_frame * HOP:end_frame * HOP]
    expected = (end_frame - start_frame) * HOP
    if excerpt.shape[0] != expected:
        raise RuntimeError("excerpt samples %d expected %d" % (excerpt.shape[0], expected))
    vocal_pilot.write_wav(path, excerpt, SR)
    return excerpt


def mouth_for_excerpt(voice_pcm, start_frame, end_frame, mapping):
    excerpt = voice_pcm[start_frame * HOP:end_frame * HOP]
    total = end_frame - start_frame
    if excerpt.shape[0] != total * HOP:
        raise RuntimeError("voice excerpt length")
    events, _activity, _analysis = vocal_pilot.build_events(
        excerpt, SR, mapping, start_frame / float(FPS), total
    )
    errors = vocal_pilot.coverage_errors(events, total)
    if errors:
        raise RuntimeError("mouth coverage: " + "; ".join(errors))
    for event in events:
        if event.get("text") or event.get("phoneme") or event.get("status") != "acoustic_candidate":
            raise RuntimeError("mouth event left the B1 acoustic contract")
    return events, vocal_pilot.hold_keys(events)


def assert_ae_log(path):
    text = Path(path).read_text(encoding="utf-8", errors="replace") if Path(path).is_file() else ""
    if "COMPLETE" not in text or "ERROR" in text:
        tail = "\n".join(text.splitlines()[-25:])
        raise RuntimeError("After Effects did not complete\n" + tail)
    return text


def run_ae(timeout, request_path):
    pointer = ROOT / "output" / "vp01_active_request.txt"
    pointer.parent.mkdir(parents=True, exist_ok=True)
    pointer.write_text(str(Path(request_path).resolve()) + "\n", encoding="utf-8")
    proc = subprocess.run(
        ["bash", str(RUN_AE), str(JSX), str(timeout)],
        cwd=str(ROOT),
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    if proc.returncode != 0:
        raise RuntimeError("osascript exit %s\n%s" % (proc.returncode, (proc.stderr or proc.stdout)[-1500:]))


def performance_request(plan, keys, rig_aep, out_dir, action, render_start=0, render_end=None):
    out_dir = Path(out_dir)
    frames = plan["audio"]["end_frame_exclusive"] - plan["audio"]["start_frame"]
    if render_end is None:
        render_end = frames
    protected = [str((ROOT / relative).resolve()) for relative in PROTECTED_RELATIVE]
    return {
        "action": action,
        "log": str((out_dir / "ae.log").resolve()),
        "input_project": str(Path(rig_aep).resolve()),
        "output_project": str((out_dir / "YellowBabyShark_VP01.aep").resolve()),
        "frames_dir": str((out_dir / "plate").resolve()),
        "protected_projects": protected,
        "fps": FPS,
        "frames": frames,
        "width": WIDTH,
        "height": HEIGHT,
        "anchor": [1032, 696],
        "position": [960, 540],
        "render_start": int(render_start),
        "render_end": int(render_end),
        "render_ranges": singing_ranges(plan),
        "keys": keys,
        "eye_controls": (plan.get("rig") or {}).get("eye_controls") or "unavailable",
    }


def plate_alpha_report(path):
    import cv2
    image = cv2.imread(str(path), cv2.IMREAD_UNCHANGED)
    if image is None:
        return {"ok": False, "reason": "unreadable"}
    if image.ndim < 3 or image.shape[2] < 4:
        return {"ok": False, "reason": "no alpha channel", "shape": list(image.shape)}
    alpha = image[:, :, 3]
    top = alpha[:36, :]
    report = {
        "ok": bool(alpha.min() < 8 and alpha.max() > 200 and float(top.mean()) < 8),
        "alpha_min": int(alpha.min()),
        "alpha_max": int(alpha.max()),
        "corner": int(alpha[0, 0]),
        "top_mean": round(float(top.mean()), 2),
        "shape": list(image.shape),
    }
    if not report["ok"]:
        report["reason"] = "expected a transparent margin and an opaque character"
    return report


def technical_probe(path, expected_frames):
    document = probe(path)
    videos = [stream for stream in document["streams"] if stream["codec_type"] == "video"]
    audios = [stream for stream in document["streams"] if stream["codec_type"] == "audio"]
    errors = []
    if len(videos) != 1:
        errors.append("video streams %d" % len(videos))
    if len(audios) != 1:
        errors.append("audio streams %d" % len(audios))
    video = videos[0] if videos else {}
    audio = audios[0] if audios else {}
    if int(video.get("width") or 0) != WIDTH or int(video.get("height") or 0) != HEIGHT:
        errors.append("dimensions")
    if video.get("r_frame_rate") != "30/1":
        errors.append("frame rate %s" % video.get("r_frame_rate"))
    if video.get("codec_name") != "h264":
        errors.append("video codec")
    if str(video.get("nb_frames")) != str(expected_frames):
        errors.append("frames %s" % video.get("nb_frames"))
    if audio.get("codec_name") != "aac":
        errors.append("audio codec")
    return {"errors": errors, "video": video, "audio": audio, "format": document.get("format")}


def audio_lags(reference, candidate, sr=SR):
    length = min(len(reference), len(candidate))
    reference = reference[:length, 0] if reference.ndim == 2 else reference[:length]
    candidate = candidate[:length, 0] if getattr(candidate, "ndim", 1) == 2 else candidate[:length]
    positions = (0.12, 0.30, 0.50, 0.70, 0.88)
    radius = int(0.35 * sr)
    max_lag = int(0.08 * sr)
    rows = []
    for pos in positions:
        center = int(pos * length)
        a = max(0, center - radius)
        b = min(length, center + radius)
        lag = vocal_pilot.lag_samples(reference[a:b], candidate[a:b], max_lag)
        rows.append({
            "position": pos,
            "lag_samples": int(lag),
            "lag_ms": round(lag / float(sr) * 1000.0, 3),
            "within_one_frame": abs(lag) <= HOP,
        })
    return rows


def contact_sheet(video, plan, destination):
    from PIL import Image, ImageDraw
    destination = Path(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    tmp = destination.parent / "contact_frames"
    tmp.mkdir(parents=True, exist_ok=True)
    thumbs = []
    for shot in plan["shots"]:
        frame = int(shot["timeline_start_frame"] + shot["duration_frames"] // 2)
        image = tmp / ("%s.png" % shot["id"])
        run_ffmpeg([
            "ffmpeg", "-y", "-v", "error", "-i", str(video),
            "-vf", "select=eq(n\\,%d)" % frame, "-frames:v", "1", str(image),
        ])
        thumbs.append((shot["id"], image, frame))
    tile_w, tile_h = 480, 270
    columns = 4
    rows = (len(thumbs) + columns - 1) // columns
    sheet = Image.new("RGB", (columns * tile_w, rows * (tile_h + 28)), (8, 24, 36))
    draw = ImageDraw.Draw(sheet)
    for index, (label, path, frame) in enumerate(thumbs):
        thumb = Image.open(path).convert("RGB").resize((tile_w, tile_h))
        x = (index % columns) * tile_w
        y = (index // columns) * (tile_h + 28)
        sheet.paste(thumb, (x, y + 28))
        draw.text((x + 8, y + 6), "%s  frame %d" % (label, frame), fill=(230, 240, 245))
    sheet.save(destination)
    return destination


def build_keys(mouth_keys, body_keys):
    visible = [{"layer": "FACIAL_CONTROL", "slider": "MOUTH_VISIBLE", "interpolation": "hold", "keys": [[0, 100]]}]
    mouth = [{"layer": "FACIAL_CONTROL", "slider": "MOUTH_INDEX", "interpolation": "hold", "keys": mouth_keys}]
    return mouth + visible + body_keys


def command_listen(args):
    _document, bpm, phase = load_timing(args.timing)
    master, voices = locate_audio(args.audio_dir)
    master_pcm = vocal_pilot.decode_pcm(master)
    voice_pcm = vocal_pilot.decode_pcm(voices)
    if master_pcm.shape[0] != voice_pcm.shape[0]:
        raise SystemExit("master and voice length differ")
    rms = frame_rms(voice_pcm[:, 0])
    window = choose_window(rms, bpm, phase)
    beats = beat_table(bpm, phase, FPS, window["end_seconds"] + 2)
    plan = build_measured_plan(window, beats, git_sha(), rig_record(args.rig_aep))
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    opening_end = int(7.0 * FPS)
    first = window["included_blocks"][0]
    first_a = int(round(first["start_seconds"] * FPS))
    first_b = int(round(first["end_seconds"] * FPS))
    evidence = {
        "listening_performed": False,
        "method": "voice-stem frame RMS, smoothed, grouped into blocks. Compared with the quiet opening. Beat grid is BS02-A. No lyric text is assigned.",
        "master_sha256": vocal_pilot.MASTER_SHA256,
        "voices_sha256": vocal_pilot.VOICES_SHA256,
        "decoded_samples": int(master_pcm.shape[0]),
        "tempo_alteration": False,
        "opening_0_to_7s_mean_rms": round(float(np.mean(rms[:opening_end])), 6),
        "first_block_mean_rms": round(float(np.mean(rms[first_a:first_b])), 6),
        "window": window,
        "section_status": "provisional",
        "prior_asr": "BS02-A-R1 local ASR hypotheses were not adopted because no_speech_prob was high. This pilot does not repeat them as lyrics.",
    }
    write_json(out / "timing_evidence.json", evidence)
    write_json(out / "shot_plan.json", plan)
    print("window %s..%s frames %s shots %d" % (
        window["start_seconds"], window["end_seconds"], window["duration_frames"], len(plan["shots"])
    ))
    return plan, evidence, master_pcm, voice_pcm


def command_performance(args, plan, mouth_keys):
    out = Path(args.out)
    total_frames = plan["audio"]["end_frame_exclusive"] - plan["audio"]["start_frame"]
    relative_beats = sorted({
        int(round(float(cue) * FPS)) - int(plan["audio"]["start_frame"])
        for shot in plan["shots"] for cue in shot["beat_cues"]
    })
    body = motion_keys(total_frames, relative_beats)
    keys = build_keys(mouth_keys, body)
    if (plan.get("rig") or {}).get("eye_controls") == "available":
        keys.extend(eye_keys(total_frames, relative_beats))
    write_json(out / "control_keys.json", {"mouth_changes": len(mouth_keys), "keys": keys})
    before = protected_hashes()
    write_json(out / "protected_before.json", before)
    log_path = out / "ae.log"
    if log_path.exists():
        log_path.unlink()
    request = performance_request(plan, keys, args.rig_aep, out, "build")
    write_json(out / "ae_request.json", request)
    started = time.time()
    run_ae(args.ae_timeout, out / "ae_request.json")
    assert_ae_log(log_path)
    shutil.copyfile(log_path, out / "ae_build.log")
    ranges = singing_ranges(plan)
    if not ranges:
        raise RuntimeError("no singing frames to render")
    if args.limit_frames:
        ranges = [[ranges[0][0], min(ranges[0][1], ranges[0][0] + int(args.limit_frames))]]
    plate = out / "plate"
    if plate.exists():
        shutil.rmtree(plate)
    plate.mkdir(parents=True)
    log_path.write_text("", encoding="utf-8")
    request = performance_request(plan, keys, args.rig_aep, out, "saveframes", ranges[0][0], ranges[-1][1])
    request["render_ranges"] = ranges
    write_json(out / "ae_request.json", request)
    run_ae(max(args.ae_timeout, 7200), out / "ae_request.json")
    assert_ae_log(log_path)
    shutil.copyfile(log_path, out / "ae_render.log")
    elapsed = time.time() - started
    sample = plate / ("frame_%04d.png" % ranges[0][0])
    alpha = plate_alpha_report(sample)
    write_json(out / "plate_alpha.json", alpha)
    if not alpha.get("ok"):
        raise RuntimeError("plate alpha check failed: %s" % alpha)
    log_path.write_text("", encoding="utf-8")
    request = performance_request(plan, keys, args.rig_aep, out, "inventory")
    write_json(out / "ae_request.json", request)
    run_ae(600, out / "ae_request.json")
    assert_ae_log(log_path)
    shutil.copyfile(log_path, out / "ae_inventory.log")
    after = protected_hashes()
    if after != before:
        changed = [key for key in after if after.get(key) != before.get(key)]
        raise RuntimeError("protected files changed: %s" % ", ".join(changed))
    rendered = sum(end - start for start, end in ranges)
    write_json(out / "render_time.json", {"ae_seconds": round(elapsed, 3), "frames_rendered": rendered, "ranges": ranges})
    return elapsed


def inspect_source_frame(path):
    """Decide whether a flat green plate can be keyed without a rectangular matte."""
    frames = decode_bgr_sequence(path, 0.5, 1)
    bgr = frames[0]
    keyed = key_bgr(bgr)
    alpha = keyed[:, :, 3]
    blue = bgr[:, :, 0].astype(np.int16)
    green = bgr[:, :, 1].astype(np.int16)
    red = bgr[:, :, 2].astype(np.int16)
    yellow = (red > 180) & (green > 160) & (blue < 120)
    green_bg = (green > 140) & (green > red + 40) & (green > blue + 40)
    yellow_lost = int(np.count_nonzero(yellow & (alpha < 200)))
    green_kept = int(np.count_nonzero(green_bg & (alpha > 40)))
    green_fraction = float(np.mean(green_bg))
    usable = green_fraction > 0.55 and yellow_lost < 800 and green_kept < 120
    return {
        "file": Path(path).name,
        "green_fraction": round(green_fraction, 4),
        "yellow_pixels_lost": yellow_lost,
        "green_pixels_kept": green_kept,
        "decision": "green_dominance" if usable else "source_intact",
        "reason": "flat green screen and the yellow body stays opaque" if usable else "clean extraction is not available; the clip stays intact",
    }


def apply_source_inspection(plan, source_dir):
    reports = []
    by_name = {}
    for shot in plan["shots"]:
        if shot.get("animation_mode") != "source_clip":
            continue
        name = shot["asset"]
        if name not in by_name:
            by_name[name] = inspect_source_frame(Path(source_dir) / name)
            reports.append(by_name[name])
        decision = by_name[name]["decision"]
        if decision == "source_intact":
            shot["background"] = "source_intact"
            shot.pop("key", None)
        else:
            shot["background"] = "underwater_layers"
            shot["key"] = "green_dominance"
    return reports


def command_all(args):
    started = time.time()
    plan, evidence, master_pcm, voice_pcm = command_listen(args)
    mapping = vocal_pilot.load_mapping(args.mapping or MAPPING)
    events, mouth_keys = mouth_for_excerpt(
        voice_pcm,
        plan["audio"]["start_frame"],
        plan["audio"]["end_frame_exclusive"],
        mapping,
    )
    out = Path(args.out)
    write_json(out / "mouth_events.json", {
        "selector": "bs02_b1_acoustic",
        "status": "acoustic_candidate",
        "confirmed_phonemes": 0,
        "events": len(events),
        "mouth_changes": max(0, len(mouth_keys) - (1 if mouth_keys else 0)),
        "rows": events,
        "hold_keys": mouth_keys,
    })
    wav = out / "audio" / "master_excerpt.wav"
    write_excerpt(master_pcm, plan["audio"]["start_frame"], plan["audio"]["end_frame_exclusive"], wav)
    inspection = apply_source_inspection(plan, args.source_dir)
    errors = validate_plan(plan)
    if errors:
        raise RuntimeError("plan invalid after source inspection: " + "; ".join(errors))
    write_json(out / "shot_plan.json", plan)
    write_json(out / "source_inspection.json", {"clips": inspection})
    render_seconds = command_performance(args, plan, mouth_keys)
    if args.limit_frames:
        print("limited plate render only")
        return
    video = out / "YellowBabyShark_Pilot.mp4"
    compose_started = time.time()
    compose_movie(plan, args.source_dir, out / "plate", wav, video)
    compose_seconds = time.time() - compose_started
    report = technical_probe(video, plan["audio"]["end_frame_exclusive"] - plan["audio"]["start_frame"])
    decoded = vocal_pilot.decode_pcm(video)
    reference = vocal_pilot.decode_pcm(wav)
    lags = audio_lags(reference, decoded)
    report["audio_lag"] = lags
    report["audio_lag_pass"] = all(row["within_one_frame"] for row in lags)
    if report["errors"] or not report["audio_lag_pass"]:
        write_json(out / "probe.json", report)
        raise RuntimeError("technical probe failed: %s" % report)
    sheet = contact_sheet(video, plan, out / "contact_sheet.png")
    write_json(out / "probe.json", report)
    metrics = {
        "active_work_note": "Wall clock of this command. It does not include earlier reading of the task.",
        "command_seconds": round(time.time() - started, 3),
        "ae_seconds": render_seconds,
        "compose_seconds": round(compose_seconds, 3),
        "manual_steps": [
            "After Effects 2026 must be free of unsaved work and must not have a project open with unsaved changes.",
            "Audio, source clips, rig projects, and BS02-A timing stay outside Git.",
        ],
        "reused_source_shots": [shot["asset"] for shot in plan["shots"] if shot["animation_mode"] == "source_clip"],
        "new_ae_shots": [shot["id"] for shot in plan["shots"] if shot["animation_mode"] == "ae_singing"],
        "failed_attempts": [
            {
                "what": "The first build request stored a relative ae.log path. After Effects wrote the log beside the JSX, so the Python check reported that After Effects did not complete.",
                "result": "The performance project had already been saved with no missing footage. The request log path is now absolute, and the JSX resolves a relative log under the project root.",
            },
            {
                "what": "A full plate was rendered from Y01-B1-R1. Those eye sliders do not move pixels.",
                "result": "The pilot was rendered again from the verified Y01-B2 project so the gaze keys move. Blink sliders stay at 0 because the lid drawing is a flat skin-colored patch.",
            },
        ],
    }
    write_json(out / "production_time.json", metrics)
    write_qa(out, plan, evidence, report, metrics, sheet)
    print("pilot %s" % video)


def write_qa(out, plan, evidence, report, metrics, sheet):
    lines = [
        "# VP01 technical probe",
        "",
        "Section status: provisional. Lyric text was not confirmed.",
        "",
        "Window %.3f–%.3f s (%d frames)." % (
            plan["audio"]["start_seconds"], plan["audio"]["end_seconds"],
            plan["audio"]["end_frame_exclusive"] - plan["audio"]["start_frame"],
        ),
        "",
        "Video %sx%s %s %s frames. Audio %s." % (
            report["video"].get("width"), report["video"].get("height"),
            report["video"].get("r_frame_rate"), report["video"].get("nb_frames"),
            report["audio"].get("codec_name"),
        ),
        "",
        "Audio lag:",
    ]
    for row in report["audio_lag"]:
        lines.append("- position %.2f: %s ms (%s samples)" % (row["position"], row["lag_ms"], row["lag_samples"]))
    lines.append("")
    lines.append("Contact sheet: %s" % sheet.name)
    lines.append("AE seconds: %s. Compose seconds: %s." % (metrics["ae_seconds"], metrics["compose_seconds"]))
    rig = plan.get("rig") or {}
    lines.append("Rig: %s. Eye controls: %s. Blink policy: %s." % (
        rig.get("id"), rig.get("eye_controls"), rig.get("blink_policy"),
    ))
    if rig.get("blink_reason"):
        lines.append(rig["blink_reason"])
    lines.append("Base SHA: %s." % plan.get("base_sha"))
    lines.append("Mouth selector: bs02_b1_acoustic. Confirmed lyric text: none.")
    lines.append("")
    lines.append("Voice blocks inside the excerpt:")
    for block in evidence["window"].get("included_blocks") or []:
        lines.append("- %.3f–%.3f" % (block["start_seconds"], block["end_seconds"]))
    lines.append("")
    lines.append("Later voice-stem blocks are measurements only. They are not shots in the pilot.")
    (Path(out) / "QA_REPORT.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def build_parser():
    parser = argparse.ArgumentParser(description="VP01 Yellow Baby Shark pilot")
    sub = parser.add_subparsers(dest="command")

    def add_common(command):
        command.add_argument("--audio-dir", default=str(Path.home() / "Desktop" / "babyshark-audio"))
        command.add_argument("--source-dir", default=str(ROOT / "assets" / "source" / "yellow-video"))
        command.add_argument("--rig-aep", default=str(default_rig()))
        command.add_argument("--timing", default=str(ROOT / "output" / "BS02-A" / "song_timing.json"))
        command.add_argument("--mapping", default=str(MAPPING))
        command.add_argument("--out", default=str(ROOT / "output" / "VP01"))
        command.add_argument("--ae-timeout", type=int, default=1800)
        command.add_argument("--limit-frames", type=int, default=0)

    listen = sub.add_parser("listen")
    add_common(listen)
    check = sub.add_parser("check")
    check.add_argument("--plan", required=True)
    assemble = sub.add_parser("assemble")
    add_common(assemble)
    assemble.add_argument("--plan", required=True)
    assemble.add_argument("--plate")
    assemble.add_argument("--wav")
    run_all = sub.add_parser("all")
    add_common(run_all)
    return parser


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command == "check":
        errors = validate_plan(read_json(args.plan))
        if errors:
            raise SystemExit("invalid plan: " + "; ".join(errors))
        print("plan ok")
        return
    if args.command == "listen":
        command_listen(args)
        return
    if args.command == "assemble":
        plan = read_json(args.plan)
        compose_movie(plan, args.source_dir, args.plate, args.wav, Path(args.out) / "YellowBabyShark_Pilot.mp4")
        return
    if args.command == "all":
        command_all(args)
        return
    parser.print_help()
    raise SystemExit(2)


if __name__ == "__main__":
    main()
