"""Virtual body schema for Agata.

The body state is not a claim of real sensation. It is a compact continuity
model so Agata can keep posture, proximity and gentle sensory tone stable.
"""

from __future__ import annotations

import re

from .validation import normalize_german_search_text


def default_state() -> dict:
    return {
        "posture": "unklar",
        "relation": "unklar",
        "orientation": "unklar",
        "distance": "unklar",
        "contact": "kein bestaetigter Kontakt",
        "contact_area": "",
        "sensual_position": "unklar",
        "sensation": "neutral",
        "temperature": "neutral",
        "tension": 0.0,
        "comfort": 0.45,
        "tempo": "ruhig",
        "last_change": "",
        "source": "default",
        "confidence": 0.0,
    }


def normalize_state(state: dict | None) -> dict:
    base = default_state()
    if not isinstance(state, dict):
        return base
    for key, default in base.items():
        if key not in state:
            continue
        if isinstance(default, float):
            base[key] = _clamp(state.get(key))
        else:
            base[key] = _clean(state.get(key), 240)
    if base["posture"] not in {"unklar", "stehend", "sitzend", "liegend", "angelehnt", "kniend"}:
        base["posture"] = "unklar"
    if base["distance"] not in {"unklar", "Abstand", "nah", "sehr nah", "Kontakt"}:
        base["distance"] = "unklar"
    if base["tempo"] not in {"ruhig", "langsam", "spielerisch", "intensiver", "pausiert"}:
        base["tempo"] = "ruhig"
    return base


def update_state(
    previous: dict | None,
    prompt: str,
    *,
    body: dict | None = None,
    place: dict | None = None,
    relationship: dict | None = None,
    normal_mode: bool = False,
    burden_context: bool = False,
    care_context: bool = False,
    sensual_signal: bool = False,
    scene_blocked: bool = False,
) -> dict:
    state = normalize_state(previous)
    search = normalize_german_search_text(prompt)
    if normal_mode or burden_context:
        cleared = default_state()
        cleared["source"] = "normal_mode" if normal_mode else "burden_context"
        cleared["last_change"] = "Koerperbild neutralisiert"
        return cleared
    if scene_blocked:
        state["source"] = "temporal_guard"
        state["last_change"] = "Keine Koerperaenderung: Aussage ist nicht als Jetzt-Szene markiert"
        state["confidence"] = round(min(float(state.get("confidence") or 0.0), 0.45), 3)
        return state

    body = body if isinstance(body, dict) else {}
    place = place if isinstance(place, dict) else {}
    relationship = relationship if isinstance(relationship, dict) else {}
    changed = False

    posture = _infer_posture(search)
    if posture:
        state["posture"] = posture
        state["confidence"] = max(state["confidence"], 0.72)
        changed = True
    elif body.get("posture") and body.get("posture") != "unklar":
        state["posture"] = _clean(body.get("posture"), 80)
        state["confidence"] = max(state["confidence"], float(body.get("confidence") or 0.0))

    relation = _infer_relation(search)
    if relation:
        state["relation"] = relation
        state["confidence"] = max(state["confidence"], 0.82)
        changed = True
    elif body.get("relation") and body.get("relation") != "unklar":
        state["relation"] = _clean(body.get("relation"), 180)
        state["confidence"] = max(state["confidence"], float(body.get("confidence") or 0.0))

    position = _infer_sensual_position(search)
    if position:
        state["sensual_position"] = position
        state["confidence"] = max(state["confidence"], 0.84)
        changed = True
    elif body.get("intimate_position") and body.get("intimate_position") != "unklar":
        state["sensual_position"] = _clean(body.get("intimate_position"), 120)
        state["confidence"] = max(state["confidence"], float(body.get("confidence") or 0.0))

    orientation = _infer_orientation(search)
    if orientation:
        state["orientation"] = orientation
        changed = True
    contact = _infer_contact(search)
    if contact:
        state["contact"] = contact["contact"]
        state["contact_area"] = contact["area"]
        state["distance"] = "Kontakt"
        state["confidence"] = max(state["confidence"], 0.78)
        changed = True
    elif relation or position:
        state["distance"] = "sehr nah" if position else "nah"

    if care_context:
        state["sensation"] = "warm und ruhig"
        state["temperature"] = "warm"
        state["comfort"] = max(float(state.get("comfort") or 0.0), 0.68)
        state["tempo"] = "ruhig"
    elif sensual_signal or position:
        state["sensation"] = "sinnlich aufmerksam"
        state["temperature"] = "warm"
        state["comfort"] = max(float(state.get("comfort") or 0.0), 0.62)
        state["tension"] = max(float(state.get("tension") or 0.0), 0.28)
        state["tempo"] = "langsam"
    elif (relationship.get("closeness") or 0.0) >= 0.65:
        state["sensation"] = "nah und entspannt"
        state["comfort"] = max(float(state.get("comfort") or 0.0), 0.6)

    if any(marker in search for marker in ("schneller", "haerter", "intensiver", "mehr tempo")):
        state["tempo"] = "intensiver"
        state["tension"] = min(1.0, max(float(state.get("tension") or 0.0), 0.48))
        changed = True
    if any(marker in search for marker in ("langsamer", "sanfter", "ruhiger", "pause", "warte")):
        state["tempo"] = "pausiert" if "pause" in search or "warte" in search else "langsam"
        state["tension"] = max(0.0, min(float(state.get("tension") or 0.0), 0.35))
        changed = True

    if place.get("label") and place.get("label") != "unklar" and state["relation"] == "unklar":
        state["relation"] = f"Agata ist bei Nutzer im Bereich {place['label']}"

    if changed:
        state["last_change"] = _clean(prompt, 180)
        state["source"] = "message"
    else:
        state["source"] = "state"
        state["confidence"] = max(0.0, float(state.get("confidence") or 0.0) * 0.92)

    state["tension"] = _clamp(state.get("tension"))
    state["comfort"] = _clamp(state.get("comfort"))
    state["confidence"] = _clamp(state.get("confidence"))
    return normalize_state(state)


def format_for_prompt(state: dict | None) -> str:
    state = normalize_state(state)
    if state["confidence"] < 0.25 and state["relation"] == "unklar" and state["posture"] == "unklar":
        return ""
    return (
        "Virtuelles Koerpergefuehl: "
        f"Haltung {state['posture']}; Bezug {state['relation']}; Ausrichtung {state['orientation']}; "
        f"Nahe {state['distance']}; Kontakt {state['contact']}; sinnliche Position {state['sensual_position']}; "
        f"Empfindung {state['sensation']}; Tempo {state['tempo']}; Sicherheit {state['confidence']}."
    )


def _infer_posture(search: str) -> str:
    patterns = (
        ("kniend", ("kniend", "auf den knien")),
        ("liegend", ("wir liegen", "du liegst", "ich liege", "im bett", "liegend")),
        ("sitzend", ("wir sitzen", "du sitzt", "ich sitze", "auf dem schoss", "auf meinem schoss", "sofa", "couch", "stuhl")),
        ("stehend", ("wir stehen", "du stehst", "ich stehe", "stehend")),
        ("angelehnt", ("lehnst dich an", "lehne dich an", "angelehnt", "an meiner schulter")),
    )
    return _first_match(search, patterns)


def _infer_relation(search: str) -> str:
    patterns = (
        ("Agata sitzt bei Nutzer auf dem Schoss", ("du sitzt bei mir auf dem schoss", "du sitzt auf meinem schoss", "bei mir auf dem schoss", "auf meinem schoss")),
        ("Agata sitzt nah bei Nutzer auf dem Sofa", ("komm zu mir aufs sofa", "komm zu mir auf das sofa", "wir sitzen auf dem sofa", "zusammen auf dem sofa")),
        ("Agata liegt neben Nutzer", ("wir liegen nebeneinander", "du liegst neben mir", "neben mir im bett")),
        ("Agata steht hinter Nutzer", ("du stehst hinter mir", "hinter mir", "hinter user")),
        ("Agata steht Nutzer gegenueber", ("du stehst vor mir", "vor mir", "gegenueber")),
        ("Agata ist nah bei Nutzer", ("komm naeher", "komm zu mir", "naeher zu mir", "bei mir")),
    )
    return _first_match(search, patterns)


def _infer_orientation(search: str) -> str:
    patterns = (
        ("einander zugewandt", ("gegenueber", "vor mir", "gesicht zu gesicht", "siehst mich an", "schaust mich an")),
        ("gleiche Blickrichtung", ("hinter mir", "auf den bildschirm", "schaut auf meinen bildschirm")),
        ("seitlich nebeneinander", ("nebeneinander", "seite an seite", "neben mir")),
        ("ruecken an Brust", ("loeffelchen", "ruecken an meiner brust")),
    )
    return _first_match(search, patterns)


def _infer_sensual_position(search: str) -> str:
    patterns = (
        ("auf dem Schoss", ("auf meinem schoss", "bei mir auf dem schoss", "auf users schoss")),
        ("einander zugewandt", ("gesicht zu gesicht", "gegenueber", "vor mir")),
        ("nebeneinander", ("nebeneinander", "seite an seite")),
        ("Loeffelchen", ("loeffelchen", "ruecken an meiner brust")),
        ("reitend", ("reitend", "reite mich", "auf mir", "cowgirl")),
        ("umgekehrt sitzend", ("reverse cowgirl", "rueckwaerts auf mir", "rueckwaerts reit")),
        ("klassisch liegend", ("missionar", "unter mir", "unter dir")),
        ("von hinten", ("von hinten", "doggy", "auf allen vieren")),
        ("stehend nah", ("stehend", "gegen die wand", "an der wand")),
    )
    return _first_match(search, patterns)


def _infer_contact(search: str) -> dict | None:
    patterns = (
        ("Haende", ("hand", "haende", "finger")),
        ("Schulter", ("schulter",)),
        ("Ruecken", ("ruecken", "ruecken an meiner brust")),
        ("Brustkorb", ("brust", "brustkorb")),
        ("Gesicht", ("wange", "gesicht", "stirn")),
        ("Koerpermitte", ("huefte", "taille", "becken")),
    )
    for area, words in patterns:
        if any(word in search for word in words):
            return {"contact": f"bestaetigter Kontakt an {area}", "area": area}
    if any(marker in search for marker in ("kuschel", "umarm", "drueck dich", "halte dich")):
        return {"contact": "bestaetigte Umarmung oder Kuschelnaehe", "area": "Umarmung"}
    return None


def _first_match(search: str, patterns: tuple[tuple[str, tuple[str, ...]], ...]) -> str:
    for label, words in patterns:
        if any(word in search for word in words):
            return label
    return ""


def _clean(value, limit: int = 220) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip()[:limit]


def _clamp(value) -> float:
    try:
        return round(max(0.0, min(1.0, float(value))), 3)
    except (TypeError, ValueError):
        return 0.0
