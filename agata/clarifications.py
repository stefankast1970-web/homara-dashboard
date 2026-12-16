"""Pending clarification handling for Agata tool actions."""

from __future__ import annotations

import re

from .validation import normalize_german_search_text


DATE_WORDS = {
    "heute",
    "morgen",
    "uebermorgen",
    "montag",
    "dienstag",
    "mittwoch",
    "donnerstag",
    "freitag",
    "samstag",
    "sonntag",
}

STOP_ANSWERS = {
    "ja",
    "jap",
    "jo",
    "ok",
    "okay",
    "nein",
    "no",
    "stop",
    "abbrechen",
    "egal",
    "weiss nicht",
    "weis nicht",
}

QUESTION_WORDS = {
    "was",
    "wie",
    "wo",
    "wer",
    "wen",
    "wem",
    "wieso",
    "warum",
    "weshalb",
}

TITLE_STOP_WORDS = STOP_ANSWERS | QUESTION_WORDS | {
    "bitte",
    "danke",
    "mach",
    "loesch",
    "loesche",
    "termin",
    "kalender",
    "aufgabe",
    "todo",
    "uhr",
}


def make(prompt: str, action_data: dict | None) -> dict | None:
    if not isinstance(action_data, dict):
        return None
    tool_action = action_data.get("tool_action") if isinstance(action_data.get("tool_action"), dict) else {}
    missing = list(tool_action.get("missing") or [])
    if not tool_action or not missing:
        return None
    return {
        "prompt": _clean(prompt, 500),
        "tool_action": dict(tool_action),
        "missing": missing,
    }


def merge_prompt(clarification: dict | None, answer: str) -> str:
    if not isinstance(clarification, dict):
        return ""
    original = _clean(clarification.get("prompt"), 500)
    followup = _clean(answer, 240)
    if not original or not followup:
        return ""
    tool_action = clarification.get("tool_action") if isinstance(clarification.get("tool_action"), dict) else {}
    missing = list(clarification.get("missing") or tool_action.get("missing") or [])
    if not supplies_missing(followup, missing):
        return ""
    return f"{original} {followup}".strip()


def supplies_missing(answer: str, missing: list[str] | tuple[str, ...] | set[str]) -> bool:
    search = normalize_german_search_text(answer)
    search = re.sub(r"\s+", " ", search).strip(" .!?")
    if not search or search in STOP_ANSWERS:
        return False
    missing_set = set(missing or [])
    if not missing_set:
        return False
    if _looks_like_unrelated_question(search):
        return False
    checks = {
        "date": _has_date(search),
        "title_or_time": _has_time(search) or _has_title(search),
        "date_or_unique_title": _has_date(search) or _has_time(search) or _has_title(search),
        "title": _has_title(search),
        "topic": _has_title(search),
        "content": _has_title(search),
        "message": _has_title(search),
        "time": _has_time(search),
    }
    return any(checks.get(item, False) for item in missing_set)


def format_for_prompt(clarification: dict | None) -> str:
    if not isinstance(clarification, dict) or not clarification:
        return ""
    tool_action = clarification.get("tool_action") if isinstance(clarification.get("tool_action"), dict) else {}
    return "\n".join([
        "Offene Klaerung:",
        f"- Intent: {tool_action.get('intent') or 'unbekannt'}.",
        f"- Fehlend: {', '.join(clarification.get('missing') or []) or 'nichts'}.",
        f"- Ursprung: {_clean(clarification.get('prompt'), 220)}",
    ])


def _has_date(search: str) -> bool:
    if any(re.search(rf"\b{re.escape(word)}\b", search) for word in DATE_WORDS):
        return True
    return bool(re.search(r"\b(?:20\d{2}-\d{2}-\d{2}|\d{1,2}\.\d{1,2}(?:\.\d{2,4})?)\b", search))


def _has_time(search: str) -> bool:
    return bool(re.search(r"\b(?:um\s+|gegen\s+)?\d{1,2}(?::|\.|\s*uhr)\d{0,2}\b", search))


def _has_title(search: str) -> bool:
    tokens = [
        token
        for token in re.findall(r"[a-z0-9_-]{3,}", search)
        if token not in TITLE_STOP_WORDS
    ]
    return bool(tokens)


def _looks_like_unrelated_question(search: str) -> bool:
    if "?" in search:
        return True
    first = search.split(" ", 1)[0]
    return first in QUESTION_WORDS and not (_has_date(search) or _has_time(search))


def _clean(value, limit: int = 240) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip()[:limit]
