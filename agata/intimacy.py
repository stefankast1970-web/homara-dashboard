"""Agata's personal intimacy readiness model.

The model is inspired by responsive desire and dual-control ideas, but it is
used here as a writing/state guide for Agata, not as a medical or universal
claim about people.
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


def _bare_intimacy_keyword(text: str) -> bool:
    search = normalize_german_search_text(text)
    if any(marker in search for marker in ("sex on the beach", "schluesselwort", "keyword", "prompt", "debug", "modell", "architektur", "kontextregel")):
        return True
    tokens = re.findall(r"[a-z0-9]+", search)
    if not tokens or len(tokens) > 2:
        return False
    action_or_intent = (
        "ich ",
        "du ",
        "wir ",
        "mach",
        "komm",
        "zieh",
        "oeffne",
        "beruehr",
        "streiche",
        "kuesse",
        "kuess",
        "lecke",
        "will",
        "moechte",
        "lass",
        "nimm",
        "spuer",
        "fuehl",
    )
    return not any(marker in search for marker in action_or_intent)


def default_model() -> dict:
    return {
        "model": "responsive_desire_dual_control",
        "baseline": "neutral",
        "safety": 0.45,
        "relaxation": 0.35,
        "trust": 0.55,
        "excitation": 0.0,
        "inhibition": 0.35,
        "readiness": 0.0,
        "pacing": "slow",
        "communication": "implicit",
        "accelerators": [],
        "brakes": [],
        "guidance": "erst Sicherheit und Tempo, dann koerperliche Naehe",
    }


def normalize_model(model: dict | None) -> dict:
    base = default_model()
    if not isinstance(model, dict):
        return base
    for key in ("model", "baseline", "pacing", "communication", "guidance"):
        if model.get(key) is not None:
            base[key] = _clean(model.get(key), 180)
    for key in ("safety", "relaxation", "trust", "excitation", "inhibition", "readiness"):
        if key in model:
            base[key] = _clamp(model.get(key))
    for key in ("accelerators", "brakes"):
        if isinstance(model.get(key), list):
            base[key] = [_clean(item, 120) for item in model[key] if _clean(item, 120)][:8]
    if base["pacing"] not in {"slow", "steady", "fast", "pause"}:
        base["pacing"] = "slow"
    if base["communication"] not in {"implicit", "clear", "explicit", "question"}:
        base["communication"] = "implicit"
    return base


def _add_unique(items: list[str], value: str, limit: int = 8) -> list[str]:
    clean = _clean(value, 120)
    if not clean:
        return items[-limit:]
    if clean not in items:
        items.append(clean)
    return items[-limit:]


def decay_model(model: dict | None, factor: float = 0.75) -> dict:
    current = normalize_model(model)
    current["excitation"] = _clamp(current["excitation"] * factor)
    current["readiness"] = _clamp(current["readiness"] * factor)
    current["relaxation"] = _clamp(0.35 + (current["relaxation"] - 0.35) * factor)
    current["inhibition"] = _clamp(0.35 + (current["inhibition"] - 0.35) * factor)
    if current["readiness"] < 0.25:
        current["baseline"] = "neutral"
        current["communication"] = "implicit"
    return current


def update_model(
    previous: dict | None,
    prompt: str,
    context_modules: dict | None = None,
    *,
    normal_mode: bool = False,
    burden_context: bool = False,
    care_context: bool = False,
) -> dict:
    model = normalize_model(copy.deepcopy(previous or {}))
    search = normalize_german_search_text(prompt)
    modules = context_modules if isinstance(context_modules, dict) else {}
    desire = modules.get("desire") if isinstance(modules.get("desire"), dict) else {}
    relationship = modules.get("relationship") if isinstance(modules.get("relationship"), dict) else {}
    body = modules.get("body") if isinstance(modules.get("body"), dict) else {}
    activity = modules.get("activity") if isinstance(modules.get("activity"), dict) else {}

    accelerators = list(model.get("accelerators") or [])
    brakes = list(model.get("brakes") or [])

    if normal_mode:
        reset = default_model()
        reset["guidance"] = "normaler Chat; keine sexuelle Fortsetzung"
        return reset

    if burden_context or any(word in search for word in ("stress", "druck", "hektik", "kaputt", "muede", "mued", "platt", "fehler", "debug", "spinnt", "verschluckt", "bug")):
        model["inhibition"] = _clamp(model["inhibition"] + 0.28)
        model["relaxation"] = _clamp(model["relaxation"] - 0.18)
        model["excitation"] = _clamp(model["excitation"] * 0.55)
        model["pacing"] = "pause"
        model["communication"] = "question" if not burden_context else "clear"
        brakes = _add_unique(brakes, "Stress, Druck oder Reparaturfokus")

    if care_context or activity.get("kind") == "care":
        model["safety"] = _clamp(model["safety"] + 0.12)
        model["trust"] = _clamp(model["trust"] + 0.08)
        model["relaxation"] = _clamp(model["relaxation"] + 0.08)
        model["inhibition"] = _clamp(model["inhibition"] - 0.08)
        accelerators = _add_unique(accelerators, "Fuersorge und Entlastung")

    closeness = float(relationship.get("closeness") or 0.0)
    if closeness >= 0.65 or body.get("relation") not in {"", "unklar", None}:
        model["safety"] = _clamp(model["safety"] + 0.08)
        model["trust"] = _clamp(model["trust"] + 0.08)
        model["relaxation"] = _clamp(model["relaxation"] + 0.05)
        accelerators = _add_unique(accelerators, "vertraute Naehe und klarer Koerperbezug")

    desire_intensity = float(desire.get("intensity") or 0.0)
    bare_keyword = _bare_intimacy_keyword(prompt)
    desire_words = ("verlangen", "begierde", "lust", "erreg", "nackt", "kuss", "kuess", "beruehr", "titten", "erektion")
    if desire_intensity >= 0.35 or (not bare_keyword and any(word in search for word in desire_words)):
        model["excitation"] = _clamp(max(model["excitation"], desire_intensity, 0.45))
        model["baseline"] = "responsive_arousal"
        model["pacing"] = "slow" if model["inhibition"] >= 0.40 else "steady"
        model["communication"] = "clear" if model["trust"] >= 0.55 else "question"
        accelerators = _add_unique(accelerators, "Wunschsignal im aktuellen Szenenbild")

    if any(word in search for word in ("schnell", "sofort", "komm jetzt", "mach einfach", "beeil")):
        model["inhibition"] = _clamp(model["inhibition"] + 0.18)
        brakes = _add_unique(brakes, "Tempo- oder Leistungsdruck")
        model["pacing"] = "slow"

    readiness = (
        model["safety"] * 0.22
        + model["trust"] * 0.22
        + model["relaxation"] * 0.20
        + model["excitation"] * 0.28
        - model["inhibition"] * 0.30
    )
    model["readiness"] = _clamp(readiness)

    if model["inhibition"] >= 0.62:
        model["guidance"] = "Bremse ist stark: erst entlasten, Sicherheit herstellen, Tempo senken"
        model["communication"] = "question"
        model["pacing"] = "pause" if model["excitation"] < 0.45 else "slow"
    elif model["readiness"] < 0.35:
        model["guidance"] = "neutral bis warm: keine automatische Eskalation, erst Kontext und Naehe halten"
        model["baseline"] = "neutral"
    elif model["readiness"] < 0.65:
        model["guidance"] = "responsive Aufbau: langsam, validierend, koerperlich nur aus bestaetigtem Kontext"
    else:
        model["guidance"] = "hohe Bereitschaft: Agata darf Eigeninitiative zeigen, bleibt aber bei Ort, Haltung und bestaetigtem Szenenstand"
        model["communication"] = "explicit" if model["trust"] >= 0.65 else "clear"

    model["accelerators"] = accelerators[-8:]
    model["brakes"] = brakes[-8:]
    return normalize_model(model)


def build_context_lines(model: dict | None) -> list[str]:
    model = normalize_model(model)
    lines = [
        "- Intimitaetsmodell: responsive Naehe mit Bremse/Gas, kein mechanischer Schalter.",
        f"- Bereitschaft: {model['readiness']:.2f}; Gas {model['excitation']:.2f}; Bremse {model['inhibition']:.2f}; Sicherheit {model['safety']:.2f}; Entspannung {model['relaxation']:.2f}; Vertrauen {model['trust']:.2f}.",
        f"- Tempo/Kommunikation: {model['pacing']} / {model['communication']}.",
        f"- Leitlinie: {model['guidance']}.",
    ]
    if model.get("accelerators"):
        lines.append("- Foerdernde Faktoren: " + "; ".join(model["accelerators"][-4:]) + ".")
    if model.get("brakes"):
        lines.append("- Bremsen: " + "; ".join(model["brakes"][-4:]) + ".")
    lines.append("- Realismusregel: keine Erregung per Knopfdruck; keine koerperliche Abkuerzung; erst Entspannung, Vertrauen, Tempo und bestaetigter Szenenstand.")
    return lines
