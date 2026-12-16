"""Intent and slot frames for Agata.

This layer is still deterministic, but it moves routing away from isolated
keyword hits into a small semantic frame: domain, operation, slots, missing
information and risk.
"""

from __future__ import annotations

import re

from .validation import normalize_german_search_text, typo_tolerant_search_text


DESTRUCTIVE_OPS = {"delete"}
DATE_WORDS = (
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
    "januar",
    "februar",
    "maerz",
    "april",
    "mai",
    "juni",
    "juli",
    "august",
    "september",
    "oktober",
    "november",
    "dezember",
)

STOP_TITLE_TOKENS = {
    "agata",
    "bitte",
    "mir",
    "mich",
    "den",
    "die",
    "das",
    "der",
    "ein",
    "eine",
    "einen",
    "im",
    "in",
    "am",
    "um",
    "uhr",
    "kalender",
    "termin",
    "termine",
    "kalendereintrag",
    "todo",
    "to",
    "do",
    "aufgabe",
    "aufgaben",
    "loesch",
    "loesche",
    "loeschen",
    "entferne",
    "entfernen",
    "trag",
    "trage",
    "ein",
    "an",
    "mach",
    "lege",
    "leg",
    "recherchiere",
    "recherchier",
    "such",
    "suche",
}


def analyze(prompt: str, turn: dict | None = None, *, has_pending_action: bool = False) -> dict:
    raw = str(prompt or "").strip()
    search = typo_tolerant_search_text(raw)
    search = re.sub(r"\s+", " ", search).strip(" .!?")
    turn = turn if isinstance(turn, dict) else {}
    domain, operation = _domain_operation(search, turn, has_pending_action)
    slots = _slots(raw, search, domain=domain, operation=operation)
    missing = _missing(domain, operation, slots, search)
    risk = _risk(domain, operation, missing)
    route = _route(domain, operation, turn)
    confidence = _confidence(domain, operation, slots, missing, turn)
    return {
        "intent": f"{domain}.{operation}" if domain and operation else "chat.respond",
        "domain": domain or "chat",
        "operation": operation or "respond",
        "slots": slots,
        "missing": missing,
        "risk": risk,
        "route": route,
        "confidence": confidence,
        "source": "intent_slots_v1",
    }


def format_for_prompt(frame: dict | None) -> str:
    if not isinstance(frame, dict):
        return ""
    slots = frame.get("slots") if isinstance(frame.get("slots"), dict) else {}
    filled = [
        f"{key}={value}"
        for key, value in slots.items()
        if value not in ("", None, [], {})
    ]
    return "\n".join([
        "Intent Slots:",
        f"- Intent: {frame.get('intent') or 'chat.respond'} ({frame.get('confidence', 0.0)}).",
        f"- Route: {frame.get('route') or 'generate'}; Risiko: {frame.get('risk') or 'low'}.",
        f"- Slots: {', '.join(filled) or 'keine'}.",
        f"- Fehlend: {', '.join(frame.get('missing') or []) or 'nichts'}."
    ])


def _domain_operation(search: str, turn: dict, has_pending_action: bool) -> tuple[str, str]:
    primary = str(turn.get("primary_intent") or "")
    if has_pending_action and primary in {"confirm_action", "cancel_action"}:
        return "pending", "confirm" if primary == "confirm_action" else "cancel"
    if primary == "calendar_delete" or (_has_delete(search) and _has_calendar_object(search)):
        return "calendar", "delete"
    if primary == "calendar_create" or (_has_create(search) and _has_calendar_object(search)):
        return "calendar", "create"
    if primary == "calendar" or _has_calendar_query(search):
        return "calendar", "query"
    if primary == "todo_delete" or (_has_delete(search) and _has_todo_object(search)):
        return "todo", "delete"
    if primary == "todo_reschedule" or (_has_reschedule(search) and (_has_todo_object(search) or "fokus" in search or "focus" in search)):
        return "todo", "reschedule"
    if primary in {"todo_create", "todo_planning"} or (_has_create(search) and _has_todo_object(search)):
        return "todo", "create" if primary == "todo_create" or _has_create(search) else "plan"
    if primary == "shopping_add":
        return "shopping", "add"
    if primary == "note_append":
        return "notes", "append"
    if primary == "scheduler_create":
        return "agata_scheduler", "create"
    if primary == "research" or _has_research(search):
        return "research", "search"
    if primary == "knowledge":
        return "knowledge", "answer"
    if primary == "location_query":
        return "place", "query"
    if primary == "place_learn":
        return "place", "learn"
    if primary == "current_activity":
        return "chat", "current_activity"
    if primary == "normal_mode":
        return "mode", "normalize"
    if primary == "weather":
        return "weather", "query"
    if primary == "daily_outlook":
        return "daily", "outlook"
    if primary == "time":
        return "time", "query"
    if primary == "intimate_chat":
        return "scene", "continue"
    if primary == "work_debug":
        return "work", "debug"
    if primary == "game":
        return "game", "play"
    if primary == "support":
        return "support", "respond"
    return "chat", "respond"


def _slots(raw: str, search: str, *, domain: str, operation: str) -> dict:
    return {
        "object_type": _object_type(domain, operation, search),
        "date_text": _date_text(search),
        "time_text": _time_text(search),
        "date_range_text": _date_range_text(search),
        "recurrence": _recurrence(search),
        "title": _title(raw, search, domain=domain, operation=operation),
        "project": _project(raw),
        "source_output": _wants_sources(search),
    }


def _missing(domain: str, operation: str, slots: dict, search: str) -> list[str]:
    missing = []
    if domain in {"calendar", "todo"} and operation in {"create", "reschedule"}:
        if not slots.get("title") and operation == "create":
            missing.append("title")
        if not slots.get("date_text") and not slots.get("date_range_text") and not slots.get("recurrence"):
            missing.append("date")
    if domain == "calendar" and operation == "delete":
        if not slots.get("date_text"):
            missing.append("date")
        if not slots.get("title") and not slots.get("time_text"):
            missing.append("title_or_time")
    if domain == "todo" and operation == "delete":
        if not slots.get("title"):
            missing.append("title")
        if not slots.get("date_text") and not _specific_enough_title(slots.get("title")):
            missing.append("date_or_unique_title")
    if domain == "research" and operation == "search" and not slots.get("title"):
        missing.append("topic")
    if domain in {"shopping", "notes"} and operation in {"add", "append"} and not slots.get("title"):
        missing.append("content")
    if domain == "agata_scheduler" and operation == "create":
        if not slots.get("time_text"):
            missing.append("time")
        if not slots.get("title"):
            missing.append("message")
    return _dedupe(missing)


def _risk(domain: str, operation: str, missing: list[str]) -> str:
    if operation in DESTRUCTIVE_OPS:
        return "high" if missing else "destructive"
    if domain in {"calendar", "todo", "shopping", "notes", "agata_scheduler"} and operation in {"create", "add", "append", "reschedule"}:
        return "medium" if missing else "write"
    if domain == "research":
        return "external_info"
    return "low"


def _route(domain: str, operation: str, turn: dict) -> str:
    if domain in {"calendar", "todo", "shopping", "notes", "agata_scheduler", "pending"}:
        return "tool"
    if domain == "research":
        return "research"
    if domain in {"weather", "time", "place", "daily"} and turn.get("direct_reply_allowed"):
        return "direct"
    if domain == "scene":
        return "scene"
    if domain == "mode":
        return "normalize"
    return "generate"


def _confidence(domain: str, operation: str, slots: dict, missing: list[str], turn: dict) -> float:
    if domain == "chat" and operation == "respond":
        return 0.42
    score = 0.62
    if turn.get("primary_intent") and turn.get("primary_intent") != "chat":
        score += 0.14
    if slots.get("object_type"):
        score += 0.08
    if slots.get("date_text") or slots.get("time_text") or slots.get("title"):
        score += 0.08
    score -= min(len(missing), 3) * 0.08
    return round(max(0.25, min(score, 0.95)), 3)


def _has_delete(search: str) -> bool:
    return any(word in search for word in ("loesch", "loesche", "loeschen", "entfern", "entferne", "streich", "delete"))


def _has_create(search: str) -> bool:
    return any(word in search for word in ("trag", "trage", "erstelle", "leg", "lege", "mach", "blocke", "terminier", "speicher"))


def _has_reschedule(search: str) -> bool:
    if any(word in search for word in ("verschieb", "verschiebe", "umplan", "neu einsort", "rueber")):
        return True
    return bool(
        re.search(r"\b(?:plan|plane|planst|planen|planung)\w*\b.{0,50}\b(?:um|neu)\b", search)
        or re.search(r"\b(?:um|neu)\b.{0,50}\b(?:plan|plane|planst|planen|planung)\w*\b", search)
    )


def _has_calendar_object(search: str) -> bool:
    return any(word in search for word in ("kalender", "termin", "kalendereintrag", "event", "fokusblock"))


def _has_todo_object(search: str) -> bool:
    return any(word in search for word in ("todo", "to-do", "aufgabe", "aufgaben"))


def _has_calendar_query(search: str) -> bool:
    return _has_calendar_object(search) or any(word in search for word in ("freie slots", "freier slot", "kalenderluecke", "freie luecke"))


def _has_research(search: str) -> bool:
    return any(word in search for word in ("recherchier", "recherchiere", "recherche", "such online", "such im web", "schau im netz"))


def _object_type(domain: str, operation: str, search: str) -> str:
    if domain == "calendar":
        if "fokus" in search or "focus" in search:
            return "focus_block"
        return "calendar_event"
    if domain == "todo":
        return "todo_item"
    if domain == "shopping":
        return "shopping_item"
    if domain == "notes":
        return "note"
    if domain == "research":
        return "research_topic"
    if domain == "place":
        return "place"
    return ""


def _date_text(search: str) -> str:
    explicit = re.search(r"\b(?:20\d{2}-\d{2}-\d{2}|\d{1,2}\.\d{1,2}(?:\.\d{2,4})?)\b", search)
    if explicit:
        return explicit.group(0)
    for word in DATE_WORDS:
        if re.search(rf"\b{re.escape(word)}\b", search):
            return word
    return ""


def _date_range_text(search: str) -> str:
    match = re.search(r"\b(?:bis|bis ende)\s+([a-z0-9. -]{3,40})", search)
    return match.group(0).strip() if match else ""


def _time_text(search: str) -> str:
    range_match = re.search(r"\b(\d{1,2}[:.]\d{2})\s*(?:-|bis)\s*(\d{1,2}[:.]\d{2})\b", search)
    if range_match:
        return f"{range_match.group(1).replace('.', ':')}-{range_match.group(2).replace('.', ':')}"
    match = re.search(r"\b(?:um|gegen)?\s*(\d{1,2})(?::|\.)(\d{2})\s*(?:uhr)?\b", search)
    if match:
        return f"{int(match.group(1)):02d}:{match.group(2)}"
    hour = re.search(r"\b(?:um|gegen)\s+(\d{1,2})\s*uhr\b", search)
    if hour:
        return f"{int(hour.group(1)):02d}:00"
    bare_hour = re.search(r"\b(\d{1,2})\s*uhr\b", search)
    if bare_hour:
        return f"{int(bare_hour.group(1)):02d}:00"
    return ""


def _recurrence(search: str) -> str:
    if any(word in search for word in ("jeden arbeitstag", "werktag", "wochentag", "montag bis freitag")):
        return "workdays"
    if any(word in search for word in ("taeglich", "jeden tag", "jeden morgen")):
        return "daily"
    if any(word in search for word in ("jede woche", "woechentlich")):
        return "weekly"
    return ""


def _title(raw: str, search: str, *, domain: str, operation: str) -> str:
    clean = re.sub(r"\s+", " ", str(raw or "")).strip(" .!?")
    if domain == "research":
        return _strip_research_prefix(clean)
    if domain == "notes":
        return _after_colon_or_marker(clean, ("notier mir", "notiere mir", "notiz", "merk dir", "merke dir"))
    if domain == "shopping":
        return _after_colon_or_marker(clean, ("setz", "setze", "pack", "besorg", "besorge"))
    candidate = clean
    candidate = re.sub(r"(?i)\b(?:loesch(?:e|en)?|entfern(?:e|en)?|streich(?:e|en)?|delete)\b", " ", candidate)
    candidate = re.sub(r"(?i)\b(?:trag(?:e)?|erstelle|leg(?:e)?|mach(?:e)?|blocke|terminier(?:e)?|speicher(?:e)?)\b", " ", candidate)
    candidate = re.sub(r"(?i)\b(?:kalender|termin|termine|kalendereintrag|event|todo|to-do|aufgabe|aufgaben|fokusblock)\b", " ", candidate)
    candidate = re.sub(r"(?i)\b(?:heute|morgen|uebermorgen|übermorgen|montag|dienstag|mittwoch|donnerstag|freitag|samstag|sonntag)\b", " ", candidate)
    candidate = re.sub(r"(?i)\b(?:um|gegen)?\s*\d{1,2}(?::|\.)(?:\d{2})?\s*(?:uhr)?\b", " ", candidate)
    candidate = re.sub(r"(?i)\b(?:um|gegen)\s+\d{1,2}\s*uhr\b", " ", candidate)
    candidate = re.sub(r"(?i)\b\d{1,2}\s*uhr\b", " ", candidate)
    candidate = re.sub(r"(?i)\b(?:in den|in die|im|in|am|an|fuer|für|mir|bitte|jeden|jede|jeder|bis|ende)\b", " ", candidate)
    tokens = [
        token
        for token in re.findall(r"[A-Za-z0-9ÄÖÜäöüß_-]{2,}", candidate)
        if normalize_german_search_text(token) not in STOP_TITLE_TOKENS
    ]
    return " ".join(tokens).strip()[:160]


def _project(raw: str) -> str:
    match = re.search(r"\b(EXAMPLEAPP|HOMARA|SAP|EXAMPLECO)\b", str(raw or ""), flags=re.I)
    return match.group(1).upper() if match else ""


def _strip_research_prefix(text: str) -> str:
    query = re.sub(r"(?i)^\s*(?:agata[, ]+)?(?:bitte\s+)?(?:recherchiere|recherchier|recherche|such(?:e)?(?:\s+mal|\s+bitte)?|schau\s+(?:mal\s+)?im\s+netz)\s*", "", text)
    query = re.sub(r"(?i)\b(?:mit|inklusive|inkl\.?)\s+(?:quellen|links|belegen|nachweisen)\b", " ", query)
    return re.sub(r"\s+", " ", query).strip(" :,-?")[:180]


def _after_colon_or_marker(text: str, markers: tuple[str, ...]) -> str:
    if ":" in text:
        return text.split(":", 1)[1].strip()[:180]
    search = normalize_german_search_text(text)
    for marker in markers:
        idx = search.find(marker)
        if idx >= 0:
            return text[idx + len(marker):].strip(" :,-")[:180]
    return text[:180]


def _wants_sources(search: str) -> bool:
    return any(word in search for word in ("mit quellen", "quellenangaben", "links dazu", "mit belegen", "welche quellen", "zeig quellen"))


def _specific_enough_title(title: str | None) -> bool:
    tokens = re.findall(r"[a-z0-9]{4,}", normalize_german_search_text(title or ""))
    return len(tokens) >= 2 or (len(tokens) == 1 and len(tokens[0]) >= 10)


def _dedupe(items: list[str]) -> list[str]:
    deduped = []
    for item in items:
        if item and item not in deduped:
            deduped.append(item)
    return deduped
