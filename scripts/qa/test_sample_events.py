"""Synthetic coverage check for singing-pilot frame sampling. No song audio."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import qa_singing_pilot


def event(kind, start, end, index=0):
    return {
        "kind": kind,
        "start_frame": start,
        "end_frame_exclusive": end,
        "mouth_index": index,
    }


def main():
    events = [event("rest", 0, 70)]
    events.append(event("hold", 70, 90, 3))
    events.append(event("attack", 90, 92, 3))
    events.append(event("hold", 92, 200, 5))
    events.append(event("rest", 200, 450))
    events.append(event("hold", 450, 470, 2))
    events.append(event("phrase_tail", 470, 474, 3))
    events.append(event("hold", 474, 670, 6))
    events.append(event("rest", 670, 750))
    chosen = qa_singing_pilot.sample_events(events, 20)
    frames = [frame for frame, _event in chosen]
    kinds = set(item["kind"] for _frame, item in chosen)
    assert len(chosen) >= 8, len(chosen)
    assert any(frame < 300 for frame in frames), frames
    assert any(frame >= 440 for frame in frames), frames
    assert "rest" in kinds and "hold" in kinds
    assert "attack" in kinds and "phrase_tail" in kinds
    print("PASS sample spans both sections (%d events)" % len(chosen))


if __name__ == "__main__":
    main()
