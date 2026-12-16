"""Action ledger helpers for Agata's tool truth.

The ledger separates "Agata noticed/prepared/asked" from "HOMARA really did
the thing".  It stays compact so prompts can use it without turning into logs.
"""

from __future__ import annotations

import re
from datetime import datetime


DONE_STATUSES = {"applied", "direct_reply"}
OPEN_STATUSES = {"needs_info", "needs_confirmation", "ready"}
FAILED_STATUSES = {"failed", "cancelled", "ignored"}


def build_entry(
    result: dict | None,
    *,
    prompt: str = "",
    source: str = "",
    turn_id: str | None = None,
    now: str | None = None,
) -> dict:
    result = result if isinstance(result, dict) else {}
    payload = result.get("payload") if isinstance(result.get("payload"), dict) else {}
    status = _token(result.get("status") or "unknown")
    domain = _token(result.get("domain") or "unknown")
    action = _token(result.get("action") or "unknown")
    return {
        "turn_id": _clean(turn_id or "", 120),
        "source": _clean(source or "voice_action", 80),
        "status": status,
        "domain": domain,
        "action": action,
        "target": _clean(result.get("target"), 320),
        "message": _clean_message(result.get("message"), 1200),
        "payload": dict(payload),
        "requires_confirmation": bool(result.get("requires_confirmation")),
        "error": _clean(result.get("error"), 700),
        "prompt": _clean(prompt, 500),
        "truth": truth_label(status),
        "created_at": now or datetime.now().isoformat(timespec="seconds"),
    }


def result_from_entry(entry: dict | None) -> dict | None:
    if not isinstance(entry, dict) or not entry:
        return None
    return {
        "status": _token(entry.get("status") or "unknown"),
        "domain": _token(entry.get("domain") or "unknown"),
        "action": _token(entry.get("action") or "unknown"),
        "target": _clean(entry.get("target"), 320),
        "message": _clean_message(entry.get("message"), 1200),
        "payload": entry.get("payload") if isinstance(entry.get("payload"), dict) else {},
        "requires_confirmation": bool(entry.get("requires_confirmation")),
        "error": _clean(entry.get("error"), 700),
        "ledger_id": entry.get("id"),
        "ledger_created_at": entry.get("created_at"),
    }


def is_applied(value: dict | None) -> bool:
    if not isinstance(value, dict):
        return False
    return _token(value.get("status") or "") == "applied"


def truth_label(status: str) -> str:
    clean = _token(status)
    if clean == "applied":
        return "wirklich ausgefuehrt"
    if clean == "direct_reply":
        return "direkt beantwortet, keine Datenaktion"
    if clean == "needs_confirmation":
        return "nur vorbereitet, Bestaetigung offen"
    if clean == "needs_info":
        return "Rueckfrage offen, nichts erledigt"
    if clean == "ready":
        return "bereit, aber noch nicht ausgefuehrt"
    if clean == "failed":
        return "fehlgeschlagen, nichts als erledigt behaupten"
    if clean == "cancelled":
        return "abgebrochen, nichts erledigt"
    if clean == "ignored":
        return "ignoriert, keine Aktion"
    return "unklar, nicht als erledigt behaupten"


def format_for_prompt(entries: list[dict] | None) -> str:
    clean_entries = [entry for entry in entries or [] if isinstance(entry, dict)]
    if not clean_entries:
        return ""
    lines = [
        "Action Ledger / Tool-Wahrheit:",
        "- Grundregel: Nur Status applied bedeutet, dass HOMARA wirklich etwas geaendert hat.",
        "- needs_info und needs_confirmation sind offen; failed/cancelled/ignored sind nicht erledigt.",
    ]
    for entry in clean_entries[:5]:
        target = _clean(entry.get("target") or entry.get("message") or entry.get("prompt"), 180)
        suffix = f"; Ziel: {target}" if target else ""
        lines.append(
            f"- {entry.get('created_at') or '?'}: {entry.get('domain') or 'unknown'}."
            f"{entry.get('action') or 'unknown'} -> {entry.get('status') or 'unknown'} "
            f"({entry.get('truth') or truth_label(str(entry.get('status') or ''))}){suffix}."
        )
        if entry.get("error"):
            lines.append(f"  Fehler: {_clean(entry.get('error'), 180)}")
    return "\n".join(lines)


def _token(value) -> str:
    token = re.sub(r"[^a-z0-9_]+", "_", str(value or "").lower()).strip("_")
    return token or "unknown"


def _clean(value, limit: int = 240) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip()[:limit]


def _clean_message(value, limit: int = 1200) -> str:
    text = str(value or "").replace("\r\n", "\n").replace("\r", "\n")
    lines = [re.sub(r"[ \t]+", " ", line).strip() for line in text.split("\n")]
    clean = "\n".join(lines)
    clean = re.sub(r"\n{3,}", "\n\n", clean).strip()
    return clean[:limit].rstrip()
