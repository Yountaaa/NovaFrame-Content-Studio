"""Review-first generation pipeline with idempotent records and a hard daily cap."""

from __future__ import annotations

import json
import os
import re
import shutil
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from .db import Database, video_key
from .quality import validate_video
from .render import render_video
from .settings import PROJECT_ROOT, RuntimeSettings, read_config
from .sources import discover_official_candidates, load_seed_ideas
from .voice import synthesize
from .writer import build_script


def _safe_error(error: BaseException) -> str:
    value = f"{type(error).__name__}: {error}"
    for secret_name in (
        "CF_API_TOKEN", "YOUTUBE_TOKEN_JSON", "INSTAGRAM_ACCESS_TOKEN", "INSTAGRAM_APP_SECRET",
        "INSTAGRAM_APP_ID", "R2_ACCOUNT_ID", "R2_ACCESS_KEY_ID", "R2_SECRET_ACCESS_KEY",
        "PUBLIC_MEDIA_BASE_URL", "INSTAGRAM_MEDIA_BASE_URL",
    ):
        secret = os.getenv(secret_name, "")
        if secret:
            value = value.replace(secret, "<redacted>")
    value = re.sub(r"[A-Za-z]:\\[^\s]+", "<local-path>", value)
    value = re.sub(r"/(?:[^/\s]+/){2,}[^\s]+", "<runner-path>", value)
    value = re.sub(r"(?i)(access_token|client_secret|refresh_token)=([^&\s]+)", r"\1=<redacted>", value)
    return value[:900]


def _run_id() -> str:
    env_id = os.getenv("GITHUB_RUN_ID", "").strip()
    if env_id:
        return f"{env_id}-{os.getenv('GITHUB_RUN_ATTEMPT', '1')}"
    return datetime.now(timezone.utc).strftime("local-%Y%m%dT%H%M%S-") + uuid.uuid4().hex[:8]


def _choose_ideas(database: Database, count: int, sample: bool, cooldown_days: int, root: Path) -> tuple[list[dict[str, Any]], list[str]]:
    seeds_path = root / "data" / "seed_ideas.json"
    seeds = load_seed_ideas(seeds_path)
    candidates: list[dict[str, Any]] = []
    errors: list[str] = []
    if not sample:
        rss, errors = discover_official_candidates()
        candidates.extend(rss)
    candidates.extend(seeds)
    category_performance = database.dashboard_data().get("insights", {}).get("categories", [])
    established = [item for item in category_performance if item["sample_count"] >= 3]
    if established:
        baseline = sum(item["average_views"] for item in established) / len(established)
        category_scores = {
            item["name"]: (item["average_views"] * item["sample_count"] + baseline * 3) / (item["sample_count"] + 3)
            for item in established
        }
        candidates = sorted(candidates, key=lambda idea: category_scores.get(idea.get("category", ""), baseline), reverse=True)
    selected: list[dict[str, Any]] = []
    already_selected: set[str] = set()
    for idea in candidates:
        idea.setdefault("consulted_at", datetime.now(timezone.utc).isoformat(timespec="seconds"))
        database.save_idea(idea)
        if idea["id"] in already_selected or not database.idea_available(idea["id"], cooldown_days):
            continue
        selected.append(idea)
        already_selected.add(idea["id"])
        if len(selected) >= count:
            break
    return selected, errors


def _video_output_path(settings: RuntimeSettings, idea: dict[str, Any], key: str) -> Path:
    slug = re.sub(r"[^a-z0-9]+", "-", idea["title"].lower()).strip("-")[:48] or "short"
    return settings.output_dir / f"{slug}-{key[:8]}.mp4"


def generate(count: int = 10, *, sample: bool = False, language: str = "en", root: Path | None = None) -> dict[str, Any]:
    root = root or PROJECT_ROOT
    config = read_config(root / "config.toml")
    production = config["production"]
    daily_cap = min(int(production["max_daily_videos"]), 10)
    run_cap = min(int(production.get("max_per_run", 10)), 10)
    requested_count = max(0, int(count))
    count = min(requested_count, run_cap)
    settings = RuntimeSettings.from_env(root)
    settings.work_dir.mkdir(parents=True, exist_ok=True)
    settings.output_dir.mkdir(parents=True, exist_ok=True)
    settings.quarantine_dir.mkdir(parents=True, exist_ok=True)
    database = Database(settings.state_db)
    generated_cutoff = (datetime.now(timezone.utc) - timedelta(hours=24)).isoformat(timespec="seconds")
    generated_last_24h = database.generated_count_since(generated_cutoff)
    generation_remaining = max(0, daily_cap - generated_last_24h)
    count = min(count, generation_remaining)
    retention_days = max(1, int(config.get("automation", {}).get("artifact_retention_days", 7)))
    cutoff = datetime.now(timezone.utc) - timedelta(days=retention_days)
    for old_video in settings.output_dir.glob("*.mp4"):
        try:
            if datetime.fromtimestamp(old_video.stat().st_mtime, timezone.utc) < cutoff:
                old_video.unlink()
        except OSError:
            pass
    with database.connect() as connection:
        expired_rows = connection.execute(
            "SELECT id FROM videos WHERE status='ready' AND created_at<?", (cutoff.isoformat(timespec="seconds"),)
        ).fetchall()
    for expired in expired_rows:
        database.update_video(expired["id"], status="expired", error=f"Review artifact expired after {retention_days} days")
    run_id = _run_id()
    database.start_run(run_id, count)
    if count == 0:
        message = ("The requested count is zero." if requested_count == 0 else
                   f"The daily generation cap of {daily_cap} has already been reached in the last 24 hours.")
        database.finish_run(run_id, "blocked", 0, error=message)
        report = {"run_id": run_id, "status": "blocked", "mode": "sample review" if sample else "official source discovery",
                  "requested": requested_count, "effective_target": 0, "selected": 0, "created": 0, "failed": [],
                  "source_errors": [message], "publishing": "disabled" if not settings.publish_enabled else "separate approval required",
                  "outputs": [], "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
        report_dir = root / "reports"
        report_dir.mkdir(exist_ok=True)
        (report_dir / "latest.json").write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
        write_dashboard(database, root)
        return report
    ideas, source_errors = _choose_ideas(database, count, sample, int(production["candidate_cooldown_days"]), root)
    created = 0
    created_paths: list[str] = []
    failed: list[dict[str, str]] = []
    retry_count = int(production["retry_limit"]) + 1
    fps = int(production["fps"])
    width = int(production["width"])
    height = int(production["height"])
    if os.getenv("NOVAFRAME_TEST_RENDER", "false").lower() == "true":
        width, height = 270, 480
        fps = 12
    for idea in ideas:
        try:
            script = build_script(idea, language=language)
            key = video_key(idea["id"], language, script["text"])
            output_path = _video_output_path(settings, idea, key)
            work_dir = settings.work_dir / key
            video = {
                "id": key,
                "idea_id": idea["id"],
                "run_id": run_id,
                "language": language,
                "title": script["title"],
                "script": script,
                "path": output_path,
            }
            if not database.save_video(video):
                # A previously completed item is idempotently skipped. A video interrupted
                # by a runner failure or quarantined by a transient render problem can retry
                # on a later run; the stable key still prevents a second published copy.
                with database.connect() as connection:
                    existing = connection.execute("SELECT status FROM videos WHERE id=?", (key,)).fetchone()
                if existing is None or existing["status"] in {"ready", "published"}:
                    if existing is not None:
                        database.mark_idea_used(idea["id"])
                    continue
                database.update_video(key, status="script_ready", path=output_path.name, error=None)
            last_error: BaseException | None = None
            for attempt in range(1, retry_count + 1):
                try:
                    database.update_video(key, status="rendering", increment_attempt=True, error=None)
                    wav_path = work_dir / "narration.wav"
                    model_dir = root / "voice-models"
                    synthesize(script["text"], wav_path, language=language, model_dir=model_dir)
                    render_report = render_video(
                        idea, script, wav_path, output_path, work_dir,
                        width=width, height=height, fps=fps,
                        ffmpeg=settings.ffmpeg, ffprobe=settings.ffprobe,
                        seed=int(key[:8], 16),
                    )
                    srt_path = work_dir / f"{output_path.stem}.srt"
                    quality_report = validate_video(
                        output_path, wav_path, srt_path, script, idea,
                        ffmpeg=settings.ffmpeg, ffprobe=settings.ffprobe,
                        width=width, height=height, fps=fps,
                        max_duration=float(production["max_duration_seconds"]),
                    )
                    quality_report.update({"attempt": attempt, "render": render_report})
                    database.update_video(
                        key, status="ready", path=str(output_path), report=quality_report,
                        duration=quality_report["duration"], width=width, height=height, error=None,
                    )
                    created += 1
                    created_paths.append(output_path.name)
                    database.mark_idea_used(idea["id"])
                    break
                except Exception as exc:
                    last_error = exc
                    database.update_video(key, status="retrying", error=_safe_error(exc))
                    if attempt == retry_count:
                        if output_path.exists():
                            quarantine_path = settings.quarantine_dir / output_path.name
                            shutil.move(str(output_path), str(quarantine_path))
                        database.update_video(key, status="quarantined", path=str(output_path), error=_safe_error(exc))
            if last_error and database.publication(key, "youtube") is None:
                with database.connect() as connection:
                    row = connection.execute("SELECT status FROM videos WHERE id=?", (key,)).fetchone()
                if row and row["status"] == "quarantined":
                    failed.append({"id": key, "error": _safe_error(last_error)})
        except Exception as exc:
            failed.append({"id": idea["id"], "error": _safe_error(exc)})

    status = "completed" if created == count and not failed else ("partial" if created else "blocked")
    if len(ideas) < count:
        source_errors.append(f"Only {len(ideas)} eligible distinct topics were available for a target of {count} videos.")
    if not ideas:
        source_errors.append("No new, approved source-backed ideas were available; the pipeline stopped without recycling recent topics.")
    database.finish_run(run_id, status, created, 0, " | ".join(source_errors[:3]) if source_errors and status != "completed" else None)
    report = {
        "run_id": run_id,
        "status": status,
        "mode": "sample review" if sample else "official source discovery",
        "requested": requested_count,
        "effective_target": count,
        "selected": len(ideas),
        "created": created,
        "failed": failed,
        "source_errors": source_errors,
        "publishing": "disabled" if not settings.publish_enabled else "separate approval required",
        "outputs": created_paths,
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    report_dir = root / "reports"
    report_dir.mkdir(exist_ok=True)
    (report_dir / "latest.json").write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    write_dashboard(database, root)
    return report


def _recent_publish_count(database: Database, platform: str) -> int:
    limit = (datetime.now(timezone.utc) - timedelta(hours=24)).isoformat(timespec="seconds")
    with database.connect() as conn:
        return int(conn.execute(
            "SELECT COUNT(*) FROM publications WHERE platform=? AND status='published' AND updated_at>=?",
            (platform, limit),
        ).fetchone()[0])


def publish_ready(platform: str, *, root: Path | None = None, dry_run: bool = False) -> dict[str, Any]:
    if platform not in {"youtube", "instagram"}:
        raise ValueError("Platform must be youtube or instagram")
    root = root or PROJECT_ROOT
    config = read_config(root / "config.toml")
    settings = RuntimeSettings.from_env(root)
    database = Database(settings.state_db)
    if not dry_run and os.getenv("PUBLISH_ENABLED", "false").strip().lower() != "true":
        raise RuntimeError("Publishing is locked. Set AUTO_PUBLISH=true only after reviewing test videos.")
    enabled = os.getenv(f"{platform.upper()}_ENABLED", str(config["platforms"][platform]["enabled"])).strip().lower() == "true"
    if not enabled and not dry_run:
        raise RuntimeError(f"{platform.title()} publishing is disabled in repository variables.")
    daily_key = "max_uploads_per_day" if platform == "youtube" else "max_posts_per_day"
    max_daily = min(int(config["platforms"][platform][daily_key]), 10)
    max_per_run = min(int(config["platforms"][platform].get("max_per_run", 10)), 10)
    published_today = _recent_publish_count(database, platform)
    published_this_run = 0
    with database.connect() as conn:
        rows = conn.execute(
            """SELECT v.id,v.title,v.path,v.script_json,v.status FROM videos v
               WHERE v.status IN ('ready','published') ORDER BY v.created_at ASC"""
        ).fetchall()
    outcomes = []
    planned_this_run = 0
    for row in rows:
        if published_today >= max_daily or (published_this_run if not dry_run else planned_this_run) >= max_per_run:
            break
        existing = database.publication(row["id"], platform)
        if existing and existing["status"] == "published":
            continue
        video_path = settings.output_dir / row["path"]
        if not video_path.exists():
            if dry_run:
                outcomes.append({"video_id": row["id"], "status": "blocked_missing_file"})
                continue
            database.save_publication(row["id"], platform, "expired", error="Video artifact is unavailable")
            database.update_video(row["id"], status="expired", error="Video artifact is unavailable")
            outcomes.append({"video_id": row["id"], "status": "expired", "error": "Video artifact is unavailable"})
            continue
        if dry_run:
            status = "would_publish" if enabled else "blocked_platform_disabled"
            outcomes.append({"video_id": row["id"], "status": status, "file_exists": True})
            planned_this_run += 1
            continue
        video = {"id": row["id"], "title": row["title"], "path": str(video_path)}
        script = json.loads(row["script_json"])
        if not database.claim_publication(row["id"], platform, max_daily):
            outcomes.append({"video_id": row["id"], "status": "deferred", "error": "A publishing slot is reserved or the daily limit is reached"})
            break
        try:
            if platform == "youtube":
                from .publish.youtube import publish_video
                result = publish_video(video, script, config["platforms"][platform]["privacy_status"])
            else:
                from .publish.instagram import publish_reel
                result = publish_reel(video, script)
            database.save_publication(row["id"], platform, "published", result["id"], result.get("url"))
            database.update_video(row["id"], status="published")
            published_today += 1
            published_this_run += 1
            outcomes.append({"video_id": row["id"], "status": "published", "url": result.get("url", "")})
        except Exception as exc:
            safe = _safe_error(exc)
            database.save_publication(row["id"], platform, "failed", error=safe)
            outcomes.append({"video_id": row["id"], "status": "failed", "error": safe})
    if not dry_run:
        write_dashboard(database, root)
    return {"platform": platform, "mode": "simulation_only" if dry_run else "live", "published_in_last_24h": published_today,
            "planned_this_run": planned_this_run if dry_run else published_this_run, "outcomes": outcomes}


def write_dashboard(database: Database, root: Path | None = None) -> None:
    root = root or PROJECT_ROOT
    dashboard = database.dashboard_data()
    for video in dashboard["videos"]:
        video["path"] = Path(video["path"]).name if video.get("path") else ""
        if video.get("publication_json"):
            try:
                video["publications"] = json.loads(video["publication_json"])
            except json.JSONDecodeError:
                video["publications"] = {}
        else:
            video["publications"] = {}
        video.pop("publication_json", None)
    config = read_config(root / "config.toml")
    dashboard["limits"] = {}
    for platform, key in (("youtube", "max_uploads_per_day"), ("instagram", "max_posts_per_day")):
        cap = min(int(config["platforms"][platform][key]), 10)
        used = min(_recent_publish_count(database, platform), cap)
        dashboard["limits"][platform] = {"limit": cap, "published_last_24h": used, "remaining": max(0, cap - used)}
    generation_cap = min(int(config["production"]["max_daily_videos"]), 10)
    generation_used = min(database.generated_count_since((datetime.now(timezone.utc) - timedelta(hours=24)).isoformat(timespec="seconds")), generation_cap)
    dashboard["generation_limit"] = {"limit": generation_cap, "generated_last_24h": generation_used,
                                      "remaining": max(0, generation_cap - generation_used),
                                      "per_run": min(int(config["production"].get("max_per_run", 10)), 10)}
    dashboard["autopublish_enabled"] = os.getenv("PUBLISH_ENABLED", "false").strip().lower() == "true"
    dashboard["hosted"] = os.getenv("GITHUB_ACTIONS", "false").lower() == "true"
    dashboard["repository_url"] = "/".join((os.getenv("GITHUB_SERVER_URL", "https://github.com").rstrip("/"), os.getenv("GITHUB_REPOSITORY", ""))).rstrip("/")
    youtube_local = root / ".secrets" / "youtube-token.json"
    instagram_local = root / ".secrets" / "instagram-token.json"
    dashboard["platforms"] = {
        "youtube": os.getenv("YOUTUBE_CONNECTED", "false").lower() == "true" or os.getenv("YOUTUBE_ENABLED", "false").lower() == "true" or youtube_local.is_file() or bool(os.getenv("YOUTUBE_TOKEN_JSON")),
        "instagram": os.getenv("INSTAGRAM_CONNECTED", "false").lower() == "true" or os.getenv("INSTAGRAM_ENABLED", "false").lower() == "true" or instagram_local.is_file() or bool(os.getenv("INSTAGRAM_ACCESS_TOKEN")),
    }
    dashboard["schedule_utc"] = config.get("automation", {}).get("schedule_utc", "07:25")
    destination = root / "site" / "data.json"
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(json.dumps(dashboard, ensure_ascii=False, indent=2), encoding="utf-8")


def collect_stats(*, root: Path | None = None) -> dict[str, Any]:
    root = root or PROJECT_ROOT
    settings = RuntimeSettings.from_env(root)
    database = Database(settings.state_db)
    with database.connect() as conn:
        rows = conn.execute(
            """SELECT p.video_id,p.platform,p.platform_id FROM publications p
               WHERE p.status='published' AND p.platform_id IS NOT NULL"""
        ).fetchall()
    outcomes: list[dict[str, Any]] = []
    youtube_rows = [row for row in rows if row["platform"] == "youtube"]
    youtube_local = root / ".secrets" / "youtube-token.json"
    if youtube_rows and (os.getenv("YOUTUBE_TOKEN_JSON") or youtube_local.is_file()):
        try:
            from .publish.youtube import fetch_statistics
            mapping = {row["platform_id"]: row["video_id"] for row in youtube_rows}
            for remote_id, metrics in fetch_statistics(list(mapping)).items():
                for name, value in metrics.items():
                    database.save_metric(mapping[remote_id], "youtube", name, float(value))
            outcomes.append({"platform": "youtube", "status": "updated", "videos": len(mapping)})
        except Exception as exc:
            outcomes.append({"platform": "youtube", "status": "unavailable", "reason": _safe_error(exc)})
    ig_rows = [row for row in rows if row["platform"] == "instagram"]
    instagram_local = root / ".secrets" / "instagram-token.json"
    if ig_rows and (os.getenv("INSTAGRAM_ACCESS_TOKEN") or instagram_local.is_file()):
        from .publish.instagram import fetch_insights
        failures = 0
        for row in ig_rows:
            try:
                metrics = fetch_insights(row["platform_id"])
                for name, value in metrics.items():
                    database.save_metric(row["video_id"], "instagram", name, value)
            except Exception as exc:
                failures += 1
                outcomes.append({"platform": "instagram", "status": "unavailable", "reason": _safe_error(exc)})
        if failures == 0:
            outcomes.append({"platform": "instagram", "status": "updated", "videos": len(ig_rows)})
    write_dashboard(database, root)
    return {"outcomes": outcomes, "published_videos_checked": len(rows)}


def stage_instagram_media(*, root: Path | None = None) -> dict[str, Any]:
    """Copy only not-yet-published Reels into the temporary public Pages deployment."""
    root = root or PROJECT_ROOT
    settings = RuntimeSettings.from_env(root)
    database = Database(settings.state_db)
    media_dir = root / "site" / "media"
    media_dir.mkdir(parents=True, exist_ok=True)
    for old_file in media_dir.glob("*.mp4"):
        old_file.unlink()
    with database.connect() as conn:
        rows = conn.execute(
            """SELECT v.id,v.path FROM videos v
               LEFT JOIN publications p ON p.video_id=v.id AND p.platform='instagram'
               WHERE v.status IN ('ready','published') AND COALESCE(p.status,'')!='published'
               ORDER BY v.created_at ASC"""
        ).fetchall()
    staged = []
    total_bytes = 0
    for row in rows:
        source = settings.output_dir / Path(row["path"]).name
        if not source.is_file():
            continue
        target = media_dir / f"{row['id']}.mp4"
        shutil.copy2(source, target)
        total_bytes += target.stat().st_size
        staged.append(target.name)
    if total_bytes > 900 * 1024 * 1024:
        for item in media_dir.glob("*.mp4"):
            item.unlink()
        raise RuntimeError("The daily Instagram media set exceeds the GitHub Pages 900 MB safety cap")
    return {"staged": staged, "count": len(staged), "bytes": total_bytes}


def clear_instagram_media(*, root: Path | None = None) -> dict[str, int]:
    """Remove the temporary public copies after the Instagram API has fetched them."""
    root = root or PROJECT_ROOT
    media_dir = root / "site" / "media"
    removed = 0
    if media_dir.is_dir():
        for item in media_dir.glob("*.mp4"):
            item.unlink()
            removed += 1
    return {"removed": removed}
