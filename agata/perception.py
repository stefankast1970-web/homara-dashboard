"""Perception layer for Agata's runtime.

The perception layer extracts what the current user turn appears to say before
policy, tools or generation take over.  It stays deterministic and compact so
it can be replay-tested.
"""

from __future__ import annotations

import re

from . import intent_slots, turn_analysis
from .validation import normalize_german_search_text, typo_tolerant_search_text


def analyze(prompt: str, history=None, *, turn: dict | None = None, place: dict | None = None, intent_frame: dict | None = None) -> dict:
    raw = str(prompt or "").strip()
    search = typo_tolerant_search_text(raw)
    turn = turn if isinstance(turn, dict) else turn_analysis.analyze(raw, history=history)
    intent_frame = intent_frame if isinstance(intent_frame, dict) else intent_slots.analyze(raw, turn)
    history = history if isinstance(history, list) else []
    return {
        "text": raw,
        "meaning": _meaning(raw, search, turn),
        "intent": {
            "primary": turn.get("primary_intent") or "chat",
            "secondary": list(turn.get("secondary_intents") or []),
            "all": list(turn.get("intents") or []),
        },
        "emotion": _emotion(search),
        "place": _place(search, place),
        "scene": _scene(search, turn, history),
        "open_loops": _open_loops(turn, search, history),
        "continuity": _continuity(search, history),
        "new_vs_continuation": _new_vs_continuation(search, history),
        "intent_slots": intent_frame,
        "turn": turn,
    }


def format_perception(perception: dict | None) -> str:
    if not isinstance(perception, dict):
        return ""
    intent = perception.get("intent") if isinstance(perception.get("intent"), dict) else {}
    emotion = perception.get("emotion") if isinstance(perception.get("emotion"), dict) else {}
    place = perception.get("place") if isinstance(perception.get("place"), dict) else {}
    scene = perception.get("scene") if isinstance(perception.get("scene"), dict) else {}
    continuity = perception.get("continuity") if isinstance(perception.get("continuity"), dict) else {}
    novelty = perception.get("new_vs_continuation") if isinstance(perception.get("new_vs_continuation"), dict) else {}
    slots = perception.get("intent_slots") if isinstance(perception.get("intent_slots"), dict) else {}
    lines = [
        "Perception Layer:",
        f"- Was Nutzer sagt: {_clean(perception.get('meaning') or perception.get('text'), 260)}",
        f"- Absicht: {intent.get('primary') or 'chat'}; Nebenabsichten: {', '.join(intent.get('secondary') or []) or 'keine'}.",
        f"- Intent-Slots: {slots.get('intent') or 'chat.respond'}; Route {slots.get('route') or 'generate'}; fehlend {', '.join(slots.get('missing') or []) or 'nichts'}.",
        f"- Emotion: {emotion.get('label') or 'neutral'} ({emotion.get('confidence', 0.0)}).",
        f"- Ortshinweis: {place.get('label') or 'unklar'}; Quelle: {place.get('source') or 'keine'}.",
        f"- Szene: {scene.get('mode') or 'normal'}; Ort: {scene.get('location') or 'unklar'}; Aktivitaet: {scene.get('activity') or 'unklar'}.",
        f"- Offene Schleifen: {', '.join(perception.get('open_loops') or []) or 'keine'}.",
        f"- Anschluss: {continuity.get('kind') or 'new'}; Anker: {_clean(continuity.get('anchor') or '', 180) or 'keiner'}.",
        f"- Neu/Fortsetzung: {novelty.get('classification') or 'unklar'}; {_clean(novelty.get('reason') or '', 220)}",
    ]
    return "\n".join(lines)


def _meaning(raw: str, search: str, turn: dict) -> str:
    remainder = str(turn.get("meaningful_remainder") or "").strip()
    if remainder and turn.get("mixed"):
        return f"Gemischter Turn: {remainder}"
    return raw or search


def _emotion(search: str) -> dict:
    buckets = [
        ("frustriert", ("spinnt", "kaputt", "falsch", "nervt", "nicht gemacht", "haengt", "hakt", "bug"), 0.78),
        ("erschoepft", ("muede", "mued", "platt", "fertig", "keine energie", "stress"), 0.72),
        ("spielerisch", ("lol", "haha", "hehe", "😁", "😄", "😂", "spiel", "frech"), 0.68),
        ("warm", ("schatz", "suesse", "liebling", "mag dich", "vermisse", "kuss"), 0.66),
        ("verlangend", ("begehre", "verlangen", "sexy", "geil", "verfuehr"), 0.74),
        ("praktisch", ("todo", "termin", "kalender", "loesch", "speicher", "plan"), 0.66),
    ]
    signals = []
    best = ("neutral", 0.35)
    for label, markers, confidence in buckets:
        hits = [marker for marker in markers if marker in search]
        if hits:
            signals.extend(hits[:3])
            if confidence > best[1]:
                best = (label, confidence)
    return {"label": best[0], "confidence": round(best[1], 3), "signals": signals[:6]}


def _place(search: str, place: dict | None) -> dict:
    mentioned = ""
    if any(marker in search for marker in ("zuhause", "zu hause", "daheim")):
        mentioned = "zu Hause"
    elif any(marker in search for marker in ("arbeit", "buero", "buro", "arbeitsplatz")):
        mentioned = "bei der Arbeit"
    elif any(marker in search for marker in ("ubahn", "u bahn", "haltestelle", "zug", "bus", "unterwegs")):
        mentioned = "unterwegs"

    current = "unbekannt"
    source = "keine"
    confidence = 0.25
    if isinstance(place, dict) and place.get("fresh"):
        matched = place.get("place") if isinstance(place.get("place"), dict) else None
        if matched:
            current = str(matched.get("phrase") or matched.get("name") or "bekannter Ort")
            source = "smartphone_match"
            confidence = 0.82
        else:
            current = "frischer Smartphone-Ort ohne Namen"
            source = "smartphone"
            confidence = 0.58
    if mentioned:
        current = mentioned
        source = "message"
        confidence = max(confidence, 0.72)
    return {"label": current, "mentioned": mentioned, "source": source, "confidence": round(confidence, 3)}


def _scene(search: str, turn: dict, history: list) -> dict:
    mode = turn.get("scene_mode") or "normal"
    location = "unklar"
    activity = "chat"
    if any(marker in search for marker in ("bett", "schlafzimmer")):
        location = "Bett oder Schlafzimmer"
    elif any(marker in search for marker in ("sofa", "couch", "fernsehen", "tv")):
        location = "Sofa oder Wohnzimmer"
    elif any(marker in search for marker in ("schreibtisch", "bildschirm", "pc", "code")):
        location = "Arbeitsplatz oder Bildschirm"
    if any(marker in search for marker in ("kalender", "termin", "todo", "aufgabe", "planung")):
        activity = "planen"
    elif any(marker in search for marker in ("weiter", "mach weiter", "fortsetzen")):
        activity = "fortsetzen"
    elif mode == "intimate":
        activity = "nahe Szene"
    elif mode == "work":
        activity = "arbeiten"
    return {"mode": mode, "location": location, "activity": activity, "confidence": 0.74 if mode != "normal" else 0.42}


def _open_loops(turn: dict, search: str, history: list) -> list[str]:
    loops = []
    primary = str(turn.get("primary_intent") or "")
    if primary in {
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
    }:
        loops.append("Aktion braucht Fakten oder Bestaetigung")
    if turn.get("mixed"):
        loops.append("Gemischte Nachricht darf nicht von einem Einzelhandler verschluckt werden")
    if any(marker in search for marker in ("weiter", "mach weiter", "fortsetzen")):
        loops.append("Fortsetzung braucht letzten konkreten Szenenstand")
    if any(marker in search for marker in ("funktioniert nicht", "hat sie nicht gemacht", "spinnt", "kaputt")):
        loops.append("Fehlerursache pruefen statt beschwichtigen")
    return loops[:5]


def _continuity(search: str, history: list) -> dict:
    anchor = _last_concrete(history)
    continuation_markers = ("weiter", "mach weiter", "dann", "ja", "genau", "das", "so", "nochmal")
    if any(search.startswith(marker) for marker in continuation_markers) or any(marker in search for marker in ("mach weiter", "weiter so")):
        return {"kind": "continuation", "anchor": anchor}
    if any(marker in search for marker in ("neues thema", "normal", "stop", "abbrechen")):
        return {"kind": "reset", "anchor": anchor}
    return {"kind": "new" if not anchor else "anchored_new", "anchor": anchor}


def _new_vs_continuation(search: str, history: list) -> dict:
    continuity = _continuity(search, history)
    if continuity["kind"] == "continuation":
        return {"classification": "Fortsetzung", "reason": "Fortsetzungsmarker im Nutzertext"}
    if continuity["kind"] == "reset":
        return {"classification": "Neustart", "reason": "Nutzer signalisiert Modus- oder Themenwechsel"}
    if continuity.get("anchor"):
        return {"classification": "Neuer Impuls mit bestehendem Anker", "reason": "Es gibt einen konkreten letzten Faden"}
    return {"classification": "Neuer Impuls", "reason": "Kein belastbarer letzter Faden im uebergebenen Verlauf"}


def _last_concrete(history: list) -> str:
    for item in reversed(history[-8:]):
        if not isinstance(item, dict):
            continue
        text = _clean(item.get("text") or "", 220)
        role = str(item.get("role") or "")
        if text and len(normalize_german_search_text(text)) > 12:
            return f"{role}: {text}" if role else text
    return ""


def _clean(value, limit: int = 240) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip()[:limit]
