"""Small intent classifier for Agata Brain v1.

This module stays deliberately rule based.  It should route obvious HOMARA
turns away from model guessing and give the prompt builder a compact label for
the current turn.
"""

from __future__ import annotations

import re

from .validation import typo_tolerant_search_text


def _has_any(text: str, markers: tuple[str, ...]) -> bool:
    return any(marker in text for marker in markers)


def classify(prompt: str, *, has_pending_action: bool = False) -> dict:
    search = typo_tolerant_search_text(prompt)
    search = re.sub(r"\s+", " ", search).strip(" .!?")

    if has_pending_action and search in {"ja", "ok", "okay", "passt", "mach", "mach das", "speichern", "loeschen"}:
        return _intent("confirm_action", 0.95, "Offene HOMARA-Aktion bestaetigen")
    if has_pending_action and search in {"nein", "abbrechen", "stop", "doch nicht", "cancel"}:
        return _intent("cancel_action", 0.95, "Offene HOMARA-Aktion verwerfen")

    if _has_any(search, ("wo bin ich", "standort", "welchem ort", "welcher ort", "zu hause", "zuhause", "arbeitsplatz")):
        if _has_any(search, ("speicher", "speichere", "merk", "merke", "das ist", "hier ist", "ich bin")):
            return _intent("place_learn", 0.88, "Bekannten Ort aus aktuellem Smartphone-Standort lernen")
        return _intent("location_query", 0.88, "Physische Standortfrage")

    if _has_any(search, ("loesch", "loesche", "loeschen", "entfern", "streich", "delete")):
        if _has_any(search, ("todo", "aufgabe")):
            return _intent("todo_delete", 0.72, "ToDo loeschen")
        return _intent("calendar_delete", 0.82, "Kalendertermin loeschen oder klaeren")

    if _has_any(search, ("kalender", "termin", "freie slots", "freier slot", "freie luecke", "terminier", "blocke")):
        return _intent("calendar", 0.78, "Kalender lesen, anlegen oder freie Slots nutzen")
    if _has_any(search, ("todo", "to-do", "aufgabe", "aufgabenplanung", "projektplanung", "lernplan")):
        return _intent("todo_planning", 0.78, "Aufgaben oder Projektplan bearbeiten")
    if _has_any(search, ("recherchier", "recherchiere", "recherie", "recheriere", "rechere", "recherchei", "such im web", "quelle", "quellen", "wissen", "wissensdatenbank")):
        return _intent("research", 0.75, "Recherche oder Wissensaufbau")
    if _has_any(search, ("was ist", "was bedeutet", "was weisst", "was weißt", "wie funktioniert", "wer ist", "kennst du")):
        return _intent("knowledge", 0.70, "Sachwissen beantworten oder vorhandenes Wissen nutzen")
    if (
        ("funktioniert" in search and _has_any(search, ("nicht", "immer noch", "weiterhin")))
        or _has_any(search, ("hat sie nicht gemacht", "macht sie nicht", "geht nicht"))
    ):
        return _intent("work_debug", 0.78, "Technisches HOMARA-Arbeiten")
    if _has_any(search, ("debug", "fehler", "bug", "kaputt", "funktioniert nicht", "spinnt", "verschluckt", "fix", "code", "commit", "intelligent", "intelligenter", "schlau", "schlauer", "brain", "faden")):
        return _intent("work_debug", 0.74, "Technisches HOMARA-Arbeiten")
    if _has_any(search, ("wetter", "temperatur", "regen", "wind")):
        return _intent("weather", 0.78, "Wetterfrage")
    if _has_any(search, ("spiel", "wort", "assoziation")):
        return _intent("game", 0.70, "Spiel oder Wortassoziation")
    if _has_any(search, ("muede", "mued", "platt", "erschoepft", "fertig", "keine energie", "stress")):
        return _intent("support", 0.72, "Belastung oder Energie beachten")
    if "?" in str(prompt or ""):
        return _intent("question", 0.58, "Direkte Frage beantworten")
    return _intent("chat", 0.40, "Normaler Gespraechsanschluss")


def _intent(name: str, confidence: float, action_hint: str) -> dict:
    return {
        "name": name,
        "confidence": round(float(confidence), 3),
        "action_hint": action_hint,
    }


def format_intent(intent: dict | None) -> str:
    if not isinstance(intent, dict):
        return ""
    name = str(intent.get("name") or "chat")
    confidence = intent.get("confidence", 0.0)
    hint = str(intent.get("action_hint") or "").strip()
    return f"- Intent: {name} ({confidence}). {hint}".strip()
