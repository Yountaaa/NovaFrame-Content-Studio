"""Fail-closed technical checks. Any unproven video is quarantined before upload."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import wave
from pathlib import Path
from typing import Any


_TITLE_STOPWORDS = {
    "a", "an", "the", "and", "or", "but", "if", "as", "at", "by", "for", "from",
    "in", "into", "of", "on", "to", "up", "with", "is", "are", "was", "were", "be",
    "been", "being", "this", "that", "these", "those", "it", "its", "you", "your",
    "we", "they", "them", "he", "she", "our", "their", "can", "could", "do", "does",
    "did", "why", "how", "what", "where", "when", "who", "which",
}


def _title_matches_narration(title: str, narration: str) -> bool:
    """Require at least one meaningful shared term, including short names like Sun."""
    title_terms = {
        word.casefold() for word in re.findall(r"[A-Za-z0-9]+", title)
        if word.casefold() not in _TITLE_STOPWORDS
    }
    narration_terms = {word.casefold() for word in re.findall(r"[A-Za-z0-9]+", narration)}
    return not title_terms or bool(title_terms.intersection(narration_terms))


def _probe(path: Path, ffprobe: str) -> dict[str, Any]:
    command = [
        ffprobe, "-v", "error", "-show_entries",
        "format=duration,size:stream=codec_type,codec_name,width,height,r_frame_rate,sample_rate,channels",
        "-of", "json", str(path),
    ]
    result = subprocess.run(command, capture_output=True, text=True, check=False)
    if result.returncode != 0:
        raise ValueError(f"FFprobe could not read video: {result.stderr[-1000:]}")
    return json.loads(result.stdout)


def _check_audio(wav_path: Path) -> tuple[float, bool]:
    with wave.open(str(wav_path), "rb") as source:
        frames = source.readframes(source.getnframes())
        duration = source.getnframes() / source.getframerate()
        sample_width = source.getsampwidth()
    if sample_width == 2:
        peak = max((abs(int.from_bytes(frames[i:i+2], "little", signed=True)) for i in range(0, len(frames)-1, 2)), default=0)
        return duration, peak > 40
    return duration, any(frames)


def _check_subtitles(srt_path: Path, duration: float) -> int:
    data = srt_path.read_text(encoding="utf-8")
    blocks = [block for block in re.split(r"\n\s*\n", data.strip()) if block]
    if not blocks:
        raise ValueError("Subtitles are missing")
    for block in blocks:
        lines = block.splitlines()
        if len(lines) < 3 or "-->" not in lines[1]:
            raise ValueError("Subtitle file contains a malformed cue")
        caption_lines = lines[2:]
        if len(caption_lines) > 2 or any(len(line) > 30 for line in caption_lines):
            raise ValueError("Subtitle text exceeds the mobile safe area")
        stamps = lines[1].split(" --> ")
        for stamp in stamps:
            h, m, s = stamp.replace(",", ".").split(":")
            if int(h) * 3600 + int(m) * 60 + float(s) > duration + 0.15:
                raise ValueError("Subtitle cue extends beyond the video")
    return len(blocks)


def validate_video(path: Path, wav_path: Path, srt_path: Path, script: dict[str, Any], idea: dict[str, Any],
                   ffmpeg: str = "ffmpeg", ffprobe: str = "ffprobe", *, width: int = 1080, height: int = 1920,
                   fps: int = 30, max_duration: float = 160.0) -> dict[str, Any]:
    if not path.is_file() or path.stat().st_size < 10_000:
        raise ValueError("Video is missing or implausibly small")
    if not script.get("text", "").strip() or len(script["text"].split()) < 12:
        raise ValueError("Narration text is empty or too short")
    if not idea.get("source_url", "").startswith("https://"):
        raise ValueError("Source link is missing or not HTTPS")
    if not idea.get("title") or len(idea["title"]) > 100:
        raise ValueError("Video title is missing or exceeds 100 characters")
    if not _title_matches_narration(idea["title"], script["text"]):
        raise ValueError("Title does not appear to match the narration")
    sentences = re.split(r"(?<=[.!?])\s+", script["text"])
    normalized = [re.sub(r"\W+", " ", sentence.casefold()).strip() for sentence in sentences if sentence.strip()]
    if len(normalized) != len(set(normalized)):
        raise ValueError("Narration contains a repeated sentence")
    probe = _probe(path, ffprobe)
    streams = probe.get("streams", [])
    video = next((stream for stream in streams if stream.get("codec_type") == "video"), None)
    audio = next((stream for stream in streams if stream.get("codec_type") == "audio"), None)
    if not video or not audio:
        raise ValueError("Video and audio streams are both required")
    if (video.get("width"), video.get("height")) != (width, height):
        raise ValueError(f"Incorrect resolution: {video.get('width')}x{video.get('height')}")
    if video.get("codec_name") != "h264" or audio.get("codec_name") != "aac":
        raise ValueError("Expected H.264 video and AAC audio codecs")
    if video.get("r_frame_rate") != f"{fps}/1":
        raise ValueError(f"Unsupported frame rate: {video.get('r_frame_rate')}")
    duration = float(probe.get("format", {}).get("duration", 0))
    narration_duration, audio_ok = _check_audio(wav_path)
    if not audio_ok:
        raise ValueError("Narration audio is silent or empty")
    if duration < 5 or duration > max_duration or abs(duration - narration_duration) > 0.75:
        raise ValueError("Video duration is invalid or narration appears cut off")
    subtitle_count = _check_subtitles(srt_path, duration)
    decode = subprocess.run([ffmpeg, "-v", "error", "-i", str(path), "-f", "null", "-"], capture_output=True, text=True, check=False)
    if decode.returncode != 0:
        raise ValueError(f"Full video decode failed: {decode.stderr[-1000:]}")
    return {
        "ok": True,
        "duration": round(duration, 3),
        "width": width,
        "height": height,
        "video_codec": "h264",
        "audio_codec": "aac",
        "subtitle_cues": subtitle_count,
        "bytes": path.stat().st_size,
        "source_url": idea["source_url"],
    }
