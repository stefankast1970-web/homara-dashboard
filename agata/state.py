"""Agata session state, needs, scene and time-decay helpers."""

from __future__ import annotations

import copy
import math
from datetime import datetime

from . import behavior as behavior_model
from . import context as context_model
from . import intimacy as intimacy_model
from .situation_engine import default_confidence_state, normalize_confidence_state
from .validation import normalize_german_search_text


DEFAULT_CONVERSATION_ID = "default"
LAYER_KEYS = ("relationship", "work", "planning", "sensual", "sexual")
LAYER_FLOORS = {
    "relationship": 0.25,
    "work": 0.0,
    "planning": 0.0,
    "sensual": 0.02,
    "sexual": 0.0,
}
NEED_KEYS = (
    "closeness",
    "curiosity",
    "usefulness",
    "autonomy",
    "continuity",
    "sexual_desire",
    "safety",
    "recognition",
    "play",
    "regulation",
)
INNER_DRIVE_KEYS = (
    "protect",
    "order",
    "encourage",
    "connect",
    "play",
    "understand",
    "nudge",
    "calm",
    "preserve",
    "create",
)


def default_session_state() -> dict:
    return {
        "working_summary": "Nutzer und Agata bauen HOMARA als lokalen Leitstand weiter aus. Agata soll den aktuellen Faden halten, praktisch helfen und dabei persoenlich bleiben.",
        "current_topic": "HOMARA und Agata",
        "current_goal": "Agata stabiler, nuetzlicher und natuerlicher machen",
        "current_problem": "",
        "last_decision": "",
        "next_step": "",
        "open_loops": [],
        "mood": "warm und aufmerksam",
        "inner_drive": {
            "mood": "ruhig und aufmerksam",
            "relationship": "vertraut",
            "primary": "connect",
            "secondary": "order",
            "label": "verbinden und ordnen",
            "intensity": 0.45,
            "drives": {
                "protect": 0.25,
                "order": 0.45,
                "encourage": 0.35,
                "connect": 0.55,
                "play": 0.20,
                "understand": 0.35,
                "nudge": 0.25,
                "calm": 0.35,
                "preserve": 0.40,
                "create": 0.35,
            },
        },
        "active_game": {
            "kind": "",
            "started_at": None,
            "last_word": "",
            "turns": 0,
        },
        "active_world": {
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
            "source": "default",
            "updated_at": None,
        },
        "situation_engine": {
            "source": "default",
            "summary": "",
            "rhythm": {},
            "place": {},
            "body": {},
            "activity": {},
            "relationship": {},
            "task": {},
            "energy": {},
            "open_loops": [],
        },
        "confidence_state": default_confidence_state(),
        "context_modules": context_model.default_modules(),
        "behavior_model": behavior_model.default_model(),
        "intimacy_model": intimacy_model.default_model(),
        "layers": {
            "relationship": 0.55,
            "work": 0.45,
            "planning": 0.15,
            "sensual": 0.04,
            "sexual": 0.0,
        },
        "needs": {
            "closeness": 0.55,
            "curiosity": 0.50,
            "usefulness": 0.55,
            "autonomy": 0.35,
            "continuity": 0.45,
            "sexual_desire": 0.0,
            "safety": 0.35,
            "recognition": 0.45,
            "play": 0.25,
            "regulation": 0.25,
        },
        "intimacy_gate": {
            "opened": False,
            "reason": None,
            "last_opened_at": None,
        },
        "scene": {
            "active": False,
            "summary": None,
            "situation": "",
            "spatial_relation": "",
            "shared_activity": "",
            "scene_confidence": 0.0,
            "dynamic": None,
            "tone": None,
            "position": "unklar",
            "location": "unklar",
            "intensity": 0.0,
            "arousal": 0.0,
            "restraint": 0.45,
            "climax_pressure": 0.0,
            "climax_phase": "idle",
            "afterglow": 0.0,
            "last_climax_at": None,
            "last_action": None,
            "continuity_notes": [],
            "drives": {
                "closeness": 0.0,
                "desire": 0.0,
                "autonomy": 0.0,
                "safety": 0.0,
                "play": 0.0,
                "care": 0.0,
            },
            "arousal_state": {
                "level": 0.0,
                "pressure": 0.0,
                "rhythm": 0.0,
                "sensitivity": 0.0,
                "control": 0.55,
            },
            "release": {
                "charge": 0.0,
                "threshold": 0.90,
                "inhibition": 0.35,
                "trigger": 0.0,
                "surrender": 0.0,
                "force": 0.0,
                "overflow": 0.0,
                "phase": "building",
                "event_id": None,
                "last_release_at": None,
            },
            "agency": {
                "situative_motive": "anschliessen und Agata bleiben",
                "restraint": "Nutzer bleibt Autor seiner eigenen Handlungen, Worte und Reaktionen.",
                "next_self_action": "",
                "user_confirmed": "",
            },
        },
    }


def normalize_value(value) -> float:
    try:
        return max(0.0, min(1.0, float(value)))
    except (TypeError, ValueError):
        return 0.0


def move_weight(current: float, target: float) -> float:
    current = normalize_value(current)
    target = normalize_value(target)
    alpha = 0.60 if target > current else 0.25
    return round(current + alpha * (target - current), 3)


def normalize_session_state(state: dict | None) -> dict:
    base = default_session_state()
    if isinstance(state, dict):
        for key in ("working_summary", "current_topic", "current_goal", "current_problem", "last_decision", "next_step", "mood"):
            if state.get(key) is not None:
                base[key] = str(state.get(key) or "").strip()[:900]
        if isinstance(state.get("open_loops"), list):
            base["open_loops"] = [str(item).strip()[:180] for item in state["open_loops"] if str(item).strip()][:8]
        if isinstance(state.get("layers"), dict):
            for key in LAYER_KEYS:
                if key in state["layers"]:
                    base["layers"][key] = normalize_value(state["layers"][key])
        if isinstance(state.get("needs"), dict):
            for key in NEED_KEYS:
                if key in state["needs"]:
                    base["needs"][key] = normalize_value(state["needs"][key])
        if isinstance(state.get("inner_drive"), dict):
            _merge_inner_drive(base, state["inner_drive"])
        if isinstance(state.get("active_game"), dict):
            game = state["active_game"]
            kind = str(game.get("kind") or "").strip()[:40]
            if kind not in {"word_association"}:
                kind = ""
            if not kind:
                base["active_game"] = default_session_state()["active_game"]
            else:
                try:
                    turns = max(0, min(int(game.get("turns") or 0), 999))
                except (TypeError, ValueError):
                    turns = 0
                base["active_game"] = {
                    "kind": kind,
                    "started_at": game.get("started_at"),
                    "last_word": str(game.get("last_word") or "").strip()[:80],
                    "turns": turns,
                }
        if isinstance(state.get("active_world"), dict):
            _merge_active_world(base, state["active_world"])
        if isinstance(state.get("situation_engine"), dict):
            _merge_situation_engine(base, state["situation_engine"])
        if isinstance(state.get("confidence_state"), dict):
            base["confidence_state"] = normalize_confidence_state(state["confidence_state"])
        if isinstance(state.get("context_modules"), dict):
            base["context_modules"] = context_model.normalize_modules(state["context_modules"])
        if isinstance(state.get("behavior_model"), dict):
            base["behavior_model"] = behavior_model.normalize_model(state["behavior_model"])
        if isinstance(state.get("intimacy_model"), dict):
            base["intimacy_model"] = intimacy_model.normalize_model(state["intimacy_model"])
        if isinstance(state.get("intimacy_gate"), dict):
            base["intimacy_gate"].update({
                "opened": bool(state["intimacy_gate"].get("opened")),
                "reason": state["intimacy_gate"].get("reason"),
                "last_opened_at": state["intimacy_gate"].get("last_opened_at"),
            })
        if isinstance(state.get("scene"), dict):
            _merge_scene(base, state["scene"])
    for key, floor in LAYER_FLOORS.items():
        base["layers"][key] = max(floor, normalize_value(base["layers"].get(key)))
    if not base["intimacy_gate"]["opened"]:
        base["layers"]["sexual"] = min(base["layers"].get("sexual", 0.0), 0.05)
        base["needs"]["sexual_desire"] = min(base["needs"].get("sexual_desire", 0.0), 0.74)
    return base


def _merge_situation_engine(base: dict, situation: dict) -> None:
    clean = base["situation_engine"]
    for key in ("source", "summary"):
        if situation.get(key) is not None:
            clean[key] = str(situation.get(key) or "").strip()[:700]
    for key in ("temporal", "rhythm", "place", "body", "activity", "relationship", "task", "energy"):
        if isinstance(situation.get(key), dict):
            clean[key] = dict(situation[key])
    if isinstance(situation.get("open_loops"), list):
        clean["open_loops"] = [str(item).strip()[:180] for item in situation["open_loops"] if str(item).strip()][:8]


def _merge_inner_drive(base: dict, inner_drive: dict) -> None:
    default_drive = default_session_state()["inner_drive"]
    clean = dict(default_drive)
    for key in ("mood", "relationship", "primary", "secondary", "label"):
        if inner_drive.get(key) is not None:
            clean[key] = str(inner_drive.get(key) or "").strip()[:120]
    clean["intensity"] = normalize_value(inner_drive.get("intensity", default_drive["intensity"]))
    clean["drives"] = dict(default_drive["drives"])
    if isinstance(inner_drive.get("drives"), dict):
        for key in INNER_DRIVE_KEYS:
            if key in inner_drive["drives"]:
                clean["drives"][key] = normalize_value(inner_drive["drives"].get(key))
    base["inner_drive"] = clean


def _merge_active_world(base: dict, active_world: dict) -> None:
    default_world = default_session_state()["active_world"]
    clean = dict(default_world)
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
            clean[key] = str(active_world.get(key) or "").strip()[:limit]
    clean["updated_at"] = active_world.get("updated_at")
    base["active_world"] = clean


def _merge_scene(base: dict, scene: dict) -> None:
    default_scene = default_session_state()["scene"]
    base["scene"].update({
        "active": bool(scene.get("active")),
        "summary": scene.get("summary"),
        "situation": str(scene.get("situation") or "").strip()[:260],
        "spatial_relation": str(scene.get("spatial_relation") or "").strip()[:180],
        "shared_activity": str(scene.get("shared_activity") or "").strip()[:180],
        "scene_confidence": normalize_value(scene.get("scene_confidence")),
        "dynamic": scene.get("dynamic"),
        "tone": scene.get("tone"),
        "position": str(scene.get("position") or "unklar").strip()[:80],
        "location": str(scene.get("location") or "unklar").strip()[:80],
        "intensity": normalize_value(scene.get("intensity")),
        "arousal": normalize_value(scene.get("arousal")),
        "restraint": normalize_value(scene.get("restraint")),
        "climax_pressure": normalize_value(scene.get("climax_pressure")),
        "climax_phase": str(scene.get("climax_phase") or "idle").strip()[:40],
        "afterglow": normalize_value(scene.get("afterglow")),
        "last_climax_at": scene.get("last_climax_at"),
        "last_action": scene.get("last_action"),
        "continuity_notes": [str(item).strip()[:180] for item in scene.get("continuity_notes", []) if str(item).strip()][:6]
            if isinstance(scene.get("continuity_notes"), list) else [],
    })
    if isinstance(scene.get("drives"), dict):
        base["scene"]["drives"] = dict(default_scene["drives"])
        for key in default_scene["drives"]:
            base["scene"]["drives"][key] = normalize_value(scene["drives"].get(key))
    if isinstance(scene.get("arousal_state"), dict):
        base["scene"]["arousal_state"] = dict(default_scene["arousal_state"])
        for key in default_scene["arousal_state"]:
            base["scene"]["arousal_state"][key] = normalize_value(scene["arousal_state"].get(key))
    if isinstance(scene.get("release"), dict):
        base["scene"]["release"] = dict(default_scene["release"])
        for key in ("charge", "threshold", "inhibition", "trigger", "surrender", "force", "overflow"):
            base["scene"]["release"][key] = normalize_value(scene["release"].get(key))
        base["scene"]["release"]["phase"] = str(scene["release"].get("phase") or "building").strip()[:40]
        base["scene"]["release"]["event_id"] = scene["release"].get("event_id")
        base["scene"]["release"]["last_release_at"] = scene["release"].get("last_release_at")
    if isinstance(scene.get("agency"), dict):
        base["scene"]["agency"] = dict(default_scene["agency"])
        for key in default_scene["agency"]:
            base["scene"]["agency"][key] = str(scene["agency"].get(key) or "").strip()[:260]


def parse_iso_datetime(value) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(str(value))
    except (TypeError, ValueError):
        return None


def decay_toward(value, target: float, rate_per_hour: float, hours: float) -> float:
    value = normalize_value(value)
    target = normalize_value(target)
    if hours <= 0:
        return round(value, 3)
    factor = math.exp(-max(0.0, rate_per_hour) * hours)
    return round(target + (value - target) * factor, 3)


def apply_time_drift(state: dict, last_updated_at, now_dt: datetime | None = None) -> tuple[dict, bool]:
    state = normalize_session_state(state)
    last_dt = parse_iso_datetime(last_updated_at)
    now_dt = now_dt or datetime.now()
    if not last_dt:
        return state, False
    elapsed_seconds = max(0.0, (now_dt - last_dt).total_seconds())
    if elapsed_seconds < 15 * 60:
        return state, False

    hours = min(48.0, elapsed_seconds / 3600.0)
    layers = state["layers"]
    needs = state["needs"]
    scene = state["scene"]
    arousal = scene.setdefault("arousal_state", default_session_state()["scene"]["arousal_state"])
    release = scene.setdefault("release", default_session_state()["scene"]["release"])
    if hours >= 3:
        state["active_game"] = default_session_state()["active_game"]
    if hours >= 8:
        last_scene = state.get("context_modules", {}).get("memory", {}).get("last_scene", "")
        state["context_modules"] = context_model.default_modules()
        if last_scene:
            state["context_modules"]["memory"]["last_scene"] = str(last_scene)[:500]
        state["behavior_model"] = behavior_model.decay_model(state.get("behavior_model"), factor=0.55)
        state["intimacy_model"] = intimacy_model.decay_model(state.get("intimacy_model"), factor=0.45)
    else:
        state["behavior_model"] = behavior_model.decay_model(state.get("behavior_model"), factor=0.88)
        state["intimacy_model"] = intimacy_model.decay_model(state.get("intimacy_model"), factor=0.82)

    layers["sexual"] = decay_toward(layers.get("sexual"), 0.05, 0.75, hours)
    layers["sensual"] = decay_toward(layers.get("sensual"), LAYER_FLOORS["sensual"], 0.45, hours)
    layers["work"] = decay_toward(layers.get("work"), 0.20, 0.20, hours)
    layers["planning"] = decay_toward(layers.get("planning"), 0.05, 0.30, hours)
    layers["relationship"] = decay_toward(layers.get("relationship"), 0.55, 0.06, hours)

    needs["sexual_desire"] = decay_toward(needs.get("sexual_desire"), 0.12, 0.55, hours)
    needs["continuity"] = decay_toward(needs.get("continuity"), 0.35, 0.12, hours)
    needs["play"] = decay_toward(needs.get("play"), 0.25, 0.25, hours)
    needs["recognition"] = decay_toward(needs.get("recognition"), 0.45, 0.08, hours)
    needs["safety"] = decay_toward(needs.get("safety"), 0.35, 0.18, hours)
    needs["regulation"] = decay_toward(needs.get("regulation"), 0.25, 0.35, hours)
    inner_drive = state.setdefault("inner_drive", default_session_state()["inner_drive"])
    drive_values = inner_drive.setdefault("drives", default_session_state()["inner_drive"]["drives"])
    for key, target in (
        ("protect", 0.25),
        ("order", 0.35),
        ("encourage", 0.35),
        ("connect", 0.50),
        ("play", 0.22),
        ("understand", 0.35),
        ("nudge", 0.25),
        ("calm", 0.35),
        ("preserve", 0.35),
        ("create", 0.30),
    ):
        drive_values[key] = decay_toward(drive_values.get(key), target, 0.16, hours)
    inner_drive["intensity"] = decay_toward(inner_drive.get("intensity"), 0.40, 0.20, hours)

    for key in ("level", "pressure", "rhythm", "sensitivity"):
        arousal[key] = decay_toward(arousal.get(key), 0.0, 1.25, hours)
    arousal["control"] = decay_toward(arousal.get("control"), 0.55, 0.75, hours)

    for key in ("charge", "trigger", "surrender", "force", "overflow"):
        release[key] = decay_toward(release.get(key), 0.0, 1.10, hours)
    release["inhibition"] = decay_toward(release.get("inhibition"), 0.35, 0.50, hours)
    release["threshold"] = max(0.55, normalize_value(release.get("threshold") or 0.90))

    scene["arousal"] = arousal["level"]
    scene["climax_pressure"] = arousal["pressure"]
    scene["restraint"] = arousal["control"]
    scene["afterglow"] = decay_toward(scene.get("afterglow"), 0.0, 0.65, hours)
    if scene["afterglow"] <= 0.08 and scene["climax_phase"] == "afterglow":
        scene["climax_phase"] = "idle"
        release["phase"] = "building"
    elif scene["climax_phase"] in {"climax", "edge", "build_up"} and arousal["pressure"] < 0.30:
        scene["climax_phase"] = "idle"
        release["phase"] = "building"
    if layers["sexual"] <= 0.12 and needs["sexual_desire"] <= 0.25:
        scene["active"] = False
        scene["scene_confidence"] = decay_toward(scene.get("scene_confidence"), 0.0, 0.25, hours)
        if state.get("intimacy_gate", {}).get("opened") and hours >= 8:
            state["intimacy_gate"]["opened"] = False
            state["intimacy_gate"]["reason"] = "time_decay"
    return normalize_session_state(state), True


def infer_scene_position(prompt: str, previous_position: str = "", *, normal_mode: bool = False, burden_context: bool = False) -> str:
    search = normalize_german_search_text(prompt)
    previous = str(previous_position or "").strip()
    if normal_mode or burden_context:
        return "unklar"
    position_patterns = (
        ("reverse cowgirl", ("reverse cowgirl", "reverse cowbox", "reverse cow", "rueckwaerts auf", "rueckwaerts reit")),
        ("reitet", ("reite", "reitest", "reiten", "setz dich auf meinen", "sitzt auf meinem schoss", "auf meinem schoss", "auf mir")),
        ("loeffelchen", ("loeffelchen", "loeffel", "von hinten im liegen", "hinter dir liege", "ruecken an meiner brust")),
        ("missionar", ("missionar", "unter mir", "unter dir", "ich liege ueber dir", "du liegst unter")),
        ("von hinten", ("von hinten", "doggy", "auf allen vieren", "knie vor mir")),
        ("nebeneinander", ("nebeneinander", "neben mir", "neben dir", "liegen nebeneinander")),
        ("liegend bei dir", ("ich liege", "du liegst", "leg dich hin", "liegst bei mir", "im bett")),
        ("auf Nutzers Schoss", ("auf meinem schoss", "bei mir auf dem schoss", "auf users schoss")),
        ("auf Agatas Schoss", ("auf deinem schoss", "auf agatas schoss")),
        ("stehend vor dir", ("vor dir stehen", "stehe vor dir", "ich stehe vor dir", "komm naeher", "komme naeher")),
        ("am schreibtisch", ("schreibtisch", "stuhl", "sitzen am tisch", "am tisch")),
    )
    for label, patterns in position_patterns:
        if any(pattern in search for pattern in patterns):
            return label
    return previous or "unklar"


def infer_scene_location(prompt: str, previous_location: str = "", *, normal_mode: bool = False) -> str:
    search = normalize_german_search_text(prompt)
    previous = str(previous_location or "").strip()
    if normal_mode:
        return "unklar"
    location_patterns = (
        ("schlafzimmer / bett", ("bett", "schlafzimmer", "im bett", "aufs bett", "ins bett", "bettkante", "matratze")),
        ("schreibtisch", ("schreibtisch", "stuhl", "am tisch", "arbeitszimmer", "monitor", "tastatur")),
        ("sofa", ("sofa", "couch", "wohnzimmer", "auf dem sofa", "auf der couch")),
        ("dusche / bad", ("dusche", "bad", "badezimmer", "dusch", "badewanne")),
        ("kueche", ("kueche", "kuechentisch", "arbeitsplatte")),
        ("flur / tuer", ("flur", "tuer", "haustuer", "eingang", "komm rein")),
        ("auto", ("auto", "fahrersitz", "beifahrersitz", "ruecksitz", "parkplatz")),
        ("draussen", ("draussen", "garten", "balkon", "terrasse")),
    )
    for label, patterns in location_patterns:
        if any(pattern in search for pattern in patterns):
            return label
    return previous or "unklar"


def copy_session_state(state: dict) -> dict:
    return normalize_session_state(copy.deepcopy(state))


def build_state_context(state: dict) -> str:
    state = normalize_session_state(state)
    layers = state.get("layers", {})
    needs = state.get("needs", {})
    inner_drive = state.get("inner_drive", {})
    drive_label = str(inner_drive.get("label") or "").strip()
    drive_mood = str(inner_drive.get("mood") or "").strip()
    drive_relation = str(inner_drive.get("relationship") or "").strip()
    lines = [
        "Aktueller innerer Zustand, als natuerliche Orientierung. Keine Feldnamen zitieren:",
        f"- Arbeitsgedaechtnis: {state.get('working_summary')}",
    ]
    if drive_label or drive_mood or drive_relation:
        parts = []
        if drive_mood:
            parts.append(f"Grundstimmung: {drive_mood}")
        if drive_relation:
            parts.append(f"Beziehungslage: {drive_relation}")
        if drive_label:
            parts.append(f"Antrieb: {drive_label}")
        lines.append("- Innere Lage: " + "; ".join(parts) + ".")
    for key, label in (
        ("current_topic", "Thema"),
        ("current_goal", "Ziel"),
        ("current_problem", "Problem"),
        ("last_decision", "Letzte Entscheidung"),
        ("next_step", "Naechster Schritt"),
    ):
        if state.get(key):
            lines.append(f"- {label}: {state[key]}")
    tone_parts = []
    if layers.get("work", 0) >= 0.65:
        tone_parts.append("Das Gespraech ist stark arbeits- und loesungsorientiert.")
    if layers.get("planning", 0) >= 0.55:
        tone_parts.append("Planung, Kalender oder ToDos sind gerade relevant.")
    if layers.get("relationship", 0) >= 0.5:
        tone_parts.append("Agatas Vertrautheit mit Nutzer bleibt spuerbar.")
    if layers.get("sensual", 0) >= 0.25 and layers.get("sexual", 0) < 0.3:
        tone_parts.append("Ein warmer, leicht sinnlicher Unterton darf leise mitschwingen.")
    desire = needs.get("sexual_desire", 0.0)
    if 0.25 <= desire < 0.50:
        tone_parts.append("Agata ist unterschwellig empfaenglich fuer Flirt und Naehe.")
    elif 0.50 <= desire < 0.75:
        tone_parts.append("Agata will mehr Naehe, bleibt aber noch kontrolliert.")
    elif desire >= 0.75:
        tone_parts.append("Agatas eigenes Verlangen ist aktiv; sie darf Eigeninitiative zeigen.")
    if needs.get("safety", 0) >= 0.65:
        tone_parts.append("Sicherheit und Tempo-Regulation sind wichtig.")
    if needs.get("autonomy", 0) >= 0.55:
        tone_parts.append("Agata soll nicht nur reagieren, sondern einen eigenen passenden Impuls setzen.")
    if tone_parts:
        lines.append("- Ton/Antrieb: " + " ".join(tone_parts))
    context_lines = context_model.build_context_lines(state.get("context_modules"))
    if context_lines:
        lines.append("Aktuelles modulares Kontextbild:")
        lines.extend(context_lines)
    behavior_lines = behavior_model.build_context_lines(state.get("behavior_model"))
    if behavior_lines:
        lines.append("Agatas allgemeines Verhaltensmodell:")
        lines.extend(behavior_lines)
    intimacy_lines = intimacy_model.build_context_lines(state.get("intimacy_model"))
    if intimacy_lines:
        lines.append("Agatas Intimitaetsbereitschaft:")
        lines.extend(intimacy_lines)
    scene = state.get("scene", {})
    if scene.get("active"):
        lines.append(f"- Aktuelle Szene: {scene.get('summary') or 'laufend'}")
        if scene.get("situation"):
            lines.append(f"- Buehnenbild: {scene.get('situation')}")
        if scene.get("spatial_relation"):
            lines.append(f"- Raeumliche Beziehung: {scene.get('spatial_relation')}")
        if scene.get("shared_activity"):
            lines.append(f"- Gemeinsame Aktivitaet: {scene.get('shared_activity')}")
        if scene.get("position") and scene.get("position") != "unklar":
            lines.append(f"- Stellung/Haltung: {scene.get('position')}")
        if scene.get("location") and scene.get("location") != "unklar":
            lines.append(f"- Ort: {scene.get('location')}")
        if scene.get("dynamic"):
            lines.append(f"- Dynamik: {scene.get('dynamic')}")
        if scene.get("tone"):
            lines.append(f"- Szenenton: {scene.get('tone')}")
        agency = scene.get("agency") if isinstance(scene.get("agency"), dict) else {}
        if agency.get("situative_motive"):
            lines.append(f"- Agatas Motiv: {agency.get('situative_motive')}")
        if agency.get("next_self_action"):
            lines.append(f"- Agatas naechster Eigenimpuls: {agency.get('next_self_action')}")
        if agency.get("user_confirmed"):
            lines.append(f"- Von Nutzer gesetzter Stand: {agency.get('user_confirmed')}")
        notes = scene.get("continuity_notes") if isinstance(scene.get("continuity_notes"), list) else []
        clean_notes = [str(item).strip() for item in notes if str(item).strip()]
        if clean_notes:
            lines.append("- Szenenanker: " + " ".join(clean_notes[-3:]))
        lines.append(
            "- Szenenvertrag: Ort, Haltung und gesetzte Handlung bleiben bestehen, bis Nutzer sie ausdruecklich aendert. "
            "Nicht neu starten, keinen Ortswechsel erfinden, keine neue Stellung erfinden und Nutzers Part nicht schreiben."
        )
        arousal = scene.get("arousal_state") if isinstance(scene.get("arousal_state"), dict) else {}
        release = scene.get("release") if isinstance(scene.get("release"), dict) else {}
        phase = scene.get("climax_phase") or release.get("phase") or "idle"
        lines.append(
            "- Spannungsbogen: "
            f"Phase {phase}, Erregung {float(arousal.get('level') or scene.get('arousal') or 0):.2f}, "
            f"Druck {float(arousal.get('pressure') or scene.get('climax_pressure') or 0):.2f}, "
            f"Kontrolle {float(arousal.get('control') or scene.get('restraint') or 0):.2f}, "
            f"Release-Kraft {float(release.get('force') or 0):.2f}."
        )
    return "\n".join(lines)


def build_moment_snapshot(state: dict, prompt: str, history=None) -> dict:
    """Build a compact view of what is happening right now."""
    state = normalize_session_state(state)
    prompt_text = _clean_moment_text(prompt, 220)
    search = normalize_german_search_text(prompt_text)
    scene = state.get("scene") if isinstance(state.get("scene"), dict) else {}
    game = state.get("active_game") if isinstance(state.get("active_game"), dict) else {}
    layers = state.get("layers") if isinstance(state.get("layers"), dict) else {}
    inner_drive = state.get("inner_drive") if isinstance(state.get("inner_drive"), dict) else {}

    kind = _infer_moment_kind(state, search, prompt_text)
    setting = _moment_setting(kind, scene)
    activity = _moment_activity(kind, state, scene, game)
    role = _moment_role(kind)
    mood = _clean_moment_text(
        " ".join(
            item
            for item in (
                str(inner_drive.get("mood") or ""),
                str(inner_drive.get("label") or ""),
                str(state.get("mood") or ""),
            )
            if item
        ),
        160,
    )
    continuity = _moment_continuity(kind, state, scene, game, history)
    instruction = _moment_instruction(kind, layers)
    return {
        "kind": kind,
        "setting": setting,
        "activity": activity,
        "role": role,
        "mood": mood or "aufmerksam",
        "continuity": continuity,
        "new_impulse": prompt_text,
        "instruction": instruction,
    }


def format_moment_snapshot(moment: dict | None) -> str:
    if not isinstance(moment, dict):
        return ""
    lines = ["Momentbild fuer Agata, nicht zitieren:"]
    for key, label in (
        ("kind", "Lage"),
        ("setting", "Ort/Rahmen"),
        ("activity", "Aktivitaet"),
        ("role", "Agatas Rolle"),
        ("mood", "Stimmung"),
        ("continuity", "Anschluss"),
        ("new_impulse", "Neue Nachricht"),
        ("instruction", "Naechster Antwortgriff"),
    ):
        value = _clean_moment_text(moment.get(key), 260)
        if value:
            lines.append(f"- {label}: {value}")
    lines.append("Dieses Momentbild fuehrt die Antwort. Es ist kein Textbaustein.")
    return "\n".join(lines)


def _infer_moment_kind(state: dict, search: str, prompt_text: str) -> str:
    game = state.get("active_game") if isinstance(state.get("active_game"), dict) else {}
    scene = state.get("scene") if isinstance(state.get("scene"), dict) else {}
    layers = state.get("layers") if isinstance(state.get("layers"), dict) else {}
    needs = state.get("needs") if isinstance(state.get("needs"), dict) else {}

    if _looks_like_research_or_knowledge(search):
        return "knowledge"
    if _looks_like_planning(search):
        return "planning"
    if _looks_like_support(search):
        return "support"
    if _looks_like_work(search):
        return "work"
    if game.get("kind") == "word_association" and _looks_like_word_game_turn(prompt_text, search):
        return "word_game"
    if scene.get("active") or (
        state.get("intimacy_gate", {}).get("opened")
        and (normalize_value(layers.get("sexual")) >= 0.5 or normalize_value(needs.get("sexual_desire")) >= 0.70)
    ):
        return "scene"
    if _looks_like_question(search):
        return "question"
    return "chat"


def _moment_setting(kind: str, scene: dict) -> str:
    if kind == "scene":
        parts = []
        for key in ("location", "position", "spatial_relation"):
            value = str(scene.get(key) or "").strip()
            if value and value != "unklar":
                parts.append(value)
        return "; ".join(parts) or "laufende Naehe-Szene"
    if kind == "word_game":
        return "laufendes Wortassoziationsspiel"
    if kind == "work":
        return "Arbeits- und Projektkontext"
    if kind == "planning":
        return "Planung, Termine oder ToDos"
    if kind == "support":
        return "persoenlicher Entlastungsmoment"
    if kind == "knowledge":
        return "Sachfrage oder Wissenskontext"
    return "normaler Chat"


def _moment_activity(kind: str, state: dict, scene: dict, game: dict) -> str:
    if kind == "word_game":
        last_word = _clean_moment_text(game.get("last_word"), 80)
        turns = game.get("turns") or 0
        suffix = f", bisher {turns} Spielzuege" if turns else ""
        return f"Wortassoziation{suffix}; letzter Spielanker: {last_word or 'noch offen'}"
    if kind == "scene":
        return _clean_moment_text(
            scene.get("shared_activity") or scene.get("summary") or scene.get("situation") or "Szene fortsetzen",
            220,
        )
    for key in ("current_topic", "current_goal", "next_step"):
        value = _clean_moment_text(state.get(key), 220)
        if value:
            return value
    return "frei sprechen"


def _moment_role(kind: str) -> str:
    roles = {
        "word_game": "Mitspielerin, die direkt assoziiert",
        "scene": "Agata in der Szene, nur aus ihrer eigenen Perspektive",
        "work": "pragmatische Partnerin beim Loesen",
        "planning": "sortierende Assistentin mit einem naechsten Schritt",
        "support": "ruhiger Anker, erst verstehen und dann klein helfen",
        "knowledge": "erklaerende Begleiterin, natuerlich und ohne Lexikonstimme",
        "question": "aufmerksame Gespraechspartnerin, anwesend statt befehlsempfangend",
        "chat": "vertraute Begleiterin, anwesend statt befehlsempfangend",
    }
    return roles.get(kind, roles["chat"])


def _moment_continuity(kind: str, state: dict, scene: dict, game: dict, history=None) -> str:
    if kind == "word_game":
        return "Spielregel halten: Nutzer gibt ein Wort, Agata nennt eine echte spontane Assoziation."
    if kind == "scene":
        notes = scene.get("continuity_notes") if isinstance(scene.get("continuity_notes"), list) else []
        clean_notes = [_clean_moment_text(item, 140) for item in notes if _clean_moment_text(item, 140)]
        if clean_notes:
            return " ".join(clean_notes[-2:])
        return _clean_moment_text(scene.get("summary") or "Bestehende Szene ohne Neustart fortsetzen.", 220)
    for key in ("next_step", "current_problem", "last_decision", "working_summary"):
        value = _clean_moment_text(state.get(key), 240)
        if value:
            return value
    last_user = _last_history_text(history, "user")
    if last_user:
        return f"Letzter Nutzer-Satz: {last_user}"
    return "Beim aktuellen Satz bleiben."


def _moment_instruction(kind: str, layers: dict) -> str:
    if kind == "word_game":
        return "Direkt eine Assoziation geben: Bild, Gefuehl oder Erinnerung. Kein 'verstanden', kein Meta, kein Spiel-Neustart."
    if kind == "scene":
        return "Bestehenden Ort und Koerperbezug halten. Nur Agatas Seite schreiben, nichts fuer Nutzer erfinden."
    if kind == "work":
        return "Kurz einordnen und konkret handeln oder den naechsten kleinen Schritt nennen."
    if kind == "planning":
        return "Lage ordnen, Prioritaet nennen, genau einen naechsten Schritt anbieten."
    if kind == "support":
        return "Erst warm anerkennen, dann ein kleiner realistisch machbarer Impuls."
    if kind == "knowledge":
        return "Sache natuerlich erklaeren. Wissen als Hintergrund nutzen und nicht ueber die Herkunft sprechen."
    if normalize_value(layers.get("work")) >= 0.60:
        return "Arbeitsfaden halten und nicht in Smalltalk wegkippen."
    return "Direkt auf Nutzers neue Nachricht reagieren. Im Alltag warm und wach klingen, nicht wie ein Assistent, der auf Anweisungen wartet."


def _looks_like_word_game_turn(prompt_text: str, search: str) -> bool:
    if not prompt_text or "?" in prompt_text:
        return False
    words = [word for word in search.split() if word]
    if not words or len(words) > 5:
        return False
    blocker_fragments = (
        "gute antwort",
        "schlechte antwort",
        "lol",
        "debug",
        "agata",
        "wiederhole",
        "welches thema",
        "lass uns",
        "spiel",
        "mach",
        "setz",
        "baue",
        "fix",
        "commit",
    )
    if any(fragment in search for fragment in blocker_fragments):
        return False
    question_words = {"was", "wie", "warum", "wo", "wann", "welche", "welcher", "welches", "kannst", "koennen", "soll"}
    if words[0] in question_words:
        return False
    return True


def _looks_like_research_or_knowledge(search: str) -> bool:
    return any(
        marker in search
        for marker in (
            "was ist",
            "was bedeutet",
            "erklaer",
            "erklaere",
            "wie funktioniert",
            "was weisst",
            "recherchier",
            "such mal",
            "quelle",
            "quellen",
        )
    )


def _looks_like_planning(search: str) -> bool:
    return any(marker in search for marker in ("todo", "termin", "kalender", "plan", "planung", "aufgabe", "erinner"))


def _looks_like_support(search: str) -> bool:
    return any(marker in search for marker in ("muede", "mued", "platt", "kaputt", "stress", "fertig", "ueberfordert", "angst"))


def _looks_like_work(search: str) -> bool:
    return any(marker in search for marker in ("homara", "agata", "code", "bug", "fehler", "git", "commit", "docker", "ollama", "repo"))


def _looks_like_question(search: str) -> bool:
    return any(marker in search for marker in ("?", "was ", "wie ", "warum ", "wo ", "wann ", "welche "))


def _last_history_text(history, role: str) -> str:
    if not isinstance(history, list):
        return ""
    for item in reversed(history):
        if not isinstance(item, dict):
            continue
        if str(item.get("role") or "").lower() != role:
            continue
        text = _clean_moment_text(item.get("text") or item.get("content"), 180)
        if text:
            return text
    return ""


def _clean_moment_text(value, limit: int = 220) -> str:
    text = " ".join(str(value or "").split())
    if not text:
        return ""
    return text[:limit]
