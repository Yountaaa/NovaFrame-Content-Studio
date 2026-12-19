"""Local and hosted readiness checks that never reveal credential values."""

from __future__ import annotations

import importlib.util
import json
import os
import shutil
import sys
from pathlib import Path
from typing import Any

from .settings import PROJECT_ROOT, RuntimeSettings, read_config
from .sources import load_seed_ideas


def _available(command: str) -> bool:
    return bool(shutil.which(command) or Path(command).is_file())


def _json_secret(env_name: str, path: Path) -> dict[str, Any]:
    raw = os.getenv(env_name, "").strip()
    if not raw:
        try:
            raw = path.read_text(encoding="utf-8")
        except OSError:
            return {}
    try:
        value = json.loads(raw)
    except (TypeError, json.JSONDecodeError):
        return {}
    return value if isinstance(value, dict) else {}


def diagnose(root: Path | None = None) -> dict[str, Any]:
    """Return a safe readiness report; secrets are represented only as booleans."""
    root = root or PROJECT_ROOT
    config = read_config(root / "config.toml")
    settings = RuntimeSettings.from_env(root)
    try:
        seeds = load_seed_ideas(root / "data" / "seed_ideas.json")
        seed_ok, seed_detail = True, f"{len(seeds)} approved source-linked ideas"
    except (OSError, ValueError, TypeError) as exc:
        seed_ok, seed_detail = False, type(exc).__name__

    checks = [
        {"name": "Python 3.11+", "ok": sys.version_info >= (3, 11), "detail": ".".join(map(str, sys.version_info[:3]))},
        {"name": "Pillow", "ok": importlib.util.find_spec("PIL") is not None, "detail": "installed" if importlib.util.find_spec("PIL") else "install project requirements"},
        {"name": "Piper voice engine", "ok": importlib.util.find_spec("piper") is not None, "detail": "installed" if importlib.util.find_spec("piper") else "install project requirements"},
        {"name": "FFmpeg", "ok": _available(settings.ffmpeg), "detail": "available" if _available(settings.ffmpeg) else "not found on PATH"},
        {"name": "FFprobe", "ok": _available(settings.ffprobe), "detail": "available" if _available(settings.ffprobe) else "not found on PATH"},
        {"name": "Approved source ideas", "ok": seed_ok, "detail": seed_detail},
    ]
    switches = {
        "automatic publishing": os.getenv("PUBLISH_ENABLED", "false").lower() == "true",
        "YouTube enabled": os.getenv("YOUTUBE_ENABLED", str(config["platforms"]["youtube"]["enabled"])).lower() == "true",
        "Instagram enabled": os.getenv("INSTAGRAM_ENABLED", str(config["platforms"]["instagram"]["enabled"])).lower() == "true",
    }
    youtube_token = _json_secret("YOUTUBE_TOKEN_JSON", root / ".secrets" / "youtube-token.json")
    youtube_scope_set = set(youtube_token.get("scopes", []))
    required_youtube_scopes = {"https://www.googleapis.com/auth/youtube.upload", "https://www.googleapis.com/auth/youtube.readonly"}
    instagram_token = _json_secret("INSTAGRAM_ACCESS_TOKEN", root / ".secrets" / "instagram-token.json")
    credential_presence = {
        "YouTube credential present": bool(youtube_token),
        "YouTube credential has refresh token": bool(youtube_token.get("refresh_token")),
        "YouTube credential has required scopes": required_youtube_scopes.issubset(youtube_scope_set),
        "Instagram credential present": bool(os.getenv("INSTAGRAM_ACCESS_TOKEN")) or bool(instagram_token.get("access_token")),
        "Instagram account ID present": bool(os.getenv("INSTAGRAM_USER_ID")) or bool(instagram_token.get("user_id")),
        "Cloudflare AI credential present": bool(os.getenv("CF_ACCOUNT_ID") and os.getenv("CF_API_TOKEN")),
    }
    publish_checks = []
    for platform, label in (("youtube", "YouTube"), ("instagram", "Instagram")):
        if switches["automatic publishing"] and switches[f"{label} enabled"] and not credential_presence[f"{label} credential present"]:
            publish_checks.append(f"{label} is enabled but its credential is not configured")
    if switches["automatic publishing"] and switches["YouTube enabled"]:
        if not credential_presence["YouTube credential has refresh token"]:
            publish_checks.append("YouTube credential is not refreshable; reconnect the account")
        if not credential_presence["YouTube credential has required scopes"]:
            publish_checks.append("YouTube credential does not declare the required upload and read scopes")
    if switches["automatic publishing"] and switches["Instagram enabled"] and not credential_presence["Instagram account ID present"]:
        publish_checks.append("Instagram account ID is missing")
    if (os.getenv("GITHUB_ACTIONS", "false").lower() == "true" and switches["automatic publishing"]
            and switches["Instagram enabled"] and os.getenv("PAGES_ENABLED", "false").lower() != "true"):
        publish_checks.append("Instagram publishing on GitHub Actions requires Pages to be enabled")
    ready = all(check["ok"] for check in checks)
    return {
        "status": "ready" if ready and not publish_checks else ("needs_setup" if not ready else "review_required"),
        "checks": checks,
        "publishing_switches": switches,
        "credential_presence": credential_presence,
        "publishing_warnings": publish_checks,
        "hosted_runner": os.getenv("GITHUB_ACTIONS", "false").lower() == "true",
        "schedule_utc": config.get("automation", {}).get("schedule_utc", "07:25"),
    }
