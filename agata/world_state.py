"""World-state builder for Agata's runtime."""

from __future__ import annotations

import copy
import re
from datetime import datetime

from .validation import normalize_german_search_text


def default_active_world() -> dict:
    return {
        "user_place": "unbekannt",
        "user_device": "unbekannt",
        "agata_place": "im Chat",
        "mode": "normal",
        "current_task": "",
        "current_topic": "HOMARA und Agata",
        "last_concrete_action": "",
        "open_loop": "",
        "scene_summary": "",
        "energy_label": "neutral",
        "energy_trend": "stabil",
        "routine_hint": "",
        "life_loop": "",
        "source": "world_state_v2",
        "updated_at": None,
    }


def build(
    *,
    perception: dict | None = None,
    session_state: dict | None = None,
    place: dict | None = None,
    pending_action: dict | None = None,
    last_action_result: dict | None = None,
    working_memory: dict | None = None,
) -> dict:
    perception = perception if isinstance(perception, dict) else {}
    session_state = session_state if isinstance(session_state, dict) else {}
    place = place if isinstance(place, dict) else {}
    last_action_result = last_action_result if isinstance(last_action_result, dict) else {}
    working_memory = working_memory if isinstance(working_memory, dict) else {}
    scene = session_state.get("scene") if isinstance(session_state.get("scene"), dict) else {}
    modules = session_state.get("context_modules") if isinstance(session_state.get("context_modules"), dict) else {}
    perceived_scene = perception.get("scene") if isinstance(perception.get("scene"), dict) else {}
    perceived_place = perception.get("place") if isinstance(perception.get("place"), dict) else {}
    intent_frame = perception.get("intent_slots") if isinstance(perception.get("intent_slots"), dict) else {}
    return {
        "user": {
            "place": _user_place(perceived_place, place),
            "device": _device(place),
            "emotional_state": (perception.get("emotion") or {}).get("label") if isinstance(perception.get("emotion"), dict) else "neutral",
            "last_message": _clean(perception.get("text") or "", 260),
        },
        "agata": {
            "assumed_place": _agata_place(perceived_scene, scene),
            "mode": perceived_scene.get("mode") or "normal",
            "activity": _agata_activity(perceived_scene, session_state),
            "posture": _first_nonempty(scene.get("position"), _module_value(modules, "body", "posture"), "unklar"),
        },
        "relationship": {
            "tone": _relationship_tone(session_state, perception),
            "closeness": _need(session_state, "closeness"),
            "tension": _module_value(modules, "relationship", "tension", 0.0),
        },
        "task": {
            "topic": _clean(session_state.get("current_topic") or working_memory.get("topic") or "", 160),
            "goal": _clean(session_state.get("current_goal") or "", 220),
            "current_problem": _clean(session_state.get("current_problem") or "", 220),
            "pending_action": _pending_summary(pending_action),
            "last_action_result": _action_result_summary(last_action_result),
            "intent_frame": _intent_frame_summary(intent_frame),
        },
        "scene": {
            "active": bool(scene.get("active")) or perceived_scene.get("mode") == "intimate",
            "mode": perceived_scene.get("mode") or "normal",
            "location": _first_nonempty(perceived_scene.get("location"), scene.get("location"), _module_value(modules, "place", "detail"), "unklar"),
            "activity": _first_nonempty(perceived_scene.get("activity"), scene.get("dynamic"), "chat"),
            "summary": _clean(scene.get("summary") or _module_value(modules, "memory", "last_scene") or "", 260),
            "last_action": _clean(scene.get("last_action") or session_state.get("next_step") or "", 220),
        },
        "life": _life_state(session_state, working_memory, perception, last_action_result),
        "open_decisions": _open_decisions(perception, pending_action, session_state),
    }


def format_world(state: dict | None) -> str:
    if not isinstance(state, dict):
        return ""
    user = state.get("user") if isinstance(state.get("user"), dict) else {}
    agata = state.get("agata") if isinstance(state.get("agata"), dict) else {}
    relationship = state.get("relationship") if isinstance(state.get("relationship"), dict) else {}
    task = state.get("task") if isinstance(state.get("task"), dict) else {}
    scene = state.get("scene") if isinstance(state.get("scene"), dict) else {}
    life = state.get("life") if isinstance(state.get("life"), dict) else {}
    lines = [
        "World State:",
        f"- Nutzer: Ort {user.get('place') or 'unklar'}, Geraet {user.get('device') or 'unklar'}, Zustand {user.get('emotional_state') or 'neutral'}.",
        f"- Agata: angenommen {agata.get('assumed_place') or 'Chat'}, Modus {agata.get('mode') or 'normal'}, Aktivitaet {agata.get('activity') or 'anschliessen'}.",
        f"- Beziehung: Ton {relationship.get('tone') or 'normal'}, Naehe {relationship.get('closeness', 0.0)}, Spannung {relationship.get('tension', 0.0)}.",
        f"- Aufgabe: {task.get('topic') or 'kein klares Thema'}; Ziel: {_clean(task.get('goal') or '', 220) or 'offen'}.",
        f"- Intent/Slots: {_clean(task.get('intent_frame') or '', 220) or 'kein Frame'}.",
        f"- Letztes Aktionsergebnis: {_clean(task.get('last_action_result') or '', 220) or 'keines'}.",
        f"- Laufende Szene: {'aktiv' if scene.get('active') else 'inaktiv'}, Ort {scene.get('location') or 'unklar'}, Aktivitaet {scene.get('activity') or 'chat'}.",
        f"- Letzte konkrete Handlung: {_clean(scene.get('last_action') or '', 220) or 'keine'}.",
        f"- Lebenslage: Energie {life.get('energy_label') or 'neutral'} ({life.get('energy_trend') or 'stabil'}), Routine {life.get('routine_hint') or 'keine'}, Lebensschleife {life.get('life_loop') or 'keine'}.",
        f"- Offene Entscheidungen: {', '.join(state.get('open_decisions') or []) or 'keine'}.",
    ]
    return "\n".join(lines)


def update_active(
    session_state: dict | None,
    world: dict | None,
    *,
    perception: dict | None = None,
    policy: dict | None = None,
    last_action_result: dict | None = None,
    now: str | None = None,
) -> dict:
    """Return a session-state copy with the persistent active world updated."""
    state = copy.deepcopy(session_state) if isinstance(session_state, dict) else {}
    world = world if isinstance(world, dict) else {}
    perception = perception if isinstance(perception, dict) else {}
    policy = policy if isinstance(policy, dict) else {}
    last_action_result = last_action_result if isinstance(last_action_result, dict) else {}

    active = _normalize_active_world(state.get("active_world"))
    user = world.get("user") if isinstance(world.get("user"), dict) else {}
    agata = world.get("agata") if isinstance(world.get("agata"), dict) else {}
    task = world.get("task") if isinstance(world.get("task"), dict) else {}
    scene = world.get("scene") if isinstance(world.get("scene"), dict) else {}
    life = world.get("life") if isinstance(world.get("life"), dict) else {}

    place = _clean(user.get("place"), 120)
    if _known_value(place):
        active["user_place"] = place
    device = _clean(user.get("device"), 80)
    if _known_value(device):
        active["user_device"] = device
    agata_place = _clean(agata.get("assumed_place"), 120)
    if _known_value(agata_place):
        active["agata_place"] = agata_place

    mode = _active_mode(world, perception, policy)
    if mode:
        active["mode"] = mode

    current_task = _active_task(perception, policy, task, world)
    if current_task or policy.get("action") == "normalize":
        active["current_task"] = current_task

    current_topic = _active_topic(active, world, policy, current_task)
    if current_topic:
        active["current_topic"] = current_topic

    open_loop = _active_open_loop(world, perception, policy)
    if open_loop or policy.get("action") == "normalize" or mode in {"normal", "intimate"}:
        active["open_loop"] = open_loop

    last_action = _active_last_action(world, perception, policy, last_action_result, current_task)
    if last_action or policy.get("action") == "normalize":
        active["last_concrete_action"] = last_action

    scene_summary = _active_scene_summary(active, scene, current_task, open_loop)
    if scene_summary:
        active["scene_summary"] = scene_summary

    for key in ("energy_label", "energy_trend", "routine_hint", "life_loop"):
        value = _clean(life.get(key), 220)
        if value:
            active[key] = value

    active["source"] = "world_state_v2"
    active["updated_at"] = now or datetime.now().isoformat(timespec="seconds")
    state["active_world"] = active

    if active.get("current_topic"):
        state["current_topic"] = active["current_topic"]
    if open_loop:
        state["next_step"] = open_loop
    elif policy.get("action") == "normalize":
        state["next_step"] = ""
        state["current_problem"] = ""
    if isinstance(state.get("scene"), dict) and last_action:
        state["scene"]["last_action"] = last_action
    return state


def format_active(active_world: dict | None) -> str:
    if not isinstance(active_world, dict):
        return ""
    lines = [
        "Aktiver Weltzustand:",
        f"- Nutzer: Ort {active_world.get('user_place') or 'unbekannt'}, Geraet {active_world.get('user_device') or 'unbekannt'}.",
        f"- Agata: Ort/Rolle {active_world.get('agata_place') or 'im Chat'}, Modus {active_world.get('mode') or 'normal'}.",
        f"- Aufgabe: {active_world.get('current_task') or 'keine konkrete Aktion'}; Thema {active_world.get('current_topic') or 'offen'}.",
        f"- Letzte konkrete Handlung: {active_world.get('last_concrete_action') or 'keine'}.",
        f"- Offene Schleife: {active_world.get('open_loop') or 'keine'}.",
        f"- Szenenstand: {active_world.get('scene_summary') or 'normaler Chat'}.",
        f"- Energie/Routine: {active_world.get('energy_label') or 'neutral'} ({active_world.get('energy_trend') or 'stabil'}); {active_world.get('routine_hint') or 'keine Routine'}; Lebensschleife {active_world.get('life_loop') or 'keine'}.",
    ]
    return "\n".join(lines)


def _user_place(perceived_place: dict, place: dict) -> str:
    if perceived_place.get("label") and perceived_place.get("label") != "unbekannt":
        return str(perceived_place.get("label"))
    if place.get("fresh") and isinstance(place.get("place"), dict):
        matched = place["place"]
        return str(matched.get("phrase") or matched.get("name") or "bekannter Ort")
    if place.get("fresh"):
        return "unterwegs oder unbekannter Ort"
    return "unbekannt"


def _device(place: dict) -> str:
    presence = place.get("presence") if isinstance(place.get("presence"), dict) else {}
    return _clean(presence.get("device") or presence.get("device_type") or presence.get("source") or "", 80) or "unbekannt"


def _agata_place(perceived_scene: dict, scene: dict) -> str:
    location = _first_nonempty(perceived_scene.get("location"), scene.get("location"))
    if location and location != "unklar":
        return str(location)
    if perceived_scene.get("mode") == "work":
        return "am Bildschirm"
    if perceived_scene.get("mode") == "context":
        return "im Chat mit Ortskontext"
    return "im Chat"


def _agata_activity(perceived_scene: dict, session_state: dict) -> str:
    if perceived_scene.get("activity") and perceived_scene.get("activity") != "chat":
        return str(perceived_scene.get("activity"))
    topic = str(session_state.get("current_topic") or "")
    if topic:
        return f"bei {topic}"
    return "anschliessen"


def _relationship_tone(session_state: dict, perception: dict) -> str:
    emotion = perception.get("emotion") if isinstance(perception.get("emotion"), dict) else {}
    label = emotion.get("label")
    if label in {"warm", "spielerisch", "verlangend", "frustriert", "erschoepft"}:
        return str(label)
    modules = session_state.get("context_modules") if isinstance(session_state.get("context_modules"), dict) else {}
    return str(_module_value(modules, "relationship", "tone", "normal"))


def _open_decisions(perception: dict, pending_action: dict | None, session_state: dict) -> list[str]:
    decisions = []
    if isinstance(pending_action, dict) and pending_action:
        decisions.append("offene Tool-/Speicheraktion bestaetigen oder verwerfen")
    decisions.extend(str(item) for item in perception.get("open_loops") or [] if _life_loop_candidate(str(item)))
    if session_state.get("current_problem"):
        decisions.append(_clean(session_state.get("current_problem"), 160))
    deduped = []
    for item in decisions:
        item = _clean(item, 180)
        if item and item not in deduped:
            deduped.append(item)
    return deduped[:6]


def _pending_summary(action: dict | None) -> str:
    if not isinstance(action, dict) or not action:
        return ""
    payload = action.get("payload") if isinstance(action.get("payload"), dict) else {}
    label = payload.get("title") or payload.get("text") or payload.get("project") or ""
    return _clean(f"{action.get('type')}: {label}".strip(" :"), 220)


def _action_result_summary(result: dict | None) -> str:
    if not isinstance(result, dict) or not result:
        return ""
    status = str(result.get("status") or "unknown")
    domain = str(result.get("domain") or "unknown")
    action = str(result.get("action") or "unknown")
    target = _clean(result.get("target") or result.get("message") or "", 140)
    return _clean(f"{status}: {domain}.{action}" + (f" - {target}" if target else ""), 240)


def _intent_frame_summary(frame: dict | None) -> str:
    if not isinstance(frame, dict) or not frame:
        return ""
    missing = ", ".join(frame.get("missing") or []) or "vollstaendig"
    risk = str(frame.get("risk") or "low")
    return _clean(f"{frame.get('intent') or 'chat.respond'}; fehlend: {missing}; risiko: {risk}", 240)


def _normalize_active_world(active_world: dict | None) -> dict:
    active = default_active_world()
    if not isinstance(active_world, dict):
        return active
    limits = {
        "user_place": 120,
        "user_device": 80,
        "agata_place": 120,
        "mode": 60,
        "current_task": 180,
        "current_topic": 180,
        "last_concrete_action": 260,
        "open_loop": 260,
        "scene_summary": 320,
        "energy_label": 80,
        "energy_trend": 80,
        "routine_hint": 220,
        "life_loop": 260,
        "source": 80,
    }
    for key, limit in limits.items():
        if active_world.get(key) is not None:
            active[key] = _clean(active_world.get(key), limit)
    active["updated_at"] = active_world.get("updated_at")
    return active


def _active_mode(world: dict, perception: dict, policy: dict) -> str:
    frame = perception.get("intent_slots") if isinstance(perception.get("intent_slots"), dict) else {}
    scene = world.get("scene") if isinstance(world.get("scene"), dict) else {}
    domain = str(policy.get("tool_domain") or frame.get("domain") or "")
    action = str(policy.get("action") or "")
    if action == "normalize" or frame.get("intent") == "mode.normalize":
        return "normal"
    if domain == "place":
        return "normal"
    if action in {"tool_action", "ask"} and domain in {"calendar", "todo", "agata_scheduler"}:
        return "planning"
    if action in {"research", "background_research"} or domain == "research":
        return "research"
    if action == "continue_scene" or domain == "scene":
        scene_text = _clean(" ".join(str(scene.get(key) or "") for key in ("activity", "summary", "last_action")), 500).lower()
        if any(marker in scene_text for marker in ("morgen", "aufwachen", "schlaf", "fuersorge", "kaffee", "runterkommen", "heimkommen")):
            return "warm_intimate"
        return "intimate"
    mode = _clean(scene.get("mode"), 60)
    if mode and mode != "normal":
        return mode
    if scene.get("active") and action in {"generate", "direct_reply", ""} and domain in {"", "chat", "keine"}:
        scene_text = _clean(" ".join(str(scene.get(key) or "") for key in ("activity", "summary", "last_action")), 500).lower()
        if any(marker in scene_text for marker in ("morgen", "aufwachen", "schlaf", "fuersorge", "kaffee", "runterkommen", "heimkommen")):
            return "warm_intimate"
        return "intimate"
    if domain == "work":
        return "work"
    return "normal"


def _active_task(perception: dict, policy: dict, task: dict, world: dict | None = None) -> str:
    world = world if isinstance(world, dict) else {}
    frame = perception.get("intent_slots") if isinstance(perception.get("intent_slots"), dict) else {}
    if policy.get("action") == "normalize":
        return ""
    action = str(policy.get("action") or "")
    domain = _clean(policy.get("tool_domain"), 80)
    if action == "continue_scene":
        return "scene.continue"
    perceived_scene = perception.get("scene") if isinstance(perception.get("scene"), dict) else {}
    world_scene = world.get("scene") if isinstance(world.get("scene"), dict) else {}
    if (
        action in {"generate", "direct_reply", ""}
        and domain in {"", "chat", "keine"}
        and (
            str(perceived_scene.get("mode") or "") == "intimate"
            or bool(world_scene.get("active"))
        )
    ):
        return "scene.continue"
    intent = _clean(frame.get("intent"), 180)
    if intent in {"mode.normalize", "place.learn", "place.query"}:
        return ""
    if intent and intent != "chat.respond":
        return intent
    slot_intent = _clean(policy.get("slot_intent"), 180)
    if slot_intent:
        return slot_intent
    if action == "background_research":
        return "research.background"
    if action == "research":
        return "research.search"
    if action == "continue_scene":
        return "scene.continue"
    if domain and domain not in {"chat", "keine"} and action in {"tool_action", "ask"}:
        return domain
    pending = _clean(task.get("pending_action"), 180)
    if pending:
        return pending
    return ""


def _active_topic(active: dict, world: dict, policy: dict, current_task: str) -> str:
    action = str(policy.get("action") or "")
    domain = str(policy.get("tool_domain") or "")
    if action == "normalize":
        return "Normaler Alltag"
    if domain in {"calendar", "todo", "agata_scheduler"} or current_task.startswith(("calendar.", "todo.", "agata_scheduler.")):
        return "Planung mit Agata"
    if domain == "research" or current_task.startswith("research."):
        return "Recherche"
    if current_task.startswith("scene."):
        return "Laufende Szene mit Agata"
    task = world.get("task") if isinstance(world.get("task"), dict) else {}
    topic = _clean(task.get("topic"), 180)
    if topic:
        return topic
    return _clean(active.get("current_topic"), 180)


def _active_open_loop(world: dict, perception: dict, policy: dict) -> str:
    missing = [str(item) for item in policy.get("missing") or [] if str(item).strip()]
    frame = perception.get("intent_slots") if isinstance(perception.get("intent_slots"), dict) else {}
    intent = _clean(frame.get("intent") or policy.get("slot_intent"), 120)
    if intent in {"mode.normalize", "place.learn", "place.query"}:
        return ""
    if missing:
        return _clean(f"Fehlt fuer {intent or 'Aktion'}: {', '.join(missing)}", 260)
    task = world.get("task") if isinstance(world.get("task"), dict) else {}
    pending = _clean(task.get("pending_action"), 220)
    if pending:
        return f"Offene Aktion: {pending}"
    scene = world.get("scene") if isinstance(world.get("scene"), dict) else {}
    if scene.get("active") and policy.get("action") in {"continue_scene", "generate", "direct_reply"}:
        return ""
    decisions = world.get("open_decisions") if isinstance(world.get("open_decisions"), list) else []
    if decisions:
        for decision in decisions:
            clean = _clean(decision, 260)
            if _life_loop_candidate(clean):
                return clean
    if policy.get("action") == "ask":
        return _clean(policy.get("reason") or "Eine kurze Rueckfrage ist offen", 260)
    return ""


def _active_last_action(world: dict, perception: dict, policy: dict, last_action_result: dict, current_task: str) -> str:
    result_summary = _action_result_summary(last_action_result)
    if result_summary:
        return result_summary
    if policy.get("action") == "normalize":
        return "Modus auf normalen Alltag gesetzt"
    place = perception.get("place") if isinstance(perception.get("place"), dict) else {}
    if place.get("source") in {"message", "smartphone_match", "smartphone"} and _known_value(place.get("label")):
        return _clean(f"Ort aktualisiert: {place.get('label')}", 260)
    if current_task and policy.get("action") in {"tool_action", "research", "background_research"}:
        return _clean(f"Aktion erkannt: {current_task}", 260)
    scene = world.get("scene") if isinstance(world.get("scene"), dict) else {}
    return _clean(scene.get("last_action"), 260)


def _active_scene_summary(active: dict, scene: dict, current_task: str, open_loop: str) -> str:
    mode = str(active.get("mode") or "normal")
    if mode == "planning":
        suffix = f"; offen: {open_loop}" if open_loop else ""
        return _clean(f"Planung in HOMARA: {current_task or 'naechste Aktion'}{suffix}.", 320)
    if mode == "research":
        return _clean(f"Recherche-Kontext: {current_task or 'Thema klaeren'}.", 320)
    if mode == "normal":
        place = active.get("user_place")
        if _known_value(place):
            return _clean(f"Normaler Alltag; Nutzer ist {place}; Agata bleibt im Chat praesent.", 320)
        return "Normaler Alltag im Chat."
    summary = _clean(scene.get("summary"), 320)
    if summary:
        return summary
    location = _clean(scene.get("location"), 120)
    activity = _clean(scene.get("activity"), 120)
    return _clean(f"Modus {mode}; Ort {location or 'unklar'}; Aktivitaet {activity or 'chat'}.", 320)


def _life_state(session_state: dict, working_memory: dict, perception: dict, last_action_result: dict) -> dict:
    active = session_state.get("active_world") if isinstance(session_state.get("active_world"), dict) else {}
    text = _clean(" ".join([
        str(perception.get("text") or ""),
        str((perception.get("emotion") or {}).get("label") if isinstance(perception.get("emotion"), dict) else ""),
    ]), 600)
    search = normalize_german_search_text(text)

    energy_label = _first_nonempty(active.get("energy_label"), "neutral")
    if any(marker in search for marker in ("muede", "mued", "platt", "erschoepft", "fertig", "kaputt")):
        energy_label = "niedrig"
    elif any(marker in search for marker in ("stress", "ueberfordert", "druck", "hektisch")):
        energy_label = "angespannt"
    elif any(marker in search for marker in ("wach", "motiviert", "energie", "fit")):
        energy_label = "wach"
    elif any(marker in search for marker in ("morgen", "kaffee", "aufgewacht", "aufstehen")):
        energy_label = "weich"

    previous = _clean(active.get("energy_label"), 80) or "neutral"
    energy_trend = _energy_trend(previous, energy_label)
    routine_hint = _routine_hint(active, working_memory, search)
    life_loop = _life_loop(session_state, working_memory, perception, last_action_result)

    return {
        "energy_label": _clean(energy_label, 80) or "neutral",
        "energy_trend": energy_trend,
        "routine_hint": routine_hint,
        "life_loop": life_loop,
    }


def _energy_trend(previous: str, current: str) -> str:
    order = {"niedrig": 0, "weich": 1, "neutral": 2, "angespannt": 2, "wach": 3}
    old = order.get(_clean(previous, 40), 2)
    new = order.get(_clean(current, 40), 2)
    if new > old:
        return "steigend"
    if new < old:
        return "sinkend"
    return "stabil"


def _routine_hint(active: dict, working_memory: dict, search: str) -> str:
    if any(marker in search for marker in ("morgen", "kaffee", "aufgewacht", "aufstehen")):
        return "Morgenroutine / Kaffee"
    if any(marker in search for marker in ("feierabend", "abend", "runterfahren", "sofa")):
        return "Abendroutine / runterfahren"
    if any(marker in search for marker in ("arbeit", "dienst", "schicht")):
        return "Arbeitsroutine"
    active_value = _clean(active.get("routine_hint") if isinstance(active, dict) else "", 220)
    if active_value:
        return active_value
    for source in (
        working_memory.get("summary") if isinstance(working_memory, dict) else "",
        working_memory.get("open_loop") if isinstance(working_memory, dict) else "",
    ):
        value = _clean(source, 220)
        if value and any(marker in normalize_german_search_text(value) for marker in ("routine", "morgens", "abends", "immer", "oft")):
            return value
    return ""


def _life_loop(session_state: dict, working_memory: dict, perception: dict, last_action_result: dict) -> str:
    active = session_state.get("active_world") if isinstance(session_state.get("active_world"), dict) else {}
    for value in (
        active.get("open_loop") if isinstance(active, dict) else "",
        session_state.get("current_problem") if isinstance(session_state, dict) else "",
        working_memory.get("open_loop") if isinstance(working_memory, dict) else "",
    ):
        clean = _clean(value, 260)
        if clean and _life_loop_candidate(clean):
            return clean
    if isinstance(last_action_result, dict) and last_action_result.get("status") in {"needs_info", "needs_confirmation"}:
        return _action_result_summary(last_action_result)
    loops = perception.get("open_loops") if isinstance(perception.get("open_loops"), list) else []
    for item in loops:
        clean = _clean(item, 260)
        if clean and _life_loop_candidate(clean):
            return clean
    return ""


def _life_loop_candidate(value: str) -> bool:
    search = normalize_german_search_text(value)
    technical_markers = (
        "gemischte nachricht darf nicht von einem einzelhandler verschluckt werden",
        "chat.respond",
        "fehlend: vollstaendig",
        "risiko: low",
    )
    return bool(search) and not any(marker in search for marker in technical_markers)


def _known_value(value) -> bool:
    clean = _clean(value, 120).lower()
    return clean not in {"", "unbekannt", "unklar", "keine", "kein", "none", "null"}


def _module_value(modules: dict, module: str, key: str, default=""):
    data = modules.get(module) if isinstance(modules.get(module), dict) else {}
    return data.get(key, default)


def _need(session_state: dict, key: str) -> float:
    needs = session_state.get("needs") if isinstance(session_state.get("needs"), dict) else {}
    try:
        return round(float(needs.get(key) or 0.0), 3)
    except (TypeError, ValueError):
        return 0.0


def _first_nonempty(*values):
    for value in values:
        if value not in (None, ""):
            return value
    return ""


def _clean(value, limit: int = 240) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip()[:limit]
