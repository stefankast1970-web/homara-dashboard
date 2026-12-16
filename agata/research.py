"""Small research layer for Agata.

The module deliberately does not know anything about Flask or Ollama.  It
turns a topic into search results, readable source snippets and a prompt that
the app can pass to the local model.
"""

from __future__ import annotations

from dataclasses import dataclass
from html.parser import HTMLParser
import html
import ipaddress
import re
from urllib.parse import urlparse

import requests

from .validation import normalize_german_search_text


USER_AGENT = "HOMARA-Agata-Research/0.1"
DEFAULT_TIMEOUT = 8
MAX_SOURCE_CHARS = 2600


@dataclass
class ResearchConfig:
    searxng_url: str = ""
    max_results: int = 8
    max_sources: int = 4
    language: str = "de-DE"
    categories: str = "general"
    timeout: int = DEFAULT_TIMEOUT


class _ReadableHTMLParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.skip_depth = 0

    def handle_starttag(self, tag, attrs):
        if tag.lower() in {"script", "style", "noscript", "svg", "nav", "footer"}:
            self.skip_depth += 1
        if tag.lower() in {"p", "br", "li", "h1", "h2", "h3", "article", "section"}:
            self.parts.append(" ")

    def handle_endtag(self, tag):
        if tag.lower() in {"script", "style", "noscript", "svg", "nav", "footer"} and self.skip_depth:
            self.skip_depth -= 1
        if tag.lower() in {"p", "li", "h1", "h2", "h3"}:
            self.parts.append(" ")

    def handle_data(self, data):
        if not self.skip_depth:
            self.parts.append(data)

    def text(self) -> str:
        clean = html.unescape(" ".join(self.parts))
        clean = re.sub(r"\s+", " ", clean).strip()
        return clean


def is_research_request(text: str) -> bool:
    search = normalize_german_search_text(text)
    patterns = (
        "recherchiere",
        "recherchier",
        "recheriere",
        "recherie",
        "recherche",
        "rechere",
        "recherchei",
        "such mal",
        "suche mal",
        "such bitte",
        "suche bitte",
        "finde quellen",
        "such quellen",
        "suche quellen",
        "was findet man zu",
        "google mal",
        "schau mal im netz",
        "schau im netz",
    )
    return any(pattern in search for pattern in patterns)


def wants_source_output(text: str) -> bool:
    search = normalize_german_search_text(text)
    patterns = (
        "mit quellen",
        "inkl quellen",
        "inklusive quellen",
        "quellenangaben",
        "quellen anzeigen",
        "quellen ausgeben",
        "welche quellen",
        "zeig quellen",
        "zeige quellen",
        "nenn quellen",
        "nenne quellen",
        "links dazu",
        "mit links",
        "urls",
        "url",
        "belege",
        "mit belegen",
        "nachweise",
        "mit nachweisen",
        "woher hast du",
    )
    return any(pattern in search for pattern in patterns)


def extract_query(text: str) -> str:
    clean = re.sub(r"\s+", " ", str(text or "")).strip()
    if not clean:
        return ""
    replacements = (
        r"^agata[, ]+",
        r"^bitte\s+",
        r"^kannst du\s+",
        r"^koenntest du\s+",
        r"^k(?:oe|\u00f6)nntest du\s+",
        r"^recherchiere(?:\s+mal|\s+bitte)?\s*",
        r"^recherchier(?:e)?(?:\s+mal|\s+bitte)?\s*",
        r"^recheriere(?:\s+mal|\s+bitte)?\s*",
        r"^recherie(?:\s+mal|\s+bitte)?\s*",
        r"^recherche(?:\s+mal|\s+bitte)?\s*",
        r"^rechere(?:\s+mal|\s+bitte)?\s*",
        r"^recherchei(?:\s+mal|\s+bitte)?\s*",
        r"^such(?:e)?(?:\s+mal|\s+bitte)?(?:\s+nach)?\s*",
        r"^finde\s+quellen\s+(?:zu|ueber|\u00fcber)?\s*",
        r"^such(?:e)?\s+quellen\s+(?:zu|ueber|\u00fcber)?\s*",
        r"^was\s+findet\s+man\s+zu\s*",
        r"^google\s+mal\s*",
        r"^schau\s+(?:mal\s+)?(?:im\s+netz|online)\s+(?:nach|zu)?\s*",
    )
    query = clean
    for pattern in replacements:
        query = re.sub(pattern, "", query, flags=re.I).strip(" :,-")
    query = re.sub(r"^(?:quellen\s+)?(?:zu|ueber|\u00fcber|nach)\s+", "", query, flags=re.I).strip(" :,-?")
    query = re.sub(
        r"\b(?:bitte\s+)?(?:mit|inkl\.?|inklusive)\s+(?:quellenangaben|quellen|belegen|nachweisen|links|urls?)\b",
        " ",
        query,
        flags=re.I,
    )
    query = re.sub(
        r"\b(?:und\s+)?(?:zeig|zeige|nenn|nenne)\s+(?:mir\s+)?(?:die\s+)?(?:quellen|links|belege|nachweise)\b",
        " ",
        query,
        flags=re.I,
    )
    query = re.sub(r"\s+(?:finden|recherchieren|suchen)\??$", "", query, flags=re.I).strip(" :,-?")
    query = re.sub(r"\s+", " ", query).strip(" :,-?")
    return query[:220]


def normalize_config(raw: dict | None) -> ResearchConfig:
    raw = raw if isinstance(raw, dict) else {}
    return ResearchConfig(
        searxng_url=str(raw.get("searxng_url") or raw.get("url") or "").strip().rstrip("/"),
        max_results=_bounded_int(raw.get("max_results"), 8, 1, 20),
        max_sources=_bounded_int(raw.get("max_sources"), 4, 1, 8),
        language=str(raw.get("language") or "de-DE").strip() or "de-DE",
        categories=str(raw.get("categories") or "general").strip() or "general",
        timeout=_bounded_int(raw.get("timeout"), DEFAULT_TIMEOUT, 2, 30),
    )


def _bounded_int(value, default: int, low: int, high: int) -> int:
    try:
        number = int(value)
    except (TypeError, ValueError):
        number = default
    return max(low, min(high, number))


def search_searxng(query: str, config: ResearchConfig) -> list[dict]:
    if not config.searxng_url:
        raise ValueError("SearXNG ist noch nicht konfiguriert.")
    url = f"{config.searxng_url}/search"
    response = requests.get(
        url,
        params={
            "q": query,
            "format": "json",
            "language": config.language,
            "categories": config.categories,
        },
        headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
        timeout=config.timeout,
    )
    response.raise_for_status()
    data = response.json()
    results = data.get("results") if isinstance(data, dict) else []
    clean_results = []
    seen = set()
    for item in results if isinstance(results, list) else []:
        if not isinstance(item, dict):
            continue
        source_url = str(item.get("url") or "").strip()
        if not _is_public_http_url(source_url):
            continue
        if source_url in seen:
            continue
        seen.add(source_url)
        clean_results.append({
            "title": _clean_text(item.get("title"), 180) or source_url,
            "url": source_url,
            "snippet": _clean_text(item.get("content") or item.get("description"), 500),
            "engine": _clean_text(item.get("engine") or ", ".join(item.get("engines") or []), 80),
            "score": item.get("score"),
        })
        if len(clean_results) >= config.max_results:
            break
    return clean_results


def fetch_source_text(url: str, timeout: int = DEFAULT_TIMEOUT) -> tuple[str, str]:
    if not _is_public_http_url(url):
        return "", "nicht oeffentliche URL uebersprungen"
    try:
        response = requests.get(
            url,
            headers={"User-Agent": USER_AGENT, "Accept": "text/html,text/plain;q=0.9,*/*;q=0.5"},
            timeout=timeout,
            allow_redirects=True,
        )
        response.raise_for_status()
    except Exception as exc:
        return "", f"nicht lesbar: {type(exc).__name__}"

    content_type = (response.headers.get("content-type") or "").lower()
    if not any(kind in content_type for kind in ("text/html", "text/plain", "application/xhtml")):
        return "", f"kein lesbarer Text ({content_type or 'unbekannter Typ'})"

    text = response.text
    if "html" in content_type or "<html" in text[:500].lower():
        parser = _ReadableHTMLParser()
        try:
            parser.feed(text)
            text = parser.text()
        except Exception:
            text = _strip_html(text)
    else:
        text = _clean_text(text, MAX_SOURCE_CHARS * 2)
    text = _clean_text(text, MAX_SOURCE_CHARS)
    if len(text) < 180:
        return "", "zu wenig lesbarer Text"
    return text, ""


def research_topic(query: str, raw_config: dict | None = None) -> dict:
    config = normalize_config(raw_config)
    report = {
        "query": query,
        "searxng_url": config.searxng_url,
        "results": [],
        "sources": [],
        "errors": [],
    }
    try:
        results = search_searxng(query, config)
    except Exception as exc:
        report["errors"].append(f"Suche fehlgeschlagen: {type(exc).__name__}: {exc}")
        return report

    report["results"] = results
    for result in results:
        text, error = fetch_source_text(result["url"], timeout=config.timeout)
        source = dict(result)
        source["text"] = text
        if not text and source.get("snippet"):
            source["text"] = source["snippet"]
            source["source_basis"] = "search_snippet"
        if error:
            source["error"] = error
        report["sources"].append(source)
        readable_count = sum(1 for item in report["sources"] if item.get("text"))
        if readable_count >= config.max_sources:
            break
    return report


def readable_sources(report: dict) -> list[dict]:
    return [
        item
        for item in report.get("sources", [])
        if isinstance(item, dict) and str(item.get("text") or "").strip()
    ]


def build_summary_prompt(report: dict, *, include_source_markers: bool = False) -> str:
    query = str(report.get("query") or "").strip()
    sources = readable_sources(report)
    source_blocks = []
    for index, source in enumerate(sources, start=1):
        excerpt_label = "AUSZUG"
        if source.get("source_basis") == "search_snippet":
            excerpt_label = "SUCHTREFFER-AUSZUG, kein Volltext"
        source_blocks.append(
            f"[{index}] {source.get('title')}\n"
            f"URL: {source.get('url')}\n"
            f"{excerpt_label}:\n{str(source.get('text') or '')[:MAX_SOURCE_CHARS]}"
        )
    if include_source_markers:
        format_hint = (
            "Wichtigste Punkte: 3-5 kurze Punkte, jeweils mit Quellenmarker wie [1].\n"
            "Einschaetzung: wie sicher wirkt die Quellenlage?\n"
        )
    else:
        format_hint = (
            "Wichtigste Punkte: 3-5 kurze Punkte ohne Quellenmarker, Linkliste oder Quellenabschnitt.\n"
            "Einschaetzung: wie sicher wirkt der Stand, ohne Quellen im Chat aufzuzahlen?\n"
        )
    return (
        "Du bist Agata im Recherchemodus fuer HOMARA.\n"
        "Nutze ausschliesslich die Quellen unten. Erfinde keine Fakten und keine Quellen.\n"
        "Unterscheide klar zwischen Fakt, Hinweis und unklar.\n"
        "Wenn nur ein Suchtreffer-Auszug vorliegt, formuliere vorsichtig und sage, dass die Quelle nicht voll gelesen wurde.\n"
        "Fuer HOMARA zaehlt lokale, einfache Nutzung. Empfiehl Docker oder Docker Compose, wenn es passt; keine Kubernetes- oder Enterprise-Loesungen, ausser die Frage verlangt das ausdruecklich.\n"
        "Antworte auf Deutsch, knapp und alltagstauglich.\n"
        "Format:\n"
        "Kurzfazit: 1-2 Saetze.\n"
        f"{format_hint}"
        "Offen: was muesste man noch pruefen?\n\n"
        f"THEMA: {query}\n\n"
        "QUELLEN:\n"
        + "\n\n".join(source_blocks)
    )


def fallback_summary(report: dict, *, include_source_details: bool = False) -> str:
    sources = readable_sources(report)
    if not sources:
        errors = "; ".join(report.get("errors") or [])
        if errors:
            return f"Ich konnte dazu gerade keine lesbaren Inhalte auswerten. Grund: {errors}"
        return "Ich habe Treffer gefunden, aber keinen Inhalt sauber genug lesen koennen."
    if not include_source_details:
        snippets = [
            _clean_text(source.get("snippet") or source.get("text"), 220)
            for source in sources[:3]
            if _clean_text(source.get("snippet") or source.get("text"), 220)
        ]
        if snippets:
            return f"Ich habe zu '{report.get('query')}' verwertbare Inhalte gefunden: " + " ".join(snippets)
        return f"Ich habe zu '{report.get('query')}' verwertbare Inhalte gefunden, aber die Auszuege sind gerade zu duenn fuer ein gutes Kurzfazit."
    lines = [f"Ich habe {len(sources)} Quelle(n) zu '{report.get('query')}' gelesen."]
    for index, source in enumerate(sources[:4], start=1):
        snippet = _clean_text(source.get("snippet") or source.get("text"), 220)
        lines.append(f"[{index}] {source.get('title')}: {snippet}")
    return "\n".join(lines)


def format_sources(report: dict) -> str:
    lines = []
    for index, source in enumerate(readable_sources(report), start=1):
        lines.append(f"[{index}] {source.get('title')} - {source.get('url')}")
    if lines:
        return "\n".join(lines)
    errors = report.get("errors") or []
    return "Keine lesbaren Quellen." + (f" {'; '.join(errors)}" if errors else "")


def _clean_text(value, limit: int = 1000) -> str:
    clean = html.unescape(str(value or ""))
    clean = re.sub(r"\s+", " ", clean).strip()
    return clean[:limit].strip()


def _strip_html(text: str) -> str:
    text = re.sub(r"(?is)<script.*?</script>|<style.*?</style>|<noscript.*?</noscript>", " ", text)
    text = re.sub(r"(?s)<[^>]+>", " ", text)
    return _clean_text(text, MAX_SOURCE_CHARS)


def _is_public_http_url(url: str) -> bool:
    try:
        parsed = urlparse(url)
    except Exception:
        return False
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        return False
    host = parsed.hostname or ""
    if host.lower() in {"localhost", "127.0.0.1", "::1"}:
        return False
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return True
    return not (ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved)
