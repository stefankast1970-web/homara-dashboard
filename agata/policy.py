"""Policy/decision layer for Agata's runtime."""

from __future__ import annotations


TOOL_INTENTS = {
    "calendar",
    "calendar_create",
    "calendar_delete",
    "todo_planning",
    "todo_create",
    "todo_delete",
    "todo_reschedule",
    "shopping_add",
    "note_append",
    "scheduler_create",
    "place_learn",
}

DIRECT_INTENTS = {"location_query", "current_activity", "weather", "daily_outlook", "time"}


def decide(
    *,
    perception: dict | None = None,
    world: dict | None = None,
    pending_action: dict | None = None,
    research_candidate: dict | None = None,
    direct_candidate: bool = False,
) -> dict:
    perception = perception if isinstance(perception, dict) else {}
    intent = perception.get("intent") if isinstance(perception.get("intent"), dict) else {}
    primary = str(intent.get("primary") or "chat")
    intent_frame = perception.get("intent_slots") if isinstance(perception.get("intent_slots"), dict) else {}
    turn = perception.get("turn") if isinstance(perception.get("turn"), dict) else {}
    side_effects = list(turn.get("side_effects") or [])
    if isinstance(pending_action, dict) and pending_action:
        if primary in {"confirm_action", "cancel_action"}:
            return _decision(
                "tool_action",
                0.94,
                "Offene Aktion bestaetigen oder verwerfen",
                side_effects,
                tool_domain="pending",
                requires_confirmation=False,
            )
        return _decision("ask", 0.72, "Offene Aktion nicht durch neues Thema ueberschreiben", side_effects)
    slot_route = str(intent_frame.get("route") or "")
    slot_domain = str(intent_frame.get("domain") or "")
    slot_operation = str(intent_frame.get("operation") or "")
    slot_missing = list(intent_frame.get("missing") or [])
    if slot_route == "tool" and slot_domain not in {"", "chat"}:
        return _decision(
            "tool_action",
            max(0.7, float(intent_frame.get("confidence") or 0.7)),
            _slot_reason(slot_domain, slot_operation, slot_missing),
            side_effects,
            tool_domain=slot_domain,
            requires_confirmation=slot_domain != "place" and slot_operation not in {"query"},
            slot_intent=intent_frame.get("intent") or "",
            missing=slot_missing,
            risk=str(intent_frame.get("risk") or ""),
        )
    if slot_route == "research":
        return _decision(
            "research",
            max(0.72, float(intent_frame.get("confidence") or 0.72)),
            "Explizite Recherche aus Intent-Slot-Frame",
            side_effects,
            tool_domain="research",
            requires_confirmation=False,
            slot_intent=intent_frame.get("intent") or "",
            missing=slot_missing,
            risk=str(intent_frame.get("risk") or ""),
        )
    if primary == "normal_mode":
        return _decision("normalize", 0.86, "Modus oder Thema normalisieren", side_effects)
    if primary in TOOL_INTENTS:
        return _decision(
            "tool_action",
            0.84,
            "Strukturierte HOMARA-Aktion vorbereiten oder ausfuehren",
            side_effects,
            tool_domain=_tool_domain(primary),
            requires_confirmation=primary not in {"place_learn"},
        )
    if primary == "research":
        return _decision(
            "research",
            0.82,
            "Explizite Recherche ausfuehren",
            side_effects,
            tool_domain="research",
            requires_confirmation=False,
        )
    if research_candidate:
        return _decision(
            "background_research",
            0.72,
            "Moegliche Hintergrundrecherche vormerken, aber keine Fakten erfinden",
            side_effects,
            tool_domain="research",
            requires_confirmation=False,
        )
    if direct_candidate and primary in DIRECT_INTENTS and turn.get("direct_reply_allowed"):
        return _decision("direct_reply", 0.88, "Direkthandler darf den Turn voll beantworten", side_effects)
    if primary in {"location_query", "current_activity"} and turn.get("mixed"):
        return _decision("generate", 0.74, "Gemischter Turn braucht natuerliche Antwort statt Direktkurzschluss", side_effects)
    if primary == "intimate_chat":
        return _decision("continue_scene", 0.78, "Laufende Naehe-/Szenenlage fortsetzen", side_effects)
    if primary == "work_debug":
        return _decision("generate", 0.76, "Technisches Arbeiten natuerlich einordnen", side_effects)
    if primary in {"knowledge", "support", "game"}:
        return _decision("generate", 0.68, "Kontextuell antworten, ohne eine Datenaktion zu behaupten", side_effects)
    if primary == "question":
        return _decision("generate", 0.66, "Frage kontextuell beantworten", side_effects)
    if (perception.get("continuity") or {}).get("kind") == "reset":
        return _decision("normalize", 0.8, "Modus oder Thema normalisieren", side_effects)
    return _decision("generate", 0.58, "Normale Chatantwort erzeugen", side_effects)


def format_decision(decision: dict | None) -> str:
    if not isinstance(decision, dict):
        return ""
    effects = ", ".join(decision.get("side_effects") or []) or "keine"
    missing = ", ".join(decision.get("missing") or []) or "nichts"
    return "\n".join([
        "Policy Layer:",
        f"- Entscheidung: {decision.get('action') or 'generate'} ({decision.get('confidence', 0.0)}).",
        f"- Grund: {decision.get('reason') or 'normaler Chat'}.",
        f"- Tool-Domaene: {decision.get('tool_domain') or 'keine'}.",
        f"- Slot-Intent: {decision.get('slot_intent') or 'keiner'}.",
        f"- Fehlende Slots: {missing}.",
        f"- Risiko: {decision.get('risk') or 'low'}.",
        f"- Bestaetigung noetig: {'ja' if decision.get('requires_confirmation') else 'nein'}.",
        f"- Nebeneffekte: {effects}.",
    ])


def should_route_to_tool(decision: dict | None) -> bool:
    if not isinstance(decision, dict):
        return False
    return str(decision.get("action") or "") in {"tool_action", "research"}


def _decision(
    action: str,
    confidence: float,
    reason: str,
    side_effects: list[str] | None = None,
    *,
    tool_domain: str = "",
    requires_confirmation: bool = False,
    slot_intent: str = "",
    missing: list[str] | None = None,
    risk: str = "",
) -> dict:
    return {
        "action": action,
        "confidence": round(float(confidence), 3),
        "reason": reason,
        "side_effects": list(side_effects or []),
        "tool_domain": tool_domain,
        "requires_confirmation": bool(requires_confirmation),
        "slot_intent": slot_intent,
        "missing": list(missing or []),
        "risk": risk,
    }


def _tool_domain(intent: str) -> str:
    if intent.startswith("calendar"):
        return "calendar"
    if intent.startswith("todo"):
        return "todo"
    if intent == "shopping_add":
        return "shopping"
    if intent == "note_append":
        return "notes"
    if intent == "scheduler_create":
        return "agata_scheduler"
    if intent == "place_learn":
        return "place"
    return "homara"


def _slot_reason(domain: str, operation: str, missing: list[str]) -> str:
    base = f"Intent-Slot-Frame: {domain}.{operation}"
    if missing:
        return base + "; fehlende Angaben klaeren oder sichere Tool-Rueckfrage erzeugen"
    return base + "; strukturierte HOMARA-Aktion vorbereiten oder ausfuehren"
