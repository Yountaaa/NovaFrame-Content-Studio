"""Persistent, restart-safe records. This database intentionally never stores credentials."""

from __future__ import annotations

import hashlib
import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterator


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class _ClosingConnection(sqlite3.Connection):
    """Make ``with connection`` commit/rollback and actually close its file handle."""

    def __exit__(self, exc_type, exc, traceback):
        try:
            return super().__exit__(exc_type, exc, traceback)
        finally:
            self.close()


class Database:
    def __init__(self, path: Path):
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._initialize()

    def connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.path, timeout=30, factory=_ClosingConnection)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA journal_mode=WAL")
        connection.execute("PRAGMA foreign_keys=ON")
        return connection

    def checkpoint(self) -> None:
        """Flush SQLite WAL records before a workflow saves the state cache."""
        with self.connect() as connection:
            connection.execute("PRAGMA wal_checkpoint(TRUNCATE)")

    def _initialize(self) -> None:
        with self.connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS runs (
                    id TEXT PRIMARY KEY,
                    started_at TEXT NOT NULL,
                    finished_at TEXT,
                    status TEXT NOT NULL,
                    requested_count INTEGER NOT NULL,
                    created_count INTEGER NOT NULL DEFAULT 0,
                    published_count INTEGER NOT NULL DEFAULT 0,
                    error TEXT
                );
                CREATE TABLE IF NOT EXISTS ideas (
                    id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    category TEXT NOT NULL,
                    format TEXT NOT NULL,
                    hook TEXT NOT NULL,
                    fact TEXT NOT NULL,
                    context TEXT NOT NULL,
                    reveal TEXT NOT NULL,
                    source_name TEXT NOT NULL,
                    source_url TEXT NOT NULL,
                    source_date TEXT,
                    consulted_at TEXT,
                    visual TEXT NOT NULL DEFAULT 'orbit',
                    first_seen_at TEXT NOT NULL,
                    last_used_at TEXT
                );
                CREATE TABLE IF NOT EXISTS videos (
                    id TEXT PRIMARY KEY,
                    idea_id TEXT NOT NULL REFERENCES ideas(id),
                    run_id TEXT NOT NULL REFERENCES runs(id),
                    language TEXT NOT NULL,
                    title TEXT NOT NULL,
                    script_json TEXT NOT NULL,
                    path TEXT,
                    status TEXT NOT NULL,
                    duration REAL,
                    width INTEGER,
                    height INTEGER,
                    attempts INTEGER NOT NULL DEFAULT 0,
                    report_json TEXT,
                    error TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS publications (
                    video_id TEXT NOT NULL REFERENCES videos(id),
                    platform TEXT NOT NULL,
                    status TEXT NOT NULL,
                    platform_id TEXT,
                    permalink TEXT,
                    attempts INTEGER NOT NULL DEFAULT 0,
                    error TEXT,
                    updated_at TEXT NOT NULL,
                    PRIMARY KEY(video_id, platform)
                );
                CREATE TABLE IF NOT EXISTS metrics (
                    video_id TEXT NOT NULL,
                    platform TEXT NOT NULL,
                    metric_name TEXT NOT NULL,
                    metric_value REAL,
                    collected_at TEXT NOT NULL,
                    PRIMARY KEY(video_id, platform, metric_name, collected_at)
                );
                CREATE INDEX IF NOT EXISTS idx_ideas_recent ON ideas(last_used_at);
                CREATE INDEX IF NOT EXISTS idx_videos_run ON videos(run_id, status);
                CREATE INDEX IF NOT EXISTS idx_publications_status ON publications(platform, status);
                """
            )
            idea_columns = {row["name"] for row in conn.execute("PRAGMA table_info(ideas)")}
            if "consulted_at" not in idea_columns:
                conn.execute("ALTER TABLE ideas ADD COLUMN consulted_at TEXT")

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        conn = self.connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def start_run(self, run_id: str, requested_count: int) -> None:
        with self.transaction() as conn:
            conn.execute(
                "INSERT OR IGNORE INTO runs(id,started_at,status,requested_count) VALUES(?,?,?,?)",
                (run_id, utc_now(), "running", requested_count),
            )

    def finish_run(self, run_id: str, status: str, created: int, published: int = 0, error: str | None = None) -> None:
        with self.transaction() as conn:
            conn.execute(
                "UPDATE runs SET finished_at=?,status=?,created_count=?,published_count=?,error=? WHERE id=?",
                (utc_now(), status, created, published, error, run_id),
            )

    def generated_count_since(self, cutoff: str) -> int:
        with self.connect() as conn:
            return int(conn.execute(
                "SELECT COUNT(*) FROM videos WHERE status IN ('ready','published','expired') AND created_at>=?",
                (cutoff,),
            ).fetchone()[0])

    def save_idea(self, idea: dict[str, Any], source_date: str | None = None) -> None:
        consulted_at = idea.get("consulted_at") or utc_now()
        with self.transaction() as conn:
            conn.execute(
                """INSERT INTO ideas(id,title,category,format,hook,fact,context,reveal,source_name,source_url,source_date,consulted_at,visual,first_seen_at)
                   VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                   ON CONFLICT(id) DO UPDATE SET title=excluded.title,
                     source_date=COALESCE(excluded.source_date,ideas.source_date), consulted_at=excluded.consulted_at""",
                (
                    idea["id"], idea["title"], idea.get("category", "curiosity"), idea.get("format", "fact_motion"),
                    idea["hook"], idea["fact"], idea.get("context", ""), idea.get("reveal", idea["fact"]),
                    idea["source_name"], idea["source_url"], source_date or idea.get("source_date"), consulted_at,
                    idea.get("visual", "orbit"), utc_now(),
                ),
            )

    def idea_seen(self, idea_id: str) -> bool:
        with self.connect() as conn:
            return conn.execute("SELECT 1 FROM ideas WHERE id=?", (idea_id,)).fetchone() is not None

    def mark_idea_used(self, idea_id: str) -> None:
        with self.transaction() as conn:
            conn.execute("UPDATE ideas SET last_used_at=? WHERE id=?", (utc_now(), idea_id))

    def idea_available(self, idea_id: str, cooldown_days: int) -> bool:
        with self.connect() as conn:
            row = conn.execute("SELECT last_used_at FROM ideas WHERE id=?", (idea_id,)).fetchone()
        if row is None or row["last_used_at"] is None:
            return True
        then = datetime.fromisoformat(row["last_used_at"])
        return (datetime.now(timezone.utc) - then).days >= cooldown_days

    def save_video(self, video: dict[str, Any]) -> bool:
        """Return False if the same stable video key is already present."""
        with self.transaction() as conn:
            exists = conn.execute("SELECT 1 FROM videos WHERE id=?", (video["id"],)).fetchone()
            if exists:
                return False
            conn.execute(
                """INSERT INTO videos(id,idea_id,run_id,language,title,script_json,path,status,created_at,updated_at)
                   VALUES(?,?,?,?,?,?,?,?,?,?)""",
                (
                    video["id"], video["idea_id"], video["run_id"], video["language"], video["title"],
                    json.dumps(video["script"], ensure_ascii=False), Path(video["path"]).name if video.get("path") else "",
                    "script_ready", utc_now(), utc_now(),
                ),
            )
        return True

    def update_video(self, video_id: str, *, status: str, path: str | None = None, report: dict[str, Any] | None = None,
                     duration: float | None = None, width: int | None = None, height: int | None = None,
                     error: str | None = None, increment_attempt: bool = False) -> None:
        with self.transaction() as conn:
            conn.execute(
                """UPDATE videos SET status=?,path=COALESCE(?,path),report_json=COALESCE(?,report_json),
                   duration=COALESCE(?,duration),width=COALESCE(?,width),height=COALESCE(?,height),
                   error=?,attempts=attempts+?,updated_at=? WHERE id=?""",
                (status, Path(path).name if path else None, json.dumps(report) if report is not None else None, duration, width, height,
                 error, int(increment_attempt), utc_now(), video_id),
            )

    def publication(self, video_id: str, platform: str) -> sqlite3.Row | None:
        with self.connect() as conn:
            return conn.execute("SELECT * FROM publications WHERE video_id=? AND platform=?", (video_id, platform)).fetchone()

    def save_publication(self, video_id: str, platform: str, status: str, platform_id: str | None = None,
                         permalink: str | None = None, error: str | None = None) -> None:
        with self.transaction() as conn:
            conn.execute(
                """INSERT INTO publications(video_id,platform,status,platform_id,permalink,attempts,error,updated_at)
                   VALUES(?,?,?,?,?,1,?,?)
                   ON CONFLICT(video_id,platform) DO UPDATE SET status=excluded.status,
                   platform_id=COALESCE(excluded.platform_id,publications.platform_id),
                   permalink=COALESCE(excluded.permalink,publications.permalink),
                   error=excluded.error,updated_at=excluded.updated_at""",
                (video_id, platform, status, platform_id, permalink, error, utc_now()),
            )

    def claim_publication(self, video_id: str, platform: str, daily_limit: int, lease_minutes: int = 360) -> bool:
        """Atomically reserve one platform slot and one video so concurrent workers cannot double post."""
        now = datetime.now(timezone.utc)
        cutoff = (now - timedelta(hours=24)).isoformat(timespec="seconds")
        lease_cutoff = (now - timedelta(minutes=lease_minutes)).isoformat(timespec="seconds")
        with self.transaction() as conn:
            current = conn.execute(
                "SELECT status,updated_at FROM publications WHERE video_id=? AND platform=?",
                (video_id, platform),
            ).fetchone()
            if current and current["status"] == "published":
                return False
            if current and current["status"] == "publishing" and current["updated_at"] >= lease_cutoff:
                return False
            reserved = int(conn.execute(
                """SELECT COUNT(*) FROM publications WHERE platform=? AND updated_at>=?
                   AND status IN ('published','publishing') AND video_id!=?""",
                (platform, cutoff, video_id),
            ).fetchone()[0])
            if reserved >= daily_limit:
                return False
            conn.execute(
                """INSERT INTO publications(video_id,platform,status,attempts,error,updated_at)
                   VALUES(?,?,'publishing',1,NULL,?)
                   ON CONFLICT(video_id,platform) DO UPDATE SET status='publishing',
                     attempts=publications.attempts+1,error=NULL,updated_at=excluded.updated_at""",
                (video_id, platform, now.isoformat(timespec="seconds")),
            )
            return True

    def save_metric(self, video_id: str, platform: str, name: str, value: float) -> None:
        with self.transaction() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO metrics(video_id,platform,metric_name,metric_value,collected_at) VALUES(?,?,?,?,?)",
                (video_id, platform, name, value, utc_now()),
            )

    def dashboard_data(self) -> dict[str, Any]:
        with self.connect() as conn:
            counts = {
                "created": conn.execute("SELECT COUNT(*) FROM videos WHERE status IN ('ready','published','expired')").fetchone()[0],
                "ready": conn.execute("SELECT COUNT(*) FROM videos WHERE status='ready'").fetchone()[0],
                "published": conn.execute("SELECT COUNT(*) FROM publications WHERE status='published'").fetchone()[0],
                "published_videos": conn.execute("SELECT COUNT(DISTINCT video_id) FROM publications WHERE status='published'").fetchone()[0],
                "failed": conn.execute("SELECT COUNT(*) FROM videos WHERE status IN ('failed','quarantined')").fetchone()[0],
            }
            rows = conn.execute(
                """SELECT v.id,v.title,v.language,v.status,v.path,v.run_id,v.created_at,v.duration,v.width,v.height,
                          v.attempts,v.error,i.category,i.format,i.visual,i.source_name,i.source_url,i.source_date,i.consulted_at,
                          (SELECT json_group_object(platform, json_object('status',status,'id',platform_id,'permalink',permalink,'attempts',attempts,'error',error))
                           FROM publications p WHERE p.video_id=v.id) AS publication_json
                   FROM videos v JOIN ideas i ON i.id=v.idea_id ORDER BY v.created_at DESC LIMIT 100"""
            ).fetchall()
            metric_rows = conn.execute(
                "SELECT video_id,platform,metric_name,metric_value,collected_at FROM metrics ORDER BY collected_at DESC"
            ).fetchall()
            latest_run = conn.execute(
                "SELECT id,started_at,finished_at,status,requested_count,created_count,published_count,error FROM runs ORDER BY started_at DESC LIMIT 1"
            ).fetchone()
            metric_index: dict[str, dict[str, dict[str, float]]] = {}
            for metric in metric_rows:
                metric_index.setdefault(metric["video_id"], {}).setdefault(metric["platform"], {}).setdefault(metric["metric_name"], metric["metric_value"])
            videos = []
            for row in rows:
                video = dict(row)
                video["metrics"] = metric_index.get(video["id"], {})
                videos.append(video)
            by_category: dict[str, list[float]] = {}
            by_format: dict[str, list[float]] = {}
            for video in videos:
                try:
                    publications = json.loads(video.get("publication_json") or "{}")
                except json.JSONDecodeError:
                    publications = {}
                if not any(item.get("status") == "published" for item in publications.values() if isinstance(item, dict)):
                    continue
                metrics = video["metrics"]
                view_values = [metrics.get(platform, {}).get(metric) for platform, metric in (
                    ("youtube", "viewCount"), ("instagram", "views"),
                )]
                view_value = next((float(value) for value in view_values if value is not None), None)
                if view_value is None:
                    continue
                by_category.setdefault(video.get("category") or "unknown", []).append(view_value)
                by_format.setdefault(video.get("format") or "unknown", []).append(view_value)
            summary = lambda table: [
                {"name": name, "sample_count": len(values), "average_views": round(sum(values) / len(values), 1)}
                for name, values in sorted(table.items(), key=lambda item: (sum(item[1]) / len(item[1]), len(item[1])), reverse=True)
            ]
            return {"generated_at": utc_now(), "counts": counts, "videos": videos,
                    "latest_run": dict(latest_run) if latest_run else None,
                    "insights": {"categories": summary(by_category), "formats": summary(by_format)}}


def video_key(idea_id: str, language: str, script_text: str) -> str:
    value = f"{idea_id}|{language}|{script_text.strip()}".encode("utf-8")
    return hashlib.sha256(value).hexdigest()[:20]
