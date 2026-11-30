"""Transcribe a local recording with a local Whisper model.

This process must not upload audio. It sets the Hugging Face offline flags
before importing the model and refuses to run unless those flags stay set.
Word text from this tool is a provisional hypothesis, not a lyric sheet.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.metadata
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path


def _sha256(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _require_offline():
    os.environ["HF_HUB_OFFLINE"] = "1"
    os.environ["TRANSFORMERS_OFFLINE"] = "1"
    os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"
    if os.environ.get("HF_HUB_OFFLINE") != "1":
        raise RuntimeError("HF_HUB_OFFLINE could not be set")


def decode_wav(song, destination, sample_rate=16000):
    """Mono PCM wav for the local model. The master file is not modified."""
    subprocess.check_call(
        [
            "ffmpeg", "-y", "-v", "error",
            "-i", str(song),
            "-ac", "1", "-ar", str(sample_rate),
            "-c:a", "pcm_s16le",
            str(destination),
        ]
    )


def transcribe(wav_path, model):
    _require_offline()
    from faster_whisper import WhisperModel

    engine = WhisperModel(model, device="cpu", compute_type="int8", local_files_only=True)
    segments, info = engine.transcribe(
        str(wav_path),
        word_timestamps=True,
        vad_filter=False,
        condition_on_previous_text=False,
        beam_size=5,
        temperature=0.0,
        without_timestamps=False,
    )
    rows = []
    for segment in segments:
        words = []
        for word in segment.words or []:
            words.append({
                "start": round(float(word.start), 3),
                "end": round(float(word.end), 3),
                "probability": round(float(word.probability), 3),
                "text": word.word,
            })
        rows.append({
            "start": round(float(segment.start), 3),
            "end": round(float(segment.end), 3),
            "avg_logprob": round(float(segment.avg_logprob), 3),
            "no_speech_prob": round(float(segment.no_speech_prob), 3),
            "text": (segment.text or "").strip(),
            "words": words,
        })
    snapshot = Path(model).name
    weight = None
    for candidate in Path(model).iterdir() if Path(model).is_dir() else []:
        if candidate.name == "model.bin" or candidate.is_symlink() and candidate.name == "model.bin":
            weight = candidate.resolve()
            break
    return {
        "tool": "faster-whisper",
        "tool_version": importlib.metadata.version("faster-whisper"),
        "engine": "ctranslate2",
        "engine_version": importlib.metadata.version("ctranslate2"),
        "model_name": "Systran/faster-whisper-small",
        "model_snapshot": snapshot,
        "model_sha256": None if weight is None else _sha256(weight),
        "license": "MIT",
        "local_files_only": True,
        "offline": True,
        "device": "cpu",
        "compute_type": "int8",
        "settings": {
            "word_timestamps": True,
            "vad_filter": False,
            "condition_on_previous_text": False,
            "beam_size": 5,
            "temperature": 0.0,
            "language": None,
        },
        "language": info.language,
        "language_probability": round(float(info.language_probability), 3),
        "audio_duration_seconds": round(float(info.duration), 3),
        "limitation": (
            "Singing and repeated syllables are outside reliable speech transcription. "
            "Segment text is provisional. A high no_speech_prob means the words were "
            "not adopted as the vocal text. This run did not listen and did not upload audio."
        ),
        "segments": rows,
    }


def main(argv=None):
    _require_offline()
    parser = argparse.ArgumentParser(description="Local offline transcription.")
    parser.add_argument("--song", required=True)
    parser.add_argument("--model", required=True)
    parser.add_argument("--out", required=True)
    args = parser.parse_args(argv)
    model = Path(args.model)
    if not model.is_dir():
        print("ASR model directory is missing: %s" % model, file=sys.stderr)
        return 2
    destination = Path(args.out)
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="bs02a-r1-asr-") as temporary:
        wav_path = Path(temporary) / "mix16k.wav"
        decode_wav(args.song, wav_path)
        payload = transcribe(wav_path, str(model))
    destination.write_text(json.dumps(payload, indent=1) + "\n")
    print(
        "asr segments %d language %s probability %s"
        % (len(payload["segments"]), payload["language"], payload["language_probability"])
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
