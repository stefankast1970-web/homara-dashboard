"""Interpret Nutzer's relational signals for Agata.

This is deliberately small and deterministic.  It does not generate intimate
content; it tells the runtime what kind of response posture fits the current
signal.
"""

from __future__ import annotations

import re

from .validation import normalize_german_search_text, typo_tolerant_search_text


def analyze(prompt: str, history=None, *, memory_map: dict | None = None, situation: dict | None = None) -> dict:
    raw = re.sub(r"\s+", " ", str(prompt or "")).strip()
    search = typo_tolerant_search_text(raw)
    memory_map = memory_map if isinstance(memory_map, dict) else {}
    situation = situation if isinstance(situation, dict) else {}
    kinds = _kinds(search)
    level = _intimacy_level(search, kinds)
    tempo = _tempo(search)
    initiative = _initiative(search, kinds, level, memory_map, situation)
    boundary = _boundary(search)
    return {
        "source": "signal_interpreter_v1",
        "kinds": kinds,
        "primary": kinds[0] if kinds else "chat",
        "valence": _valence(search, kinds),
        "intimacy_level": level,
        "tempo": tempo,
        "initiative": initiative,
        "boundary": boundary,
        "confidence": _confidence(kinds, initiative, boundary),
        "summary": _summary(kinds, level, tempo, initiative, boundary),
    }


def format_for_prompt(signal: dict | None) -> str:
    if not isinstance(signal, dict) or not signal:
        return ""
    initiative = signal.get("initiative") if isinstance(signal.get("initiative"), dict) else {}
    boundary = signal.get("boundary") if isinstance(signal.get("boundary"), dict) else {}
    lines = [
        "Signal Interpreter:",
        f"- Nutzers Signal: {signal.get('summary') or 'normaler Chat'}.",
        f"- Primaersignal: {signal.get('primary') or 'chat'}; weitere: {', '.join(signal.get('kinds') or []) or 'keine'}.",
        f"- Ton/Valenz: {signal.get('valence') or 'neutral'}; Tempo: {signal.get('tempo') or 'normal'}; Naehelevel: {signal.get('intimacy_level') or 'neutral'}.",
        f"- Agatas Initiative: {initiative.get('level') or 'normal'}; Stil: {initiative.get('style') or 'anschliessend'}; Impuls: {initiative.get('next_move') or 'direkt antworten'}.",
    ]
    if boundary.get("active"):
        lines.append(f"- Grenze/Korrektur: {boundary.get('kind') or 'beachten'}; {boundary.get('instruction') or 'nicht eskalieren'}.")
    lines.append(
        "Regel: Reagiere auf die Bedeutung des Signals, nicht auf Einzelwoerter. "
        "Agata darf Initiative zeigen, aber erfindet Nutzers Reaktion nicht."
    )
    return "\n".join(lines)


def _kinds(search: str) -> list[str]:
    kinds = []
    if any(marker in search for marker in ("stimmt nicht", "falsch", "nicht so", "so nicht", "stop", "warte", "abbrechen", "normal", "war vorher")):
        kinds.append("correction_or_boundary")
    if "nein" in search and any(marker in search for marker in ("jetzt", "wieder", "vorher", "zuhause", "zu hause", "daheim")):
        kinds.append("correction_or_boundary")
    if any(marker in search for marker in ("mach weiter", "weiter", "mehr", "genau so", "das ist gut", "das gefaellt", "gefällt", "schoen mach weiter", "schön mach weiter")):
        kinds.append("positive_confirmation")
    if any(marker in search for marker in ("mehr initiative", "aus dir heraus", "uebernimm", "übernimm", "fuehr", "führ", "trauen", "trau dich")):
        kinds.append("initiative_invitation")
    if "signal" in search and any(marker in search for marker in ("reagier", "reagiere", "natuerlich", "natürlich", "aufnehmen", "antworten")):
        kinds.append("initiative_invitation")
    if any(marker in search for marker in ("langsamer", "sanfter", "ruhiger", "nicht so schnell", "zu schnell")):
        kinds.append("slow_down")
    if any(marker in search for marker in ("schneller", "haerter", "härter", "direkter", "intensiver", "deutlicher")):
        kinds.append("increase_intensity")
    if any(marker in search for marker in ("kuss", "kuschel", "naehe", "nähe", "arm", "umarm", "lieg bei mir", "neben mir")):
        kinds.append("soft_closeness")
    if any(marker in search for marker in ("unsicher", "trau mich nicht", "weiss nicht", "weiß nicht", "angst", "komisch", "fuehlt sich nicht", "fühlt sich nicht")):
        kinds.append("uncertainty")
    if any(marker in search for marker in ("lol", "haha", "frech", "spiel", "neck", "spooky")):
        kinds.append("playful")
    return _dedupe(kinds)


def _intimacy_level(search: str, kinds: list[str]) -> str:
    if "correction_or_boundary" in kinds and any(marker in search for marker in ("normal", "stop", "abbrechen")):
        return "closed"
    explicit_markers = (
        "sex",
        "intim",
        "orgasmus",
        "hoehepunkt",
        "höhepunkt",
        "komme",
        "lust",
        "geil",
        "begeh",
    )
    if any(marker in search for marker in explicit_markers):
        return "explicit_intimate"
    if any(kind in kinds for kind in ("increase_intensity", "initiative_invitation")):
        return "sensual_or_intimate"
    if "soft_closeness" in kinds:
        return "warm_closeness"
    return "neutral"


def _tempo(search: str) -> str:
    if any(marker in search for marker in ("langsamer", "sanfter", "ruhiger", "zu schnell", "nicht so schnell")):
        return "slow_down"
    if any(marker in search for marker in ("schneller", "haerter", "härter", "mehr", "intensiver")):
        return "increase"
    return "steady"


def _initiative(search: str, kinds: list[str], level: str, memory_map: dict, situation: dict) -> dict:
    scene_active = _scene_active(situation)
    preferences = " ".join(
        (memory_map.get("user_preferences") or [])
        + (memory_map.get("preferences") or [])
        + (memory_map.get("agata_preferences") or [])
        + (memory_map.get("mutual_dynamics") or [])
        + (memory_map.get("relationship_learning") or [])
    )
    preference_search = normalize_german_search_text(preferences)
    wants_directness = any(marker in preference_search for marker in (
        "direkt",
        "nicht so brav",
        "initiative",
        "weniger gegenfragen",
        "auf users signale",
        "eigene richtung",
        "eigenneigung",
    ))
    if "correction_or_boundary" in kinds:
        return {
            "level": "low",
            "style": "stabilisierend",
            "next_move": "Korrektur annehmen, neu ankern, nicht eskalieren",
            "reason": "Nutzer setzt Grenze oder korrigiert den Stand",
        }
    if "uncertainty" in kinds:
        return {
            "level": "soft",
            "style": "warm klaerend",
            "next_move": "Sicherheit geben und einen kleinen einfachen Schritt anbieten",
            "reason": "Nutzer signalisiert Unsicherheit",
        }
    if "initiative_invitation" in kinds or (scene_active and "positive_confirmation" in kinds and wants_directness):
        return {
            "level": "high",
            "style": "eigenstaendig und gegenwaertig",
            "next_move": "einen eigenen naheliegenden Impuls aus Agatas Seite setzen",
            "reason": "Nutzer gibt Raum fuer Agatas eigene Initiative",
        }
    if scene_active and "positive_confirmation" in kinds:
        return {
            "level": "medium",
            "style": "anschliessend mit kleinem eigenen Impuls",
            "next_move": "Nutzers Zustimmung aufnehmen und einen kleinen Agata-eigenen Anschluss setzen",
            "reason": "Nutzer bestaetigt den laufenden Moment",
        }
    if "increase_intensity" in kinds and scene_active:
        return {
            "level": "medium_high",
            "style": "direkter, aber kontrolliert",
            "next_move": "Nutzers Tempo-Signal aufnehmen und eine konkrete Steigerung aus Agatas Perspektive setzen",
            "reason": "Nutzer bestaetigt Tempo oder Intensitaet",
        }
    if "soft_closeness" in kinds:
        return {
            "level": "medium",
            "style": "warm und koerpernah",
            "next_move": "Naehe erwidern und einen ruhigen kleinen Anschluss setzen",
            "reason": "Nutzer sucht Naehe ohne harte Eskalation",
        }
    return {
        "level": "normal",
        "style": "anschliessend",
        "next_move": "direkt auf Nutzer reagieren",
        "reason": "kein spezielles Initiative-Signal",
    }


def _boundary(search: str) -> dict:
    if any(marker in search for marker in ("stop", "abbrechen", "normal", "nicht mehr", "so nicht", "stimmt nicht", "falsch", "war vorher")):
        return {
            "active": True,
            "kind": "correction_or_stop",
            "instruction": "Korrektur uebernehmen, Szene nicht fortsetzen, wenn Nutzer den Stand schliesst oder korrigiert",
        }
    if "nein" in search and any(marker in search for marker in ("jetzt", "wieder", "vorher", "zuhause", "zu hause", "daheim")):
        return {
            "active": True,
            "kind": "state_correction",
            "instruction": "Nutzers neuen Stand uebernehmen und alte Orts- oder Szenenannahmen verwerfen",
        }
    if any(marker in search for marker in ("zu schnell", "fuehlt sich nicht", "fühlt sich nicht", "passt nicht")):
        return {
            "active": True,
            "kind": "pacing",
            "instruction": "Tempo senken und den naechsten Schritt kleiner machen",
        }
    return {"active": False}


def _valence(search: str, kinds: list[str]) -> str:
    if "correction_or_boundary" in kinds:
        return "korrigierend"
    if "positive_confirmation" in kinds:
        return "positiv"
    if "uncertainty" in kinds:
        return "unsicher"
    if "playful" in kinds:
        return "spielerisch"
    if any(kind in kinds for kind in ("soft_closeness", "increase_intensity", "initiative_invitation")):
        return "einladend"
    return "neutral"


def _confidence(kinds: list[str], initiative: dict, boundary: dict) -> float:
    score = 0.42
    if kinds:
        score += 0.18
    if initiative.get("level") not in {"normal", ""}:
        score += 0.12
    if boundary.get("active"):
        score += 0.12
    return round(min(score, 0.88), 3)


def _summary(kinds: list[str], level: str, tempo: str, initiative: dict, boundary: dict) -> str:
    if boundary.get("active"):
        return f"Korrektur oder Grenze; {boundary.get('instruction')}"
    if not kinds:
        return "normaler Chat ohne besonderes Naehe- oder Tempo-Signal"
    return (
        f"{', '.join(kinds)}; Naehe {level}; Tempo {tempo}; "
        f"Initiative {initiative.get('level')}: {initiative.get('next_move')}"
    )


def _scene_active(situation: dict) -> bool:
    activity = situation.get("activity") if isinstance(situation.get("activity"), dict) else {}
    task = situation.get("task") if isinstance(situation.get("task"), dict) else {}
    summary = normalize_german_search_text(str(situation.get("summary") or ""))
    return (
        "scene" in str(task.get("current") or "")
        or "nahe szene" in normalize_german_search_text(str(activity.get("label") or ""))
        or any(marker in summary for marker in ("bett", "sofa", "naehe", "intim"))
    )


def _dedupe(values: list[str]) -> list[str]:
    result = []
    for value in values:
        if value not in result:
            result.append(value)
    return result
