"""First-pass turn analysis for Agata.

This module is deliberately rule based.  It does not generate a reply; it
decides what kind of turn arrived and whether a direct handler may consume it.
The goal is to stop single keyword routes from swallowing mixed messages.
"""

from __future__ import annotations

import re

from .validation import typo_tolerant_search_text


INTIMATE_MARKERS = (
    "sexy",
    "koerper",
    "brust",
    "brueste",
    "titten",
    "nackt",
    "bett",
    "kuess",
    "kuss",
    "begehre",
    "begehren",
    "verfuehr",
    "hingeb",
    "hemmungslos",
    "gib dich",
    "nimm mich",
    "bin dein",
    "leidenschaft",
    "sex",
    "pussy",
    "muschi",
    "klit",
    "schwanz",
    "reiten",
    "fick",
    "geil",
)

WORK_MARKERS = (
    "homara",
    "code",
    "bug",
    "debug",
    "commit",
    "push",
    "repo",
    "ollama",
    "brain",
    "faden",
    "router",
    "hakt",
    "chatverlauf",
)

CONFIRM_TURNS = {"ja", "ok", "okay", "passt", "genau", "mach", "mach das", "speichern", "loeschen"}
CANCEL_TURNS = {"nein", "no", "abbrechen", "stop", "doch nicht", "cancel", "verwerfen"}

DELETE_MARKERS = ("loesch", "loesche", "loeschen", "entfern", "entferne", "streich", "delete")
CREATE_MARKERS = ("trag", "trage", "eintrag", "erstelle", "leg", "lege", "mach", "blocke", "block mir", "terminier", "speicher")
CALENDAR_MARKERS = (
    "kalender",
    "termin",
    "kalendereintrag",
    "event",
    "freie slots",
    "freier slot",
    "freien slot",
    "freie luecke",
    "freien luecke",
    "kalenderluecke",
    "blocke",
    "fokusblock",
)
TODO_MARKERS = ("todo", "to-do", "to dos", "aufgabe", "aufgaben", "projektplanung", "aufgabenplanung", "lernplan")
TODO_RESCHEDULE_MARKERS = ("verschieb", "verschiebe", "umplan", "neu einsort", "rueber", "liegengeblieben")
SHOPPING_MARKERS = ("einkaufsliste", "einkaufszettel", "besorgen", "einkaufen")
NOTE_MARKERS = ("notier", "notiere", "notiz", "notizen", "merk dir", "merke dir")
RESEARCH_MARKERS = (
    "recherchier",
    "recherchiere",
    "recheriere",
    "recherie",
    "rechere",
    "recherche",
    "such im web",
    "such online",
    "suche online",
    "such quellen",
    "finde quellen",
    "schau im netz",
)
KNOWLEDGE_PATTERNS = (
    r"\bwas\s+ist\b",
    r"\bwas\s+bedeutet\b",
    r"\bwie\s+funktioniert\b",
    r"\bwer\s+ist\b",
    r"\bkennst\s+du\b",
)
WEATHER_MARKERS = ("wetter", "temperatur", "regen", "wind")
DAY_OUTLOOK_PATTERNS = (
    r"\bwie\s+wird\s+(?:mein|der)\s+tag\b",
    r"\bwie\s+sieht\s+(?:mein|der)\s+tag\s+aus\b",
    r"\bwas\s+steht\s+heute\s+an\b",
    r"\bwas\s+liegt\s+heute\s+an\b",
    r"\bwie\s+ist\s+meine\s+tageslage\b",
    r"\btageslage\b",
    r"\btagesausblick\b",
)
TIME_PATTERNS = (
    r"\bwie\s+spaet\b",
    r"\bwie\s+viel\s+uhr\b",
    r"\buhrzeit\b",
    r"\bwelch(?:er|es)?\s+tag\b",
    r"\bwelches\s+datum\b",
)
SCHEDULER_MARKERS = ("weck", "erinner", "sag mir", "sage mir", "wuensch mir", "wunsch mir", "jeden morgen", "morgens")
NORMALIZE_PATTERNS = (
    r"\bnormal(?:er|en)?\s+alltag\b",
    r"\bstell(?:e)?\s+.*\bnormal\b",
    r"\bnormal(?:er|en)?\s+modus\b",
    r"\bzurueck\s+in\s+den\s+normalen\s+modus\b",
)
SUPPORT_MARKERS = ("muede", "mued", "platt", "erschoepft", "fertig", "keine energie", "stress")
GAME_MARKERS = ("spiel", "wort", "assoziation")
WEEKDAY_MARKERS = ("montag", "dienstag", "mittwoch", "donnerstag", "freitag", "samstag", "sonntag", "heute", "morgen", "uebermorgen")

LOCATION_LEARN_PATTERNS = (
    r"\b(?:ich\s+bin|bin)\s+(?:zuhause|zu\s+hause|daheim)\b",
    r"\b(?:das|hier|das\s+hier)\s+ist\s+(?:zuhause|zu\s+hause|daheim)\b",
    r"\b(?:ich\s+bin|bin)\s+bei\s+der\s+arbeit\b",
    r"\b(?:das|hier|das\s+hier)\s+ist\s+(?:arbeit|buero|buro|mein\s+arbeitsplatz)\b",
    r"\b(?:speicher|speichere|merk|merke|lern|lerne)\b.*\b(?:ort|standort|hier|diesen\s+ort|diese\s+stelle)\b",
)

LOCATION_QUERY_PATTERNS = (
    r"\bwo\s+bin\s+ich\b",
    r"\bwo\s+ich\s+bin\b",
    r"\bwo\s+befinde\s+ich\s+mich\b",
    r"\bwelch(?:em|er)?\s+ort\b",
    r"\bmein\s+standort\b",
)

CURRENT_ACTIVITY_PATTERNS = (
    r"\bwas\s+machst\s+du(?:\s+gerade)?\b",
    r"\bwas\s+tust\s+du(?:\s+gerade)?\b",
    r"\bwomit\s+(?:bist\s+du\s+beschaeftigt|beschaeftigst\s+du\s+dich)\b",
    r"\bwo\s+bist\s+du\s+gerade\b",
)

FILLER_TOKENS = {
    "na",
    "hey",
    "hi",
    "hallo",
    "agata",
    "agatha",
    "kleine",
    "kleines",
    "suesse",
    "suesses",
    "suesse",
    "schatz",
    "mein",
    "meine",
    "gerade",
    "mal",
    "doch",
    "erst",
    "erstmal",
    "bitte",
    "schau",
    "schaue",
    "pruef",
    "pruefe",
    "check",
    "schoen",
    "waere",
    "ware",
    "es",
    "und",
    "ja",
    "ok",
    "okay",
}


def analyze(prompt: str, history=None, *, has_pending_action: bool = False) -> dict:
    raw = str(prompt or "").strip()
    search = typo_tolerant_search_text(raw)
    search = re.sub(r"\s+", " ", search).strip(" .!?")
    tokens = re.findall(r"[a-z0-9]+", search)
    intents = _detect_intents(search, raw, has_pending_action)
    primary = _primary_intent(intents, search, has_pending_action)
    scene_mode = _scene_mode(search, intents)
    remainder = _meaningful_remainder(search)
    mixed = _is_mixed_turn(primary, intents, remainder, search)
    direct_allowed = _direct_allowed(primary, intents, scene_mode, mixed, remainder, tokens)
    side_effects = []
    if "place_learn" in intents and primary != "place_learn":
        side_effects.append("learn_place")
    if "place_learn" in intents and primary == "place_learn" and not direct_allowed:
        side_effects.append("learn_place")

    return {
        "raw": raw,
        "search": search,
        "primary_intent": primary,
        "secondary_intents": [intent for intent in intents if intent != primary],
        "intents": intents,
        "scene_mode": scene_mode,
        "direct_reply_allowed": direct_allowed,
        "mixed": mixed,
        "side_effects": side_effects,
        "meaningful_remainder": remainder,
        "token_count": len(tokens),
    }


def allows_direct(analysis: dict | None, intent: str) -> bool:
    if not isinstance(analysis, dict):
        return True
    if analysis.get("primary_intent") != intent:
        return False
    return bool(analysis.get("direct_reply_allowed"))


def has_side_effect(analysis: dict | None, effect: str) -> bool:
    if not isinstance(analysis, dict):
        return False
    return effect in (analysis.get("side_effects") or [])


def format_for_prompt(analysis: dict | None) -> str:
    if not isinstance(analysis, dict):
        return ""
    secondary = ", ".join(analysis.get("secondary_intents") or []) or "keine"
    side_effects = ", ".join(analysis.get("side_effects") or []) or "keine"
    lines = [
        f"- Hauptabsicht: {analysis.get('primary_intent') or 'chat'}",
        f"- Nebenabsichten: {secondary}",
        f"- Szenenmodus: {analysis.get('scene_mode') or 'normal'}",
        f"- Direkte Antwort erlaubt: {'ja' if analysis.get('direct_reply_allowed') else 'nein'}",
        f"- Nebeneffekte vor Antwort: {side_effects}",
    ]
    remainder = str(analysis.get("meaningful_remainder") or "").strip()
    if remainder:
        lines.append(f"- Restinhalt nach Routing-Signalen: {remainder[:220]}")
    return "\n".join(lines)


def _detect_intents(search: str, raw: str, has_pending_action: bool) -> list[str]:
    intents = []
    if has_pending_action and search in CONFIRM_TURNS:
        intents.append("confirm_action")
    if has_pending_action and search in CANCEL_TURNS:
        intents.append("cancel_action")
    if _matches_any(search, LOCATION_QUERY_PATTERNS):
        intents.append("location_query")
    if _matches_any(search, LOCATION_LEARN_PATTERNS):
        intents.append("place_learn")
    if _matches_any(search, CURRENT_ACTIVITY_PATTERNS):
        intents.append("current_activity")
    if _matches_any(search, NORMALIZE_PATTERNS):
        intents.append("normal_mode")
    delete_requested = any(marker in search for marker in DELETE_MARKERS)
    if delete_requested and any(marker in search for marker in TODO_MARKERS):
        intents.append("todo_delete")
    elif delete_requested and (
        any(marker in search for marker in CALENDAR_MARKERS)
        or any(marker in search for marker in WEEKDAY_MARKERS)
    ):
        intents.append("calendar_delete")
    if not delete_requested and _is_todo_reschedule_request(search):
        intents.append("todo_reschedule")
    if not delete_requested and any(marker in search for marker in TODO_MARKERS):
        if any(marker in search for marker in ("projektplanung", "aufgabenplanung", "lernplan", "plane", "planen")):
            intents.append("todo_planning")
        elif any(marker in search for marker in CREATE_MARKERS):
            intents.append("todo_create")
        else:
            intents.append("todo_planning")
    if not delete_requested and any(marker in search for marker in CALENDAR_MARKERS):
        if any(marker in search for marker in CREATE_MARKERS):
            intents.append("calendar_create")
        else:
            intents.append("calendar")
    if any(marker in search for marker in SHOPPING_MARKERS):
        intents.append("shopping_add")
    if any(marker in search for marker in NOTE_MARKERS):
        intents.append("note_append")
    if any(marker in search for marker in SCHEDULER_MARKERS) and re.search(r"\b\d{1,2}(?::|\.)?\d{0,2}\s*(?:uhr)?\b", search):
        intents.append("scheduler_create")
    if any(marker in search for marker in RESEARCH_MARKERS):
        intents.append("research")
    if _matches_any(search, KNOWLEDGE_PATTERNS):
        intents.append("knowledge")
    if any(marker in search for marker in WEATHER_MARKERS):
        intents.append("weather")
    if _matches_any(search, DAY_OUTLOOK_PATTERNS):
        intents.append("daily_outlook")
    if _matches_any(search, TIME_PATTERNS):
        intents.append("time")
    if any(marker in search for marker in SUPPORT_MARKERS):
        intents.append("support")
    if any(marker in search for marker in GAME_MARKERS):
        intents.append("game")
    if any(marker in search for marker in INTIMATE_MARKERS):
        intents.append("intimate_chat")
    if any(marker in search for marker in WORK_MARKERS):
        intents.append("work_debug")
    if "?" in raw and "question" not in intents:
        intents.append("question")
    if not intents:
        intents.append("chat")
    return intents


def _primary_intent(intents: list[str], search: str, has_pending_action: bool) -> str:
    if "confirm_action" in intents:
        return "confirm_action"
    if "cancel_action" in intents:
        return "cancel_action"
    if "intimate_chat" in intents and ("place_learn" in intents or "current_activity" in intents):
        return "intimate_chat"
    for candidate in (
        "normal_mode",
        "calendar_delete",
        "todo_delete",
        "todo_reschedule",
        "calendar_create",
        "todo_create",
        "calendar",
        "todo_planning",
        "shopping_add",
        "note_append",
        "scheduler_create",
        "research",
        "weather",
        "daily_outlook",
        "time",
    ):
        if candidate in intents:
            return candidate
    if "work_debug" in intents:
        return "work_debug"
    for candidate in ("location_query", "place_learn", "current_activity", "knowledge", "intimate_chat", "support", "game", "question"):
        if candidate in intents:
            return candidate
    return intents[0] if intents else "chat"


def _scene_mode(search: str, intents: list[str]) -> str:
    if "work_debug" in intents:
        return "work"
    if any(intent in intents for intent in ("calendar", "calendar_create", "calendar_delete", "todo_planning", "todo_create", "todo_delete", "todo_reschedule", "scheduler_create")):
        return "planning"
    if "intimate_chat" in intents:
        return "intimate"
    if "place_learn" in intents or "location_query" in intents:
        return "context"
    return "normal"


def _meaningful_remainder(search: str) -> str:
    remainder = search
    for pattern in LOCATION_LEARN_PATTERNS + LOCATION_QUERY_PATTERNS + CURRENT_ACTIVITY_PATTERNS:
        remainder = re.sub(pattern, " ", remainder)
    tokens = [
        token
        for token in re.findall(r"[a-z0-9]+", remainder)
        if token not in FILLER_TOKENS and len(token) > 1
    ]
    return " ".join(tokens)


def _is_mixed_turn(primary: str, intents: list[str], remainder: str, search: str) -> bool:
    if len(set(intents)) >= 2 and not (set(intents) <= {"question", primary}):
        return True
    if primary in {"place_learn", "location_query", "current_activity"}:
        if any(marker in search for marker in INTIMATE_MARKERS):
            return True
        return len(remainder.split()) >= 3
    return False


def _direct_allowed(primary: str, intents: list[str], scene_mode: str, mixed: bool, remainder: str, tokens: list[str]) -> bool:
    if primary == "chat":
        return False
    if primary in {
        "confirm_action",
        "cancel_action",
        "normal_mode",
        "calendar_delete",
        "todo_delete",
        "todo_reschedule",
        "calendar_create",
        "todo_create",
        "calendar",
        "todo_planning",
        "shopping_add",
        "note_append",
        "scheduler_create",
        "research",
        "knowledge",
    }:
        return False
    if primary == "daily_outlook":
        return not mixed
    if primary == "intimate_chat":
        return False
    if primary == "work_debug":
        return False
    if primary == "current_activity":
        return not mixed and scene_mode == "normal" and "intimate_chat" not in intents and len(tokens) <= 8
    if primary == "place_learn":
        return not mixed and len(remainder.split()) <= 2
    if primary == "location_query":
        return not mixed and "intimate_chat" not in intents
    return True


def _matches_any(search: str, patterns: tuple[str, ...]) -> bool:
    return any(re.search(pattern, search) for pattern in patterns)

def _is_todo_reschedule_request(search: str) -> bool:
    has_todo_target = any(marker in search for marker in TODO_MARKERS + ("fokus", "focus"))
    if not has_todo_target:
        return False
    if any(marker in search for marker in TODO_RESCHEDULE_MARKERS):
        return True
    return bool(
        re.search(r"\b(?:plan|plane|planst|planen|planung)\w*\b.{0,50}\b(?:um|neu)\b", search)
        or re.search(r"\b(?:um|neu)\b.{0,50}\b(?:plan|plane|planst|planen|planung)\w*\b", search)
    )
