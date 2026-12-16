"""Structured results for Agata tool/action handling.

The voice action parser may still prepare the concrete payload, but chat code
should pass around this compact result shape instead of raw reply strings.
"""

from __future__ import annotations

import re


ACTION_META = {
    "calendar_create": ("calendar", "create", True),
    "calendar_bulk_create": ("calendar", "create_many", True),
    "calendar_delete": ("calendar", "delete", True),
    "todo_create": ("todo", "create", True),
    "todo_bulk_create": ("todo", "create_many", True),
    "todo_series_create": ("todo", "create_series", True),
    "todo_delete": ("todo", "delete", True),
    "todo_reschedule": ("todo", "reschedule", True),
    "focus_reschedule": ("todo", "reschedule_focus", True),
    "todo_project_status": ("todo", "set_status", True),
    "shopping_add": ("shopping", "add", True),
    "note_append": ("notes", "append", True),
    "agata_scheduler_create": ("agata_scheduler", "create", True),
    "direct_reply": ("chat", "reply", False),
    "missing": ("unknown", "needs_info", False),
}


def make(
    *,
    status: str,
    domain: str = "",
    action: str = "",
    target: str = "",
    message: str = "",
    payload: dict | None = None,
    requires_confirmation: bool = False,
    error: str = "",
) -> dict:
    return {
        "status": _clean_token(status or "unknown"),
        "domain": _clean_token(domain or "unknown"),
        "action": _clean_token(action or "unknown"),
        "target": _clean(target, 320),
        "message": _clean_message(message, 1800),
        "payload": payload if isinstance(payload, dict) else {},
        "requires_confirmation": bool(requires_confirmation),
        "error": _clean(error, 700),
    }


def for_detected_action(action_data: dict | None, *, description: str = "") -> dict | None:
    if not isinstance(action_data, dict) or not action_data:
        return None
    action_type = str(action_data.get("type") or "")
    tool_action = action_data.get("tool_action") if isinstance(action_data.get("tool_action"), dict) else {}
    if action_type == "missing":
        return make(
            status="needs_info",
            domain=str(tool_action.get("domain") or "unknown"),
            action="clarify",
            message=str(action_data.get("reply") or ""),
            payload=_payload(action_type, tool_action),
        )
    if action_type == "direct_reply":
        return make(
            status="direct_reply",
            domain=str(tool_action.get("domain") or "chat"),
            action="reply",
            message=str(action_data.get("reply") or ""),
            payload=_payload(action_type, tool_action),
        )
    domain, operation, requires_confirmation = meta_for_type(action_type)
    return make(
        status="needs_confirmation" if requires_confirmation else "ready",
        domain=domain,
        action=operation,
        target=description,
        payload=_payload(action_type, tool_action),
        requires_confirmation=requires_confirmation,
    )


def confirmation_result(action_data: dict, *, description: str, message: str) -> dict:
    domain, operation, _requires_confirmation = meta_for_type(str(action_data.get("type") or ""))
    tool_action = action_data.get("tool_action") if isinstance(action_data.get("tool_action"), dict) else {}
    return make(
        status="needs_confirmation",
        domain=domain,
        action=operation,
        target=description,
        message=message,
        payload=_payload(str(action_data.get("type") or ""), tool_action),
        requires_confirmation=True,
    )


def applied(action_data: dict, *, message: str) -> dict:
    domain, operation, _requires_confirmation = meta_for_type(str(action_data.get("type") or ""))
    tool_action = action_data.get("tool_action") if isinstance(action_data.get("tool_action"), dict) else {}
    return make(
        status="applied",
        domain=domain,
        action=operation,
        target=message,
        message=message,
        payload=_payload(str(action_data.get("type") or ""), tool_action),
    )


def failed(action_data: dict | None, *, message: str, error: str = "") -> dict:
    action_type = str((action_data or {}).get("type") or "")
    tool_action = (action_data or {}).get("tool_action") if isinstance((action_data or {}).get("tool_action"), dict) else {}
    domain, operation, _requires_confirmation = meta_for_type(action_type)
    return make(
        status="failed",
        domain=domain,
        action=operation,
        message=message,
        payload=_payload(action_type, tool_action),
        error=error,
    )


def cancelled(*, had_action: bool) -> dict:
    return make(
        status="cancelled" if had_action else "ignored",
        domain="pending",
        action="cancel",
        message="Okay, ich verwerfe den Vorschlag. Nichts gespeichert." if had_action else "",
    )


def format_for_chat(result: dict | None) -> str:
    if not isinstance(result, dict):
        return ""
    return str(result.get("message") or "").strip()


def format_for_prompt(result: dict | None) -> str:
    if not isinstance(result, dict) or not result:
        return ""
    lines = [
        "Action Result:",
        f"- Status: {result.get('status') or 'unknown'}.",
        f"- Domaene: {result.get('domain') or 'unknown'}.",
        f"- Aktion: {result.get('action') or 'unknown'}.",
        f"- Bestaetigung noetig: {'ja' if result.get('requires_confirmation') else 'nein'}.",
    ]
    if result.get("target"):
        lines.append(f"- Ziel: {_clean(result.get('target'), 240)}")
    if result.get("error"):
        lines.append(f"- Fehler: {_clean(result.get('error'), 240)}")
    return "\n".join(lines)


def meta_for_type(action_type: str) -> tuple[str, str, bool]:
    return ACTION_META.get(str(action_type or ""), ("homara", str(action_type or "action") or "action", True))


def _payload(action_type: str, tool_action: dict | None = None) -> dict:
    payload = {"raw_action_type": str(action_type or "")}
    if isinstance(tool_action, dict) and tool_action:
        payload["tool_action"] = dict(tool_action)
    return payload


def _clean(value, limit: int = 240) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip()[:limit]


def _clean_message(value, limit: int = 1800) -> str:
    text = str(value or "").replace("\r\n", "\n").replace("\r", "\n")
    lines = [re.sub(r"[ \t]+", " ", line).strip() for line in text.split("\n")]
    clean = "\n".join(lines)
    clean = re.sub(r"\n{3,}", "\n\n", clean).strip()
    return clean[:limit].rstrip()


def _clean_token(value: str) -> str:
    token = re.sub(r"[^a-z0-9_]+", "_", str(value or "").lower()).strip("_")
    return token or "unknown"
