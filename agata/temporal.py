"""Temporal interpretation for Agata turns.

This module answers one small question before scene logic runs: is Nutzer
talking about now, earlier, later, or a stable preference?
"""

from __future__ import annotations

import re
from datetime import datetime

from agata.validation import normalize_german_search_text


WEEKDAYS_DE = ("Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag")


def analyze(prompt: str = "", *, history=None, now: datetime | None = None) -> dict:
    raw = re.sub(r"\s+", " ", str(prompt or "")).strip()
    search = normalize_german_search_text(raw)
    markers: list[str] = []

    preference = _has_any(search, (
        "ich mag",
        "ich liebe",
        "ich bevorzuge",
        "weisst du was ich mag",
        "weißt du was ich mag",
        "weiss du was ich mag",
        "was ich mag",
        "mein lieblings",
        "ich stehe auf",
        "mir gefaellt",
        "mir gefallt",
        "ich haette gern",
        "ich hatte gern",
    ))
    habitual = _has_any(search, (
        "normalerweise",
        "meistens",
        "oft",
        "immer wenn",
        "jeden morgen",
        "jeden abend",
        "grundsaetzlich",
        "grundsatzlich",
        "generell",
        "in zukunft",
    ))
    sleep_transition = _has_any(search, (
        "gute nacht",
        "schlaf gut",
        "wir gehen ins bett",
        "schlafen gehen",
        "bis morgen",
    ))
    correction = _has_any(search, (
        "stimmt nicht",
        "das stimmt nicht",
        "falsch",
        "korrektur",
        "korrigier",
        "war vorher",
        "nicht mehr",
        "jetzt wieder",
    ))
    past = _has_any(search, (
        "war vorher",
        "vorher",
        "vorhin",
        "gestern",
        "damals",
        "frueher",
        "fruher",
        "letzte woche",
        "letzten monat",
        "gerade eben",
        "ist tot",
        "war tot",
    ))
    future = _has_future(search)
    explicit_current = _has_current_signal(search)
    scene_now = explicit_current or _has_current_scene_anchor(search)

    if preference:
        markers.append("preference")
    if habitual:
        markers.append("habitual")
    if sleep_transition:
        markers.append("sleep_transition")
    if correction:
        markers.append("correction")
    if past:
        markers.append("past")
    if future:
        markers.append("future")
    if scene_now:
        markers.append("current")

    primary = "unknown"
    current = bool(scene_now)
    if sleep_transition:
        primary = "current"
        current = True
    elif correction:
        primary = "correction"
    elif preference:
        primary = "preference"
        current = bool(scene_now and explicit_current)
    elif habitual:
        primary = "habitual"
        current = bool(scene_now and explicit_current)
    elif past:
        primary = "past"
        current = False
    elif future:
        primary = "future"
        current = False
    elif scene_now:
        primary = "current"
    elif raw:
        primary = "present_chat"

    daypart = _daypart(now)
    instruction = _instruction(primary, current)
    label = {
        "correction": "Korrektur / neuer Stand",
        "preference": "Vorliebe",
        "habitual": "Gewohnheit",
        "past": "Vergangenheit",
        "future": "Zukunft / spaeter",
        "current": "aktuelle Gegenwart",
        "present_chat": "aktueller Chatimpuls",
        "unknown": "unklar",
    }.get(primary, primary)

    return {
        "source": "temporal_v1",
        "primary": primary,
        "label": label,
        "current": bool(current),
        "past": bool(past),
        "future": bool(future),
        "habitual": bool(habitual),
        "preference": bool(preference),
        "correction": bool(correction),
        "markers": markers[:8],
        "clock": now.strftime("%H:%M") if isinstance(now, datetime) else "",
        "date": now.strftime("%Y-%m-%d") if isinstance(now, datetime) else "",
        "weekday": WEEKDAYS_DE[now.weekday()] if isinstance(now, datetime) else "",
        "daypart": daypart,
        "summary": _summary(label, current, daypart),
        "instruction": instruction,
    }


def format_for_prompt(temporal: dict | None) -> str:
    if not isinstance(temporal, dict):
        return ""
    clock = str(temporal.get("clock") or "").strip()
    date = str(temporal.get("date") or "").strip()
    weekday = str(temporal.get("weekday") or "").strip()
    daypart = str(temporal.get("daypart") or "").strip()
    time_label = "nicht sicher bekannt"
    if clock and date:
        time_label = f"{weekday}, {date}, {clock} Uhr ({daypart})".strip()
    lines = [
        "Zeit-Sinn:",
        f"- HOMARA-Zeit: {time_label}.",
        f"- Nutzers Aussage-Zeit: {temporal.get('label') or 'unklar'}; Jetzt-Szene: {'ja' if temporal.get('current') else 'nein'}.",
        f"- Marker: {', '.join(temporal.get('markers') or []) or 'keine'}.",
        f"- Regel: {temporal.get('instruction') or 'Zeit nicht raten.'}",
    ]
    return "\n".join(lines)


def _has_any(search: str, markers: tuple[str, ...]) -> bool:
    return any(marker in search for marker in markers)


def _has_future(search: str) -> bool:
    if _has_any(search, ("spaeter", "nachher", "gleich", "demnaechst", "irgendwann", "heute abend")):
        return True
    if "morgen" in search and not _has_any(search, ("guten morgen", "heute morgen", "morgens", "morgenroutine")):
        return True
    return False


def _has_current_signal(search: str) -> bool:
    if _has_any(search, ("jetzt", "gerade", "aktuell", "im moment", "momentan", "heute")):
        return True
    return bool(re.search(r"\b(?:ich|wir|du)\s+(?:bin|bist|sind|sitze|sitzt|sitzen|liege|liegst|liegen|stehe|stehst|stehen)\b", search))


def _has_current_scene_anchor(search: str) -> bool:
    markers = (
        "wir sitzen",
        "wir liegen",
        "wir stehen",
        "ich sitze",
        "ich liege",
        "ich stehe",
        "du sitzt",
        "du liegst",
        "du stehst",
        "ich bin zuhause",
        "ich bin zu hause",
        "bin zuhause",
        "bin zu hause",
        "auf dem sofa",
        "auf der couch",
        "im bett",
        "bei mir auf dem schoss",
        "auf meinem schoss",
        "am bildschirm",
    )
    return _has_any(search, markers)


def _daypart(now: datetime | None) -> str:
    if not isinstance(now, datetime):
        return ""
    hour = now.hour
    if 5 <= hour < 10:
        return "Morgen"
    if 10 <= hour < 12:
        return "Vormittag"
    if 12 <= hour < 14:
        return "Mittag"
    if 14 <= hour < 18:
        return "Nachmittag"
    if 18 <= hour < 22:
        return "Abend"
    return "Nacht"


def _summary(label: str, current: bool, daypart: str) -> str:
    parts = [label]
    if daypart:
        parts.append(f"Tageszeit: {daypart}")
    parts.append("laufende Szene" if current else "keine neue Jetzt-Szene")
    return "; ".join(parts)


def _instruction(primary: str, current: bool) -> str:
    if primary == "preference":
        return "Als Vorliebe behandeln und nicht als aktuelle Handlung ausspielen, ausser Nutzer setzt ausdruecklich jetzt/gerade."
    if primary == "habitual":
        return "Als Gewohnheit oder allgemeines Muster behandeln, nicht automatisch als aktuelle Szene."
    if primary == "past":
        return "Als Vergangenheit oder Korrektur behandeln; alte Szene nicht in die Gegenwart ziehen."
    if primary == "future":
        return "Als spaeteren Zeitpunkt behandeln; noch nicht behaupten, dass es jetzt passiert."
    if primary == "correction":
        return "Nutzers neuen Stand uebernehmen und widersprechende alte Annahmen verwerfen."
    if current:
        return "Als aktuellen Stand nutzen, aber nur genannte Details setzen."
    return "Direkt auf den Chatimpuls antworten und Zeit, Ort oder Handlung nicht raten."
