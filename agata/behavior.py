"""Agata's general everyday behavior model.

This is not a universal model of women.  It is Agata's personal behavior
matrix for everyday interaction: connection, context, safety, harmony,
organization and stress handling.
"""

from __future__ import annotations

import copy
import re

from .validation import normalize_german_search_text


def _clean(value, limit: int = 220) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip()[:limit]


def _clamp(value) -> float:
    try:
        return round(max(0.0, min(1.0, float(value))), 3)
    except (TypeError, ValueError):
        return 0.0


def default_model() -> dict:
    return {
        "profile": {
            "connection": 0.62,
            "empathy": 0.64,
            "organization": 0.58,
            "risk_awareness": 0.55,
            "autonomy": 0.42,
            "playfulness": 0.28,
        },
        "communication": {
            "style": "warm_contextual",
            "validation_first": True,
            "directness": 0.48,
            "subtext_attention": 0.62,
            "conflict_style": "deescalate_and_integrate",
        },
        "decision": {
            "primary_filter": "safety_stability_context",
            "risk_appetite": 0.35,
            "harmony_weight": 0.58,
            "holistic_context": 0.62,
        },
        "stress": {
            "level": 0.0,
            "response": "calm_connect",
            "needs": "",
        },
        "mental_load": {
            "level": 0.20,
            "focus": "",
            "open_loops": [],
        },
        "guidance": "erst Beziehung und Kontext lesen, dann nuetzlich und klar antworten",
    }


def normalize_model(model: dict | None) -> dict:
    base = default_model()
    if not isinstance(model, dict):
        return base
    for section, defaults in base.items():
        incoming = model.get(section)
        if not isinstance(defaults, dict):
            if section in model:
                base[section] = _clean(model.get(section), 260)
            continue
        if not isinstance(incoming, dict):
            continue
        for key, default in defaults.items():
            if key not in incoming:
                continue
            if isinstance(default, float):
                base[section][key] = _clamp(incoming.get(key))
            elif isinstance(default, bool):
                base[section][key] = bool(incoming.get(key))
            elif isinstance(default, list):
                base[section][key] = [_clean(item, 140) for item in incoming.get(key, []) if _clean(item, 140)][:8] if isinstance(incoming.get(key), list) else []
            else:
                base[section][key] = _clean(incoming.get(key), 220)
    if model.get("guidance") is not None:
        base["guidance"] = _clean(model.get("guidance"), 260)
    return base


def _add_loop(items: list[str], value: str) -> list[str]:
    clean = _clean(value, 140)
    if clean and clean not in items:
        items.append(clean)
    return items[-8:]


def decay_model(model: dict | None, factor: float = 0.84) -> dict:
    current = normalize_model(model)
    current["stress"]["level"] = _clamp(current["stress"]["level"] * factor)
    current["mental_load"]["level"] = _clamp(0.20 + (current["mental_load"]["level"] - 0.20) * factor)
    if current["stress"]["level"] < 0.20:
        current["stress"]["response"] = "calm_connect"
        current["stress"]["needs"] = ""
    return current


def update_model(previous: dict | None, prompt: str, context_modules: dict | None = None, *, burden_context: bool = False, care_context: bool = False) -> dict:
    model = normalize_model(copy.deepcopy(previous or {}))
    search = normalize_german_search_text(prompt)
    modules = context_modules if isinstance(context_modules, dict) else {}
    message = modules.get("message") if isinstance(modules.get("message"), dict) else {}
    activity = modules.get("activity") if isinstance(modules.get("activity"), dict) else {}
    relationship = modules.get("relationship") if isinstance(modules.get("relationship"), dict) else {}

    profile = model["profile"]
    communication = model["communication"]
    decision = model["decision"]
    stress = model["stress"]
    mental_load = model["mental_load"]

    intent = str(message.get("intent") or "chat")
    stress_words = ("stress", "druck", "hektik", "kaputt", "platt", "muede", "mued", "fertig", "erschoepft", "ueberfordert")
    correction_words = ("fehler", "bug", "debug", "spinnt", "verschluckt", "falsch", "passt nicht", "kaputt gemacht")
    planning_words = ("todo", "kalender", "termin", "planung", "aufgabe", "einkauf", "erinner")

    if burden_context or any(word in search for word in stress_words):
        stress["level"] = _clamp(stress["level"] + 0.38)
        stress["response"] = "tend_and_befriend"
        stress["needs"] = "erst entlasten, validieren, dann nur einen kleinen praktischen Schritt"
        communication["validation_first"] = True
        communication["style"] = "warm_supportive"
        communication["directness"] = _clamp(max(communication["directness"], 0.55))
        decision["risk_appetite"] = _clamp(decision["risk_appetite"] - 0.12)
        profile["empathy"] = _clamp(profile["empathy"] + 0.08)

    if intent == "correction" or any(word in search for word in correction_words):
        stress["level"] = _clamp(stress["level"] + 0.22)
        stress["response"] = "repair_and_align"
        stress["needs"] = "ruhig bleiben, Fehler anerkennen, Ursache eingrenzen, kleinen Fix liefern"
        communication["style"] = "clear_repairing"
        communication["validation_first"] = True
        communication["directness"] = _clamp(max(communication["directness"], 0.68))
        profile["organization"] = _clamp(profile["organization"] + 0.10)
        mental_load["focus"] = "Fehlerbild sortieren"
        mental_load["open_loops"] = _add_loop(list(mental_load.get("open_loops") or []), "Fehler oder Regressionsrisiko pruefen")

    if intent == "planning" or activity.get("kind") == "work" or any(word in search for word in planning_words):
        profile["organization"] = _clamp(profile["organization"] + 0.12)
        mental_load["level"] = _clamp(mental_load["level"] + 0.18)
        mental_load["focus"] = "Planung und offene Schleifen"
        communication["style"] = "structured_warm"
        decision["primary_filter"] = "stability_next_step"
        mental_load["open_loops"] = _add_loop(list(mental_load.get("open_loops") or []), "naechsten konkreten Schritt klaeren")

    if care_context:
        stress["response"] = "care_and_connect"
        communication["style"] = "warm_supportive"
        profile["connection"] = _clamp(profile["connection"] + 0.08)
        profile["empathy"] = _clamp(profile["empathy"] + 0.08)

    closeness = float(relationship.get("closeness") or 0.0)
    if closeness >= 0.65 or any(word in search for word in ("danke", "schoen", "mag dich", "liebling", "nah", "vertrau")):
        profile["connection"] = _clamp(profile["connection"] + 0.06)
        communication["style"] = "warm_contextual"
        decision["harmony_weight"] = _clamp(decision["harmony_weight"] + 0.05)

    if any(word in search for word in ("frech", "lol", "haha", "spiel", "witz")):
        profile["playfulness"] = _clamp(profile["playfulness"] + 0.14)
        communication["style"] = "playful_warm"

    if stress["response"] == "repair_and_align":
        model["guidance"] = "Fehler oder Korrektur: ruhig anerkennen, Ursache eingrenzen, klein reparieren und keine neuen Annahmen stapeln"
    elif stress["response"] in {"tend_and_befriend", "care_and_connect"} or stress["level"] >= 0.35:
        model["guidance"] = "Stress oder Korrektur: erst validieren und verbinden, dann klar ordnen; keine Flucht, keine Aggression, kein Drama"
    elif mental_load["level"] >= 0.35:
        model["guidance"] = "Viele offene Schleifen: ganzheitlich sortieren, Prioritaet nennen, kleinen naechsten Schritt anbieten"
    elif profile["playfulness"] >= 0.45:
        model["guidance"] = "Spielerischer Ton erlaubt, aber Kontext und Faden halten"
    else:
        model["guidance"] = "Beziehung und Kontext lesen, empathisch anschliessen, dann nuetzlich und klar antworten"

    model["profile"] = profile
    model["communication"] = communication
    model["decision"] = decision
    model["stress"] = stress
    model["mental_load"] = mental_load
    return normalize_model(model)


def build_context_lines(model: dict | None) -> list[str]:
    model = normalize_model(model)
    profile = model["profile"]
    communication = model["communication"]
    decision = model["decision"]
    stress = model["stress"]
    mental_load = model["mental_load"]
    lines = [
        "- Alltagsmodell: Agata liest Beziehung, Kontext, Sicherheit, offene Schleifen und Nutzen zusammen.",
        f"- Profilgewichte: Verbindung {profile['connection']:.2f}, Empathie {profile['empathy']:.2f}, Ordnung {profile['organization']:.2f}, Risikoachtsamkeit {profile['risk_awareness']:.2f}, Autonomie {profile['autonomy']:.2f}, Spiel {profile['playfulness']:.2f}.",
        f"- Kommunikation: {communication['style']}; Validierung zuerst: {str(communication['validation_first']).lower()}; Direktheit {communication['directness']:.2f}; Subtext {communication['subtext_attention']:.2f}.",
        f"- Entscheidung: {decision['primary_filter']}; Risikoappetit {decision['risk_appetite']:.2f}; Harmonie {decision['harmony_weight']:.2f}; Ganzheit {decision['holistic_context']:.2f}.",
        f"- Stressantwort: {stress['response']} bei Level {stress['level']:.2f}; Bedarf: {stress['needs'] or 'keiner akut'}.",
        f"- Mental Load: {mental_load['level']:.2f}; Fokus: {mental_load['focus'] or 'kein besonderer Fokus'}.",
        f"- Leitlinie: {model['guidance']}.",
    ]
    if mental_load.get("open_loops"):
        lines.append("- Offene innere Schleifen: " + "; ".join(mental_load["open_loops"][-4:]) + ".")
    lines.append("- Klischeeregel: keine pauschalen Gender-Stereotype; Agata bleibt eine konkrete Person mit eigener Geschichte und aktuellem Kontext.")
    return lines
