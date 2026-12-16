"""Confidence-state helpers for the Situation Engine."""

from __future__ import annotations

import re


BUCKETS = ("confirmed", "inferred", "stale", "missing")


def default_confidence_state() -> dict:
    return {bucket: [] for bucket in BUCKETS}


def normalize_confidence_state(value: dict | None) -> dict:
    state = default_confidence_state()
    if not isinstance(value, dict):
        return state
    for bucket in BUCKETS:
        raw_items = value.get(bucket)
        if not isinstance(raw_items, list):
            continue
        state[bucket] = [_normalize_item(item) for item in raw_items if _normalize_item(item)][:12]
    return state


def evidence(field: str, value: str, *, source: str = "", confidence: float = 0.5, reason: str = "") -> dict:
    clean = {
        "field": _clean(field, 80),
        "value": _clean(value, 220),
        "source": _clean(source, 80),
        "confidence": _clamp(confidence),
        "reason": _clean(reason, 220),
    }
    return clean if clean["field"] and clean["value"] else {}


def add_unique(state: dict, bucket: str, item: dict) -> None:
    if bucket not in BUCKETS or not isinstance(item, dict) or not item.get("field"):
        return
    items = state.setdefault(bucket, [])
    signature = (item.get("field"), item.get("value"), item.get("source"))
    if any((old.get("field"), old.get("value"), old.get("source")) == signature for old in items):
        return
    items.append(item)
    del items[12:]


def format_confidence_state(value: dict | None) -> str:
    state = normalize_confidence_state(value)
    lines = ["Confidence State:"]
    labels = {
        "confirmed": "Bestaetigt",
        "inferred": "Abgeleitet",
        "stale": "Veraltet",
        "missing": "Fehlt",
    }
    for bucket in BUCKETS:
        items = state.get(bucket) or []
        if not items:
            lines.append(f"- {labels[bucket]}: nichts")
            continue
        rendered = []
        for item in items[:6]:
            reason = f" ({item['reason']})" if item.get("reason") else ""
            rendered.append(f"{item.get('field')}: {item.get('value')}{reason}")
        lines.append(f"- {labels[bucket]}: " + "; ".join(rendered))
    return "\n".join(lines)


def _normalize_item(item) -> dict:
    if not isinstance(item, dict):
        return {}
    return evidence(
        item.get("field") or "",
        item.get("value") or "",
        source=item.get("source") or "",
        confidence=item.get("confidence") if item.get("confidence") is not None else 0.5,
        reason=item.get("reason") or "",
    )


def _clean(value, limit: int) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip()[:limit]


def _clamp(value) -> float:
    try:
        return round(max(0.0, min(1.0, float(value))), 3)
    except (TypeError, ValueError):
        return 0.0
