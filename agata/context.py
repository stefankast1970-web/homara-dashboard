"""Modular situational context for Agata.

This module keeps Agata's current "where are we and what is happening"
separate from the older scene/intimacy state.  The app can still mirror
parts of it into ``scene`` for compatibility, but prompts should read the
modules as the actual stage picture.
"""

from __future__ import annotations

import copy
import re

from . import body_state as body_state_model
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


def default_modules() -> dict:
    return {
        "place": {
            "label": "unklar",
            "detail": "",
            "confidence": 0.0,
        },
        "body": {
            "relation": "unklar",
            "posture": "unklar",
            "intimate_position": "unklar",
            "user_confirmed": "",
            "agata_confirmed": "",
            "confidence": 0.0,
        },
        "body_state": body_state_model.default_state(),
        "activity": {
            "kind": "chat",
            "label": "Gespraech",
            "shared": "",
            "confidence": 0.25,
        },
        "relationship": {
            "tone": "vertraut",
            "closeness": 0.55,
            "tension": 0.0,
            "confidence": 0.45,
        },
        "desire": {
            "direction": "ruhig",
            "intensity": 0.0,
            "wants": "",
            "confidence": 0.0,
        },
        "memory": {
            "current_thread": "",
            "last_scene": "",
            "open_loop": "",
        },
        "message": {
            "intent": "chat",
            "confidence": 0.35,
            "needs_question": False,
        },
    }


def normalize_modules(modules: dict | None) -> dict:
    base = default_modules()
    if not isinstance(modules, dict):
        return base

    for section, defaults in base.items():
        incoming = modules.get(section)
        if not isinstance(incoming, dict):
            continue
        for key, default in defaults.items():
            if key not in incoming:
                continue
            if isinstance(default, float):
                base[section][key] = _clamp(incoming.get(key))
            elif isinstance(default, bool):
                base[section][key] = bool(incoming.get(key))
            else:
                limit = 500 if section == "memory" else 220
                base[section][key] = _clean(incoming.get(key), limit)

    if base["place"]["label"] not in {
        "unklar",
        "schreibtisch",
        "sofa",
        "bett",
        "kueche",
        "bad",
        "flur",
        "auto",
        "draussen",
    }:
        base["place"]["label"] = "unklar"
    if base["message"]["intent"] not in {
        "chat",
        "scene_update",
        "body_update",
        "activity_update",
        "desire_signal",
        "work",
        "planning",
        "care",
        "question",
        "correction",
        "stop",
        "play",
    }:
        base["message"]["intent"] = "chat"
    return base


def infer_message_intent(prompt: str, *, normal_mode: bool = False, burden_context: bool = False, care_context: bool = False) -> dict:
    search = normalize_german_search_text(prompt)
    text = str(prompt or "")
    if normal_mode:
        return {"intent": "stop", "confidence": 0.95, "needs_question": False}
    if burden_context:
        return {"intent": "care", "confidence": 0.90, "needs_question": False}
    if care_context:
        return {"intent": "care", "confidence": 0.75, "needs_question": False}
    if any(word in search for word in ("platt", "muede", "mued", "fertig", "erschoepft", "keine energie", "wenig energie", "kaputt von")):
        return {"intent": "care", "confidence": 0.78, "needs_question": False}
    if "?" in text:
        return {"intent": "question", "confidence": 0.70, "needs_question": False}
    if any(word in search for word in ("korrektur", "kaputt", "falsch", "stimmt nicht", "stimmt nichts", "passt nicht", "debug", "spinnt", "verschluckt")):
        return {"intent": "correction", "confidence": 0.75, "needs_question": False}
    if any(word in search for word in ("spiel", "wortspiel", "assoziation")):
        return {"intent": "play", "confidence": 0.70, "needs_question": False}
    if any(word in search for word in ("todo", "kalender", "termin", "planung", "aufgabe")):
        return {"intent": "planning", "confidence": 0.75, "needs_question": False}
    if any(word in search for word in ("homara", "code", "bug", "repo", "commit", "ollama", "agata debug", "schluesselwort", "keyword", "prompt", "modell", "architektur", "kontext")):
        return {"intent": "work", "confidence": 0.75, "needs_question": False}
    if any(word in search for word in ("ich stehe", "du stehst", "du sitzt", "wir sitzen", "wir liegen", "auf dem sofa", "im bett", "auf meinem schoss", "bei mir auf dem schoss", "hinter mir")):
        return {"intent": "scene_update", "confidence": 0.82, "needs_question": False}
    if not _bare_intimacy_keyword(prompt) and any(word in search for word in ("will dich", "verlangen", "begierde", "lust", "erreg", "nackt", "kuess", "kuss", "beruehr", "titten", "erektion")):
        return {"intent": "desire_signal", "confidence": 0.78, "needs_question": False}
    return {"intent": "chat", "confidence": 0.40, "needs_question": False}


def infer_place(prompt: str, previous: dict | None = None, *, normal_mode: bool = False) -> dict:
    previous = normalize_modules({"place": previous or {}})["place"]
    if normal_mode:
        return {"label": "unklar", "detail": "", "confidence": 0.0}
    search = normalize_german_search_text(prompt)
    patterns = (
        ("schreibtisch", ("schreibtisch", "bildschirm", "monitor", "tastatur", "stuhl", "arbeitszimmer", "pc")),
        ("sofa", ("sofa", "couch", "wohnzimmer", "fernsehen", "tv", "film", "serie")),
        ("bett", ("bett", "schlafzimmer", "matratze", "bettkante", "liegen gemeinsam", "wir liegen")),
        ("kueche", ("kueche", "kuechentisch", "kaffee", "fruehstueck", "arbeitsplatte")),
        ("bad", ("bad", "dusche", "badezimmer", "badewanne")),
        ("flur", ("flur", "tuer", "haustuer", "eingang")),
        ("auto", ("auto", "fahrersitz", "beifahrersitz", "ruecksitz")),
        ("draussen", ("draussen", "garten", "balkon", "terrasse")),
    )
    for label, words in patterns:
        if any(word in search for word in words):
            detail = {
                "schreibtisch": "bei Nutzers Bildschirm oder Arbeitsplatz",
                "sofa": "auf dem Sofa beim Fernsehen oder Ausruhen",
                "bett": "im Bett oder Schlafzimmer",
                "kueche": "in der Kueche oder bei einer Versorgungsgeste",
                "bad": "im Bad oder bei der Dusche",
                "flur": "an Tuer oder Eingang",
                "auto": "im Auto",
                "draussen": "draussen",
            }.get(label, "")
            return {"label": label, "detail": detail, "confidence": 0.82}
    return previous


def infer_body(prompt: str, previous: dict | None = None, *, normal_mode: bool = False, burden_context: bool = False, care_context: bool = False) -> dict:
    previous = normalize_modules({"body": previous or {}})["body"]
    if normal_mode or burden_context:
        return {
            "relation": "unklar",
            "posture": "unklar",
            "intimate_position": "unklar",
            "user_confirmed": "",
            "agata_confirmed": "",
            "confidence": 0.0,
        }
    search = normalize_german_search_text(prompt)
    relation = previous.get("relation") or "unklar"
    posture = previous.get("posture") or "unklar"
    intimate_position = previous.get("intimate_position") or "unklar"
    confidence = float(previous.get("confidence") or 0.0)
    morning_bed_correction = (
        "du liegst" in search
        and "bett" in search
        and any(marker in search for marker in ("kaffee", "wach geworden", "morgen"))
    )
    if morning_bed_correction:
        relation = "Agata liegt im Bett, Nutzer macht Kaffee"
        posture = "liegend"
        intimate_position = "unklar"
        confidence = max(confidence, 0.9)

    relation_patterns = (
        ("Agata steht hinter Nutzer und schaut auf seinen Bildschirm", ("du stehst hinter mir", "hinter mir und schaust", "hinter user", "ich stehe hinter user", "hinter dir am bildschirm")),
        ("Agata sitzt bei Nutzer auf dem Schoss", ("du sitzt auf meinem schoss", "bei mir auf dem schoss", "auf meinem schoss", "auf users schoss")),
        ("Agata und Nutzer sitzen zusammen auf dem Sofa", ("wir sitzen auf dem sofa", "wir sitzen auf der couch", "zusammen auf dem sofa", "zusammen auf der couch")),
        ("Agata und Nutzer sitzen nebeneinander", ("wir sitzen nebeneinander", "neben mir", "neben dir", "nebeneinander")),
        ("Agata und Nutzer liegen gemeinsam", ("wir liegen gemeinsam", "liegen gemeinsam", "liegen im bett", "nebeneinander im bett")),
        ("Agata steht Nutzer gegenueber", ("vor mir", "vor dir", "gegenueber", "komm naeher")),
    )
    for label, words in relation_patterns:
        if any(word in search for word in words):
            relation = label
            confidence = max(confidence, 0.84)
            break

    posture_patterns = (
        ("stehend", ("ich stehe", "du stehst", "stehst", "stehen")),
        ("sitzend", ("ich sitze", "du sitzt", "wir sitzen", "sitzen", "schoss")),
        ("liegend", ("ich liege", "du liegst", "wir liegen", "liegen", "bett")),
        ("kniend", ("knie", "kniend", "auf allen vieren")),
    )
    for label, words in posture_patterns:
        if any(word in search for word in words):
            posture = label
            confidence = max(confidence, 0.72)
            break

    intimate_patterns = (
        ("reverse cowgirl", ("reverse cowgirl", "rueckwaerts auf", "rueckwaerts reit")),
        ("reitend", ("cowgirl", "reite", "reitest", "reiten", "auf mir", "setz dich auf meinen")),
        ("loeffelchen", ("loeffelchen", "loeffel", "von hinten im liegen", "ruecken an meiner brust")),
        ("missionar", ("missionar", "unter mir", "unter dir", "liege ueber dir", "du liegst unter")),
        ("von hinten", ("von hinten", "doggy", "auf allen vieren")),
        ("nebeneinander intim", ("nebeneinander", "seite an seite")),
    )
    for label, words in intimate_patterns:
        if any(word in search for word in words):
            intimate_position = label
            confidence = max(confidence, 0.86)
            break

    if care_context and any(marker in search for marker in ("kaffee", "fruehstueck", "wach geworden", "guten morgen")):
        if "bett" in search and posture == "unklar":
            posture = "liegend"
        if not any(marker in search for marker in ("sex", "intim", "nackt", "verlangen", "begierde", "erreg")):
            intimate_position = "unklar"

    return {
        "relation": relation,
        "posture": posture,
        "intimate_position": intimate_position,
        "user_confirmed": previous.get("user_confirmed", ""),
        "agata_confirmed": previous.get("agata_confirmed", ""),
        "confidence": _clamp(confidence),
    }


def infer_activity(prompt: str, previous: dict | None = None, *, care_context: bool = False) -> dict:
    previous = normalize_modules({"activity": previous or {}})["activity"]
    search = normalize_german_search_text(prompt)
    if care_context:
        if "kaffee" in search and any(marker in search for marker in ("du liegst", "bett", "wach geworden", "morgen")):
            return {"kind": "care", "label": "Morgen im Bett mit Kaffee", "shared": "Nutzer macht Kaffee, Agata liegt noch im Bett", "confidence": 0.86}
        if any(marker in search for marker in ("guten morgen", "gut geschlafen", "geschlafen", "wach geworden", "morgen")):
            return {"kind": "morning", "label": "Morgen nach dem Schlaf", "shared": "Morgen nach dem Schlaf; beide sind wach geworden", "confidence": 0.82}
        return {"kind": "care", "label": "Fuersorge", "shared": "Kaffee, Trinken, Fruehstueck oder kleine Versorgung", "confidence": 0.75}
    patterns = (
        ("work", "gemeinsam auf den Bildschirm schauen", ("bildschirm", "monitor", "pc", "code", "homara")),
        ("tv", "gemeinsam Fernsehen schauen", ("fernsehen", "tv", "film", "serie")),
        ("rest", "gemeinsam auf dem Sofa ausruhen", ("sofa", "couch", "ausruhen")),
        ("bed", "gemeinsam im Bett liegen", ("bett", "wir liegen", "schlafzimmer")),
        ("play", "spielerischer Austausch", ("wortspiel", "spiel", "assoziation")),
    )
    for kind, label, words in patterns:
        if any(word in search for word in words):
            return {"kind": kind, "label": label, "shared": label, "confidence": 0.78}
    return previous


def infer_relationship(prompt: str, previous: dict | None = None) -> dict:
    previous = normalize_modules({"relationship": previous or {}})["relationship"]
    search = normalize_german_search_text(prompt)
    closeness = float(previous.get("closeness") or 0.55)
    tension = float(previous.get("tension") or 0.0)
    tone = previous.get("tone") or "vertraut"
    confidence = float(previous.get("confidence") or 0.45)
    if any(word in search for word in ("kaputt", "falsch", "debug", "problem", "passt nicht", "spinnt", "verschluckt", "bug")):
        tone = "reparierend und aufmerksam"
        tension = min(1.0, tension + 0.20)
        confidence = max(confidence, 0.70)
    if any(word in search for word in ("platt", "muede", "mued", "fertig", "erschoepft", "keine energie", "wenig energie")):
        tone = "fuersorglich und ruhig"
        closeness = min(1.0, closeness + 0.10)
        confidence = max(confidence, 0.70)
    if any(word in search for word in ("nah", "kuschel", "liebling", "schatz", "bei dir", "bei mir")):
        tone = "nah und vertraut"
        closeness = min(1.0, closeness + 0.16)
        confidence = max(confidence, 0.72)
    if any(word in search for word in ("frech", "lol", "haha", "neck", "spiel")):
        tone = "spielerisch"
        confidence = max(confidence, 0.62)
    return {"tone": tone, "closeness": _clamp(closeness), "tension": _clamp(tension), "confidence": _clamp(confidence)}


def infer_desire(prompt: str, previous: dict | None = None, *, sensual_signal: bool = False, normal_mode: bool = False, burden_context: bool = False, care_context: bool = False) -> dict:
    previous = normalize_modules({"desire": previous or {}})["desire"]
    if normal_mode or burden_context:
        return {"direction": "ruhig", "intensity": 0.0, "wants": "", "confidence": 0.0}
    search = normalize_german_search_text(prompt)
    intensity = float(previous.get("intensity") or 0.0)
    direction = previous.get("direction") or "ruhig"
    wants = previous.get("wants") or ""
    confidence = float(previous.get("confidence") or 0.0)
    bare_keyword = _bare_intimacy_keyword(prompt)
    personal_lust_question = "worauf habe ich" in search and "lust" in search
    desire_words = ("verlangen", "begierde", "lust", "begeh", "erreg", "erektion", "titten", "nackt", "sex")
    has_desire_signal = sensual_signal or (not bare_keyword and not personal_lust_question and any(word in search for word in desire_words))
    if care_context and not has_desire_signal:
        intensity = max(0.0, intensity * 0.35)
        confidence = max(0.0, confidence * 0.45)
        if intensity < 0.35:
            direction = "ruhig"
            wants = ""
    if not has_desire_signal:
        intensity = max(0.0, intensity * 0.72)
        confidence = max(0.0, confidence * 0.70)
        if intensity < 0.35:
            direction = "ruhig"
            wants = ""
    if sensual_signal:
        direction = "sinnliche Naehe"
        intensity = max(intensity, 0.55)
        wants = "Naehe halten und aus Agatas eigener Perspektive reagieren"
        confidence = max(confidence, 0.70)
    if not bare_keyword and any(word in search for word in desire_words):
        direction = "sexuelle Naehe"
        intensity = max(intensity, 0.78)
        wants = "Agata darf ihr eigenes Verlangen zeigen, ohne Nutzers Part zu schreiben"
        confidence = max(confidence, 0.82)
    return {"direction": direction, "intensity": _clamp(intensity), "wants": wants, "confidence": _clamp(confidence)}


def update_modules(previous: dict | None, prompt: str, *, normal_mode: bool = False, burden_context: bool = False, care_context: bool = False, sensual_signal: bool = False, current_thread: str = "", scene_blocked: bool = False) -> dict:
    modules = normalize_modules(copy.deepcopy(previous or {}))
    modules["message"] = infer_message_intent(prompt, normal_mode=normal_mode, burden_context=burden_context, care_context=care_context)
    if normal_mode:
        cleared = default_modules()
        cleared["message"] = modules["message"]
        if current_thread:
            cleared["memory"]["current_thread"] = _clean(current_thread, 500)
        return cleared
    if scene_blocked:
        modules["body_state"] = body_state_model.update_state(
            modules.get("body_state"),
            prompt,
            body=modules.get("body"),
            place=modules.get("place"),
            relationship=modules.get("relationship"),
            scene_blocked=True,
        )
        if current_thread:
            modules["memory"]["current_thread"] = _clean(current_thread, 500)
        return normalize_modules(modules)
    modules["place"] = infer_place(prompt, modules.get("place"), normal_mode=normal_mode)
    modules["body"] = infer_body(prompt, modules.get("body"), normal_mode=normal_mode, burden_context=burden_context, care_context=care_context)
    modules["activity"] = infer_activity(prompt, modules.get("activity"), care_context=care_context)
    modules["relationship"] = infer_relationship(prompt, modules.get("relationship"))
    modules["desire"] = infer_desire(prompt, modules.get("desire"), sensual_signal=sensual_signal, normal_mode=normal_mode, burden_context=burden_context, care_context=care_context)
    modules["body_state"] = body_state_model.update_state(
        modules.get("body_state"),
        prompt,
        body=modules.get("body"),
        place=modules.get("place"),
        relationship=modules.get("relationship"),
        normal_mode=normal_mode,
        burden_context=burden_context,
        care_context=care_context,
        sensual_signal=sensual_signal,
    )
    memory = modules["memory"]
    if current_thread:
        memory["current_thread"] = _clean(current_thread, 500)
    if modules["place"]["label"] != "unklar" or modules["body"]["relation"] != "unklar":
        parts = [
            modules["place"].get("detail") or modules["place"].get("label"),
            modules["body"].get("relation"),
            modules["activity"].get("shared"),
        ]
        memory["last_scene"] = _clean(" | ".join(part for part in parts if part and part != "unklar"), 500)
    modules["memory"] = memory
    return normalize_modules(modules)


def scene_projection(modules: dict | None) -> dict:
    modules = normalize_modules(modules)
    place = modules["place"]
    body = modules["body"]
    virtual_body = body_state_model.normalize_state(modules.get("body_state"))
    activity = modules["activity"]
    desire = modules["desire"]
    relationship = modules["relationship"]

    position = virtual_body.get("sensual_position") if virtual_body.get("sensual_position") != "unklar" else body.get("intimate_position")
    if not position or position == "unklar":
        position = virtual_body.get("posture") if virtual_body.get("posture") != "unklar" else body.get("posture")
    if not position or position == "unklar":
        position = body.get("posture") or "unklar"

    active = any((
        place.get("confidence", 0.0) >= 0.55,
        body.get("confidence", 0.0) >= 0.55,
        virtual_body.get("confidence", 0.0) >= 0.55,
        desire.get("intensity", 0.0) >= 0.45,
        activity.get("confidence", 0.0) >= 0.65 and activity.get("kind") != "chat",
    ))
    summary_parts = []
    if place.get("detail"):
        summary_parts.append(place["detail"])
    elif place.get("label") != "unklar":
        summary_parts.append(place["label"])
    if body.get("relation") != "unklar":
        summary_parts.append(body["relation"])
    elif virtual_body.get("relation") != "unklar":
        summary_parts.append(virtual_body["relation"])
    if activity.get("shared"):
        summary_parts.append(activity["shared"])
    if desire.get("direction") not in {"", "ruhig"}:
        summary_parts.append(f"Unterton: {desire['direction']}")

    return {
        "active": active,
        "summary": _clean("; ".join(summary_parts) or "Situationsbild ist offen", 260),
        "situation": _clean("; ".join(summary_parts), 260),
        "spatial_relation": body.get("relation", ""),
        "shared_activity": activity.get("shared", ""),
        "scene_confidence": max(
            float(place.get("confidence") or 0.0),
            float(body.get("confidence") or 0.0),
            float(virtual_body.get("confidence") or 0.0),
            float(activity.get("confidence") or 0.0),
            float(desire.get("confidence") or 0.0),
        ),
        "position": position or "unklar",
        "location": place.get("label") or "unklar",
        "dynamic": activity.get("label") or relationship.get("tone"),
        "tone": relationship.get("tone") or "vertraut",
    }


def build_context_lines(modules: dict | None) -> list[str]:
    modules = normalize_modules(modules)
    projection = scene_projection(modules)
    lines = []
    if projection["scene_confidence"] < 0.35 and projection["location"] == "unklar":
        return lines
    lines.append("- Situationsbild: " + (projection["summary"] or "unklar"))
    if modules["message"].get("intent"):
        lines.append(f"- Neue Nachricht wirkt wie: {modules['message']['intent']}.")
    if modules["place"]["label"] != "unklar":
        lines.append(f"- Ortsmodul: {modules['place']['detail'] or modules['place']['label']}.")
    if modules["body"]["relation"] != "unklar":
        lines.append(f"- Koerper-/Haltungsmodul: {modules['body']['relation']}; Haltung {modules['body']['posture']}.")
    body_state_line = body_state_model.format_for_prompt(modules.get("body_state"))
    if body_state_line:
        lines.append("- " + body_state_line)
    if modules["activity"].get("shared"):
        lines.append(f"- Aktivitaetsmodul: {modules['activity']['shared']}.")
    if modules["desire"]["intensity"] >= 0.35:
        lines.append(f"- Wunschmodul: {modules['desire']['direction']}; {modules['desire']['wants']}.")
    if modules["memory"].get("last_scene"):
        lines.append(f"- Szenen-Gedaechtnis: {modules['memory']['last_scene']}.")
    lines.append("- Regel: Erst das Situationsbild aktualisieren, dann antworten. Bei unklarer Koerperlage kurz fragen statt Stellung oder Ort zu erfinden.")
    return lines
