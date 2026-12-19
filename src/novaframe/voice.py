"""Piper voice generation. The selected English voice is listed as CC0 by its maintainers."""

from __future__ import annotations

import subprocess
import sys
import wave
from pathlib import Path


MODEL_BY_LANGUAGE = {
    "en": "en_US-joe-medium",
    "fr": "fr_FR-mls-medium",
}


def ensure_voice(model: str, model_dir: Path) -> None:
    model_dir.mkdir(parents=True, exist_ok=True)
    model_file = model_dir / f"{model}.onnx"
    if model_file.exists() and Path(str(model_file) + ".json").exists():
        return
    command = [sys.executable, "-m", "piper_tts.download_voices", model, "--data-dir", str(model_dir)]
    completed = subprocess.run(command, capture_output=True, text=True, check=False)
    if completed.returncode != 0 or not model_file.exists():
        raise RuntimeError(f"Could not download Piper voice '{model}': {completed.stderr[-1500:]}")


def synthesize(text: str, output_wav: Path, language: str = "en", model_dir: Path | None = None) -> float:
    if not text.strip():
        raise ValueError("Narration text is empty")
    model_dir = model_dir or Path("voice-models")
    model = MODEL_BY_LANGUAGE.get(language)
    if not model:
        raise ValueError(f"No Piper model is configured for language '{language}'")
    ensure_voice(model, model_dir)
    output_wav.parent.mkdir(parents=True, exist_ok=True)
    command = [
        sys.executable, "-m", "piper_tts", "-m", model, "--data-dir", str(model_dir),
        "-f", str(output_wav), "--sentence-silence", "0.18", "--", text,
    ]
    completed = subprocess.run(command, capture_output=True, text=True, check=False)
    if completed.returncode != 0 or not output_wav.exists():
        raise RuntimeError(f"Piper narration failed: {completed.stderr[-1500:]}")
    with wave.open(str(output_wav), "rb") as wav_file:
        return wav_file.getnframes() / float(wav_file.getframerate())
