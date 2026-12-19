"""Official YouTube Data API v3 uploader with a remote duplicate check before each insert."""

from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any


SCOPES = [
    "https://www.googleapis.com/auth/youtube.upload",
    "https://www.googleapis.com/auth/youtube.readonly",
]


def _service():
    raw = os.getenv("YOUTUBE_TOKEN_JSON", "").strip()
    local_token = Path(__file__).resolve().parents[3] / ".secrets" / "youtube-token.json"
    if not raw and local_token.is_file():
        raw = local_token.read_text(encoding="utf-8")
    if not raw:
        raise RuntimeError("YOUTUBE_TOKEN_JSON is not configured")
    try:
        token_info = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise RuntimeError("YOUTUBE_TOKEN_JSON is not valid JSON") from exc
    try:
        from google.auth.transport.requests import Request
        from google.oauth2.credentials import Credentials
        from googleapiclient.discovery import build
        from googleapiclient.http import MediaFileUpload
    except ImportError as exc:
        raise RuntimeError("Install the YouTube requirements from requirements.txt") from exc
    credentials = Credentials.from_authorized_user_info(token_info, SCOPES)
    if credentials.expired and credentials.refresh_token:
        credentials.refresh(Request())
    if not credentials.valid:
        raise RuntimeError("YouTube OAuth is expired or missing a refresh token; reconnect the account")
    return build("youtube", "v3", credentials=credentials, cache_discovery=False), MediaFileUpload


def _reference(video_id: str) -> str:
    return f"NF-{video_id[:10].upper()}"


def _existing_uploads(service, reference: str) -> dict[str, Any] | None:
    """Look through the latest 100 uploads to recover safely after a lost API response."""
    channel_response = service.channels().list(part="contentDetails", mine=True, maxResults=1).execute()
    items = channel_response.get("items", [])
    if not items:
        raise RuntimeError("The connected YouTube account has no channel")
    playlist_id = items[0]["contentDetails"]["relatedPlaylists"]["uploads"]
    candidates: list[str] = []
    token = None
    for _ in range(2):
        page = service.playlistItems().list(part="contentDetails", playlistId=playlist_id, maxResults=50, pageToken=token).execute()
        candidates.extend(item["contentDetails"]["videoId"] for item in page.get("items", []))
        token = page.get("nextPageToken")
        if not token:
            break
    for start in range(0, len(candidates), 50):
        videos = service.videos().list(part="snippet,status", id=",".join(candidates[start:start+50]), maxResults=50).execute()
        for video in videos.get("items", []):
            description = video.get("snippet", {}).get("description", "")
            if reference in description:
                return {"id": video["id"], "status": video.get("status", {}).get("privacyStatus", "unknown")}
    return None


def publish_video(video: dict[str, Any], script: dict[str, Any], privacy_status: str = "private") -> dict[str, str]:
    if os.getenv("PUBLISH_ENABLED", "false").lower() != "true":
        raise RuntimeError("Publishing is disabled. Set AUTO_PUBLISH=true only after reviewing generated videos.")
    if privacy_status not in {"private", "unlisted", "public"}:
        raise ValueError("privacy_status must be private, unlisted, or public")
    service, media_upload_type = _service()
    reference = _reference(video["id"])
    existing = _existing_uploads(service, reference)
    if existing:
        return {"id": existing["id"], "url": f"https://www.youtube.com/shorts/{existing['id']}", "recovered": "true"}
    description = (
        f"{script.get('summary', script['text'])}\n\n"
        f"Source: {script['source_url']}\n"
        f"Reference: {reference}\n\n"
        "#Shorts #Science #Curiosity"
    )
    body = {
        "snippet": {
            "title": script["title"][:100],
            "description": description[:5000],
            "tags": ["Shorts", "science", "curiosity", "education"],
            "categoryId": os.getenv("YOUTUBE_CATEGORY_ID", "27"),
        },
        # This channel uses a synthetic narration voice and computer-generated motion graphics.
        # Be transparent through YouTube's official altered/synthetic-content field.
        "status": {"privacyStatus": privacy_status, "selfDeclaredMadeForKids": False, "containsSyntheticMedia": True},
    }
    request = service.videos().insert(
        part="snippet,status",
        body=body,
        media_body=media_upload_type(video["path"], chunksize=-1, resumable=True),
    )
    response = None
    while response is None:
        _, response = request.next_chunk()
    video_id = response.get("id")
    if not video_id:
        raise RuntimeError("YouTube upload returned no video ID")
    return {"id": video_id, "url": f"https://www.youtube.com/shorts/{video_id}", "recovered": "false"}


def fetch_statistics(video_ids: list[str]) -> dict[str, dict[str, int]]:
    if not video_ids:
        return {}
    service, _ = _service()
    output: dict[str, dict[str, int]] = {}
    for start in range(0, len(video_ids), 50):
        response = service.videos().list(part="statistics", id=",".join(video_ids[start:start+50]), maxResults=50).execute()
        for video in response.get("items", []):
            output[video["id"]] = {key: int(value) for key, value in video.get("statistics", {}).items() if value.isdigit()}
    return output
