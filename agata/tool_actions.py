"""Unified tool-action frames for Agata.

This module sits between policy/intent-slots and the older HOMARA action
builders. It does not execute anything; it only describes what should happen
and when Agata should ask for missing details first.
"""

from __future__ import annotations

import re


LEGACY_TYPE_BY_INTENT = {
    "calendar.create": "calendar_create",
    "calendar.delete": "calendar_delete",
    "todo.create": "todo_create",
    "todo.delete": "todo_delete",
    "todo.reschedule": "todo_reschedule",
    "research.search": "direct_reply",
    "shopping.add": "shopping_add",
    "notes.append": "note_append",
    "agata_scheduler.create": "agata_scheduler_create",
}


def envelope(frame: dict | None, *, legacy_type: str = "") -> dict:
    frame = frame if isinstance(frame, dict) else {}
    slots = frame.get("slots") if isinstance(frame.get("slots"), dict) else {}
    missing = list(frame.get("missing") or [])
    return {
        "intent": str(frame.get("intent") or "chat.respond"),
        "domain": str(frame.get("domain") or "chat"),
        "operation": str(frame.get("operation") or "respond"),
        "route": str(frame.get("route") or "generate"),
        "risk": str(frame.get("risk") or "low"),
        "missing": missing,
        "slots": dict(slots),
        "legacy_type": legacy_type or legacy_type_for_frame(frame),
        "requires_confirmation": _requires_confirmation(frame),
    }


def legacy_type_for_frame(frame: dict | None) -> str:
    if not isinstance(frame, dict):
        return ""
    return LEGACY_TYPE_BY_INTENT.get(str(frame.get("intent") or ""), "")


def attach_frame(action: dict | None, frame: dict | None) -> dict | None:
    if not isinstance(action, dict) or not action:
        return action
    if not isinstance(frame, dict) or not frame:
        return action
    attached = dict(action)
    attached["tool_action"] = envelope(frame, legacy_type=str(action.get("type") or ""))
    return attached


def missing_action(frame: dict | None) -> dict | None:
    if not isinstance(frame, dict):
        return None
    missing = list(frame.get("missing") or [])
    if not missing:
        return None
    if str(frame.get("route") or "") not in {"tool", "research"}:
        return None
    reply = missing_reply(frame)
    return {
        "type": "missing",
        "reply": reply,
        "tool_action": envelope(frame),
    }


def missing_reply(frame: dict) -> str:
    domain = str(frame.get("domain") or "")
    operation = str(frame.get("operation") or "")
    slots = frame.get("slots") if isinstance(frame.get("slots"), dict) else {}
    missing = set(frame.get("missing") or [])
    title = _clean(slots.get("title"))
    date_text = _clean(slots.get("date_text") or slots.get("date_range_text"))
    time_text = _clean(slots.get("time_text"))

    if domain == "calendar" and operation == "delete":
        if "date" in missing and "title_or_time" in missing:
            return "Ich kann den Termin loeschen, brauche aber Tag und Titel oder Uhrzeit."
        if "title_or_time" in missing:
            day = f" am {date_text}" if date_text else ""
            return f"Welchen Termin{day} meinst du? Sag mir bitte Titel oder Uhrzeit."
        if "date" in missing:
            target = f" '{title}'" if title else ""
            return f"An welchem Tag soll ich den Termin{target} loeschen?"

    if domain == "todo" and operation == "delete":
        if "title" in missing:
            return "Welche Aufgabe soll ich loeschen? Sag mir bitte Titel plus Tag."
        if "date_or_unique_title" in missing:
            if title:
                return f"Die Aufgabe '{title}' ist mir zum Loeschen noch zu ungenau. Sag mir bitte Tag oder den exakten Titel."
            return "Welche Aufgabe genau meinst du? Sag mir bitte Tag oder einen eindeutigeren Titel."

    if domain in {"calendar", "todo"} and operation in {"create", "reschedule"}:
        parts = []
        if "title" in missing:
            parts.append("was genau")
        if "date" in missing:
            parts.append("an welchem Tag")
        if parts:
            return "Ich kann das vorbereiten, brauche aber noch: " + ", ".join(parts) + "."

    if domain == "research" and operation == "search":
        return "Wonach soll ich recherchieren? Gib mir bitte ein konkretes Thema."

    if domain == "shopping":
        return "Was soll ich auf die Einkaufsliste setzen?"

    if domain == "notes":
        return "Was soll ich mir genau notieren?"

    if domain == "agata_scheduler":
        if "time" in missing and "message" in missing:
            return "Ich kann dich erinnern, brauche aber Uhrzeit und Text."
        if "time" in missing:
            return "Um welche Uhrzeit soll ich dich erinnern?"
        if "message" in missing:
            return "Woran soll ich dich erinnern?"

    return "Ich kann das machen, brauche aber noch eine genauere Angabe."


def confirmation_message(action: dict, description: str) -> str:
    tool = action.get("tool_action") if isinstance(action.get("tool_action"), dict) else {}
    domain = str(tool.get("domain") or "")
    operation = str(tool.get("operation") or "")
    target = description or "diese Aktion"

    if domain == "calendar" and operation == "delete":
        return f"Ich wuerde diesen Termin loeschen:\n\n{target}\n\nSag kurz ja, dann loesche ich ihn. Mit nein verwerfe ich es."
    if domain == "todo" and operation == "delete":
        return f"Ich wuerde dieses ToDo loeschen:\n\n{target}\n\nSag kurz ja, dann loesche ich es. Mit nein verwerfe ich es."
    if operation in {"delete", "reschedule"}:
        return f"Ich wuerde das so aendern:\n\n{target}\n\nSag kurz ja, dann mache ich es. Mit nein verwerfe ich es."
    return f"Ich wuerde das so speichern:\n\n{target}\n\nSag kurz ja, dann trage ich es ein. Mit nein verwerfe ich es."


def _requires_confirmation(frame: dict) -> bool:
    domain = str(frame.get("domain") or "")
    operation = str(frame.get("operation") or "")
    risk = str(frame.get("risk") or "")
    if domain in {"place", "weather", "time", "research", "chat"}:
        return False
    return operation not in {"query", "respond"} or risk in {"high", "destructive", "write", "medium"}


def _clean(value, limit: int = 120) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip()[:limit]
