"""Working-memory helpers for Agata Brain v1."""

from __future__ import annotations

import re
from datetime import datetime

from .validation import normalize_german_search_text


FILLERS = {
    "ok",
    "okay",
    "ja",
    "jap",
    "jo",
    "hmm",
    "hm",
    "genau",
    "weiter",
    "passt",
}


def clean_text(value: str, limit: int = 260) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip()[:limit]


def is_filler(value: str) -> bool:
    search = normalize_german_search_text(value)
    search = re.sub(r"\s+", " ", search).strip(" .!?")
    return search in FILLERS or (len(search) <= 16 and any(word in search for word in ("weiter", "okay", "hmm")))


def infer_thread(prompt: str, intent: dict | None, previous: dict | None = None) -> dict:
    prompt_text = clean_text(prompt, 320)
    previous = previous if isinstance(previous, dict) else {}
    intent_name = str((intent or {}).get("name") or "chat")
    thread = {
        "topic": clean_text(previous.get("topic") or "Alltag mit Agata", 120),
        "summary": clean_text(previous.get("summary") or "", 420),
        "open_loop": clean_text(previous.get("open_loop") or "", 260),
        "last_user_anchor": clean_text(previous.get("last_user_anchor") or "", 260),
        "last_agata_anchor": clean_text(previous.get("last_agata_anchor") or "", 260),
        "updated_reason": intent_name,
    }

    topic_by_intent = {
        "calendar": "Kalenderplanung",
        "calendar_delete": "Kalendertermin loeschen",
        "todo_planning": "ToDo- und Projektplanung",
        "place_learn": "Ort lernen",
        "location_query": "Standortklaerung",
        "research": "Recherche und Wissen",
        "knowledge": "Recherche und Wissen",
        "work_debug": "HOMARA-Entwicklung",
        "support": "Entlastung",
        "game": "Spiel",
        "weather": "Wetter",
    }
    if intent_name in topic_by_intent:
        thread["topic"] = topic_by_intent[intent_name]

    if prompt_text and not is_filler(prompt_text):
        thread["last_user_anchor"] = prompt_text
        thread["summary"] = f"Nutzer und Agata sind bei: {thread['topic']}. Letzter konkreter Nutzerimpuls: {prompt_text}"

    if intent_name in {"calendar_delete", "calendar", "todo_planning", "place_learn"}:
        thread["open_loop"] = {
            "calendar_delete": "Kalenderaktion braucht eindeutigen Treffer und meist Bestaetigung.",
            "calendar": "Kalenderaktion braucht Datum, Zeit oder freien Slot und Bestaetigung.",
            "todo_planning": "Aufgabenplanung braucht realistische Zeitslots und speicherbare ToDos.",
            "place_learn": "Ort lernen braucht frischen Smartphone-Standort.",
        }[intent_name]
    elif intent_name in {"confirm_action", "cancel_action"}:
        thread["open_loop"] = ""

    return thread


def merge_turn(memory: dict | None, *, prompt: str, reply: str, intent: dict | None = None) -> dict:
    memory = memory if isinstance(memory, dict) else {}
    thread = infer_thread(prompt, intent, memory)
    reply_text = clean_text(reply, 260)
    if reply_text and not is_filler(reply_text):
        thread["last_agata_anchor"] = reply_text
    thread["updated_at"] = datetime.now().isoformat(timespec="seconds")
    return thread


def format_memory(memory: dict | None) -> str:
    if not isinstance(memory, dict) or not memory:
        return ""
    lines = ["Arbeitsgedaechtnis:"]
    for key, label in (
        ("topic", "Faden"),
        ("summary", "Kurzlage"),
        ("open_loop", "Offen"),
        ("last_user_anchor", "Letzter Nutzeranker"),
        ("last_agata_anchor", "Letzter Agata-Anker"),
    ):
        value = clean_text(memory.get(key) or "", 500)
        if value:
            lines.append(f"- {label}: {value}")
    lines.append("- Regel: Dies ist der aktuelle Faden. Nicht zitieren, sondern daran anschliessen.")
    return "\n".join(lines)
