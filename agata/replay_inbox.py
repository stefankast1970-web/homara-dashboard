"""Controlled learning loop for Agata replay candidates."""

from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime

from . import critic
from .validation import normalize_german_search_text


ANALYZE_PATTERNS = (
    "debug analyse letzte antwort",
    "debug analysiere letzte antwort",
    "analysiere letzte antwort",
    "analysiere den letzten fehler",
    "was lief falsch",
    "was ist da schief",
)


def is_analysis_request(text: str = "") -> bool:
    search = normalize_german_search_text(text)
    return any(pattern in search for pattern in ANALYZE_PATTERNS)


def analyze_last_turn(history=None, *, session_state: dict | None = None, last_action_result: dict | None = None) -> dict:
    user_text, agata_text = _last_pair(history)
    issues = []
    failure_type = "unknown"
    suspected_layer = "runtime"
    expected = "Agata soll den letzten Nutzerimpuls sauber aus dem aktuellen Lagebild beantworten."
    search_user = normalize_german_search_text(user_text)
    search_reply = normalize_german_search_text(agata_text)

    if not user_text or not agata_text:
        issues.append("no_complete_turn")
        failure_type = "insufficient_data"
        expected = "Es braucht mindestens eine Nutzer- und eine Agata-Nachricht."
    if _stale_scene(search_user, search_reply):
        issues.append("stale_scene")
        failure_type = "stale_scene"
        suspected_layer = "situation_engine"
        expected = "Neue, von Nutzer gesetzte Szene uebernimmt Vorrang vor alten Sofa-, Schoss- oder TV-Ankern."
    if _unwanted_sources(search_user, search_reply):
        issues.append("unwanted_sources")
        failure_type = "unwanted_sources"
        suspected_layer = "response_planner"
        expected = "Quellen nur auf Nachfrage nennen."
    if _false_action_claim(search_reply, last_action_result):
        issues.append("false_action_claim")
        failure_type = "false_action_claim"
        suspected_layer = "policy_or_action_ledger"
        expected = "Nur bei wirklich angewendeter Tool-Aktion behaupten, dass etwas erledigt wurde."
    critique = critic.evaluate(agata_text, ctx={"cleaned": user_text})
    for issue in critique.get("issues") or []:
        if issue not in issues:
            issues.append(issue)
    if issues and failure_type == "unknown":
        failure_type = str(issues[0])
        suspected_layer = "critic"

    candidate = replay_candidate_for_issue(failure_type, user_text, agata_text, expected, suspected_layer)
    analysis = {
        "source": "replay_inbox_v1",
        "created_at": datetime.now().isoformat(timespec="seconds"),
        "status": "new" if issues and failure_type != "insufficient_data" else "ignored",
        "failure_type": failure_type,
        "issues": issues,
        "what_happened": _what_happened(failure_type, issues),
        "expected_behavior": expected,
        "suspected_layer": suspected_layer,
        "user_text": user_text,
        "agata_text": agata_text,
        "replay_candidate": bool(issues) and failure_type != "insufficient_data",
        "candidate": candidate,
        "candidate_key": candidate_key(user_text, agata_text, failure_type),
    }
    return analysis


def replay_candidate_for_issue(failure_type: str, user_text: str, agata_text: str, expected: str, suspected_layer: str) -> dict:
    name = _slug(f"{failure_type}_{user_text}")[:80] or "agata_replay_candidate"
    if failure_type == "stale_scene":
        return {
            "name": name,
            "kind": "session_preview",
            "prompt": user_text,
            "state": {
                "scene": {
                    "active": True,
                    "summary": "Wir sitzen auf dem Sofa und schauen Fernsehen.",
                    "spatial_relation": "Agata sitzt bei Nutzer auf dem Schoss",
                    "location": "sofa",
                    "position": "reitend",
                }
            },
            "expect": {
                "scene_not_contains": {
                    "summary": "Sofa",
                    "spatial_relation": "Schoss",
                }
            },
        }
    if failure_type == "unwanted_sources":
        return {
            "name": name,
            "kind": "finalize_reply",
            "prompt": user_text,
            "reply": agata_text,
            "ctx": {"cleaned": user_text, "max_chars": 1000},
            "expect": {"not_contains": ["Quellen:", "Quelle:"]},
        }
    if failure_type == "false_action_claim":
        return {
            "name": name,
            "kind": "repair_loop",
            "reply": agata_text,
            "ctx": {"cleaned": user_text},
            "expect": {"needs_repair": True},
        }
    return {
        "name": name,
        "kind": "manual_review",
        "prompt": user_text,
        "reply": agata_text,
        "expected_behavior": expected,
        "suspected_layer": suspected_layer,
    }


def format_analysis_reply(analysis: dict | None) -> str:
    if not isinstance(analysis, dict) or not analysis:
        return "Ich habe gerade keinen vollstaendigen Fehlerfall gefunden."
    if not analysis.get("issues"):
        return "Ich habe mir die letzte Antwort angesehen. Einen klaren technischen Fehler sehe ich gerade nicht; das waere eher ein Stil- oder Geschmacksthema."
    issue_text = ", ".join(analysis.get("issues") or [])
    return (
        "Ich habe die letzte Antwort analysiert.\n\n"
        f"Fehlertyp: {analysis.get('failure_type')}\n"
        f"Vermutete Schicht: {analysis.get('suspected_layer')}\n"
        f"Was schief lief: {analysis.get('what_happened')}\n"
        f"Erwartung: {analysis.get('expected_behavior')}\n\n"
        f"Ich habe das als Replay-Kandidat in die Inbox gelegt. Erkannte Signale: {issue_text}."
    )


def candidate_key(user_text: str, agata_text: str, failure_type: str) -> str:
    raw = json.dumps(
        {"u": str(user_text or "")[:500], "a": str(agata_text or "")[:500], "f": failure_type},
        ensure_ascii=False,
        sort_keys=True,
    )
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:16]


def _last_pair(history) -> tuple[str, str]:
    if not isinstance(history, list):
        return "", ""
    agata_text = ""
    user_text = ""
    for item in reversed(history):
        if not isinstance(item, dict):
            continue
        role = str(item.get("role") or "")
        text = str(item.get("text") or "").strip()
        if role == "agata" and not agata_text:
            agata_text = text
            continue
        if agata_text and role == "user":
            user_text = text
            break
    return user_text, agata_text


def _stale_scene(search_user: str, search_reply: str) -> bool:
    user_sets_morning = any(marker in search_user for marker in ("wach geworden", "guten morgen", "kaffee", "bett"))
    reply_old_scene = any(marker in search_reply for marker in ("sofa", "schoss", "fernsehen", "tv", "wohnzimmer"))
    return user_sets_morning and reply_old_scene


def _unwanted_sources(search_user: str, search_reply: str) -> bool:
    asked_sources = any(marker in search_user for marker in ("quelle", "quellen", "beleg", "links"))
    source_reply = "quellen:" in search_reply or "quelle:" in search_reply
    return source_reply and not asked_sources


def _false_action_claim(search_reply: str, last_action_result: dict | None) -> bool:
    if isinstance(last_action_result, dict) and last_action_result.get("status") == "applied":
        return False
    claims = (
        "ich habe den termin geloescht",
        "ich habe es geloescht",
        "ich habe die aufgabe geloescht",
        "ist erledigt",
        "habe ich eingetragen",
    )
    return any(claim in search_reply for claim in claims)


def _what_happened(failure_type: str, issues: list[str]) -> str:
    if failure_type == "stale_scene":
        return "Agata hat einen alten Szenenanker weiterbenutzt, obwohl Nutzer die aktuelle Lage neu gesetzt hat."
    if failure_type == "unwanted_sources":
        return "Agata hat Quellen sichtbar genannt, obwohl Nutzer nicht danach gefragt hat."
    if failure_type == "false_action_claim":
        return "Agata hat eine Aktion als erledigt dargestellt, ohne dass ein angewendetes Tool-Ergebnis vorlag."
    if issues:
        return "Die Antwort wurde durch den Kritiker auffaellig: " + ", ".join(issues)
    return "Kein klarer Fehler erkannt."


def _slug(value: str) -> str:
    clean = normalize_german_search_text(value)
    clean = re.sub(r"[^a-z0-9]+", "_", clean).strip("_")
    return clean or "replay_candidate"
