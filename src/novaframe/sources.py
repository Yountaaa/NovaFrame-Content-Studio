"""Curated seed facts plus official RSS discovery; no social-platform scraping."""

from __future__ import annotations

import hashlib
import html
import re
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any


OFFICIAL_FEEDS = (
    ("NASA", "https://www.nasa.gov/news-release/feed/", "space"),
    ("ESA", "https://www.esa.int/rssfeed/Our_Activities/Space_Science", "space"),
    ("NOAA", "https://www.noaa.gov/rss.xml", "nature"),
    ("U.S. National Park Service", "https://www.nps.gov/feeds/newsroom/rss.xml", "geography"),
)
ALLOWED_HOSTS = {"nasa.gov", "esa.int", "noaa.gov", "nps.gov"}
MAX_FEED_BYTES = 2_000_000
USER_AGENT = "NovaFrame/0.1 (+source-grounded educational video pipeline)"


def _local_name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1].lower()


def _clean_html(value: str) -> str:
    value = re.sub(r"<script\b[^>]*>.*?</script>", " ", value, flags=re.I | re.S)
    value = re.sub(r"<style\b[^>]*>.*?</style>", " ", value, flags=re.I | re.S)
    value = re.sub(r"<[^>]+>", " ", value)
    return re.sub(r"\s+", " ", html.unescape(value)).strip()


def _feed_field(item: ET.Element, names: tuple[str, ...]) -> str:
    for child in item.iter():
        if _local_name(child.tag) in names and child.text:
            if child.attrib.get("href"):
                return child.attrib["href"].strip()
            return child.text.strip()
    return ""


def _is_allowed_source(url: str) -> bool:
    try:
        parsed = urllib.parse.urlparse(url)
        if parsed.scheme.lower() != "https":
            return False
        host = (parsed.hostname or "").lower().rstrip(".")
    except ValueError:
        return False
    return any(host == domain or host.endswith("." + domain) for domain in ALLOWED_HOSTS)


def _stable_id(url: str, title: str) -> str:
    identity = (url.strip().rstrip("/") or title.casefold()).encode("utf-8")
    return "rss-" + hashlib.sha256(identity).hexdigest()[:16]


def _published_date(item: ET.Element) -> str | None:
    raw = _feed_field(item, ("pubdate", "published", "updated", "date"))
    if not raw:
        return None
    try:
        parsed = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        try:
            parsed = parsedate_to_datetime(raw)
        except (TypeError, ValueError, OverflowError):
            return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc).date().isoformat()


def load_seed_ideas(path: Path) -> list[dict[str, Any]]:
    import json

    with path.open("r", encoding="utf-8") as handle:
        ideas = json.load(handle)
    for idea in ideas:
        if not idea.get("source_url") or not _is_allowed_source(idea["source_url"]):
            raise ValueError(f"Seed idea has an unapproved or missing source: {idea.get('id', '?')}")
    return ideas


def parse_feed(xml_bytes: bytes, source_name: str, category: str) -> list[dict[str, Any]]:
    if len(xml_bytes) > MAX_FEED_BYTES:
        raise ValueError("RSS feed exceeded the 2 MB safety limit")
    root = ET.fromstring(xml_bytes)
    items = [node for node in root.iter() if _local_name(node.tag) in {"item", "entry"}]
    candidates = []
    for item in items:
        title = _clean_html(_feed_field(item, ("title",)))
        summary = _clean_html(_feed_field(item, ("description", "summary", "encoded", "content")))
        link = _feed_field(item, ("link", "id"))
        if not link and item.tag.lower().endswith("entry"):
            link = next((child.attrib.get("href", "") for child in item if _local_name(child.tag) == "link"), "")
        if not title or len(summary) < 80 or not _is_allowed_source(link):
            continue
        summary = summary[:300].rsplit(" ", 1)[0]
        idea_id = _stable_id(link, title)
        candidates.append(
            {
                "id": idea_id,
                "category": category,
                "format": "source_brief",
                "title": title[:120],
                "hook": f"A new story from {source_name} starts with one surprising question: {title}",
                "fact": f"{source_name} reports: {summary}",
                "context": "This short explains only the details in the linked source summary.",
                "reveal": "Open the source link in the caption for the original report.",
                "source_name": source_name,
                "source_url": link,
                "source_date": _published_date(item),
                "consulted_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                "visual": category if category in {"nature", "geography"} else "constellation",
            }
        )
    return candidates


def discover_official_candidates(timeout: float = 12.0) -> tuple[list[dict[str, Any]], list[str]]:
    candidates: list[dict[str, Any]] = []
    errors: list[str] = []
    for source_name, url, category in OFFICIAL_FEEDS:
        request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/rss+xml, application/atom+xml, application/xml"})
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                data = response.read(MAX_FEED_BYTES + 1)
            candidates.extend(parse_feed(data, source_name, category))
        except (urllib.error.URLError, TimeoutError, OSError, ET.ParseError, ValueError) as exc:
            errors.append(f"{source_name}: {type(exc).__name__}: {exc}")
    # Preserve feed order but remove duplicates across mirrors and syndication.
    unique: dict[str, dict[str, Any]] = {}
    for candidate in candidates:
        unique.setdefault(candidate["id"], candidate)
    return list(unique.values()), errors
