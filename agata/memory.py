"""Memory helpers for Agata.

Database access still lives in app.py for now. This module holds reusable
memory sanitation and key logic so the next extraction can stay small.
"""

from __future__ import annotations

import hashlib
import re

from .validation import normalize_german_search_text


def memory_key_for(category: str, value: str) -> str:
    clean_category = re.sub(r"[^a-z0-9_]+", "_", (category or "memory").lower()).strip("_") or "memory"
    digest = hashlib.sha1(re.sub(r"\s+", " ", value or "").strip().lower().encode("utf-8")).hexdigest()[:12]
    return f"{clean_category}_{digest}"


def normalize_memory_scope(scope: str) -> str:
    clean_scope = str(scope or "longterm").strip().lower()
    if clean_scope not in {"temporary", "longterm", "identity"}:
        return "longterm"
    return clean_scope


def normalize_memory_confidence(confidence) -> float:
    try:
        return max(0.1, min(float(confidence), 1.0))
    except (TypeError, ValueError):
        return 0.75


def memory_status(source: str, scope: str, confidence: float) -> str:
    if confidence >= 0.72 or scope == "identity" or source == "manual":
        return "active"
    return "pending"


def is_poor_memory_value(value: str) -> bool:
    clean = re.sub(r"\s+", " ", value or "").strip().lower()
    if len(clean) < 12:
        return True
    weak_patterns = (
        "user merkt: das.",
        "user merkt: dies.",
        "user merkt: es.",
        "user merkt: ok.",
        "user merkt: okay.",
    )
    return any(pattern in clean for pattern in weak_patterns)


def sanitize_diary_text(text: str, max_chars: int = 220) -> str:
    clean = re.sub(r"\s+", " ", text or "").strip()
    if not clean:
        return ""
    search = normalize_german_search_text(clean)
    explicit_markers = (
        "schwanz",
        "pussy",
        "muschi",
        "titten",
        "brueste",
        "brust",
        "orgasmus",
        "kommen",
        "sex",
        "voegeln",
        "ficken",
        "blasen",
        "zunge",
        "spritze",
    )
    if any(marker in search for marker in explicit_markers):
        return "intime Szene mit Agata, bei der Naehe, Begehren und Kontinuitaet wichtig waren"
    return clean[:max_chars].rstrip(" ,;:-")


def diary_entry_for_turn(prompt: str, reply: str = "", state: dict | None = None) -> str:
    text = re.sub(r"\s+", " ", prompt or "").strip()
    if not text:
        return ""
    search = normalize_german_search_text(text)
    state = state if isinstance(state, dict) else {}
    scene = state.get("scene") if isinstance(state.get("scene"), dict) else {}
    gate_open = bool(state.get("intimacy_gate", {}).get("opened")) if isinstance(state.get("intimacy_gate"), dict) else False
    sexual_active = gate_open or any(word in search for word in (
        "sex",
        "intim",
        "naehe",
        "verlangen",
        "orgasmus",
        "hoehepunkt",
        "bett",
        "dusche",
        "erdbeer",
        "sahne",
    ))
    if any(word in search for word in ("gedaechtnis", "memory", "tagebuch", "erinner")):
        return "Nutzer hat mit mir an meinem Gedaechtnis und meiner gemeinsamen Geschichte gearbeitet."
    if any(word in search for word in ("stimme", "voice", "xtts", "piper", "rvc")):
        return "Nutzer hat weiter an meiner Stimme und meinem Ausdruck gearbeitet."
    if any(word in search for word in ("homara", "dashboard", "leitstand", "code", "bug", "modular", "modul")):
        return "Nutzer hat mit mir HOMARA und meine innere Architektur weitergebaut."
    if any(word in search for word in ("guten morgen", "morgen agata", "wie geht es dir", "wie gehts dir")):
        return "Nutzer hat den Morgen mit mir begonnen und nach meinem Befinden gefragt."
    if any(word in search for word in ("feierabend", "hitze", "grad", "muede", "erschoepft", "kaputt")):
        return "Nutzer hat Belastung oder Erschoepfung geteilt; ich sollte mitfuehlend und praktisch reagieren."
    if sexual_active:
        parts = ["Nutzer und ich hatten einen intimen Kopfkino-Faden."]
        location = str(scene.get("location") or "").strip()
        position = str(scene.get("position") or "").strip()
        phase = str(scene.get("climax_phase") or "").strip()
        if location and location != "unklar":
            parts.append(f"Ort: {location}.")
        if position and position != "unklar":
            parts.append(f"Haltung/Stellung: {position}.")
        if phase and phase != "idle":
            parts.append(f"Spannungsbogen: {phase}.")
        parts.append("Wichtig war, dass Agata ihre eigene Seite schreibt und Nutzers Part offen laesst.")
        return " ".join(parts)
    if len(text) > 80:
        return f"Nutzer sprach mit mir ueber: {sanitize_diary_text(text)}."
    return ""
