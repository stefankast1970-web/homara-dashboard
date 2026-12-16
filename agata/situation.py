"""Agata Brain v1 situation snapshot.

This module does not call tools or databases.  The Flask app passes in current
runtime facts, session state, intent and working memory.  The result is a
compact prompt block that tells Agata what is actually happening now.
"""

from __future__ import annotations

import re

from . import context as agata_context
from . import intent as agata_intent
from . import affect as agata_affect
from . import working_memory


def _clean(value, limit: int = 240) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip()[:limit]


def build_snapshot(
    *,
    prompt: str,
    intent: dict | None = None,
    session_state: dict | None = None,
    working: dict | None = None,
    affect: dict | None = None,
    place: dict | None = None,
    device: str = "",
    pending_action: dict | None = None,
) -> dict:
    session_state = session_state if isinstance(session_state, dict) else {}
    modules = agata_context.normalize_modules(session_state.get("context_modules"))
    projection = agata_context.scene_projection(modules)
    place = place if isinstance(place, dict) else {}
    physical = _physical_place(place)
    pending = _pending_action_summary(pending_action)
    return {
        "prompt": _clean(prompt, 320),
        "intent": intent if isinstance(intent, dict) else {},
        "physical_place": physical,
        "device": _clean(device, 80),
        "pending_action": pending,
        "topic": _clean(session_state.get("current_topic") or ""),
        "goal": _clean(session_state.get("current_goal") or ""),
        "problem": _clean(session_state.get("current_problem") or ""),
        "next_step": _clean(session_state.get("next_step") or ""),
        "context_modules": modules,
        "scene_projection": projection,
        "working_memory": working if isinstance(working, dict) else {},
        "affect": affect if isinstance(affect, dict) else {},
    }


def format_snapshot(snapshot: dict | None) -> str:
    if not isinstance(snapshot, dict):
        return ""
    lines = ["Agata Brain v1 - aktuelle Lage:"]
    intent_line = agata_intent.format_intent(snapshot.get("intent"))
    if intent_line:
        lines.append(intent_line)
    physical = snapshot.get("physical_place") if isinstance(snapshot.get("physical_place"), dict) else {}
    if physical.get("label"):
        lines.append(f"- Physischer Ort: {physical['label']}. {physical.get('detail') or ''}".rstrip())
    if snapshot.get("device"):
        lines.append(f"- Geraet: {snapshot['device']}.")
    if snapshot.get("pending_action"):
        lines.append(f"- Offene Aktion: {snapshot['pending_action']}")
    for key, label in (
        ("topic", "Thema"),
        ("goal", "Ziel"),
        ("problem", "Problem"),
        ("next_step", "Naechster Schritt"),
    ):
        value = _clean(snapshot.get(key) or "")
        if value:
            lines.append(f"- {label}: {value}.")

    projection = snapshot.get("scene_projection") if isinstance(snapshot.get("scene_projection"), dict) else {}
    if projection.get("scene_confidence", 0.0) >= 0.35:
        lines.append(f"- Situationsbild: {_clean(projection.get('summary') or 'unklar')}.")

    affect_text = agata_affect.format_affect(snapshot.get("affect"))
    if affect_text:
        lines.append("Emotionale Intelligenz:")
        lines.append(affect_text)

    modules = snapshot.get("context_modules") if isinstance(snapshot.get("context_modules"), dict) else {}
    for line in agata_context.build_context_lines(modules):
        lines.append(line)

    memory_text = working_memory.format_memory(snapshot.get("working_memory"))
    if memory_text:
        lines.append(memory_text)

    lines.append(
        "- Verhaltensregel: sichere HOMARA-Aktionen nicht behaupten; erst Tool-/Action-Ergebnis oder Bestaetigung abwarten."
    )
    lines.append(
        "- Verhaltensregel: Bei Standort, Kalender, ToDos, Recherche und Ortslernen nicht raten, sondern vorhandene Fakten nutzen oder knapp Grenze nennen."
    )
    lines.append("Diesen Brain-Block nicht erwaehnen und keine Feldnamen ausgeben.")
    return "\n".join(lines)


def _physical_place(place: dict) -> dict:
    if not place or not place.get("fresh"):
        age = place.get("age_minutes")
        detail = "kein frischer Smartphone-Standort"
        if age is not None:
            detail = f"letzter Smartphone-Standort ist {age} Minuten alt"
        return {"label": "unbekannt", "detail": detail}
    matched = place.get("place") if isinstance(place.get("place"), dict) else None
    if matched:
        phrase = str(matched.get("phrase") or matched.get("name") or "bekannter Ort").strip()
        return {
            "label": phrase,
            "detail": f"bekannter Ort {matched.get('name') or phrase}",
        }
    location = place.get("location") if isinstance(place.get("location"), dict) else {}
    lat = location.get("lat")
    lon = location.get("lon")
    acc = location.get("accuracy_m")
    detail = f"Koordinaten {lat}, {lon}" if lat is not None and lon is not None else "frisch, aber ohne bekannten Ort"
    if acc is not None:
        detail += f", Genauigkeit ca. {acc:g} m"
    return {"label": "unbekannter frischer Ort", "detail": detail}


def _pending_action_summary(action: dict | None) -> str:
    if not isinstance(action, dict) or not action:
        return ""
    action_type = str(action.get("type") or "Aktion")
    payload = action.get("payload") if isinstance(action.get("payload"), dict) else {}
    title = payload.get("title") or payload.get("text") or payload.get("project") or ""
    if action_type == "calendar_delete":
        events = payload.get("events") if isinstance(payload.get("events"), list) else []
        title = "; ".join(str(event.get("title") or "") for event in events if isinstance(event, dict))[:180]
    return _clean(f"{action_type}: {title}".strip(" :"), 220)
