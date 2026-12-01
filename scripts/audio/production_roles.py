"""Schema checks for a five-shark song role map.

The checker accepts a synthetic example or a future measured map. It does not
read the song, infer equal sections, or treat acoustic energy as a verse.
"""

from __future__ import annotations

import json
from pathlib import Path


SCHEMA = "babyshark.role_assignment.v1"
CHARACTERS = (
    ("baby_shark", "yellow", 1),
    ("mommy_shark", "purple", 2),
    ("daddy_shark", "blue", 3),
    ("grandma_shark", "orange", 4),
    ("grandpa_shark", "green", 5),
)
TRACKS = ("mouth", "body", "fin", "gaze", "blink")
CHARACTER_IDS = {item[0] for item in CHARACTERS}


def load_document(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def validate_role_document(document):
    """Return a list of error strings. An empty list is a valid map."""
    errors = []
    if document.get("schema") != SCHEMA:
        errors.append("schema")
    if document.get("song_timestamps") is True:
        errors.append("song timestamps are not allowed in this check")
    if document.get("lyrics"):
        errors.append("lyrics are not stored in the role map")
    characters = document.get("characters") or []
    if [ (item.get("character_id"), item.get("color"), item.get("order")) for item in characters ] != [
        (name, color, order) for name, color, order in CHARACTERS
    ]:
        errors.append("character sequence")
    known_sections = {}
    for section in document.get("sections") or []:
        section_id = section.get("assigned_section_id")
        if not section_id or section_id in known_sections:
            errors.append("section id")
            continue
        start = section.get("absolute_start_seconds")
        end = section.get("absolute_end_seconds")
        if not isinstance(start, (int, float)) or not isinstance(end, (int, float)) or end <= start:
            errors.append("section timing %s" % section_id)
        leads = list(section.get("lead_singer_ids") or [])
        backing = list(section.get("backing_singer_ids") or [])
        if any(name not in CHARACTER_IDS for name in leads + backing):
            errors.append("unknown singer %s" % section_id)
        if set(leads) & set(backing):
            errors.append("lead and backing overlap %s" % section_id)
        known_sections[section_id] = section
    finale = [section for section in document.get("sections") or [] if section.get("coordinated_singing")]
    if len(finale) != 1:
        errors.append("finale")
    elif set(finale[0].get("lead_singer_ids") or []) != CHARACTER_IDS or not finale[0].get("individual_dance"):
        errors.append("finale cast")
    seen = set()
    for performer in document.get("performers") or []:
        character_id = performer.get("character_id")
        section_id = performer.get("assigned_section_id")
        if character_id not in CHARACTER_IDS:
            errors.append("performer character")
            continue
        if section_id not in known_sections:
            errors.append("performer section %s" % character_id)
            continue
        key = (character_id, section_id)
        if key in seen:
            errors.append("duplicate performer %s" % character_id)
        seen.add(key)
        role = performer.get("role")
        section = known_sections[section_id]
        leads = set(section.get("lead_singer_ids") or [])
        backing = set(section.get("backing_singer_ids") or [])
        if role == "lead" and character_id not in leads:
            errors.append("lead mismatch %s" % character_id)
        if role == "backing" and character_id not in backing:
            errors.append("backing mismatch %s" % character_id)
        if role == "visible_non_singer" and character_id in leads | backing:
            errors.append("non-singer listed as singer %s" % character_id)
        tracks = performer.get("tracks") or {}
        if tuple(tracks) != TRACKS and set(tracks) != set(TRACKS):
            errors.append("tracks %s" % character_id)
        mouth = tracks.get("mouth") or {}
        singing = role in ("lead", "backing")
        if singing and mouth.get("active") is not True:
            errors.append("singer mouth inactive %s" % character_id)
        if role == "visible_non_singer" and (mouth.get("active") is True or mouth.get("rest") is not True):
            errors.append("non-singer mouth %s" % character_id)
        for name in ("body", "fin", "gaze", "blink"):
            track = tracks.get(name) or {}
            if track.get("independent") is not True:
                errors.append("track %s %s is not independent" % (character_id, name))
    if not seen:
        errors.append("no performers")
    return errors
