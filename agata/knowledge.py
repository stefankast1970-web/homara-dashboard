"""Knowledge helpers for Agata.

Research finds fresh sources. Knowledge keeps compact, sourced notes that can
be reused later without searching again.
"""

from __future__ import annotations

import hashlib
import re

from .validation import normalize_german_search_text


STOPWORDS = {
    "aber",
    "auch",
    "bitte",
    "dass",
    "deine",
    "deinem",
    "deinen",
    "einer",
    "einen",
    "eine",
    "finden",
    "frage",
    "gerade",
    "gibt",
    "habe",
    "ich",
    "ist",
    "kann",
    "kannst",
    "kein",
    "keine",
    "mehr",
    "mir",
    "mit",
    "nicht",
    "noch",
    "oder",
    "sind",
    "recherchiere",
    "sag",
    "sage",
    "suche",
    "such",
    "thema",
    "ueber",
    "uber",
    "und",
    "von",
    "was",
    "welche",
    "welcher",
    "welches",
    "wie",
    "weisst",
    "wissen",
}


def normalize_topic(topic: str) -> str:
    clean = re.sub(r"\s+", " ", str(topic or "")).strip(" \t\r\n:,-?.!")
    return clean[:180]


def topic_key(topic: str) -> str:
    clean = normalize_german_search_text(normalize_topic(topic))
    clean = re.sub(r"[^a-z0-9]+", " ", clean).strip()
    digest = hashlib.sha1(clean.encode("utf-8")).hexdigest()[:14]
    slug = re.sub(r"[^a-z0-9]+", "_", clean).strip("_")[:48] or "wissen"
    return f"{slug}_{digest}"


def compact_summary(summary: str, max_chars: int = 1400) -> str:
    clean = re.sub(r"\s+", " ", str(summary or "")).strip()
    clean = clean.replace("**", "")
    clean = re.sub(r"\[\d+\]", "", clean)
    clean = re.sub(r"\b(?:Kurzfazit|Wichtigste Punkte|Einschaetzung|Einschätzung|Offen):\s*", "", clean, flags=re.I)
    clean = re.sub(r"\bQuellen:\s*.*$", "", clean, flags=re.I).strip()
    clean = re.sub(r"\b(?:Die\s+)?Quellenlage[^.?!]*(?:[.?!]|$)", " ", clean, flags=re.I)
    clean = re.sub(
        r"[^.?!]*\b(?:Quelle|Quellen)\b[^.?!]*\b(?:lesen|gelesen|pruefen|prüfen|wirkt|unabhaengig\w*|unabhängig\w*|sicher\w*|vollstaendig\w*|vollständig\w*)\b[^.?!]*(?:[.?!]|$)",
        " ",
        clean,
        flags=re.I,
    )
    clean = re.sub(
        r"[^.?!]*\b(?:lesen|gelesen|pruefen|prüfen|wirkt|unabhaengig\w*|unabhängig\w*|sicher\w*|vollstaendig\w*|vollständig\w*)\b[^.?!]*\b(?:Quelle|Quellen)\b[^.?!]*(?:[.?!]|$)",
        " ",
        clean,
        flags=re.I,
    )
    clean = re.sub(r"\s+", " ", clean).strip()
    clean = re.sub(r"\s+([.,;:!?])", r"\1", clean)
    return clean[:max_chars].rstrip(" ,;:-")


def source_payload(report: dict, max_sources: int = 6) -> list[dict]:
    sources = []
    for source in report.get("sources", []) if isinstance(report, dict) else []:
        if not isinstance(source, dict) or not source.get("url"):
            continue
        sources.append({
            "title": str(source.get("title") or source.get("url") or "")[:220],
            "url": str(source.get("url") or "")[:600],
            "basis": str(source.get("source_basis") or "fulltext"),
            "engine": str(source.get("engine") or "")[:80],
        })
        if len(sources) >= max_sources:
            break
    return sources


def source_basis(sources: list[dict]) -> str:
    if not sources:
        return "none"
    snippet_count = sum(1 for source in sources if source.get("basis") == "search_snippet")
    if snippet_count == len(sources):
        return "snippet"
    if snippet_count:
        return "mixed"
    return "fulltext"


def confidence_for_sources(sources: list[dict]) -> float:
    basis = source_basis(sources)
    base = {
        "fulltext": 0.84,
        "mixed": 0.74,
        "snippet": 0.62,
    }.get(basis, 0.50)
    return min(0.95, base + min(len(sources), 5) * 0.02)


def entry_from_research(query: str, summary: str, report: dict) -> dict:
    fallback_query = report.get("query") if isinstance(report, dict) else ""
    topic = normalize_topic(query or fallback_query)
    clean_summary = compact_summary(summary)
    sources = source_payload(report)
    if not topic or not clean_summary or not sources:
        return {}
    basis = source_basis(sources)
    return {
        "topic": topic,
        "topic_key": topic_key(topic),
        "summary": clean_summary,
        "sources": sources,
        "source_count": len(sources),
        "source_basis": basis,
        "confidence": confidence_for_sources(sources),
    }


def tokens(text: str) -> set[str]:
    normalized = normalize_german_search_text(text)
    words = set()
    for token in re.findall(r"[a-z0-9_]{3,}", normalized):
        if token not in STOPWORDS:
            words.add(token)
    return words


def _row_get(row, key: str, default=""):
    try:
        value = row[key]
    except (KeyError, IndexError, TypeError):
        value = getattr(row, key, default)
    return default if value is None else value


def score_row(row, prompt_text: str) -> float:
    prompt_tokens = tokens(prompt_text)
    if not prompt_tokens:
        return 0.0
    topic = str(_row_get(row, "topic"))
    summary = str(_row_get(row, "summary"))
    row_tokens = tokens(f"{topic} {summary}")
    overlap = len(prompt_tokens & row_tokens)
    if overlap <= 0:
        return 0.0
    exact_bonus = 2.0 if normalize_german_search_text(topic) in normalize_german_search_text(prompt_text) else 0.0
    confidence = float(_row_get(row, "confidence", 0.0) or 0.0)
    source_bonus = min(int(_row_get(row, "source_count", 0) or 0), 5) * 0.12
    return overlap * 1.7 + exact_bonus + confidence + source_bonus


def pick_relevant(rows, prompt_text: str, limit: int = 4) -> list:
    ranked = [
        (score_row(row, prompt_text), row)
        for row in rows
    ]
    return [row for score, row in sorted(ranked, key=lambda item: item[0], reverse=True) if score >= 2.0][:max(1, min(limit, 8))]


def format_context(rows) -> str:
    lines = []
    for row in rows:
        basis = str(_row_get(row, "source_basis", "unknown"))
        quality = {
            "fulltext": "solide",
            "mixed": "mittel",
            "snippet": "duenn",
        }.get(basis, "unklar")
        researched_at = str(_row_get(row, "last_researched_at", "") or _row_get(row, "updated_at", ""))
        date_hint = f", Stand {researched_at[:10]}" if researched_at else ""
        lines.append(
            f"- Thema: {str(_row_get(row, 'topic'))}. "
            f"Wissen: {str(_row_get(row, 'summary'))} "
            f"Interne Sicherheit: {quality}{date_hint}."
        )
    return "\n".join(lines)
