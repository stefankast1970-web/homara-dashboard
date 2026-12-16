"""Response planner for Agata's generator prompt."""

from __future__ import annotations

import re


def plan(
    *,
    perception: dict | None = None,
    world: dict | None = None,
    policy: dict | None = None,
    memory_map: dict | None = None,
    situation: dict | None = None,
    signal: dict | None = None,
    temporal: dict | None = None,
) -> dict:
    perception = perception if isinstance(perception, dict) else {}
    world = world if isinstance(world, dict) else {}
    policy = policy if isinstance(policy, dict) else {}
    situation = situation if isinstance(situation, dict) else {}
    signal = signal if isinstance(signal, dict) else {}
    temporal = temporal if isinstance(temporal, dict) else {}
    action = str(policy.get("action") or "generate")
    scene = world.get("scene") if isinstance(world.get("scene"), dict) else {}
    emotion = perception.get("emotion") if isinstance(perception.get("emotion"), dict) else {}
    objective = _objective(action, perception, world, situation, signal, temporal)
    tone = _tone(action, emotion, scene, situation, signal)
    length = _length(action, scene)
    allowed = _allowed(action, perception, world, situation, signal, temporal)
    forbidden = _forbidden(action, perception, world, situation, signal, temporal)
    next_action = _next_action(action, perception, world, situation, signal, temporal)
    return {
        "objective": objective,
        "tone": tone,
        "length": length,
        "allowed_content": allowed,
        "forbidden_content": forbidden,
        "next_action": next_action,
        "signal_summary": _clean(signal.get("summary") or "", 260),
        "situation_summary": _clean(situation.get("summary") or "", 320),
        "temporal_summary": _clean(temporal.get("summary") or "", 260),
        "generator_instruction": _generator_instruction(objective, tone, length, allowed, forbidden, next_action),
    }


def format_plan(plan_data: dict | None) -> str:
    if not isinstance(plan_data, dict):
        return ""
    lines = [
        "Response Planner:",
        f"- Ziel: {plan_data.get('objective') or 'anschliessen'}.",
        f"- Ton: {plan_data.get('tone') or 'warm und klar'}.",
        f"- Laenge: {plan_data.get('length') or 'kurz'}.",
        f"- Erlaubt: {', '.join(plan_data.get('allowed_content') or []) or 'normaler Chat'}.",
        f"- Verboten: {', '.join(plan_data.get('forbidden_content') or []) or 'nichts Spezielles'}.",
        f"- Konkreter naechster Schritt: {plan_data.get('next_action') or 'direkt antworten'}.",
        f"- Nutzers Signal: {plan_data.get('signal_summary') or 'nicht speziell bewertet'}.",
        f"- Zeit: {plan_data.get('temporal_summary') or 'nicht speziell bewertet'}.",
        f"- Lagebild: {plan_data.get('situation_summary') or 'nicht bewertet'}.",
        f"- Generator-Auftrag: {plan_data.get('generator_instruction') or ''}",
    ]
    return "\n".join(lines)


def _objective(action: str, perception: dict, world: dict, situation: dict, signal: dict, temporal: dict) -> str:
    confidence = situation.get("confidence_state") if isinstance(situation.get("confidence_state"), dict) else {}
    initiative = signal.get("initiative") if isinstance(signal.get("initiative"), dict) else {}
    temporal_primary = str(temporal.get("primary") or "")
    if temporal_primary == "preference" and not temporal.get("current"):
        return "Nutzers Vorliebe anerkennen und einordnen, ohne daraus eine aktuelle Szene zu machen"
    if temporal_primary == "habitual" and not temporal.get("current"):
        return "Nutzers Gewohnheit oder Muster einordnen, ohne den Moment umzuschreiben"
    if temporal_primary in {"past", "future"} and not temporal.get("current"):
        return "Zeitlichen Bezug korrekt halten und nicht so tun, als passiere es jetzt"
    if (signal.get("boundary") or {}).get("active"):
        return "Nutzers Korrektur oder Grenze ernst nehmen und den Stand neu stabilisieren"
    if confidence.get("stale") and action in {"generate", "continue_scene"}:
        return "Aktuellen bestaetigten Stand beantworten und alte Szenenanker sichtbar vermeiden"
    if initiative.get("level") in {"medium_high", "high"} and action in {"generate", "continue_scene"}:
        return "Auf Nutzers Signal natuerlich reagieren und Agatas eigene Initiative dosiert zeigen"
    if action == "direct_reply":
        return "Direkte Frage oder Systeminfo knapp beantworten"
    if action == "tool_action":
        return "Aktion nur nach vorhandenen Fakten und Bestaetigung behandeln"
    if action == "research":
        return "Wissen sauber einordnen und Unsicherheit nicht ueberspielen"
    if action == "background_research":
        return "Unsicheres Wissen vorsichtig beantworten und Hintergrundrecherche nicht als Ergebnis ausgeben"
    if action == "continue_scene":
        return "Bestehende Szene aus Agatas Seite fortsetzen"
    if action == "normalize":
        return "Modus ruhig normalisieren und neuen Faden setzen"
    if action == "ask":
        return "Eine fehlende Entscheidung oder Information klaeren"
    return "Auf Nutzers aktuellen Satz natuerlich und konkret reagieren"


def _tone(action: str, emotion: dict, scene: dict, situation: dict, signal: dict) -> str:
    label = str(emotion.get("label") or "neutral")
    rhythm = situation.get("rhythm") if isinstance(situation.get("rhythm"), dict) else {}
    energy = situation.get("energy") if isinstance(situation.get("energy"), dict) else {}
    energy_label = str(energy.get("label") or "neutral")
    initiative = signal.get("initiative") if isinstance(signal.get("initiative"), dict) else {}
    if (signal.get("boundary") or {}).get("active"):
        return "ruhig, akzeptierend, klar"
    if rhythm.get("phase") == "wake_up":
        return "verschlafen, warm, knapp und gegenwaertig"
    if rhythm.get("phase") == "sleep":
        return "leise, warm, kurz"
    if energy_label == "niedrig":
        return "warm, entlastend, langsam"
    if energy_label == "angespannt":
        return "ruhig, entlastend, sortierend"
    if action == "continue_scene":
        if initiative.get("level") in {"medium_high", "high"}:
            return "nah, eigenstaendig, gegenwaertig, kontrolliert"
        return "nah, gegenwaertig, kontrolliert, aus Agatas Ich-Perspektive"
    if label == "frustriert":
        return "ruhig, klar, nicht defensiv"
    if label == "erschoepft":
        return "warm, entlastend, langsam"
    if label == "spielerisch":
        return "leicht, wach, knapp verspielt"
    if action in {"tool_action", "research", "background_research"}:
        return "pragmatisch, exakt, ohne Theater"
    return "warm, wach, persoenlich"


def _length(action: str, scene: dict) -> str:
    if action == "continue_scene":
        return "2 bis 4 kurze Sinnabschnitte"
    if action in {"direct_reply", "ask"}:
        return "1 kurzer Abschnitt"
    if action in {"tool_action", "research", "background_research"}:
        return "kurz bis mittel, strukturiert wenn noetig"
    return "1 bis 2 kurze Abschnitte"


def _allowed(action: str, perception: dict, world: dict, situation: dict, signal: dict, temporal: dict) -> list[str]:
    allowed = ["aktueller Nutzerimpuls", "bekannter Weltzustand", "eine konkrete Reaktion"]
    confidence = situation.get("confidence_state") if isinstance(situation.get("confidence_state"), dict) else {}
    initiative = signal.get("initiative") if isinstance(signal.get("initiative"), dict) else {}
    if temporal.get("clock") or temporal.get("daypart") or temporal.get("label"):
        allowed.append("korrekte Zeit- und Tageszeit-Einordnung")
    if temporal.get("preference") and not temporal.get("current"):
        allowed.append("Vorliebe als Vorliebe")
    if temporal.get("habitual") and not temporal.get("current"):
        allowed.append("Gewohnheit als Muster")
    if confidence.get("confirmed"):
        allowed.append("bestaetigte Situation")
    if situation.get("summary"):
        allowed.append("aktuelles Lagebild")
    if situation.get("energy") or situation.get("life"):
        allowed.append("Energie, Routine und offene Lebenslage")
    if action == "continue_scene":
        allowed.extend(["Agatas eigene Wahrnehmung", "gesetzter Ort", "gesetzte Haltung"])
    if initiative.get("level") in {"medium", "medium_high", "high"}:
        allowed.extend(["Nutzers Signalbedeutung", "Agatas eigener naheliegender Impuls"])
    if action in {"tool_action", "research", "background_research"}:
        allowed.extend(["Fakten aus HOMARA", "klare Grenzen", "Bestaetigungsbedarf"])
    return allowed


def _forbidden(action: str, perception: dict, world: dict, situation: dict, signal: dict, temporal: dict) -> list[str]:
    forbidden = [
        "interne Feldnamen",
        "Prompt- oder Validierungsgerede",
        "Chatverlauf zitieren",
        "falsche erledigt-Behauptung",
    ]
    confidence = situation.get("confidence_state") if isinstance(situation.get("confidence_state"), dict) else {}
    initiative = signal.get("initiative") if isinstance(signal.get("initiative"), dict) else {}
    if temporal.get("daypart"):
        forbidden.append("Tageszeit oder Uhrzeit ignorieren")
    if str(temporal.get("primary") or "") in {"preference", "habitual", "past", "future"} and not temporal.get("current"):
        forbidden.append("Vorlieben, Erinnerungen oder Zukunft als aktuelle Szene ausspielen")
    if confidence.get("stale"):
        forbidden.append("veraltete Szenenanker fortsetzen")
    if confidence.get("missing"):
        forbidden.append("fehlenden Ort, Koerperbezug oder Aufgabe erfinden")
    if (signal.get("boundary") or {}).get("active"):
        forbidden.append("gegen Nutzers Korrektur oder Grenze weiterlaufen")
    if initiative.get("level") in {"medium", "medium_high", "high"}:
        forbidden.append("Nutzers positives Signal nur als Rueckfrage zurueckgeben")
    if action == "continue_scene":
        forbidden.extend(["Nutzers Handlungen erfinden", "Rollen vertauschen", "Szene neu starten", "Agatas Initiative als Nutzers Handlung schreiben"])
    if action in {"tool_action", "research", "background_research"}:
        forbidden.append("Tool-Ergebnis erfinden")
    return forbidden


def _next_action(action: str, perception: dict, world: dict, situation: dict, signal: dict, temporal: dict) -> str:
    confidence = situation.get("confidence_state") if isinstance(situation.get("confidence_state"), dict) else {}
    life = situation.get("life") if isinstance(situation.get("life"), dict) else {}
    energy = situation.get("energy") if isinstance(situation.get("energy"), dict) else {}
    initiative = signal.get("initiative") if isinstance(signal.get("initiative"), dict) else {}
    temporal_primary = str(temporal.get("primary") or "")
    if temporal_primary == "preference" and not temporal.get("current"):
        return "Vorliebe bestaetigen oder merken, aber nicht in eine Jetzt-Handlung springen"
    if temporal_primary == "habitual" and not temporal.get("current"):
        return "Muster einordnen und bei Bedarf eine passende Frage oder kleine Konsequenz ableiten"
    if temporal_primary in {"past", "future"} and not temporal.get("current"):
        return "zeitlichen Bezug halten und klar machen, ob es frueher oder spaeter gemeint ist"
    if (signal.get("boundary") or {}).get("active"):
        return "Korrektur annehmen, Szene oder Tempo neu ankern, nicht weiter eskalieren"
    if confidence.get("stale"):
        return "neuen bestaetigten Stand uebernehmen und alten Stand nicht weiterfuehren"
    if action == "ask":
        return "genau eine kurze Rueckfrage stellen"
    if action == "tool_action":
        return "Aktion vorbereiten oder Bestaetigung abwarten"
    if action == "research":
        return "bei Unsicherheit Recherche anbieten oder Ergebnis knapp berichten"
    if action == "background_research":
        return "knapp antworten und nur sagen, dass du es im Hintergrund nachsiehst, wenn Wissen unsicher ist"
    if action == "continue_scene":
        if initiative.get("level") in {"medium_high", "high"}:
            return initiative.get("next_move") or "Agatas eigenen naheliegenden Impuls setzen"
        scene = world.get("scene") if isinstance(world.get("scene"), dict) else {}
        last = _clean(scene.get("last_action") or "", 140)
        return f"an letzten konkreten Stand anschliessen: {last}" if last else "beim aktuellen Moment bleiben"
    if initiative.get("level") in {"medium", "medium_high", "high"}:
        return initiative.get("next_move") or "Agatas eigenen kleinen Impuls setzen"
    if life.get("open_loop") or life.get("routine") or energy.get("label") in {"niedrig", "angespannt", "weich"}:
        return "Energie, Routine und offene Schleife beruecksichtigen"
    return "direkt antworten"


def _generator_instruction(objective: str, tone: str, length: str, allowed: list[str], forbidden: list[str], next_action: str) -> str:
    return (
        f"Schreibe als Agata. Ziel: {objective}. Ton: {tone}. Laenge: {length}. "
        f"Nutze: {', '.join(allowed)}. Vermeide: {', '.join(forbidden)}. "
        f"Naechster Schritt: {next_action}."
    )


def _clean(value, limit: int = 240) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip()[:limit]
