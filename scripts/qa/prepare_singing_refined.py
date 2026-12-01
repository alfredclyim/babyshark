"""Copy the B1 singing project and write the B2 render request.

The copy is the only project After Effects opens. The library and the
accepted B1 project stay untouched. The master excerpt is also written to
output/BS02-B2/audio so the saved project still finds it after staging is
promoted.
"""

from __future__ import annotations

import hashlib
import json
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "audio"))
import vocal_pilot


ROOT = Path(__file__).resolve().parents[2]
STAGE = ROOT / "output" / "BS02-B2.staging"
FINAL_AUDIO = ROOT / "output" / "BS02-B2" / "audio" / "master_excerpt.wav"
B1_PROJECT = ROOT / "output" / "BS02-B1" / "BlueShark_SingingPilot.aep"
LIBRARY = ROOT / "output" / "BS01-B02" / "BlueShark_AnimationLibrary.aep"
TIMING = ROOT / "output" / "BS02-A" / "song_timing.json"


def sha256(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def snapshot_hashes():
    rows = {
        "library": {"path": str(LIBRARY), "sha256": sha256(LIBRARY)},
        "timing": {"path": str(TIMING), "sha256": sha256(TIMING)},
        "b1_project": {"path": str(B1_PROJECT), "sha256": sha256(B1_PROJECT)},
        "sources": [],
    }
    for line in (ROOT / "output" / "source_sha256.txt").read_text().splitlines():
        digest, rel = line.strip().split(None, 1)
        path = ROOT / rel
        rows["sources"].append({"path": rel, "sha256": digest, "current": sha256(path)})
    return rows


def main():
    events_path = STAGE / "mouth_events.json"
    excerpt = STAGE / "audio" / "master_excerpt.wav"
    if not events_path.is_file() or not excerpt.is_file():
        raise SystemExit("staging events and master excerpt are required")
    if not B1_PROJECT.is_file():
        raise SystemExit("B1 project missing")
    document = json.loads(events_path.read_text())
    events = document["events"]
    errors = vocal_pilot.coverage_errors(events, vocal_pilot.PILOT_FRAMES)
    if errors:
        raise SystemExit("coverage failed: " + "; ".join(errors))
    if any(int(event["mouth_index"]) == 4 for event in events):
        raise SystemExit("downturn index is present without frown evidence")
    FINAL_AUDIO.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(excerpt, FINAL_AUDIO)
    destination = STAGE / "BlueShark_SingingRefined.aep"
    shutil.copyfile(B1_PROJECT, destination)
    keys = document["keys"]
    stamp = hashlib.sha256(json.dumps(keys).encode("utf-8")).hexdigest()
    stamp_path = STAGE / "frames_stamp.txt"
    frame_dir = STAGE / "frames"
    previous = stamp_path.read_text().strip() if stamp_path.is_file() else ""
    if previous != stamp and frame_dir.exists():
        shutil.rmtree(frame_dir)
    stamp_path.write_text(stamp + "\n")
    request = {
        "project": str(destination),
        "audio_wav": str(FINAL_AUDIO),
        "frames": vocal_pilot.PILOT_FRAMES,
        "frame_start": 0,
        "frame_end": vocal_pilot.PILOT_FRAMES,
        "skip_existing": True,
        "mouth_keys": keys,
    }
    (STAGE / "refine_request.json").write_text(json.dumps(request) + "\n")
    hashes = snapshot_hashes()
    (STAGE / "hashes_before.json").write_text(json.dumps(hashes, indent=2) + "\n")
    print("project", destination)
    print("audio", FINAL_AUDIO)
    print("keys", len(keys), "events", len(events))
    print("b1", hashes["b1_project"]["sha256"])
    print("library", hashes["library"]["sha256"])


if __name__ == "__main__":
    main()
