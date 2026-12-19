"""Load the small, human-editable TOML configuration and safe environment values."""

from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Any


def _resolve_project_root() -> Path:
    """Find the checked-out project even when the CLI runs from site-packages."""
    configured_root = os.getenv("NOVAFRAME_PROJECT_ROOT", "").strip()
    workflow_root = os.getenv("GITHUB_WORKSPACE", "").strip()
    if configured_root or workflow_root:
        return Path(configured_root or workflow_root).expanduser().resolve()

    module_root = Path(__file__).resolve().parents[2]
    if (module_root / "config.toml").is_file():
        return module_root
    current_root = Path.cwd()
    if (current_root / "config.toml").is_file():
        return current_root.resolve()
    return module_root


PROJECT_ROOT = _resolve_project_root()


def read_config(path: Path | None = None) -> dict[str, Any]:
    config_path = path or PROJECT_ROOT / "config.toml"
    with config_path.open("rb") as handle:
        config = tomllib.load(handle)
    return config


@dataclass(frozen=True)
class RuntimeSettings:
    root: Path
    output_dir: Path
    quarantine_dir: Path
    state_db: Path
    work_dir: Path
    ffmpeg: str
    ffprobe: str
    publish_enabled: bool

    @classmethod
    def from_env(cls, root: Path | None = None) -> "RuntimeSettings":
        root = root or PROJECT_ROOT
        runtime_dir = Path(os.getenv("NOVAFRAME_RUNTIME_DIR", root / "runtime"))
        output_dir = Path(os.getenv("NOVAFRAME_OUTPUT_DIR", root / "output"))
        quarantine_dir = Path(os.getenv("NOVAFRAME_QUARANTINE_DIR", root / "quarantine"))
        for directory in (runtime_dir, output_dir, quarantine_dir):
            directory.mkdir(parents=True, exist_ok=True)
        publish_enabled = os.getenv("PUBLISH_ENABLED", "false").strip().lower() == "true"
        return cls(
            root=root,
            output_dir=output_dir,
            quarantine_dir=quarantine_dir,
            state_db=Path(os.getenv("NOVAFRAME_DB", runtime_dir / "novaframe.sqlite3")),
            work_dir=Path(os.getenv("NOVAFRAME_WORK_DIR", runtime_dir / "work")),
            ffmpeg=os.getenv("FFMPEG", "ffmpeg"),
            ffprobe=os.getenv("FFPROBE", "ffprobe"),
            publish_enabled=publish_enabled,
        )
