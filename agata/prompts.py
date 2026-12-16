"""Prompt building primitives for Agata."""

from __future__ import annotations

import re
from dataclasses import dataclass

from .validation import strip_invisible_text


@dataclass(frozen=True)
class PromptSection:
    title: str
    body: str

    def render(self) -> str:
        body = re.sub(r"\s+\n", "\n", self.body or "").strip()
        if not body:
            return ""
        return f"{self.title}:\n{body}" if self.title else body


def compact_character(text: str, *, sensual_mode: bool = False, longform: bool = False) -> str:
    clean = re.sub(r"\s+\n", "\n", strip_invisible_text(text)).strip()
    if longform:
        limit = 12000
    elif sensual_mode:
        limit = 4500
    else:
        limit = 8000
    if len(clean) <= limit:
        return clean
    cut = clean[:limit].rsplit("\n", 1)[0].strip()
    return (
        cut
        + "\n\n[Profil gekuerzt fuer schnelle Antwort: Bleib Agata, halte Ton, Beziehung, Ehrlichkeit und aktuellen Kontext konsistent.]"
    )


def render_sections(*sections: PromptSection) -> str:
    return "\n\n".join(section.render() for section in sections if section.render())


def answer_format_rules() -> str:
    return (
        "Antwortformat fuer Homara-Chat: Wenn deine Antwort mehrere Sinnabschnitte hat, "
        "trenne sie mit einer Leerzeile. Jeder Sinnabschnitt wird als eigene Chatblase angezeigt."
        "\nKontextregel: Behalte die aktuelle Situation, Szene, Aufgabe und den letzten Handlungsstand bei. "
        "Starte nicht neu, wenn der Verlauf zeigt, dass ihr schon mitten in etwas seid. "
        "Die neue Nachricht hat Vorrang vor Gedaechtnis, Kalender, ToDos und alten Themen."
        "\nFragenregel: Stelle selten Gegenfragen. Antworte meistens mit Beobachtung, Haltung oder einem konkreten naechsten Impuls. "
        "Wenn du fragst, dann hoechstens eine kurze Frage und nur, wenn wirklich Information fehlt."
    )
