"""Local-only account connection helpers. Tokens are written on the user's device, never printed."""

from __future__ import annotations

import getpass
import json
import os
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
SECRET_DIR = ROOT / ".secrets"


def _protect(path: Path) -> None:
    try:
        path.chmod(0o600)
    except OSError:
        pass


def connect_youtube(client_file: Path | None = None) -> Path:
    try:
        from google_auth_oauthlib.flow import InstalledAppFlow
    except ImportError as exc:
        raise RuntimeError("Install google-auth-oauthlib from requirements.txt first") from exc
    client_file = client_file or SECRET_DIR / "youtube-client.json"
    if not client_file.exists():
        raise FileNotFoundError(f"Download your Google OAuth desktop client JSON to: {client_file}")
    scopes = [
        "https://www.googleapis.com/auth/youtube.upload",
        "https://www.googleapis.com/auth/youtube.readonly",
    ]
    flow = InstalledAppFlow.from_client_secrets_file(str(client_file), scopes)
    credentials = flow.run_local_server(port=0, access_type="offline", prompt="consent")
    SECRET_DIR.mkdir(parents=True, exist_ok=True)
    destination = SECRET_DIR / "youtube-token.json"
    destination.write_text(credentials.to_json(), encoding="utf-8")
    _protect(destination)
    return destination


def connect_instagram() -> Path:
    app_id = os.getenv("INSTAGRAM_APP_ID", "").strip()
    app_secret = getpass.getpass("Meta app secret (it will not be shown): ").strip()
    if not app_id or not app_secret:
        raise RuntimeError("Set INSTAGRAM_APP_ID in your local environment first")
    short_token = getpass.getpass("Paste the temporary Instagram token here (it will not be shown): ").strip()
    if not short_token:
        raise RuntimeError("No temporary token was entered")
    query = urllib.parse.urlencode({
        "grant_type": "ig_exchange_token",
        "client_secret": app_secret,
        "access_token": short_token,
    })
    request = urllib.request.Request(f"https://graph.instagram.com/access_token?{query}")
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            result = json.loads(response.read())
    except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError) as exc:
        raise RuntimeError(f"Instagram token exchange failed: {type(exc).__name__}") from exc
    token = result.get("access_token")
    if not token:
        raise RuntimeError("Meta returned no long-lived Instagram token")
    user_id = ""
    profile_query = urllib.parse.urlencode({"fields": "user_id,username", "access_token": token})
    profile_request = urllib.request.Request(f"https://graph.instagram.com/{os.getenv('META_API_VERSION', 'v27.0')}/me?{profile_query}")
    try:
        with urllib.request.urlopen(profile_request, timeout=30) as response:
            profile = json.loads(response.read())
        user_id = str(profile.get("user_id") or profile.get("id") or "")
    except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError):
        # The token is still useful; the account ID can be set in .env after connecting.
        pass
    SECRET_DIR.mkdir(parents=True, exist_ok=True)
    destination = SECRET_DIR / "instagram-token.json"
    destination.write_text(json.dumps({"access_token": token, "user_id": user_id, "expires_in": result.get("expires_in")}, indent=2), encoding="utf-8")
    _protect(destination)
    return destination
