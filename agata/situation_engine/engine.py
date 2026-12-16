"""Situation Engine core."""

from __future__ import annotations

import copy
import re
from datetime import datetime

from agata.validation import normalize_german_search_text

from . import confidence as confidence_model
from .rhythm import infer_rhythm


UNKNOWN = {"", "unklar", "unbekannt", "none", "null"}


def evaluate(
    *,
    prompt: str = "",
    history=None,
    session_state: dict | None = None,
    world: dict | None = None,
    memory_map: dict | None = None,
    perception: dict | None = None,
    current_place: dict | None = None,
    temporal: dict | None = None,
    now: datetime | None = None,
) -> dict:
    """Build a compact current situation with confidence buckets."""
    prompt = _clean(prompt, 1000)
    search = normalize_german_search_text(prompt)
    session_state = session_state if isinstance(session_state, dict) else {}
    world = world if isinstance(world, dict) else {}
    memory_map = memory_map if isinstance(memory_map, dict) else {}
    perception = perception if isinstance(perception, dict) else {}
    current_place = current_place if isinstance(current_place, dict) else {}
    temporal = temporal if isinstance(temporal, dict) else {}
    scene = session_state.get("scene") if isinstance(session_state.get("scene"), dict) else {}
    modules = session_state.get("context_modules") if isinstance(session_state.get("context_modules"), dict) else {}
    active_world = session_state.get("active_world") if isinstance(session_state.get("active_world"), dict) else {}
    rhythm = infer_rhythm(prompt, history, now=now, temporal=temporal)
    confidence = confidence_model.default_confidence_state()

    place = _place(search, world, perception, current_place, active_world, confidence)
    body = _body(search, scene, modules, confidence, temporal=temporal)
    activity = _activity(search, scene, modules, world, rhythm, confidence, temporal=temporal)
    relationship = _relationship(session_state, world, confidence)
    task = _task(world, perception, active_world, confidence)
    energy = _energy(search, perception, rhythm, active_world, confidence)
    life = _life(search, rhythm, task, energy, active_world, memory_map, confidence, temporal=temporal)

    _mark_stale(scene, modules, place, body, rhythm, search, confidence, temporal=temporal)
    _mark_missing(place, body, activity, task, confidence)

    summary = _summary(rhythm, place, body, activity, task, energy, life)
    return {
        "source": "situation_engine_v1",
        "summary": summary,
        "temporal": temporal,
        "rhythm": rhythm,
        "place": place,
        "body": body,
        "activity": activity,
        "relationship": relationship,
        "task": task,
        "energy": energy,
        "life": life,
        "open_loops": _open_loops(perception, task, life, confidence),
        "confidence_state": confidence_model.normalize_confidence_state(confidence),
    }


def apply_to_session(session_state: dict | None, situation: dict | None) -> dict:
    state = copy.deepcopy(session_state) if isinstance(session_state, dict) else {}
    if not isinstance(situation, dict):
        return state
    state["situation_engine"] = {
        "source": situation.get("source") or "situation_engine_v1",
        "summary": _clean(situation.get("summary") or "", 500),
        "temporal": situation.get("temporal") if isinstance(situation.get("temporal"), dict) else {},
        "rhythm": situation.get("rhythm") if isinstance(situation.get("rhythm"), dict) else {},
        "place": situation.get("place") if isinstance(situation.get("place"), dict) else {},
        "body": situation.get("body") if isinstance(situation.get("body"), dict) else {},
        "activity": situation.get("activity") if isinstance(situation.get("activity"), dict) else {},
        "relationship": situation.get("relationship") if isinstance(situation.get("relationship"), dict) else {},
        "task": situation.get("task") if isinstance(situation.get("task"), dict) else {},
        "energy": situation.get("energy") if isinstance(situation.get("energy"), dict) else {},
        "life": situation.get("life") if isinstance(situation.get("life"), dict) else {},
        "open_loops": list(situation.get("open_loops") or [])[:8],
    }
    state["confidence_state"] = confidence_model.normalize_confidence_state(situation.get("confidence_state"))
    if _has_stale_scene_signal(situation):
        _clear_stale_scene_state(state)
    return state


def format_for_prompt(situation: dict | None) -> str:
    if not isinstance(situation, dict):
        return ""
    rhythm = situation.get("rhythm") if isinstance(situation.get("rhythm"), dict) else {}
    temporal = situation.get("temporal") if isinstance(situation.get("temporal"), dict) else {}
    place = situation.get("place") if isinstance(situation.get("place"), dict) else {}
    body = situation.get("body") if isinstance(situation.get("body"), dict) else {}
    virtual_body = body.get("body_state") if isinstance(body.get("body_state"), dict) else {}
    activity = situation.get("activity") if isinstance(situation.get("activity"), dict) else {}
    relationship = situation.get("relationship") if isinstance(situation.get("relationship"), dict) else {}
    task = situation.get("task") if isinstance(situation.get("task"), dict) else {}
    energy = situation.get("energy") if isinstance(situation.get("energy"), dict) else {}
    life = situation.get("life") if isinstance(situation.get("life"), dict) else {}
    lines = [
        "Situation Engine:",
        f"- Lagebild: {situation.get('summary') or 'unklar'}.",
        f"- Zeit: {temporal.get('label') or 'unklar'}; Jetzt-Szene {'ja' if temporal.get('current') else 'nein'}; Uhr {temporal.get('clock') or rhythm.get('clock') or 'unbekannt'}; Tageszeit {temporal.get('daypart') or rhythm.get('label') or 'unklar'}.",
        f"- Tagesrhythmus: {rhythm.get('label') or 'unklar'} ({rhythm.get('confidence', 0.0)}).",
        f"- Ort: {place.get('label') or 'unklar'}; Quelle {place.get('source') or 'keine'}; Sicherheit {place.get('confidence', 0.0)}.",
        f"- Koerper/Szene: {body.get('relation') or 'unklar'}; Haltung {body.get('posture') or 'unklar'}; Sicherheit {body.get('confidence', 0.0)}.",
        f"- Virtuelles Koerpergefuehl: Position {virtual_body.get('sensual_position') or body.get('intimate_position') or 'unklar'}; Kontakt {virtual_body.get('contact') or 'unklar'}; Empfindung {virtual_body.get('sensation') or 'neutral'}; Tempo {virtual_body.get('tempo') or 'ruhig'}.",
        f"- Aktivitaet: {activity.get('label') or 'Gespraech'}; gemeinsam {activity.get('shared') or 'unklar'}.",
        f"- Beziehung/Ton: {relationship.get('tone') or 'normal'}; Naehe {relationship.get('closeness', 0.0)}.",
        f"- Aufgabe: {task.get('current') or 'keine konkrete Aufgabe'}; offen {task.get('open_loop') or 'nichts'}; Aktion {task.get('last_action_result') or 'kein Ergebnis'}.",
        f"- Energie: {energy.get('label') or 'neutral'}; Trend {energy.get('trend') or 'stabil'}; Hinweis {energy.get('reason') or 'keiner'}.",
        f"- Alltag/Leben: Routine {life.get('routine') or 'keine klare Routine'}; Lebensschleife {life.get('open_loop') or 'keine'}; Gewohnheiten {', '.join(life.get('habits') or []) or 'keine'}.",
    ]
    loops = [str(item) for item in situation.get("open_loops") or [] if str(item).strip()]
    if loops:
        lines.append("- Offene Schleifen: " + "; ".join(loops[:6]))
    confidence_text = confidence_model.format_confidence_state(situation.get("confidence_state"))
    if confidence_text:
        lines.append(confidence_text)
    lines.append(
        "Nutze dieses Lagebild still. Bestaetigtes ueberstimmt Abgeleitetes; Veraltetes nicht fortsetzen; bei Fehlendem nicht raten."
    )
    return "\n".join(lines)


def _place(search: str, world: dict, perception: dict, current_place: dict, active_world: dict, confidence: dict) -> dict:
    perceived = perception.get("place") if isinstance(perception.get("place"), dict) else {}
    user = world.get("user") if isinstance(world.get("user"), dict) else {}
    label = _first_known(perceived.get("label"), user.get("place"), active_world.get("user_place"))
    source = perceived.get("source") or "world_state"
    conf = float(perceived.get("confidence") or 0.4)
    if any(marker in search for marker in ("zuhause", "zu hause", "daheim")):
        label, source, conf = "zu Hause", "message", 0.88
    elif any(marker in search for marker in ("arbeit", "buero", "buro", "arbeitsplatz")):
        label, source, conf = "bei der Arbeit", "message", 0.82
    elif current_place.get("fresh") and isinstance(current_place.get("place"), dict):
        matched = current_place["place"]
        label = str(matched.get("phrase") or matched.get("name") or "bekannter Ort")
        source = "smartphone_match"
        conf = max(conf, 0.82)
    if _known(label):
        confidence_model.add_unique(confidence, "confirmed" if source in {"message", "smartphone_match"} else "inferred", confidence_model.evidence("place", label, source=source, confidence=conf))
    return {"label": label or "unbekannt", "source": source, "confidence": round(conf, 3)}


def _body(search: str, scene: dict, modules: dict, confidence: dict, *, temporal: dict | None = None) -> dict:
    body_mod = modules.get("body") if isinstance(modules.get("body"), dict) else {}
    body_state_mod = modules.get("body_state") if isinstance(modules.get("body_state"), dict) else {}
    block_new_scene = _temporal_blocks_new_scene(temporal)
    old_text = normalize_german_search_text(" ".join(str(scene.get(key) or "") for key in ("summary", "situation", "spatial_relation", "location", "dynamic", "shared_activity")))
    if block_new_scene and _old_scene_has_anchor(old_text):
        return {
            "relation": "unklar",
            "posture": "unklar",
            "intimate_position": "unklar",
            "confidence": 0.0,
        }
    if _scene_correction_signal(search) and not _body_replacement_scene(search):
        return {
            "relation": "unklar",
            "posture": "unklar",
            "intimate_position": "unklar",
            "confidence": 0.0,
        }
    relation = _first_known(body_state_mod.get("relation"), body_mod.get("relation"), scene.get("spatial_relation"))
    posture = _first_known(body_state_mod.get("posture"), body_mod.get("posture"), scene.get("position"))
    intimate_position = _first_known(body_state_mod.get("sensual_position"), body_mod.get("intimate_position"), "")
    conf = max(float(body_state_mod.get("confidence") or 0.0), float(body_mod.get("confidence") or 0.0), float(scene.get("scene_confidence") or 0.0))
    if not block_new_scene and "du liegst" in search and "bett" in search:
        relation, posture, intimate_position, conf = "Agata liegt im Bett", "liegend", "", 0.9
    if not block_new_scene and "ich mache" in search and "kaffee" in search and "bett" in search:
        relation, posture, intimate_position, conf = "Agata liegt im Bett, Nutzer macht Kaffee", "liegend", "", 0.92
    if not block_new_scene and any(marker in search for marker in ("auf meinem schoss", "bei mir auf dem schoss")):
        relation, posture, conf = "Agata sitzt bei Nutzer auf dem Schoss", "sitzend", 0.9
    if _known(relation):
        bucket = "confirmed" if conf >= 0.85 else "inferred"
        confidence_model.add_unique(confidence, bucket, confidence_model.evidence("body.relation", relation, source="message_or_state", confidence=conf))
    return {
        "relation": relation or "unklar",
        "posture": posture or "unklar",
        "intimate_position": intimate_position or "unklar",
        "body_state": body_state_mod if body_state_mod else {},
        "confidence": round(conf, 3),
    }


def _activity(search: str, scene: dict, modules: dict, world: dict, rhythm: dict, confidence: dict, *, temporal: dict | None = None) -> dict:
    activity_mod = modules.get("activity") if isinstance(modules.get("activity"), dict) else {}
    block_new_scene = _temporal_blocks_new_scene(temporal)
    old_text = normalize_german_search_text(" ".join(str(scene.get(key) or "") for key in ("summary", "situation", "spatial_relation", "location", "dynamic", "shared_activity")))
    if block_new_scene and _old_scene_has_anchor(old_text):
        return {"label": "Gespraech", "shared": "", "confidence": 0.25}
    label = _first_known(activity_mod.get("label"), scene.get("dynamic"))
    shared = _first_known(activity_mod.get("shared"), scene.get("shared_activity"))
    conf = float(activity_mod.get("confidence") or scene.get("scene_confidence") or 0.3)
    if rhythm.get("phase") == "wake_up" and not block_new_scene:
        label = "Aufwachen"
        shared = "Morgen nach dem Schlaf"
        conf = max(conf, 0.84)
    if not block_new_scene and "kaffee" in search and "bett" in search:
        label = "Morgen im Bett mit Kaffee"
        shared = "Nutzer macht Kaffee, Agata liegt noch im Bett"
        conf = max(conf, 0.9)
    if any(marker in search for marker in ("kalender", "termin", "todo", "aufgabe", "planung")):
        label = "Planung"
        shared = "Planung oder Tool-Aktion klaeren"
        conf = max(conf, 0.78)
    if _known(label):
        confidence_model.add_unique(confidence, "confirmed" if conf >= 0.82 and ("kaffee" in search or "planung" in search) else "inferred", confidence_model.evidence("activity", label, source="message_or_state", confidence=conf))
    return {"label": label or "Gespraech", "shared": shared or "", "confidence": round(conf, 3)}


def _relationship(session_state: dict, world: dict, confidence: dict) -> dict:
    rel = world.get("relationship") if isinstance(world.get("relationship"), dict) else {}
    tone = _first_known(rel.get("tone"), session_state.get("mood"), "vertraut")
    closeness = _clamp(rel.get("closeness") if rel.get("closeness") is not None else (session_state.get("needs") or {}).get("closeness", 0.0))
    if tone:
        confidence_model.add_unique(confidence, "inferred", confidence_model.evidence("relationship.tone", tone, source="state", confidence=0.58))
    return {"tone": tone, "closeness": closeness, "confidence": 0.58}


def _task(world: dict, perception: dict, active_world: dict, confidence: dict) -> dict:
    task = world.get("task") if isinstance(world.get("task"), dict) else {}
    intent = perception.get("intent") if isinstance(perception.get("intent"), dict) else {}
    current = _first_known(active_world.get("current_task"), task.get("intent_frame"), intent.get("primary"))
    open_loop = _first_known(
        _life_loop_candidate(active_world.get("open_loop") if isinstance(active_world, dict) else ""),
        task.get("pending_action"),
    )
    last_action_result = _first_known(task.get("last_action_result"), active_world.get("last_concrete_action"))
    if _known(current):
        confidence_model.add_unique(confidence, "inferred", confidence_model.evidence("task.current", current, source="policy", confidence=0.66))
    if _known(last_action_result):
        bucket = "confirmed" if any(marker in normalize_german_search_text(last_action_result) for marker in ("applied", "failed", "needs_info", "needs_confirmation")) else "inferred"
        confidence_model.add_unique(confidence, bucket, confidence_model.evidence("task.last_action_result", last_action_result, source="action_ledger", confidence=0.82))
    return {
        "current": current or "",
        "open_loop": open_loop or "",
        "last_action_result": last_action_result or "",
        "confidence": 0.66 if current else 0.2,
    }


def _energy(search: str, perception: dict, rhythm: dict, active_world: dict, confidence: dict) -> dict:
    emotion = perception.get("emotion") if isinstance(perception.get("emotion"), dict) else {}
    previous = _first_known(active_world.get("energy_label") if isinstance(active_world, dict) else "", "neutral")
    label = emotion.get("label") or previous or "neutral"
    reason = ""
    if any(marker in search for marker in ("muede", "mued", "platt", "erschoepft", "fertig")):
        label, reason = "niedrig", "Nutzer nennt Muedigkeit oder Erschoepfung"
    elif any(marker in search for marker in ("stress", "ueberfordert", "druck", "hektisch", "angespannt")):
        label, reason = "angespannt", "Nutzer nennt Druck oder Anspannung"
    elif any(marker in search for marker in ("wach", "fit", "motiviert", "energie")):
        label, reason = "wach", "Nutzer nennt Wachheit oder Energie"
    elif rhythm.get("phase") in {"sleep", "wake_up", "night"}:
        label, reason = "weich", "Tagesrhythmus spricht fuer niedrige Reizlage"
    elif not reason and label != "neutral":
        reason = "aus dem aktiven Weltzustand uebernommen"
    if label != "neutral":
        confidence_model.add_unique(confidence, "inferred", confidence_model.evidence("energy", label, source="message_or_rhythm", confidence=0.62, reason=reason))
    return {
        "label": label,
        "trend": _energy_trend(previous, label),
        "reason": reason,
        "confidence": 0.62 if label != "neutral" else 0.35,
    }


def _life(search: str, rhythm: dict, task: dict, energy: dict, active_world: dict, memory_map: dict, confidence: dict, *, temporal: dict | None = None) -> dict:
    habits = [_clean(item, 160) for item in memory_map.get("habits") or [] if _clean(item, 160)]
    projects = [_clean(item, 180) for item in memory_map.get("projects") or [] if _clean(item, 180)]
    emotional = [_clean(item, 180) for item in memory_map.get("emotional_patterns") or [] if _clean(item, 180)]
    active_routine = _clean(active_world.get("routine_hint") if isinstance(active_world, dict) else "", 220)
    active_loop = _clean(active_world.get("life_loop") if isinstance(active_world, dict) else "", 260)

    routine = _routine_from_context(search, rhythm, habits, active_routine, temporal=temporal)
    open_loop = _first_known(
        _life_loop_candidate(task.get("open_loop") if isinstance(task, dict) else ""),
        _life_loop_candidate(active_loop),
        _first_interesting(projects),
        _first_interesting(emotional),
    )
    if routine:
        confidence_model.add_unique(confidence, "inferred", confidence_model.evidence("life.routine", routine, source="situation_engine", confidence=0.6))
    else:
        confidence_model.add_unique(confidence, "missing", confidence_model.evidence("life.routine", "aktuelle Routine nicht sicher bekannt", source="situation_engine", confidence=0.45))
    if open_loop:
        confidence_model.add_unique(confidence, "inferred", confidence_model.evidence("life.open_loop", open_loop, source="memory_or_world", confidence=0.58))

    return {
        "routine": routine,
        "open_loop": open_loop,
        "habits": habits[:3],
        "energy_label": energy.get("label") or "neutral",
        "energy_trend": energy.get("trend") or "stabil",
        "confidence": 0.6 if routine or open_loop else 0.35,
    }


def _mark_stale(scene: dict, modules: dict, place: dict, body: dict, rhythm: dict, search: str, confidence: dict, *, temporal: dict | None = None) -> None:
    old_summary = normalize_german_search_text(str(scene.get("summary") or scene.get("situation") or ""))
    old_relation = normalize_german_search_text(str(scene.get("spatial_relation") or ""))
    old_location = normalize_german_search_text(str(scene.get("location") or ""))
    old_dynamic = normalize_german_search_text(str(scene.get("dynamic") or scene.get("shared_activity") or ""))
    old_text = " ".join(part for part in (old_summary, old_relation, old_location, old_dynamic) if part)
    if _temporal_blocks_new_scene(temporal) and _old_scene_has_anchor(old_text):
        confidence_model.add_unique(
            confidence,
            "stale",
            confidence_model.evidence(
                "scene.previous",
                "alte Szene ist fuer diesen Satz nicht bestaetigt",
                source="temporal",
                confidence=0.78,
                reason="Nutzer spricht ueber Vorliebe, Gewohnheit, Vergangenheit oder Zukunft, nicht ueber eine neue Jetzt-Szene",
            ),
        )
    if rhythm.get("phase") == "wake_up" and any(marker in old_summary + " " + old_relation for marker in ("sofa", "schoss", "fernsehen", "tv")):
        confidence_model.add_unique(confidence, "stale", confidence_model.evidence("scene.previous", "alte Sofa/Schoss/TV-Szene", source="state", confidence=0.86, reason="Morgen/Aufwachen widerspricht altem Abendanker"))
    if "kaffee" in search and "bett" in search and any(marker in old_relation for marker in ("schoss", "reitend", "missionar")):
        confidence_model.add_unique(confidence, "stale", confidence_model.evidence("body.previous_position", old_relation, source="state", confidence=0.86, reason="Nutzer setzt Bett/Kaffee neu"))
    if _scene_correction_signal(search) and _old_scene_has_anchor(old_text):
        confidence_model.add_unique(
            confidence,
            "stale",
            confidence_model.evidence(
                "scene.previous",
                "alte Szenenannahme",
                source="state",
                confidence=0.9,
                reason="Nutzer korrigiert den aktuellen Ort oder Szenenstand",
            ),
        )


def _mark_missing(place: dict, body: dict, activity: dict, task: dict, confidence: dict) -> None:
    if not _known(place.get("label")):
        confidence_model.add_unique(confidence, "missing", confidence_model.evidence("place", "aktueller Ort nicht sicher bekannt", source="situation_engine", confidence=0.7))
    if not _known(body.get("relation")):
        confidence_model.add_unique(confidence, "missing", confidence_model.evidence("body.relation", "Koerperlage nicht bestaetigt", source="situation_engine", confidence=0.64))
    task_loop = _life_loop_candidate(task.get("open_loop") if isinstance(task, dict) else "")
    if task_loop:
        confidence_model.add_unique(confidence, "missing", confidence_model.evidence("task.open_loop", task_loop, source="world_state", confidence=0.7))


def _scene_correction_signal(search: str) -> bool:
    if not search:
        return False
    correction_markers = (
        "stimmt nicht",
        "passt nicht",
        "falsch",
        "korrektur",
        "korrig",
        "haeng",
        "hakt",
        "durcheinander",
        "war vorher",
        "vorher",
        "nicht mehr",
        "nein",
        "nee",
        "noe",
        "stop",
    )
    scene_markers = (
        "szene",
        "bett",
        "sofa",
        "schoss",
        "kaffee",
        "ort",
        "standort",
        "zuhause",
        "zu hause",
        "daheim",
        "arbeit",
        "buero",
        "buro",
        "haltestelle",
        "nordhafen",
        "unterwegs",
    )
    place_update = bool(re.search(
        r"\b(?:ich\s+bin|bin)\s+(?:jetzt\s+|gerade\s+|wieder\s+|nun\s+)*"
        r"(?:zuhause|zu hause|daheim|bei der arbeit|auf arbeit|im buero|im buro|unterwegs)\b",
        search,
    ))
    if place_update and any(marker in search for marker in ("jetzt", "wieder", "gerade", "vorher")):
        return True
    if "vorher" in search and any(marker in search for marker in ("jetzt", "wieder", "gerade", "aktuell")):
        return True
    if "szene" in search and any(marker in search for marker in ("haeng", "hakt", "stimmt nicht", "passt nicht", "falsch")):
        return True
    return any(marker in search for marker in correction_markers) and any(marker in search for marker in scene_markers)


def _body_replacement_scene(search: str) -> bool:
    if "du liegst" in search and "bett" in search:
        return True
    if "ich mache" in search and "kaffee" in search and "bett" in search:
        return True
    if any(marker in search for marker in ("wir liegen", "wir sitzen", "du sitzt", "ich sitze", "ich stehe")) and any(
        place in search for place in ("bett", "sofa", "couch", "schreibtisch", "bildschirm")
    ):
        return True
    return False


def _old_scene_has_anchor(old_text: str) -> bool:
    return any(marker in old_text for marker in (
        "bett",
        "sofa",
        "schoss",
        "kaffee",
        "decke",
        "schlafzimmer",
        "intim",
        "naehe",
        "morgen",
        "aufwachen",
        "liegen",
        "sitzen",
        "fernsehen",
        "tv",
        "nordhafen",
        "wasser",
        "steht",
        "stehen",
    ))


def _has_stale_scene_signal(situation: dict) -> bool:
    confidence = situation.get("confidence_state") if isinstance(situation.get("confidence_state"), dict) else {}
    for item in confidence.get("stale") or []:
        field = normalize_german_search_text(str(item.get("field") or ""))
        reason = normalize_german_search_text(str(item.get("reason") or ""))
        value = normalize_german_search_text(str(item.get("value") or ""))
        combined = f"{field} {reason} {value}"
        if any(marker in combined for marker in ("scene", "szene", "body.previous_position", "alte szenenannahme", "alte sofa", "schoss")):
            return True
    return False


def _clear_stale_scene_state(state: dict) -> None:
    scene = state.get("scene") if isinstance(state.get("scene"), dict) else {}
    if scene:
        notes = [str(item).strip() for item in scene.get("continuity_notes") or [] if str(item).strip()]
        note = "Situation Engine hat alte Szene als veraltet markiert; nicht fortsetzen, bis Nutzer neu ankert."
        if note not in notes:
            notes.append(note)
        scene.update({
            "active": False,
            "summary": "",
            "situation": "",
            "spatial_relation": "",
            "shared_activity": "",
            "dynamic": "neu ankern",
            "position": "unklar",
            "location": "unklar",
            "scene_confidence": 0.0,
            "continuity_notes": notes[-6:],
        })
    active = state.get("active_world") if isinstance(state.get("active_world"), dict) else {}
    if active:
        active["scene_summary"] = ""
        if str(active.get("mode") or "") in {"intimate", "sex", "warm_intimate"}:
            active["mode"] = "normal"


def _energy_trend(previous: str, current: str) -> str:
    order = {"niedrig": 0, "weich": 1, "neutral": 2, "angespannt": 2, "wach": 3}
    old = order.get(_clean(previous, 40), 2)
    new = order.get(_clean(current, 40), 2)
    if new > old:
        return "steigend"
    if new < old:
        return "sinkend"
    return "stabil"


def _routine_from_context(search: str, rhythm: dict, habits: list[str], active_routine: str, *, temporal: dict | None = None) -> str:
    habit_text = normalize_german_search_text(" ".join(habits))
    if _temporal_blocks_new_scene(temporal):
        return active_routine or ""
    if any(marker in search for marker in ("morgen", "kaffee", "aufgewacht", "aufstehen", "guten morgen")):
        return "Morgenroutine / Kaffee" if "kaffee" in search or "kaffee" in habit_text else "Morgenroutine"
    if rhythm.get("phase") in {"wake_up", "morning"}:
        if "kaffee" in habit_text:
            return "Morgenroutine / Kaffee"
        return "Morgenroutine"
    if any(marker in search for marker in ("feierabend", "abend", "runterfahren", "sofa")) or rhythm.get("phase") in {"wind_down", "evening", "homecoming"}:
        return "Abendroutine / runterfahren"
    if any(marker in search for marker in ("arbeit", "dienst", "schicht", "buero", "buro")) or rhythm.get("phase") == "day_work":
        return "Arbeitsroutine"
    if active_routine:
        return active_routine
    for habit in habits:
        if any(marker in normalize_german_search_text(habit) for marker in ("routine", "morgens", "abends", "oft", "immer")):
            return habit
    return ""


def _temporal_blocks_new_scene(temporal: dict | None) -> bool:
    if not isinstance(temporal, dict):
        return False
    if temporal.get("current"):
        return False
    return str(temporal.get("primary") or "") in {"preference", "habitual", "past", "future"}


def _first_interesting(values: list[str]) -> str:
    for value in values:
        clean = _clean(value, 220)
        if clean and _life_loop_candidate(clean):
            return clean
    return ""


def _life_loop_candidate(value: str) -> str:
    clean = _clean(value, 260)
    search = normalize_german_search_text(clean)
    technical_markers = (
        "gemischte nachricht darf nicht von einem einzelhandler verschluckt werden",
        "chat.respond",
        "fehlend: vollstaendig",
        "risiko: low",
    )
    if not search or any(marker in search for marker in technical_markers):
        return ""
    return clean


def _open_loops(perception: dict, task: dict, life: dict, confidence: dict) -> list[str]:
    loops = []
    loops.extend(str(item) for item in perception.get("open_loops") or [])
    task_loop = _life_loop_candidate(task.get("open_loop") if isinstance(task, dict) else "")
    if task_loop:
        loops.append(task_loop)
    if isinstance(life, dict) and life.get("open_loop"):
        loops.append(str(life["open_loop"]))
    missing = confidence.get("missing") if isinstance(confidence.get("missing"), list) else []
    for item in missing[:3]:
        loops.append(f"Fehlt: {item.get('field')}")
    deduped = []
    for item in loops:
        item = _clean(item, 180)
        if item and _life_loop_candidate(item) and item not in deduped:
            deduped.append(item)
    return deduped[:8]


def _summary(rhythm: dict, place: dict, body: dict, activity: dict, task: dict, energy: dict, life: dict) -> str:
    parts = []
    if rhythm.get("label") and rhythm.get("phase"):
        parts.append(str(rhythm["label"]))
    if _known(place.get("label")):
        parts.append(f"Ort: {place['label']}")
    if _known(body.get("relation")):
        parts.append(str(body["relation"]))
    if _known(activity.get("label")):
        parts.append(str(activity["label"]))
    if task.get("current"):
        parts.append(f"Aufgabe: {task['current']}")
    if task.get("last_action_result"):
        parts.append(f"Aktion: {task['last_action_result']}")
    if energy.get("label") and energy.get("label") != "neutral":
        parts.append(f"Energie: {energy['label']}")
    if isinstance(life, dict) and life.get("routine"):
        parts.append(f"Routine: {life['routine']}")
    if isinstance(life, dict) and life.get("open_loop"):
        parts.append(f"Lebensschleife: {life['open_loop']}")
    return "; ".join(parts) if parts else "normaler Chat mit unvollstaendigem Lagebild"


def _first_known(*values) -> str:
    for value in values:
        clean = _clean(value, 260)
        if _known(clean):
            return clean
    return ""


def _known(value) -> bool:
    return normalize_german_search_text(str(value or "")).strip() not in UNKNOWN


def _clean(value, limit: int = 240) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip()[:limit]


def _clamp(value) -> float:
    try:
        return round(max(0.0, min(1.0, float(value))), 3)
    except (TypeError, ValueError):
        return 0.0
