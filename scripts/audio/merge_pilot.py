"""Merge approved B1 mouth holds onto a private copy of the C dance rig.

The merge writes MOUTH_INDEX only. It does not clear channels, rest the mouth,
rebuild the dance, or open a protected project for saving.
"""

from __future__ import annotations

from pathlib import Path


FPS = 30
SR = 44100
CLIP_START = 5.0
CLIP_END = 30.0
CLIP_FRAMES = 750
MOUTH_MIN = 0
MOUTH_MAX = 6
SAMPLE_TOLERANCE = 1e-5

PROTECTED_NAMES = (
    "BlueShark_AnimationLibrary.aep",
    "BlueShark_SingingPilot.aep",
    "BlueShark_SingingRefined.aep",
    "BlueShark_DancePilot.aep",
)
STAGE_DIRS = ("BS02-D", "BS02-D.staging")
READONLY_SOURCES = {
    "sample_b1": "BlueShark_SingingPilot.aep",
    "sample_c": "BlueShark_DancePilot.aep",
}


def is_protected_project(path):
    candidate = Path(path)
    if candidate.name in PROTECTED_NAMES:
        return True
    return any(part in PROTECTED_NAMES for part in candidate.parts)


def in_private_stage(path):
    return any(part in STAGE_DIRS for part in Path(path).parts)


def assert_merge_target(path):
    """Accept only the combined project inside the private D stage."""
    candidate = Path(path)
    if candidate.suffix.lower() != ".aep":
        raise ValueError("merge target must be an AEP")
    if is_protected_project(candidate):
        raise ValueError("refusing protected project %s" % candidate.name)
    if not in_private_stage(candidate):
        raise ValueError("refusing project outside BS02-D")
    if candidate.name != "BlueShark_CombinedPilot.aep":
        raise ValueError("refusing unexpected project name %s" % candidate.name)
    return candidate


def assert_readonly_source(path, mode):
    expected = READONLY_SOURCES.get(mode)
    if expected is None:
        raise ValueError("unknown read-only mode")
    candidate = Path(path)
    if candidate.name != expected:
        raise ValueError("read-only %s must open %s" % (mode, expected))
    return candidate


def excerpt_bounds(start=CLIP_START, end=CLIP_END, sample_rate=SR):
    """Sample span of the master excerpt. End is exclusive."""
    first = int(round(float(start) * sample_rate))
    last = int(round(float(end) * sample_rate))
    if last <= first:
        raise ValueError("empty excerpt")
    return first, last


def frames_from_events(events, total_frames=CLIP_FRAMES):
    """Expand hold events to one integer mouth index per frame."""
    frames = [None] * int(total_frames)
    for event in events:
        start = int(event["start_frame"])
        end = int(event["end_frame_exclusive"])
        index = int(event["mouth_index"])
        if index != event["mouth_index"] or not MOUTH_MIN <= index <= MOUTH_MAX:
            raise ValueError("mouth index outside 0-6")
        if start < 0 or end > total_frames or end <= start:
            raise ValueError("mouth event outside the clip")
        for frame in range(start, end):
            if frames[frame] is not None:
                raise ValueError("overlapping mouth events at %d" % frame)
            frames[frame] = index
    missing = [frame for frame, value in enumerate(frames) if value is None]
    if missing:
        raise ValueError("mouth timeline has gaps, first %d" % missing[0])
    return frames


def coalesce_holds(frames):
    """One hold at each change. Adjacent identical states stay one hold."""
    if not frames:
        raise ValueError("empty mouth timeline")
    keys = [[0, int(frames[0])]]
    for frame, value in enumerate(frames):
        index = int(value)
        if index != keys[-1][1]:
            keys.append([frame, index])
    return keys


def replay_holds(keys, total_frames):
    """Step replay. Holds do not blend between keys."""
    if not keys or int(keys[0][0]) != 0:
        raise ValueError("mouth holds must start at frame 0")
    frames = []
    key_index = 0
    current = int(keys[0][1])
    for frame in range(int(total_frames)):
        while key_index + 1 < len(keys) and int(keys[key_index + 1][0]) <= frame:
            key_index += 1
            current = int(keys[key_index][1])
        frames.append(current)
    return frames


def holds_match_frames(keys, frames):
    return replay_holds(keys, len(frames)) == [int(value) for value in frames]


def reject_destructive_request(request):
    if request.get("clear_channels"):
        raise ValueError("clear_channels is refused on the combined rig")
    if request.get("rest_mouth"):
        raise ValueError("rest_mouth is refused on the combined rig")
    writes = list(request.get("writes") or [])
    if writes != ["MOUTH_INDEX"]:
        raise ValueError("the merge may write only MOUTH_INDEX")
    return request


def build_merge_request(events, project, total_frames=CLIP_FRAMES):
    assert_merge_target(project)
    frames = frames_from_events(events, total_frames)
    keys = coalesce_holds(frames)
    if not holds_match_frames(keys, frames):
        raise ValueError("coalescing changed the per-frame mouth")
    request = {
        "schema": "bs02d.merge_request.v1",
        "mode": "merge",
        "project": str(Path(project)),
        "frames": int(total_frames),
        "fps": FPS,
        "mouth_channel": "MOUTH_INDEX",
        "mouth_keys": keys,
        "mouth_changes": max(0, len(keys) - 1),
        "writes": ["MOUTH_INDEX"],
        "rest_mouth": False,
    }
    return reject_destructive_request(request)


def compare_mouth(expected, actual, tolerance=SAMPLE_TOLERANCE):
    mismatches = []
    if len(expected) != len(actual):
        raise ValueError("mouth length %d != %d" % (len(expected), len(actual)))
    worst = 0.0
    for frame, (left, right) in enumerate(zip(expected, actual)):
        value = float(right)
        delta = abs(value - int(left))
        if delta > worst:
            worst = delta
        if delta > tolerance or int(round(value)) != int(left):
            mismatches.append({
                "frame": frame,
                "expected": int(left),
                "actual": value,
                "delta": delta,
            })
    return mismatches, worst


def compare_columns(left_rows, right_rows, columns, tolerance=SAMPLE_TOLERANCE):
    if len(left_rows) != len(right_rows):
        raise ValueError("sample length %d != %d" % (len(left_rows), len(right_rows)))
    mismatches = []
    worst = 0.0
    for frame, (left, right) in enumerate(zip(left_rows, right_rows)):
        for name in columns:
            delta = abs(float(left[name]) - float(right[name]))
            if delta > worst:
                worst = delta
            if delta > tolerance:
                mismatches.append({
                    "frame": frame,
                    "control": name,
                    "c": float(left[name]),
                    "d": float(right[name]),
                    "delta": delta,
                })
    return mismatches, worst


def _key_token(row):
    return (
        row.get("layer"),
        row.get("control"),
        round(float(row.get("time", 0.0)), 6),
        round(float(row.get("value", 0.0)), 6),
        row.get("inInterp"),
        row.get("outInterp"),
        row.get("inSpeed"),
        row.get("inInfluence"),
        row.get("outSpeed"),
        row.get("outInfluence"),
        row.get("continuous"),
        row.get("autoBezier"),
    )


def changed_controls(before, after, ignore=("MOUTH_INDEX",)):
    """Controls whose key identity changed. Mouth is ignored by default."""
    ignored = set(ignore)

    def grouped(rows):
        groups = {}
        for row in rows:
            control = row.get("control")
            if control in ignored:
                continue
            groups.setdefault(control, []).append(_key_token(row))
        for control in groups:
            groups[control] = tuple(sorted(groups[control]))
        return groups

    left = grouped(before)
    right = grouped(after)
    names = set(left) | set(right)
    return sorted(name for name in names if left.get(name) != right.get(name))


def numeric_close(left, right, tolerance):
    if left is None and right is None:
        return True
    if left is None or right is None:
        return False
    if isinstance(left, (list, tuple)) or isinstance(right, (list, tuple)):
        if not isinstance(left, (list, tuple)) or not isinstance(right, (list, tuple)):
            return False
        if len(left) != len(right):
            return False
        return all(numeric_close(a, b, tolerance) for a, b in zip(left, right))
    if isinstance(left, bool) or isinstance(right, bool):
        return bool(left) is bool(right)
    if isinstance(left, str) or isinstance(right, str):
        return left == right
    return abs(float(left) - float(right)) <= tolerance


def compare_key_props(before, after, ignore=("MOUTH_INDEX",), tolerance=SAMPLE_TOLERANCE):
    """Non-mouth key lists, including ease and interpolation, must agree."""
    ignored = set(ignore)

    def grouped(rows):
        groups = {}
        for row in rows:
            if row.get("control") in ignored:
                continue
            groups.setdefault((row.get("layer"), row.get("control")), []).append(row)
        return groups

    left = grouped(before)
    right = grouped(after)
    mismatches = []
    names = sorted(set(left) | set(right))
    fields = (
        "time", "value", "inInterp", "outInterp",
        "inSpeed", "inInfluence", "outSpeed", "outInfluence",
        "continuous", "autoBezier",
    )
    for name in names:
        lkeys = left.get(name) or []
        rkeys = right.get(name) or []
        if len(lkeys) != len(rkeys):
            mismatches.append({"control": name[1], "layer": name[0], "reason": "count", "c": len(lkeys), "d": len(rkeys)})
            continue
        order_left = sorted(lkeys, key=lambda row: float(row.get("time", 0.0)))
        order_right = sorted(rkeys, key=lambda row: float(row.get("time", 0.0)))
        for index, (lrow, rrow) in enumerate(zip(order_left, order_right)):
            for field in fields:
                if not numeric_close(lrow.get(field), rrow.get(field), tolerance):
                    mismatches.append({
                        "control": name[1],
                        "layer": name[0],
                        "key": index,
                        "field": field,
                        "c": lrow.get(field),
                        "d": rrow.get(field),
                    })
    return mismatches


def extremum_frame(values, start, end, target, prefer):
    start = max(1, int(start))
    end = min(len(values) - 1, int(end))
    if end <= start:
        return int(target)
    candidates = []
    for frame in range(start, end):
        here = values[frame]
        left = values[frame - 1]
        right = values[frame + 1]
        if prefer == "max" and here >= left and here >= right and (here > left or here > right):
            candidates.append(frame)
        if prefer == "min" and here <= left and here <= right and (here < left or here < right):
            candidates.append(frame)
    if not candidates:
        window = list(values[start:end])
        offset = window.index(max(window) if prefer == "max" else min(window))
        return start + offset
    return min(candidates, key=lambda frame: (abs(frame - int(target)), frame))


def blink_peak_frames(values, threshold=99.0):
    return [frame for frame, value in enumerate(values) if float(value) >= threshold]
