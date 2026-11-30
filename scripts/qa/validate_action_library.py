"""Validate library/action_library.json without a jsonschema package."""
from pathlib import Path
import json
import sys

ROOT = Path(__file__).resolve().parents[2]
CANDIDATES = [
    ROOT / "library" / "action_library.json",
    ROOT / "output" / "BS01-B02" / "action_library.json",
]
REQUIRED = [
    "id", "display_name", "view", "category", "source_composition",
    "fps", "duration_frames", "duration_seconds", "timing",
    "entry_pose", "exit_pose", "transitions", "channels",
    "mouth_animation", "playback_rate_range", "limitations",
]
VIEWS = {"front", "side"}
CATEGORIES = {"facial", "swimming", "fin", "dance"}
TIMING = {"loop", "one_shot"}
TRANSITIONS = {"control_blend", "hard_cut"}
EXPECTED = {
    "FACE_NEUTRAL": 30, "FACE_BLINK": 15, "FACE_CHEERFUL": 30,
    "FACE_GAZE_LEFT": 20, "FACE_GAZE_RIGHT": 20, "FACE_GAZE_UP": 20, "FACE_GAZE_DOWN": 20,
    "FACE_SINGING_LOOP": 240,
    "FRONT_IDLE": 60, "FRONT_SWIM_GENTLE": 240, "FRONT_FIN_GREETING": 180,
    "FRONT_FIN_LIFT_LEFT": 45, "FRONT_FIN_LIFT_RIGHT": 45,
    "SIDE_SWIM_GENTLE": 60, "SIDE_SWIM_NATURAL": 60, "SIDE_SWIM_MUSICAL": 60,
    "DANCE_BOUNCE": 30, "DANCE_SWAY": 60, "DANCE_LEAN_LEFT": 45, "DANCE_LEAN_RIGHT": 45,
    "DANCE_FIN_GREETING": 90, "DANCE_BASIC_LOOP": 240, "DANCE_SINGING_LOOP": 240,
}
KNOWN_CHANNELS = {
    "body", "fin_left", "fin_right", "fin_lower", "fin_dorsal",
    "mouth", "gaze", "blink", "cheerful", "swim_deform",
}


def fail(errors):
    for error in errors:
        print("ERROR " + error)
    print("INVALID " + str(len(errors)))
    return 1


def main():
    path = next((item for item in CANDIDATES if item.exists()), None)
    if path is None:
        return fail(["missing action_library.json"])
    data = json.loads(path.read_text())
    errors = []
    if data.get("fps") != 30:
        errors.append("library fps is not 30")
    if "channels" not in data or not isinstance(data["channels"], dict):
        errors.append("library channels missing")
    actions = data.get("actions")
    if not isinstance(actions, list) or not actions:
        return fail(errors + ["actions missing"])
    seen = set()
    inventory_path = ROOT / "output" / "BS01-B02" / "comp_inventory.json"
    inventory = None
    if inventory_path.exists():
        inventory = set(json.loads(inventory_path.read_text()).get("compositions", []))
    for action in actions:
        ident = action.get("id", "?")
        for field in REQUIRED:
            if field not in action:
                errors.append(ident + " missing " + field)
        if ident in seen:
            errors.append("duplicate id " + ident)
        seen.add(ident)
        if action.get("view") not in VIEWS:
            errors.append(ident + " bad view")
        if action.get("category") not in CATEGORIES:
            errors.append(ident + " bad category")
        if action.get("timing") not in TIMING:
            errors.append(ident + " bad timing")
        if action.get("fps") != 30:
            errors.append(ident + " fps is not 30")
        frames = action.get("duration_frames")
        seconds = action.get("duration_seconds")
        if not isinstance(frames, int) or frames < 1:
            errors.append(ident + " bad duration_frames")
        elif isinstance(seconds, (int, float)) and abs(seconds - frames / 30.0) > 0.02:
            errors.append(ident + " duration_seconds does not match frames")
        if ident in EXPECTED and frames != EXPECTED[ident]:
            errors.append(ident + " frames " + str(frames) + " expected " + str(EXPECTED[ident]))
        rate = action.get("playback_rate_range")
        if not isinstance(rate, list) or len(rate) != 2 or rate[0] > rate[1]:
            errors.append(ident + " bad playback_rate_range")
        transitions = action.get("transitions") or []
        if not transitions or any(item not in TRANSITIONS for item in transitions):
            errors.append(ident + " bad transitions")
        channels = action.get("channels") or []
        if not channels:
            errors.append(ident + " has no channels")
        for channel in channels:
            if channel not in KNOWN_CHANNELS:
                errors.append(ident + " unknown channel " + channel)
            if channel not in data.get("channels", {}) and channel != "swim_deform":
                errors.append(ident + " channel " + channel + " is not in the library channel map")
        if action.get("view") == "side" and action.get("playback_rate_range") != [1, 1]:
            errors.append(ident + " side action claims a retiming range")
        if not action.get("source_composition"):
            errors.append(ident + " missing source composition")
        elif inventory is not None and action["source_composition"] not in inventory:
            errors.append(ident + " source composition is not in the project: " + action["source_composition"])
        if not isinstance(action.get("mouth_animation"), bool):
            errors.append(ident + " mouth_animation is not boolean")
        if not isinstance(action.get("limitations"), list) or not action["limitations"]:
            errors.append(ident + " limitations missing")
    missing = [ident for ident in EXPECTED if ident not in seen]
    for ident in missing:
        errors.append("catalog missing " + ident)
    extra = sorted(seen - set(EXPECTED))
    for ident in extra:
        errors.append("unexpected action " + ident)
    if errors:
        return fail(errors)
    print("VALID " + str(len(actions)) + " actions from " + str(path))
    return 0


if __name__ == "__main__":
    sys.exit(main())
