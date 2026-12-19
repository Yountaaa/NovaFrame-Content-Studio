"""Readable, bounded subtitles; each cue is proportionally timed to Piper's audio."""

from __future__ import annotations

import re
from pathlib import Path


MAX_LINE_CHARS = 30
MAX_LINES = 2


def _wrap(text: str) -> list[str]:
    words = text.split()
    rows: list[str] = []
    current = ""
    for word in words:
        if len(word) > MAX_LINE_CHARS:
            raise ValueError(f"Subtitle word exceeds {MAX_LINE_CHARS} characters")
        candidate = f"{current} {word}".strip()
        if len(candidate) <= MAX_LINE_CHARS:
            current = candidate
        else:
            if current:
                rows.append(current)
            current = word
    if current:
        rows.append(current)
    if len(rows) > MAX_LINES:
        # Split lengthy narration lines into separate timed cues before reaching this function.
        raise ValueError("Subtitle cue exceeds two safe-area lines")
    return rows


def _stamp(seconds: float) -> str:
    milliseconds = max(0, round(seconds * 1000))
    hours, milliseconds = divmod(milliseconds, 3_600_000)
    minutes, milliseconds = divmod(milliseconds, 60_000)
    whole_seconds, milliseconds = divmod(milliseconds, 1000)
    return f"{hours:02}:{minutes:02}:{whole_seconds:02},{milliseconds:03}"


def _sentences(text: str) -> list[str]:
    pieces = re.split(r"(?<=[.!?])\s+", text.strip())
    output: list[str] = []
    for piece in pieces:
        # Split by actual greedy wrapping, not only total length: two lines can
        # overflow even when their combined text is under 60 chars because each
        # line has its own unused space at the end.
        chunk: list[str] = []
        for word in piece.split():
            candidate = " ".join([*chunk, word])
            try:
                _wrap(candidate)
            except ValueError:
                if not chunk:
                    raise
                output.append(" ".join(chunk))
                chunk = [word]
                _wrap(word)
            else:
                chunk.append(word)
        if chunk:
            output.append(" ".join(chunk))
    return output


def write_srt(text: str, duration: float, path: Path) -> list[dict[str, float | str]]:
    sentences = _sentences(text)
    if not sentences:
        raise ValueError("Cannot caption an empty script")
    weights = [max(1, len(re.sub(r"\W", "", sentence))) for sentence in sentences]
    total = sum(weights)
    cursor = 0.0
    cues: list[dict[str, float | str]] = []
    for index, (sentence, weight) in enumerate(zip(sentences, weights), start=1):
        start = cursor
        end = duration if index == len(sentences) else cursor + duration * weight / total
        # Keep a short breathing gap between captions without losing the final word.
        lines = _wrap(sentence)
        body = "\n".join(lines)
        cues.append({"start": start, "end": end, "text": body})
        cursor = end
    parts = []
    for index, cue in enumerate(cues, start=1):
        parts.append(f"{index}\n{_stamp(float(cue['start']))} --> {_stamp(float(cue['end']))}\n{cue['text']}\n")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(parts), encoding="utf-8")
    return cues
