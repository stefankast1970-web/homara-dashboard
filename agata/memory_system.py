"""Memory map for Agata's runtime.

This is an adapter over existing memory sources.  It separates the prompt view
into categories without introducing a second persistence model.
"""

from __future__ import annotations

import re


CATEGORY_MARKERS = {
    "facts": ("fakt", "ist ", "wohn", "arbeit", "ort", "name", "geburtstag"),
    "preferences": ("mag", "liebt", "bevorzug", "gern", "lieblings", "wunsch"),
    "user_preferences": ("users wunsch", "users vorliebe", "user mag", "user will", "user braucht"),
    "user_boundaries": ("users grenze", "users abneigung", "user mag nicht", "stoert", "nervt", "passt nicht"),
    "agata_preferences": ("agatas moegliche eigenneigung", "agatas verhaltensrichtung", "agata darf", "agata soll"),
    "mutual_dynamics": ("dynamik zwischen user und agata", "zwischen user und agata", "zwischen uns", "wir beide"),
    "relationship_learning": ("agata soll kontrolliert lernen", "was user will", "worauf user reagiert"),
    "habits": ("immer", "oft", "morgens", "abends", "gewohn", "routine"),
    "projects": ("projekt", "homara", "exampleapp", "exampleco", "sap", "code"),
    "emotional_patterns": ("stress", "muede", "mued", "frustriert", "freut", "sorge"),
    "scene_continuity": ("szene", "bett", "sofa", "naehe", "nahe", "faden", "anschluss"),
    "avoid": ("nicht wiederholen", "no-go", "vermeide", "stoert", "nervt", "kaputt"),
}


def build_map(
    *,
    memory_text: str = "",
    knowledge_text: str = "",
    idea_pool_text: str = "",
    working_memory: dict | None = None,
    session_state: dict | None = None,
) -> dict:
    categories = {key: [] for key in CATEGORY_MARKERS}
    for line in _lines(memory_text):
        _assign(categories, line)
    for line in _lines(knowledge_text):
        _add(categories, "facts", line)
    for line in _lines(idea_pool_text):
        _add(categories, "projects", line)
    if isinstance(working_memory, dict):
        for key in ("topic", "summary", "open_loop", "last_user_anchor", "last_agata_anchor"):
            value = _clean(working_memory.get(key) or "", 320)
            if value:
                _add(categories, "scene_continuity" if key.startswith("last_") else "projects", value)
    if isinstance(session_state, dict):
        scene = session_state.get("scene") if isinstance(session_state.get("scene"), dict) else {}
        for key in ("summary", "last_action", "dynamic", "tone"):
            value = _clean(scene.get(key) or "", 280)
            if value:
                _add(categories, "scene_continuity", value)
        for note in scene.get("continuity_notes") or []:
            _add(categories, "avoid" if "nicht" in str(note).lower() else "scene_continuity", str(note))
    return {key: values[:8] for key, values in categories.items()}


def format_memory_map(memory_map: dict | None) -> str:
    if not isinstance(memory_map, dict):
        return ""
    labels = {
        "facts": "Fakten",
        "preferences": "Vorlieben",
        "user_preferences": "Nutzers Vorlieben und Wuensche",
        "user_boundaries": "Nutzers Grenzen",
        "agata_preferences": "Agatas eigene Richtung",
        "mutual_dynamics": "Gemeinsame Dynamik",
        "relationship_learning": "Beziehungslernen",
        "habits": "Gewohnheiten",
        "projects": "Laufende Projekte",
        "emotional_patterns": "Emotionale Muster",
        "scene_continuity": "Szenen-Kontinuitaet",
        "avoid": "Nicht wiederholen / vermeiden",
    }
    lines = ["Memory System:"]
    added = False
    for key, label in labels.items():
        values = [value for value in memory_map.get(key) or [] if value]
        if not values:
            continue
        added = True
        lines.append(f"- {label}:")
        lines.extend(f"  - {_clean(value, 180)}" for value in values[:5])
    if not added:
        return ""
    lines.append("Nutze Memory als Hintergrund. Nicht als Liste vorlesen.")
    return "\n".join(lines)


def _assign(categories: dict, line: str) -> None:
    search = line.lower()
    matched = False
    for key, markers in CATEGORY_MARKERS.items():
        if any(marker in search for marker in markers):
            _add(categories, key, line)
            matched = True
    if not matched:
        _add(categories, "facts", line)


def _add(categories: dict, key: str, value: str) -> None:
    clean = _clean(value, 320)
    if not clean:
        return
    bucket = categories.setdefault(key, [])
    if clean not in bucket:
        bucket.append(clean)


def _lines(text: str) -> list[str]:
    result = []
    for raw in re.split(r"\r?\n+", str(text or "")):
        line = re.sub(r"^\s*[-*]\s*", "", raw).strip()
        line = _clean(line, 360)
        if line:
            result.append(line)
    return result[:40]


def _clean(value, limit: int = 240) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip()[:limit]
