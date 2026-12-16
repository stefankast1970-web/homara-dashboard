from __future__ import annotations
from dataclasses import dataclass
from datetime import date, timedelta
from typing import List, Dict
from db import get_conn

GESTALTEND_KEYS = ("projekt", "kreativ", "koerper")
REAKTIV_KEYS    = ("operativ", "reaktiv")

@dataclass
class Metrics:
    day: str
    index_today: float
    index_7d: float
    index_30d: float
    reactive_ratio_14d: float
    streak_no_kreativ_days: int
    streak_no_projekt_days: int

def _compute_index(rows: List[dict]) -> float:
    if not rows:
        return 0.0
    gestaltend = 0
    reaktiv = 0
    total = 0
    for r in rows:
        g = sum(int(r[k]) for k in GESTALTEND_KEYS)
        rr = sum(int(r[k]) for k in REAKTIV_KEYS)
        gestaltend += g
        reaktiv += rr
        total += (g + rr)
    if total == 0:
        return 0.0
    return (gestaltend - reaktiv) / total * 100.0

def _fetch_range(days_back: int) -> List[dict]:
    today = date.today()
    start = (today - timedelta(days=days_back-1)).isoformat()
    end = today.isoformat()
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM daily_log WHERE day BETWEEN ? AND ? ORDER BY day ASC",
            (start, end)
        ).fetchall()
    return [dict(r) for r in rows]

def _reactive_ratio(rows: List[dict]) -> float:
    if not rows:
        return 0.0
    reaktiv = sum(sum(int(r[k]) for k in REAKTIV_KEYS) for r in rows)
    total = sum(
        sum(int(r[k]) for k in GESTALTEND_KEYS) + sum(int(r[k]) for k in REAKTIV_KEYS)
        for r in rows
    )
    return (reaktiv / total) if total else 0.0

def _streak_no(key: str, max_days: int = 60) -> int:
    # zählt rückwärts: wie viele Tage am Stück war key == 0 (oder kein Eintrag)
    today = date.today()
    with get_conn() as conn:
        # hole bis max_days zurück
        start = (today - timedelta(days=max_days-1)).isoformat()
        rows = conn.execute(
            "SELECT day, COALESCE(%s, 0) AS v FROM daily_log WHERE day BETWEEN ? AND ? ORDER BY day DESC"
            % key,
            (start, today.isoformat())
        ).fetchall()
    streak = 0
    # wenn Tage fehlen, zählen wir sie als 0 (pflegeleicht, aber streng). Alternativ: ignorieren.
    seen_days = {r["day"]: int(r["v"]) for r in rows}
    for i in range(max_days):
        d = (today - timedelta(days=i)).isoformat()
        v = seen_days.get(d, 0)
        if v == 0:
            streak += 1
        else:
            break
    return streak

def build_metrics() -> Metrics:
    day = date.today().isoformat()
    rows_7 = _fetch_range(7)
    rows_30 = _fetch_range(30)
    rows_14 = _fetch_range(14)

    # today row
    today_row = None
    if rows_30:
        for r in rows_30[::-1]:
            if r["day"] == day:
                today_row = r
                break

    index_today = _compute_index([today_row]) if today_row else 0.0
    index_7d = _compute_index(rows_7)
    index_30d = _compute_index(rows_30)

    return Metrics(
        day=day,
        index_today=round(index_today, 1),
        index_7d=round(index_7d, 1),
        index_30d=round(index_30d, 1),
        reactive_ratio_14d=round(_reactive_ratio(rows_14), 3),
        streak_no_kreativ_days=_streak_no("kreativ", 60),
        streak_no_projekt_days=_streak_no("projekt", 60),
    )