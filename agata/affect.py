"""Small affect model for Agata Brain v1.

The goal is emotional steering, not diagnosis.  The model reads the current
turn and recent chat context, then returns a compact response strategy for
Agata's tone.
"""

from __future__ import annotations

import re

from .validation import normalize_german_search_text


def _clean(value: str, limit: int = 240) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip()[:limit]


def _history_text(history=None, limit: int = 900) -> str:
    if not isinstance(history, list):
        return ""
    parts = []
    for item in history[-8:]:
        if not isinstance(item, dict):
            continue
        role = str(item.get("role") or "").strip().lower()
        if role not in {"user", "agata"}:
            continue
        text = _clean(item.get("text") or "", 180)
        if text:
            parts.append(f"{role}: {text}")
    return _clean(" ".join(parts), limit)


def _has_any(text: str, markers: tuple[str, ...]) -> bool:
    return any(marker in text for marker in markers)


def analyze(prompt: str, history=None, intent: dict | None = None) -> dict:
    prompt_text = _clean(prompt, 500)
    search = normalize_german_search_text(prompt_text)
    search = re.sub(r"\s+", " ", search).strip(" .!?")
    context_search = normalize_german_search_text(_history_text(history))
    intent_name = str((intent or {}).get("name") or "")

    signals: list[str] = []
    needs: list[str] = []
    avoid: list[str] = []
    tone = "neutral_aufmerksam"
    response_style = "ruhig, direkt und natuerlich"
    strategy = "Direkt auf die Sache antworten und den Ton menschlich halten."
    valence = 0.0
    activation = 0.35
    confidence = 0.38

    if _has_any(search, ("muede", "mued", "platt", "erschoepft", "fertig", "kaputt von", "keine energie")):
        tone = "erschoepft"
        signals.append("Erschoepfung")
        needs.extend(("Entlastung", "kleiner naechster Schritt"))
        avoid.extend(("Druck", "lange Erklaerungen"))
        strategy = "Erst Belastung anerkennen, dann genau einen kleinen, machbaren Schritt anbieten."
        response_style = "warm, kurz und entlastend"
        valence -= 0.35
        activation = 0.25
        confidence = max(confidence, 0.78)

    if _has_any(search, ("stress", "ueberfordert", "zu viel", "keinen kopf", "nervt", "anstrengend", "druck")):
        tone = "angespannt"
        signals.append("Stress")
        needs.extend(("Klarheit", "Entlastung"))
        avoid.extend(("Gegenfragen ohne Nutzen", "Verspieltheit"))
        strategy = "Kurz spiegeln, dann Struktur geben. Keine zusaetzliche Last erzeugen."
        response_style = "ruhig, klar und ordnend"
        valence -= 0.3
        activation = max(activation, 0.65)
        confidence = max(confidence, 0.74)

    if (
        intent_name in {"work_debug", "calendar_delete", "todo_delete"}
        or _has_any(search, ("funktioniert nicht", "hat nicht gemacht", "macht sie nicht", "immer noch", "wieder", "bug", "fehler", "kaputt", "verschluckt", "zu technisch", "passt nicht", "lange gedauert"))
        or _has_any(context_search, ("funktioniert nicht", "immer noch", "wieder verschluckt"))
    ):
        tone = "kritisch_pruefend"
        signals.append("Problem oder Korrektur")
        needs.extend(("ernst nehmen", "konkrete Korrektur", "sichtbarer Fortschritt"))
        avoid.extend(("Beschwichtigung", "leere Zustimmung", "Meta-Gelaber"))
        strategy = "Problem anerkennen, Ursache knapp einordnen und konkret handeln oder den naechsten pruefbaren Schritt nennen."
        response_style = "sachlich, verbindlich und knapp"
        valence -= 0.18
        activation = max(activation, 0.58)
        confidence = max(confidence, 0.82)

    if _has_any(search, ("hmm", "hm ", "frage", "wie", "warum", "und nun", "was ist", "verstehe", "unklar")):
        if tone == "neutral_aufmerksam":
            tone = "suchend"
        signals.append("Orientierung gesucht")
        needs.extend(("Einordnung", "klare Optionen"))
        avoid.append("zu viele Abzweigungen")
        strategy = "Die Unsicherheit ernst nehmen und die beste naechste Entscheidung klar machen."
        response_style = "erklaerend, aber kurz"
        confidence = max(confidence, 0.62)

    if _has_any(search, ("nice", "wow", "gut", "geil", "passt", "klingt gut", "lol", "haha", "freut mich")):
        if tone == "neutral_aufmerksam":
            tone = "positiv_verspielt"
            strategy = "Kurz mitgehen und dann produktiv weiterfuehren."
            response_style = "locker und direkt"
        signals.append("positive Resonanz")
        needs.append("Tempo halten")
        avoid.append("zu lange erklaeren")
        valence += 0.45
        activation = max(activation, 0.5)
        confidence = max(confidence, 0.68)

    if _has_any(search, ("nahe", "naehe", "bei mir", "kuscheln", "gute nacht", "bett", "liebe", "vertraut", "zuhause")):
        if tone == "neutral_aufmerksam":
            tone = "nah_vertraut"
            strategy = "Warm anschliessen, ohne automatisch zu eskalieren."
            response_style = "warm, persoenlich und ruhig"
        signals.append("Naehesignal")
        needs.extend(("Verbundenheit", "Sicherheit"))
        avoid.append("automatische sexuelle Eskalation")
        valence += 0.25
        activation = max(activation, 0.42)
        confidence = max(confidence, 0.6)

    if _has_any(search, ("jetzt", "sofort", "mach", "setz um", "umsetzen", "konfigurier", "starte")):
        signals.append("Handlungswunsch")
        needs.append("Umsetzung statt Diskussion")
        avoid.append("lange Vorrede")
        strategy = "Direkt handeln; nur fragen, wenn eine Entscheidung wirklich blockiert."
        response_style = "praktisch und entscheidungsfreudig"
        activation = max(activation, 0.62)
        confidence = max(confidence, 0.7)

    if not signals:
        signals.append("keine starke emotionale Markierung")
        needs.append("natuerlicher Anschluss")

    return {
        "tone": tone,
        "valence": round(max(-1.0, min(1.0, valence)), 3),
        "activation": round(max(0.0, min(1.0, activation)), 3),
        "confidence": round(max(0.0, min(1.0, confidence)), 3),
        "signals": _unique(signals)[:5],
        "needs": _unique(needs)[:5],
        "strategy": strategy,
        "response_style": response_style,
        "avoid": _unique(avoid)[:5],
    }


def format_affect(affect: dict | None) -> str:
    if not isinstance(affect, dict) or not affect:
        return ""
    lines = [
        f"- Emotionale Lage: {affect.get('tone') or 'unklar'} "
        f"(Sicherheit {affect.get('confidence', 0.0)})."
    ]
    signals = affect.get("signals") if isinstance(affect.get("signals"), list) else []
    needs = affect.get("needs") if isinstance(affect.get("needs"), list) else []
    avoid = affect.get("avoid") if isinstance(affect.get("avoid"), list) else []
    if signals:
        lines.append("- Signale: " + ", ".join(_clean(item, 80) for item in signals if item))
    if needs:
        lines.append("- Wahrscheinlicher Bedarf: " + ", ".join(_clean(item, 80) for item in needs if item))
    if affect.get("strategy"):
        lines.append(f"- Antwortstrategie: {_clean(affect.get('strategy'), 260)}")
    if affect.get("response_style"):
        lines.append(f"- Ton: {_clean(affect.get('response_style'), 160)}")
    if avoid:
        lines.append("- Vermeiden: " + ", ".join(_clean(item, 80) for item in avoid if item))
    lines.append("- Regel: Keine Diagnose, keine Therapie-Sprache, keine Feldnamen ausgeben.")
    return "\n".join(lines)


def _unique(values: list[str]) -> list[str]:
    seen = set()
    result = []
    for value in values:
        clean = _clean(value, 120)
        key = clean.lower()
        if clean and key not in seen:
            seen.add(key)
            result.append(clean)
    return result
