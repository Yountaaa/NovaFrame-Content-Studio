"""Official Instagram Graph API publishing using a temporary public GitHub Pages URL."""

from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any


API_VERSION = os.getenv("META_API_VERSION", "v27.0")
API_BASE = "https://graph.instagram.com"


def _credentials() -> tuple[str, str]:
    token = os.getenv("INSTAGRAM_ACCESS_TOKEN", "").strip()
    user_id = os.getenv("INSTAGRAM_USER_ID", "").strip()
    if not token:
        local_token = Path(__file__).resolve().parents[3] / ".secrets" / "instagram-token.json"
        if local_token.is_file():
            try:
                local_values = json.loads(local_token.read_text(encoding="utf-8"))
                token = str(local_values.get("access_token", "")).strip()
                user_id = user_id or str(local_values.get("user_id", "")).strip()
            except (OSError, json.JSONDecodeError):
                token = ""
    if not token or not user_id:
        raise RuntimeError("INSTAGRAM_ACCESS_TOKEN and INSTAGRAM_USER_ID are required")
    return token, user_id


def _call(method: str, endpoint: str, token: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
    url = f"{API_BASE}/{API_VERSION}/{endpoint.lstrip('/')}"
    data = urllib.parse.urlencode({**(params or {}), "access_token": token}).encode()
    if method.upper() == "GET":
        url = f"{url}?{data.decode('ascii')}"
    request = urllib.request.Request(url, data=data if method.upper() == "POST" else None, method=method.upper())
    try:
        with urllib.request.urlopen(request, timeout=45) as response:
            result = json.loads(response.read())
    except urllib.error.HTTPError as exc:
        details = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"Instagram API returned HTTP {exc.code}: {details[:1200]}") from exc
    except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError) as exc:
        raise RuntimeError(f"Instagram API request failed: {type(exc).__name__}: {exc}") from exc
    if "error" in result:
        raise RuntimeError(f"Instagram API error: {result['error'].get('message', 'unknown error')}")
    return result


def _recent_reels(token: str, user_id: str, reference: str) -> dict[str, str] | None:
    response = _call("GET", f"{user_id}/media", token, {"fields": "id,caption,permalink", "limit": "50"})
    for item in response.get("data", []):
        if reference in item.get("caption", ""):
            return {"id": item["id"], "permalink": item.get("permalink", "")}
    return None


def _enforce_publishing_limit(token: str, user_id: str) -> None:
    response = _call("GET", f"{user_id}/content_publishing_limit", token, {"fields": "config,quota_usage"})
    rows = response.get("data", [])
    if rows:
        data = rows[0]
        config = data.get("config", {})
        limit = int(config.get("quota_total", config.get("limit", 50)))
        usage = data.get("quota_usage", data.get("usage"))
        if usage is not None:
            if int(usage) >= limit:
                raise RuntimeError(f"Instagram reports that the {limit}-post rolling limit is already reached")
            return
    # Fail-safe fallback for API versions that omit quota_usage from the response.
    media = _call("GET", f"{user_id}/media", token, {"fields": "id,timestamp", "limit": "50"})
    cutoff = datetime.now(timezone.utc) - timedelta(hours=24)
    recent = 0
    for item in media.get("data", []):
        stamp = item.get("timestamp")
        if not stamp:
            continue
        try:
            published_at = datetime.fromisoformat(stamp.replace("Z", "+00:00"))
        except ValueError:
            continue
        if published_at >= cutoff:
            recent += 1
    if recent >= 50:
        raise RuntimeError("Instagram has 50 posts in the current 24-hour window; this Reel will wait")


def publish_reel(video: dict[str, Any], script: dict[str, Any]) -> dict[str, str]:
    if os.getenv("PUBLISH_ENABLED", "false").lower() != "true":
        raise RuntimeError("Publishing is disabled. Set AUTO_PUBLISH=true only after reviewing generated videos.")
    token, user_id = _credentials()
    _enforce_publishing_limit(token, user_id)
    reference = f"NF-{video['id'][:10].upper()}"
    existing = _recent_reels(token, user_id, reference)
    if existing:
        return {"id": existing["id"], "url": existing.get("permalink", ""), "recovered": "true"}
    media_base = os.getenv("INSTAGRAM_MEDIA_BASE_URL", "").strip().rstrip("/")
    if not media_base:
        raise RuntimeError("Instagram requires INSTAGRAM_MEDIA_BASE_URL from a completed GitHub Pages deployment")
    if not (Path(video["path"]).is_file() and (Path(video["path"]).stat().st_size > 0)):
        raise RuntimeError("The local video file is missing or empty")
    media_url = f"{media_base}/{urllib.parse.quote(video['id'], safe='')}.mp4"
    caption = (
        f"{script['title']}\n\n{script.get('summary', script['text'])}\n\n"
        f"Source: {script['source_url']}\nReference: {reference}\n\n"
        "#reels #science #curiosity #learnsomething"
    )[:2200]
    container = _call("POST", f"{user_id}/media", token, {
        "media_type": "REELS", "video_url": media_url, "caption": caption,
        "share_to_feed": "true", "is_ai_generated": "true",
    })
    container_id = container.get("id")
    if not container_id:
        raise RuntimeError("Instagram did not return a media container ID")
    status = "IN_PROGRESS"
    for _ in range(5):
        time.sleep(60)
        status_response = _call("GET", container_id, token, {"fields": "status_code"})
        status = status_response.get("status_code", "ERROR")
        if status in {"FINISHED", "ERROR", "EXPIRED"}:
            break
    if status != "FINISHED":
        raise RuntimeError(f"Instagram media container did not finish processing: {status}")
    published = _call("POST", f"{user_id}/media_publish", token, {"creation_id": container_id})
    media_id = published.get("id")
    if not media_id:
        raise RuntimeError("Instagram did not return a published Reel ID")
    details = _call("GET", media_id, token, {"fields": "id,permalink"})
    return {"id": media_id, "url": details.get("permalink", ""), "recovered": "false"}


def refresh_long_lived_token() -> dict[str, Any]:
    token, _ = _credentials()
    params = urllib.parse.urlencode({"grant_type": "ig_refresh_token", "access_token": token})
    request = urllib.request.Request(f"{API_BASE}/refresh_access_token?{params}")
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            result = json.loads(response.read())
        refreshed = result.get("access_token")
        if refreshed:
            local_token = Path(__file__).resolve().parents[3] / ".secrets" / "instagram-token.json"
            user_id = _credentials()[1]
            local_token.parent.mkdir(parents=True, exist_ok=True)
            local_token.write_text(json.dumps({"access_token": refreshed, "user_id": user_id, "expires_in": result.get("expires_in")}, indent=2), encoding="utf-8")
            try:
                local_token.chmod(0o600)
            except OSError:
                pass
        return result
    except urllib.error.HTTPError as exc:
        raise RuntimeError(f"Instagram token refresh returned HTTP {exc.code}") from None
    except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError) as exc:
        raise RuntimeError(f"Instagram token refresh failed: {type(exc).__name__}") from None


def fetch_insights(media_id: str) -> dict[str, float]:
    token, _ = _credentials()
    result = _call("GET", f"{media_id}/insights", token, {
        "metric": "views,reach,likes,comments,saved,shares,ig_reels_avg_watch_time",
    })
    metrics: dict[str, float] = {}
    for item in result.get("data", []):
        name = item.get("name")
        value = item.get("values", [{}])[0].get("value") if item.get("values") else item.get("value")
        if name and isinstance(value, (int, float)):
            metrics[name] = float(value)
    return metrics
