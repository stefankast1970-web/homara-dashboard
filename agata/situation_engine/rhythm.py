"""Daily rhythm detection for Agata's Situation Engine."""

from __future__ import annotations

import re
from datetime import datetime

from agata.validation import normalize_german_search_text


def infer_rhythm(text: str = "", history=None, now: datetime | None = None, temporal: dict | None = None) -> dict:
    search = normalize_german_search_text(text)
    history_text = _history_text(history)
    hour = now.hour if isinstance(now, datetime) else None
    temporal = temporal if isinstance(temporal, dict) else {}
    temporal_primary = str(temporal.get("primary") or "")
    temporal_current = bool(temporal.get("current"))

    if temporal_primary in {"preference", "habitual", "past", "future"} and not temporal_current:
        base = _clock_phase(now)
        if base.get("phase"):
            base["summary"] = f"{base['summary']} Aussage ist {temporal.get('label') or temporal_primary}; daraus keine neue Jetzt-Szene ableiten."
            base["confidence"] = max(float(base.get("confidence") or 0.0), 0.58)
            return base

    sleep_anchor = any(marker in f"{history_text} {search}" for marker in ("gute nacht", "schlaf gut", "bis morgen", "wir haben geschlafen", "geschlafen"))
    wake_words = ("guten morgen", "wach geworden", "aufgewacht", "fruehstueck", "morgens", "heute morgen", "morgen im bett")
    wake_clock_ok = hour is None or 4 <= hour < 11 or any(marker in search for marker in ("guten morgen", "heute morgen", "morgens", "wach geworden", "aufgewacht"))
    if sleep_anchor and any(marker in search for marker in wake_words) and wake_clock_ok:
        return _phase("wake_up", "Aufwachen", "Morgen nach dem Schlaf", 0.88, "verschlafen, warm und aufmerksam", sleep_anchor=True, now=now)
    if any(marker in search for marker in ("wach geworden", "aufgewacht", "guten morgen", "heute morgen")) and any(marker in search for marker in ("bett", "kaffee", "fruehstueck", "morgen", "05:")) and wake_clock_ok:
        return _phase("wake_up", "Aufwachen", "Morgen nach dem Schlaf", 0.84, "verschlafen, warm und aufmerksam", sleep_anchor=sleep_anchor, now=now)
    if any(marker in search for marker in ("gute nacht", "schlaf gut", "wir gehen ins bett", "bis morgen")):
        return _phase("sleep", "Schlafenszeit", "Schlafenszeit; Naehe ruhig parken und morgen wieder anschliessen.", 0.9, "ruhig, warm und kurz", now=now)
    if any(marker in search for marker in ("feierabend", "bin zuhause", "bin zu hause", "nach hause gekommen", "heimgekommen", "gerade zuhause angekommen")):
        return _phase("homecoming", "Ankommen", "Heimkommen; erst ankommen, runterfahren und Lage sortieren.", 0.82, "warm, praktisch und entlastend", now=now)
    if any(marker in search for marker in ("abend", "runterkommen", "sofa", "film", "fernsehen", "muede", "mued", "bett")):
        if hour is None or hour >= 17 or "bett" in search:
            return _phase("wind_down", "Runterkommen", "Abend oder Runterkommen; weniger Druck, mehr ruhige Orientierung.", 0.72, "ruhig, nah und unaufgeregt", now=now)
    if any(marker in search for marker in ("arbeit", "buero", "termin", "todo", "aufgabe", "kalender", "projekt", "fokus")):
        return _phase("day_work", "Tagesfokus", "Arbeits- oder Planungslage; konkret bleiben und offene Schleifen sauber halten.", 0.7, "klar, wach und pragmatisch", now=now)
    return _clock_phase(now)


def _phase(phase: str, label: str, summary: str, confidence: float, tone: str, *, sleep_anchor: bool = False, now: datetime | None = None) -> dict:
    data = {
        "phase": phase,
        "label": label,
        "summary": summary,
        "confidence": round(float(confidence), 3),
        "tone": tone,
        "sleep_anchor": bool(sleep_anchor),
    }
    if isinstance(now, datetime):
        data.update({
            "clock": now.strftime("%H:%M"),
            "date": now.strftime("%Y-%m-%d"),
            "hour": now.hour,
        })
    return data


def _clock_phase(now: datetime | None) -> dict:
    if not isinstance(now, datetime):
        return _phase("", "unklar", "", 0.0, "")
    hour = now.hour
    if 4 <= hour < 10:
        return _phase("morning", "Morgen", "Morgen; Tagesstart, Energie und erster Fokus sind relevant.", 0.48, "wach und warm", now=now)
    if 10 <= hour < 17:
        return _phase("day", "Tag", "Tag; Aufgaben, Kontext und Energie zaehlen.", 0.42, "klar und aufmerksam", now=now)
    if 17 <= hour < 22:
        return _phase("evening", "Abend", "Abend; Tagesreste, Runterkommen und Planung koennen relevant sein.", 0.44, "warm und sortierend", now=now)
    return _phase("night", "Nacht", "Nacht; Ruhe und niedrige Reizlage haben Vorrang.", 0.5, "leise und ruhig", now=now)


def _history_text(history) -> str:
    if not isinstance(history, list):
        return ""
    parts = []
    for item in history[-8:]:
        if isinstance(item, dict):
            parts.append(str(item.get("text") or ""))
    return re.sub(r"\s+", " ", " ".join(parts)).strip().lower()
