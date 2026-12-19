"""Command line interface. Generation defaults to review mode; uploading requires two opt-ins."""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from .auth import connect_instagram, connect_youtube
from .diagnostics import diagnose
from .db import Database
from .pipeline import clear_instagram_media, collect_stats, generate, publish_ready, stage_instagram_media, write_dashboard
from .publish.instagram import refresh_long_lived_token
from .settings import RuntimeSettings


def _print(value: object) -> None:
    print(json.dumps(value, indent=2, ensure_ascii=False))


def _load_local_env() -> None:
    env_path = Path(__file__).resolve().parents[2] / ".env"
    if not env_path.is_file():
        return
    for line in env_path.read_text(encoding="utf-8").splitlines():
        value = line.strip()
        if not value or value.startswith("#") or "=" not in value:
            continue
        key, raw = value.split("=", 1)
        key, raw = key.strip(), raw.strip()
        if raw[:1] == raw[-1:] and raw[:1] in {"'", '"'} and len(raw) >= 2:
            raw = raw[1:-1]
        if key and key.replace("_", "").isalnum():
            os.environ.setdefault(key, raw)


def main(argv: list[str] | None = None) -> int:
    _load_local_env()
    parser = argparse.ArgumentParser(prog="novaframe", description="NovaFrame short-video studio")
    commands = parser.add_subparsers(dest="command", required=True)
    run_parser = commands.add_parser("run", help="Generate videos for review; never publishes by default")
    run_parser.add_argument("--count", type=int, default=10)
    run_parser.add_argument("--sample", action="store_true", help="Use the ten curated, source-linked sample ideas")
    run_parser.add_argument("--language", choices=("en", "fr"), default="en")
    publish_parser = commands.add_parser("publish", help="Publish already-reviewed, quality-passed videos")
    publish_parser.add_argument("--platform", choices=("youtube", "instagram"), required=True)
    publish_parser.add_argument("--dry-run", action="store_true", help="Simulate eligibility without contacting a platform or changing publication records")
    commands.add_parser("dashboard", help="Refresh the local dashboard data from the real database")
    commands.add_parser("doctor", help="Check local runtime and account setup without exposing secrets")
    commands.add_parser("stats", help="Fetch platform statistics through connected official APIs")
    commands.add_parser("stage-instagram", help="Stage pending videos for a temporary public Pages deployment")
    commands.add_parser("clear-instagram-media", help="Remove temporary video copies from the dashboard site")
    commands.add_parser("checkpoint", help="Flush the local database before it is saved to cloud cache")
    commands.add_parser("auth-youtube", help="Connect YouTube locally through Google's official OAuth flow")
    commands.add_parser("auth-instagram", help="Exchange a temporary Instagram token locally")
    commands.add_parser("refresh-instagram", help="Refresh the locally saved long-lived Instagram token")
    args = parser.parse_args(argv)
    try:
        if args.command == "run":
            _print(generate(args.count, sample=args.sample, language=args.language))
            return 0
        if args.command == "publish":
            if args.dry_run:
                _print(publish_ready(args.platform, dry_run=True))
                return 0
            enabled = os.getenv("PUBLISH_ENABLED", "false").strip().lower() == "true"
            if not enabled:
                raise RuntimeError("Publication is locked. First review the videos, then set PUBLISH_ENABLED=true.")
            if os.getenv(f"{args.platform.upper()}_ENABLED", "false").strip().lower() != "true":
                raise RuntimeError(f"{args.platform.title()} publishing is not enabled for this channel.")
            _print(publish_ready(args.platform))
            return 0
        if args.command == "dashboard":
            settings = RuntimeSettings.from_env()
            write_dashboard(Database(settings.state_db))
            print("Dashboard data refreshed from the local database.")
            return 0
        if args.command == "doctor":
            report = diagnose()
            _print(report)
            return 0 if report["status"] == "ready" else 1
        if args.command == "stats":
            _print(collect_stats())
            return 0
        if args.command == "stage-instagram":
            _print(stage_instagram_media())
            return 0
        if args.command == "clear-instagram-media":
            _print(clear_instagram_media())
            return 0
        if args.command == "checkpoint":
            settings = RuntimeSettings.from_env()
            Database(settings.state_db).checkpoint()
            print("Database state checkpointed.")
            return 0
        if args.command == "auth-youtube":
            path = connect_youtube()
            print(f"OAuth token saved locally to {path}. Do not upload this file or send it in chat.")
            return 0
        if args.command == "auth-instagram":
            path = connect_instagram()
            print(f"Long-lived token saved locally to {path}. Do not upload this file or send it in chat.")
            return 0
        if args.command == "refresh-instagram":
            result = refresh_long_lived_token()
            print(f"Instagram token refreshed locally; approximate remaining lifetime: {int(result.get('expires_in', 0)) // 86400} days.")
            return 0
    except Exception as exc:
        print(f"NovaFrame: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
