"""Write ACTION_CATALOG.md from the measured action library JSON."""
from pathlib import Path
import json
import sys

ROOT = Path(__file__).resolve().parents[2]


def main():
    source = ROOT / "output" / "BS01-B02" / "action_library.json"
    if not source.exists():
        source = ROOT / "library" / "action_library.json"
    data = json.loads(source.read_text())
    lines = [
        "# Blue Shark action catalog",
        "",
        "Library %s. %s fps. Baseline %s BPM (%s frames per beat)." % (
            data.get("library_version"), data.get("fps"),
            data.get("baseline_bpm"), data.get("frames_per_beat_at_baseline")),
        "",
        "Front and side are separate rigs. Same-view transitions may blend rig controls. A view change is a hard cut.",
        "",
        "| ID | View | Category | Comp | Frames | Seconds | Timing | BPM | Entry | Exit | Mouth | Rate |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for action in data["actions"]:
        rate = action["playback_rate_range"]
        lines.append("| `%s` | %s | %s | `%s` | %s | %s | %s | %s | %s | %s | %s | %s–%s |" % (
            action["id"], action["view"], action["category"], action["source_composition"],
            action["duration_frames"], action["duration_seconds"], action["timing"],
            action.get("native_bpm") if action.get("native_bpm") is not None else "—",
            action["entry_pose"], action["exit_pose"],
            "yes" if action["mouth_animation"] else "no",
            rate[0], rate[1],
        ))
    lines.append("")
    lines.append("## Notes")
    lines.append("")
    for action in data["actions"]:
        lines.append("### %s" % action["id"])
        lines.append("")
        lines.append(action["display_name"] + ". Channels: " + ", ".join(action["channels"]) + ".")
        lines.append("Transitions: " + ", ".join(action["transitions"]) + ".")
        for note in action["limitations"]:
            lines.append("- " + note)
        lines.append("")
    if data.get("limitations"):
        lines.append("## Library limits")
        lines.append("")
        for note in data["limitations"]:
            lines.append("- " + note)
        lines.append("")
    text = "\n".join(lines)
    for dest in (ROOT / "library" / "ACTION_CATALOG.md", ROOT / "output" / "BS01-B02" / "ACTION_CATALOG.md"):
        if dest.parent.exists():
            dest.write_text(text)
            print(dest)
    return 0


if __name__ == "__main__":
    sys.exit(main())
