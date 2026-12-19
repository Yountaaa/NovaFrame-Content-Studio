"""Render motion-art frames to 1080x1920 H.264/AAC using FFmpeg."""

from __future__ import annotations

import json
import math
import shutil
import subprocess
import wave
from pathlib import Path
from typing import Any

from .captions import write_srt
from .visuals import draw_visual_frame


def audio_duration(wav_path: Path) -> float:
    with wave.open(str(wav_path), "rb") as source:
        return source.getnframes() / source.getframerate()


def _font_path() -> str:
    candidates = (
        Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
        Path("/usr/share/fonts/truetype/liberation2/LiberationSans-Bold.ttf"),
        Path("C:/Windows/Fonts/arialbd.ttf"),
        Path("C:/Windows/Fonts/Arial.ttf"),
    )
    return next((str(path) for path in candidates if path.exists()), "")


def _safe_filter_path(path: Path) -> str:
    return path.resolve().as_posix().replace(":", r"\:").replace("'", r"\'")


def _probe_duration(path: Path, ffprobe: str) -> float:
    command = [ffprobe, "-v", "error", "-show_entries", "format=duration", "-of", "json", str(path)]
    result = subprocess.run(command, capture_output=True, text=True, check=True)
    return float(json.loads(result.stdout)["format"]["duration"])


def render_video(idea: dict[str, Any], script: dict[str, Any], wav_path: Path, output_path: Path,
                 work_dir: Path, *, width: int = 1080, height: int = 1920, fps: int = 30,
                 ffmpeg: str = "ffmpeg", ffprobe: str = "ffprobe", seed: int = 0) -> dict[str, Any]:
    if not shutil.which(ffmpeg) and not Path(ffmpeg).is_file():
        raise FileNotFoundError("FFmpeg was not found. Install FFmpeg or set the FFMPEG environment variable.")
    if not shutil.which(ffprobe) and not Path(ffprobe).is_file():
        raise FileNotFoundError("FFprobe was not found. Install FFmpeg or set the FFPROBE environment variable.")
    if width % 2 or height % 2:
        raise ValueError("H.264 yuv420p output requires even width and height")
    duration = audio_duration(wav_path)
    if duration < 5 or duration > 160:
        raise ValueError(f"Narration duration {duration:.2f}s falls outside the 5–160 second safety range")
    work_dir.mkdir(parents=True, exist_ok=True)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    captions_path = work_dir / f"{output_path.stem}.srt"
    cues = write_srt(script["text"], duration, captions_path)
    title_path = work_dir / f"{output_path.stem}.title.txt"
    title_path.write_text(script["title"], encoding="utf-8")
    graph_path = work_dir / f"{output_path.stem}.filters.txt"
    title_textfile = _safe_filter_path(title_path)
    subtitle_file = _safe_filter_path(captions_path)
    font = _font_path()
    font_part = f"fontfile='{_safe_filter_path(Path(font))}':" if font else ""
    graph = (
        f"[0:v]scale={width}:{height}:flags=lanczos,fps={fps},"
        f"drawtext={font_part}textfile='{title_textfile}':fontcolor=white:fontsize=64:"
        "line_spacing=12:box=1:boxcolor=0x10263BE0:boxborderw=24:"
        "x=(w-text_w)/2:y=170:enable='between(t,0,4.5)',"
        f"subtitles='{subtitle_file}':force_style='FontName=DejaVu Sans,FontSize=42,"
        "PrimaryColour=&H00FFFFFF,OutlineColour=&H00111A28,BackColour=&HAA10263B,"
        "Bold=1,BorderStyle=3,Outline=2,Shadow=0,Alignment=2,MarginV=270,MarginL=100,MarginR=100'"
        "[v]"
    )
    graph_path.write_text(graph, encoding="utf-8")
    frame_count = math.ceil(duration * fps)
    command = [
        ffmpeg, "-hide_banner", "-loglevel", "error", "-y",
        "-f", "rawvideo", "-pixel_format", "rgb24", "-video_size", "540x960", "-framerate", str(fps), "-i", "pipe:0",
        "-i", str(wav_path), "-filter_complex_script", str(graph_path), "-map", "[v]", "-map", "1:a:0",
        "-frames:v", str(frame_count), "-c:v", "libx264", "-preset", "veryfast", "-crf", "19",
        "-profile:v", "high", "-pix_fmt", "yuv420p", "-r", str(fps), "-c:a", "aac", "-b:a", "128k",
        "-movflags", "+faststart", "-shortest", str(output_path),
    ]
    process = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    assert process.stdin is not None
    try:
        for frame_number in range(frame_count):
            frame = draw_visual_frame(idea, frame_number, fps, seed)
            process.stdin.write(frame)
        process.stdin.close()
        stderr = process.stderr.read().decode("utf-8", errors="replace") if process.stderr else ""
        return_code = process.wait(timeout=300)
    except (BrokenPipeError, OSError, subprocess.TimeoutExpired) as exc:
        process.kill()
        process.wait()
        raise RuntimeError(f"FFmpeg rendering failed while streaming frames: {exc}") from exc
    if return_code != 0:
        raise RuntimeError(f"FFmpeg rendering failed: {stderr[-3000:]}")
    return {
        "path": str(output_path),
        "duration": _probe_duration(output_path, ffprobe),
        "frame_count": frame_count,
        "fps": fps,
        "width": width,
        "height": height,
        "subtitle_cues": len(cues),
        "size_bytes": output_path.stat().st_size,
    }
