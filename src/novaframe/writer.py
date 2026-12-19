"""Short factual scripts with a hard separation between sourced facts and creative framing."""

from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.request
from typing import Any


class ScriptError(RuntimeError):
    pass


def _clean(value: str, max_chars: int = 260) -> str:
    value = re.sub(r"\s+", " ", value).strip()
    if len(value) <= max_chars:
        return value
    return value[:max_chars].rsplit(" ", 1)[0]


def _cloudflare_frame(idea: dict[str, Any], language: str) -> dict[str, str] | None:
    account = os.getenv("CF_ACCOUNT_ID", "").strip()
    token = os.getenv("CF_API_TOKEN", "").strip()
    model = os.getenv("CF_TEXT_MODEL", "@cf/google/gemma-4-26b-a4b-it").strip()
    if not account or not token:
        return None
    lang_label = "French" if language == "fr" else "English"
    endpoint = f"https://api.cloudflare.com/client/v4/accounts/{account}/ai/run/{model}"
    payload = {
        "messages": [
            {
                "role": "system",
                "content": (
                    "You are an editor for concise educational short videos. Return JSON only. "
                    "Do not add factual claims, numbers, dates, causes, or named entities. "
                    "For English, return only hook and close. For French, return title, hook, fact, context, reveal, and close translated faithfully from the supplied source. "
                    "Keep every supplied number, date, and proper name unchanged. Do not add explanations or evidence not in the source. "
                    f"Write in {lang_label}; hook at most 12 words, close at most 10 words."
                ),
            },
            {"role": "user", "content": json.dumps({"title": idea["title"], "source_hook": idea["hook"], "source_fact": idea["fact"]}, ensure_ascii=False)},
        ],
        "max_tokens": 100,
        "temperature": 0.6,
    }
    request = urllib.request.Request(
        endpoint,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            result = json.loads(response.read())
    except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError) as exc:
        raise ScriptError(f"Workers AI request failed: {type(exc).__name__}: {exc}") from exc
    raw = result.get("result", {}).get("response") or result.get("result", {}).get("text")
    if not raw:
        choices = result.get("result", {}).get("choices") or []
        raw = choices[0].get("message", {}).get("content") if choices else ""
    try:
        parsed = json.loads(raw)
        hook = _clean(str(parsed["hook"]), 120)
        close = _clean(str(parsed["close"]), 100)
    except (TypeError, KeyError, json.JSONDecodeError) as exc:
        raise ScriptError("Workers AI returned an invalid script framing response") from exc
    if not hook or not close or len(hook.split()) > 14 or len(close.split()) > 12:
        raise ScriptError("Workers AI framing exceeded the safe length limits")
    result = {"hook": hook, "close": close}
    if language == "fr":
        for field in ("title", "fact", "context", "reveal"):
            value = _clean(str(parsed.get(field, "")), 480)
            if not value:
                raise ScriptError(f"Workers AI did not translate the required {field} field")
            original = str(idea.get(field, ""))
            source_numbers = re.findall(r"\d+(?:[.,]\d+)?", original)
            translated_numbers = re.findall(r"\d+(?:[.,]\d+)?", value)
            if source_numbers != translated_numbers:
                raise ScriptError(f"Workers AI changed a number in {field}")
            result[field] = value
    return result


def build_script(idea: dict[str, Any], language: str = "en", use_ai: bool = True) -> dict[str, Any]:
    if language not in {"en", "fr"}:
        raise ScriptError(f"Unsupported language: {language}")
    ai_frame = None
    ai_error = None
    if use_ai:
        try:
            ai_frame = _cloudflare_frame(idea, language)
        except ScriptError as exc:
            ai_error = str(exc)
            if language == "fr":
                raise
    if language == "fr" and ai_frame is None:
        raise ScriptError("French is prepared but needs the free Workers AI connection for faithful translation")
    hook = (ai_frame or {}).get("hook", _clean(idea["hook"]))
    close = (ai_frame or {}).get("close", "Follow NovaFrame for another curious idea.")
    title = (ai_frame or {}).get("title", _clean(idea["title"], 100))
    fact = _clean((ai_frame or {}).get("fact", idea["fact"]), 480)
    context = _clean((ai_frame or {}).get("context", idea.get("context", "")), 320)
    reveal = _clean((ai_frame or {}).get("reveal", idea.get("reveal", "")), 240)
    lines = [hook, fact]
    if context and context.casefold() != fact.casefold():
        lines.append(context)
    if reveal and reveal.casefold() not in {fact.casefold(), context.casefold()}:
        lines.append(reveal)
    lines.append(close)
    spoken = " ".join(part for part in lines if part)
    words = spoken.split()
    if len(words) > 105:
        # Keep complete sourced sentences and trim only the optional context and reveal.
        spoken = " ".join([hook, fact, close])
        lines = [hook, fact, close]
    if len(spoken.split()) > 105:
        raise ScriptError("The source material is too long for a short video")
    return {
        "language": language,
        "title": title[:100],
        "lines": lines,
        "text": spoken,
        "word_count": len(spoken.split()),
        "source_name": idea["source_name"],
        "source_url": idea["source_url"],
        "source_date": idea.get("source_date"),
        "consulted_at": idea.get("consulted_at"),
        "claims": [
            {"text": claim, "source_name": idea["source_name"], "source_url": idea["source_url"],
             "source_date": idea.get("source_date")}
            for claim in (fact, context, reveal) if claim
        ],
        "summary": " ".join([fact, reveal])[:500],
        "ai_framing_used": ai_frame is not None,
        "ai_warning": ai_error,
    }
