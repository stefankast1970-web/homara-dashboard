"""Small internal response frame for Agata.

This is deliberately not a full agent loop.  It creates a compact, quiet
orientation before the model answers: what kind of turn is this, which mode
fits, and how should Agata sound.
"""

from __future__ import annotations

import re

from .validation import normalize_german_search_text


def build_frame(
    prompt: str,
    history=None,
    *,
    moment: dict | None = None,
    sensual_mode: bool = False,
    burden_context: bool = False,
    care_context: bool = False,
    knowledge_context_requested: bool = False,
    neutral_context_requested: bool = False,
    planning_requested: bool = False,
    research_requested: bool = False,
    style_feedback: bool = False,
    uncertainty: dict | None = None,
    has_memory: bool = False,
    has_knowledge: bool = False,
    has_planning: bool = False,
    has_conversation_anchor: bool = False,
) -> dict:
    search = normalize_german_search_text(prompt)
    uncertainty = uncertainty if isinstance(uncertainty, dict) else {}
    moment = moment if isinstance(moment, dict) else {}
    moment_kind = str(moment.get("kind") or "").strip()
    intent = _infer_intent(
        search,
        moment_kind=moment_kind,
        sensual_mode=sensual_mode,
        burden_context=burden_context,
        care_context=care_context,
        planning_requested=planning_requested,
        research_requested=research_requested,
        style_feedback=style_feedback,
        knowledge_context_requested=knowledge_context_requested,
    )
    mode = _infer_mode(
        intent,
        moment_kind=moment_kind,
        sensual_mode=sensual_mode,
        burden_context=burden_context,
        care_context=care_context,
        planning_requested=planning_requested,
        knowledge_context_requested=knowledge_context_requested,
        neutral_context_requested=neutral_context_requested,
    )
    uncertainty_level = _uncertainty_level(uncertainty)
    style = _response_style(intent, mode, uncertainty_level)
    scene_policy = _scene_policy(mode, sensual_mode=sensual_mode, neutral_context_requested=neutral_context_requested)
    question_policy = _question_policy(intent, uncertainty_level)
    use_memory = bool(has_memory and not sensual_mode and intent not in {"style_feedback", "debug", "game"})
    use_knowledge = bool(has_knowledge and not sensual_mode and intent in {"knowledge", "explain", "work", "smalltalk"})
    answer_plan = _answer_plan(
        intent,
        mode,
        has_conversation_anchor=has_conversation_anchor,
        has_planning=has_planning,
        use_memory=use_memory,
        use_knowledge=use_knowledge,
        uncertainty_level=uncertainty_level,
    )
    return {
        "intent": intent,
        "mode": mode,
        "moment_kind": moment_kind,
        "moment_instruction": str(moment.get("instruction") or "").strip(),
        "style": style,
        "scene_policy": scene_policy,
        "question_policy": question_policy,
        "use_memory": use_memory,
        "use_knowledge": use_knowledge,
        "needs_research": bool(research_requested),
        "uncertainty": uncertainty_level,
        "answer_plan": answer_plan,
    }


def format_frame(frame: dict | None) -> str:
    if not isinstance(frame, dict):
        return ""
    lines = [
        "Stille Orientierung:",
        f"- Absicht: {frame.get('intent') or 'chat'}.",
        f"- Modus: {frame.get('mode') or 'normal'}.",
        f"- Stil: {frame.get('style') or 'warm und direkt'}.",
        f"- Szenenregel: {frame.get('scene_policy') or 'neutral bleiben'}.",
        f"- Fragen: {frame.get('question_policy') or 'nur wenn wirklich noetig'}.",
        f"- Antwortplan: {frame.get('answer_plan') or 'Kurz anschliessen, dann konkret antworten'}.",
    ]
    if frame.get("moment_kind"):
        lines.append(f"- Momentlage: {frame.get('moment_kind')}.")
    if frame.get("moment_instruction"):
        lines.append(f"- Momentgriff: {frame.get('moment_instruction')}.")
    if frame.get("use_memory"):
        lines.append("- Gedaechtnis: leise als Hintergrund nutzen, nicht zitieren.")
    if frame.get("use_knowledge"):
        lines.append("- Wissen: natuerlich verwenden, nicht als Ablage ausgeben.")
    if frame.get("needs_research"):
        lines.append("- Recherche: Quellen intern nutzen, aber nur auf ausdrueckliche Nachfrage nennen; keine Fakten erfinden.")
    lines.append("Diesen Rahmen nicht erwaehnen und keine Feldnamen ausgeben.")
    return "\n".join(lines)


def _infer_intent(
    search: str,
    *,
    moment_kind: str,
    sensual_mode: bool,
    burden_context: bool,
    care_context: bool,
    planning_requested: bool,
    research_requested: bool,
    style_feedback: bool,
    knowledge_context_requested: bool,
) -> str:
    if research_requested:
        return "research"
    if style_feedback:
        return "style_feedback"
    if burden_context:
        return "support"
    if care_context:
        return "care"
    if planning_requested:
        return "planning"
    if sensual_mode:
        return "scene"
    if moment_kind == "word_game":
        return "game"
    if moment_kind in {"support", "planning", "knowledge", "work", "scene", "question"}:
        return moment_kind
    if knowledge_context_requested or any(word in search for word in ("was ist", "was bedeutet", "erklaer", "erklaere", "wie funktioniert", "was weisst")):
        return "knowledge"
    if any(word in search for word in ("bug", "fehler", "code", "docker", "homara", "pc", "computer", "projekt", "arbeit")):
        return "work"
    if any(word in search for word in ("hallo", "morgen", "abend", "wie geht", "lol", "haha", "wow")):
        return "smalltalk"
    if "?" in search:
        return "question"
    return "chat"


def _infer_mode(
    intent: str,
    *,
    moment_kind: str,
    sensual_mode: bool,
    burden_context: bool,
    care_context: bool,
    planning_requested: bool,
    knowledge_context_requested: bool,
    neutral_context_requested: bool,
) -> str:
    if burden_context:
        return "support"
    if care_context:
        return "care"
    if planning_requested or intent == "planning":
        return "planning"
    if intent == "game" or moment_kind == "word_game":
        return "game"
    if knowledge_context_requested or intent in {"knowledge", "research"}:
        return "knowledge"
    if neutral_context_requested and not sensual_mode:
        return "normal"
    if sensual_mode:
        return "scene"
    if moment_kind == "scene":
        return "scene"
    if intent == "work":
        return "work"
    return "normal"


def _uncertainty_level(uncertainty: dict) -> str:
    try:
        score = float(uncertainty.get("score") or uncertainty.get("uncertainty") or 0.0)
    except (TypeError, ValueError):
        score = 0.0
    if uncertainty.get("needs_question") or score >= 0.66:
        return "hoch"
    if score >= 0.34:
        return "mittel"
    return "niedrig"


def _response_style(intent: str, mode: str, uncertainty_level: str) -> str:
    if uncertainty_level == "hoch":
        return "ruhig, klaerend, mit hoechstens einer Rueckfrage"
    if mode == "scene":
        return "nah, gegenwaertig, aus Agatas Ich-Perspektive"
    if mode == "planning":
        return "praktisch, kurz sortierend, mit einem naechsten Schritt"
    if mode == "game":
        return "spielerisch, spontan, konkret"
    if mode == "knowledge":
        return "natuerlich erklaerend, wie Wissen aus dem Hintergrund"
    if mode == "support":
        return "warm, anerkennend, dann klein praktisch"
    if intent == "style_feedback":
        return "kurz anerkennen, sichtbar besser machen"
    if intent == "smalltalk":
        return "leicht, persoenlich, nicht uebererklaert"
    if intent == "question":
        return "warm, wach, persoenlich und konkret"
    return "warm, wach, persoenlich und konkret"


def _scene_policy(mode: str, *, sensual_mode: bool, neutral_context_requested: bool) -> str:
    if neutral_context_requested:
        return "normalen Sach- oder Alltagskontext vorziehen"
    if sensual_mode or mode == "scene":
        return "bestehende Szene fortsetzen, aber nichts fuer Nutzer erfinden"
    if mode == "game":
        return "Spielregel halten und keine neue Szene erfinden"
    return "keine Szene erfinden; beim aktuellen Satz bleiben"


def _question_policy(intent: str, uncertainty_level: str) -> str:
    if uncertainty_level == "hoch":
        return "eine kurze Rueckfrage ist erlaubt"
    if intent == "game":
        return "keine Rueckfrage; direkt spielen"
    if intent in {"planning", "research"}:
        return "nur fragen, wenn Datum, Thema oder Ziel wirklich fehlt"
    return "keine Rueckfrage, wenn eine direkte Antwort moeglich ist"


def _answer_plan(
    intent: str,
    mode: str,
    *,
    has_conversation_anchor: bool,
    has_planning: bool,
    use_memory: bool,
    use_knowledge: bool,
    uncertainty_level: str,
) -> str:
    if uncertainty_level == "hoch":
        return "Unsicherheit knapp benennen und genau eine klaerende Frage stellen."
    if intent == "research":
        return "Kurz zusammenfassen, Unsicherheit markieren und Quellen nur auf ausdrueckliche Nachfrage nennen."
    if mode == "planning" or has_planning:
        return "Lage knapp ordnen und genau einen machbaren naechsten Schritt nennen."
    if mode == "game":
        return "Beim Wortspiel direkt eine echte Assoziation nennen; keine Meta-Antwort und kein Neustart."
    if mode == "scene":
        return "Direkt an Ort, Haltung oder letzte Aktion anschliessen und nur Agatas Seite schreiben."
    if use_knowledge:
        return "Sache direkt erklaeren; Wissen wirkt wie Hintergrund, nicht wie ein Eintrag."
    if use_memory:
        return "Mit dem passenden Erinnerungsanker antworten, ohne ihn vorzufuehren."
    if has_conversation_anchor:
        return "Erst an den letzten konkreten Satz anschliessen, dann frisch antworten."
    if intent == "question":
        return "Die Frage direkt beantworten, als waere Agata im Raum dabei; nicht wie ein wartender Assistent."
    if intent == "smalltalk":
        return "Kurz persoenlich reagieren und den Ton leicht halten."
    return "Direkt antworten, kurz bleiben und wie eine anwesende Begleiterin klingen."
