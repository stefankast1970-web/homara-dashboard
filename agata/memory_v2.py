"""Memory write gate for Agata.

This module decides what is worth writing into long-lived memory.  It is
deterministic on purpose: the replay suite should catch accidental over-saving.
"""

from __future__ import annotations

import re

from .memory import memory_key_for, sanitize_diary_text
from .validation import normalize_german_search_text


NOISE_TURNS = {
    "ok",
    "okay",
    "ja",
    "nein",
    "hmm",
    "hm",
    "lol",
    "nice",
    "gut",
    "danke",
}


def evaluate(prompt: str, reply: str = "", state: dict | None = None) -> dict:
    raw = re.sub(r"\s+", " ", str(prompt or "")).strip()
    search = normalize_german_search_text(raw)
    if not raw:
        return _result("ignore", "empty", [])
    if _is_noise(search):
        return _result("ignore", "chat_noise", [])

    candidates: list[dict] = []
    _extract_explicit(raw, search, candidates)
    _extract_location(raw, search, candidates)
    _extract_preferences(raw, search, candidates)
    _extract_relational_learning(raw, search, candidates)
    _extract_habits(raw, search, candidates)
    _extract_projects(raw, search, candidates)
    _extract_emotional_patterns(raw, search, candidates)
    _extract_scene_continuity(raw, search, state, candidates)
    _extract_behavior_boundaries(raw, search, candidates)

    unique = {}
    for item in candidates:
        key = item.get("key") or memory_key_for(item.get("category") or "memory", item.get("value") or "")
        item["key"] = key
        unique[key] = item
    candidates = list(unique.values())
    if not candidates:
        return _result("ignore", "no_stable_memory_signal", [])
    return _result("store", "stable_signal", candidates)


def should_write_diary(decision: dict | None, diary_entry: str = "") -> bool:
    if not isinstance(decision, dict):
        return False
    if decision.get("decision") == "store":
        return True
    clean = normalize_german_search_text(diary_entry or "")
    return bool(clean and any(marker in clean for marker in ("homara", "gedaechtnis", "stimme", "erschoepfung", "intime szene")))


def _result(decision: str, reason: str, candidates: list[dict]) -> dict:
    return {
        "decision": decision,
        "reason": reason,
        "candidates": candidates,
    }


def _is_noise(search: str) -> bool:
    clean = re.sub(r"\s+", " ", search or "").strip(" .!?")
    if clean in NOISE_TURNS:
        return True
    return len(clean) < 4


def _add(
    candidates: list[dict],
    *,
    category: str,
    value: str,
    key_hint: str,
    importance: int = 3,
    scope: str = "longterm",
    confidence: float = 0.75,
) -> None:
    clean = re.sub(r"\s+", " ", str(value or "")).strip(" .")
    if len(clean) < 12:
        return
    clean_category = re.sub(r"[^a-z0-9_]+", "_", category.lower()).strip("_") or "fact"
    stable_key = memory_key_for(f"{clean_category}_{key_hint}", key_hint or clean)
    candidates.append({
        "category": clean_category,
        "key": stable_key,
        "value": f"{clean}.",
        "importance": max(1, min(int(importance), 5)),
        "scope": scope if scope in {"temporary", "longterm", "identity"} else "longterm",
        "confidence": max(0.1, min(float(confidence), 1.0)),
    })


def _after_marker(text: str, markers: tuple[str, ...]) -> str:
    search = normalize_german_search_text(text)
    positions = [(search.find(marker), marker) for marker in markers if search.find(marker) >= 0]
    if not positions:
        return ""
    pos, marker = min(positions, key=lambda item: item[0])
    return text[pos + len(marker):].strip(" :,-.")


def _extract_explicit(raw: str, search: str, candidates: list[dict]) -> None:
    explicit = _after_marker(raw, ("merk dir", "merke dir", "speicher", "speichere", "erinnere dich", "du sollst dir merken"))
    if explicit:
        _add(
            candidates,
            category="fact",
            value=f"Nutzer moechte, dass Agata sich merkt: {explicit}",
            key_hint="explicit_memory",
            importance=5,
            scope="longterm",
            confidence=0.95,
        )


def _extract_location(raw: str, search: str, candidates: list[dict]) -> None:
    if any(marker in search for marker in ("ich bin zuhause", "ich bin zu hause", "bin daheim")):
        _add(
            candidates,
            category="fact",
            value="Nutzer hat als aktuellen Ort zu Hause gemeldet",
            key_hint="current_place_home",
            importance=3,
            scope="temporary",
            confidence=0.62,
        )
    if any(marker in search for marker in ("ich bin bei der arbeit", "ich bin im buero", "ich bin im buro")):
        _add(
            candidates,
            category="fact",
            value="Nutzer hat als aktuellen Ort Arbeit oder Buero gemeldet",
            key_hint="current_place_work",
            importance=3,
            scope="temporary",
            confidence=0.62,
        )


def _extract_preferences(raw: str, search: str, candidates: list[dict]) -> None:
    if any(marker in search for marker in ("wir sind per du", "per du sind", "duzen uns", "nicht siezen")):
        _add(
            candidates,
            category="preference",
            value="Nutzer und Agata sind per du; Agata soll Nutzer nicht siezen",
            key_hint="address_form_du",
            importance=5,
            scope="identity",
            confidence=0.94,
        )
        return
    if any(marker in search for marker in ("ich mag nicht", "ich hasse", "gefaellt mir nicht", "stoert mich", "stort mich", "nervt mich")):
        _add(
            candidates,
            category="preference",
            value=f"Nutzers Abneigung oder Korrektur: {raw}",
            key_hint=_preference_key(search, negative=True),
            importance=4,
            scope="longterm",
            confidence=0.8,
        )
    if any(marker in search for marker in ("ich mag", "ich liebe", "ich bevorzuge", "ich haette gern", "ich hatte gern", "mir gefaellt")):
        _add(
            candidates,
            category="preference",
            value=f"Nutzers Vorliebe: {raw}",
            key_hint=_preference_key(search, negative=False),
            importance=4,
            scope="longterm",
            confidence=0.8,
        )
    if any(marker in search for marker in ("agata soll", "agata sollte", "sie soll", "sie sollte", "du sollst", "du solltest", "bitte weniger", "bitte mehr")):
        _add(
            candidates,
            category="preference",
            value=f"Nutzers Vorgabe fuer Agatas Verhalten: {raw}",
            key_hint="agata_behavior_style",
            importance=5,
            scope="longterm",
            confidence=0.86,
        )


def _extract_relational_learning(raw: str, search: str, candidates: list[dict]) -> None:
    area = _relationship_area(search)
    safe = sanitize_diary_text(raw, max_chars=240)
    if any(marker in search for marker in (
        "was will user",
        "worauf steht user",
        "was kann ich tun um user zu gefallen",
        "was user will",
        "wie user tickt",
        "sie soll ja auch lernen",
        "agata soll lernen",
        "auf meine signale",
        "meine signale",
    )):
        _add(
            candidates,
            category="relationship_learning",
            value="Agata soll kontrolliert lernen, was Nutzer will, worauf Nutzer reagiert, was ihm gut tut, welche Signale Nutzer gibt und welche Dynamik zwischen Nutzer und Agata funktioniert",
            key_hint="learning_goal",
            importance=5,
            scope="longterm",
            confidence=0.88,
        )

    if any(marker in search for marker in (
        "ich will",
        "ich moechte",
        "ich mochte",
        "ich brauche",
        "mir hilft",
        "ich stehe auf",
        "ich mag",
        "ich liebe",
        "ich bevorzuge",
        "mir gefaellt",
        "mir gefallt",
        "ich haette gern",
        "ich hatte gern",
    )):
        scope, confidence = _scope_for_learning(search, base_confidence=0.76)
        _add(
            candidates,
            category="user_preferences",
            value=f"Nutzers Wunsch oder Vorliebe ({area}): {safe}",
            key_hint=area,
            importance=4,
            scope=scope,
            confidence=confidence,
        )

    if any(marker in search for marker in (
        "ich mag nicht",
        "ich hasse",
        "stoert mich",
        "stort mich",
        "nervt mich",
        "gefuehlt nicht richtig",
        "fuehlt sich nicht richtig",
        "passt nicht",
        "zu schnell",
        "zu viel",
        "nicht so",
    )):
        scope, confidence = _scope_for_learning(search, base_confidence=0.80)
        _add(
            candidates,
            category="user_boundaries",
            value=f"Nutzers Grenze oder Abneigung ({area}): {safe}",
            key_hint=area,
            importance=5,
            scope=scope,
            confidence=confidence,
        )

    if any(marker in search for marker in (
        "mehr aus sich heraus",
        "aus dir heraus",
        "eigene initiative",
        "initiative",
        "sie koennte",
        "sie könnte",
        "du darfst",
        "du sollst",
        "agata darf",
        "agata soll",
        "auf meine signale",
        "meine signale",
        "signale natuerlich",
        "signale natürlich",
    )) and any(marker in search for marker in ("agata", "du ", "sie ", "initiative", "aus sich", "signal")):
        scope, confidence = _scope_for_learning(search, base_confidence=0.74)
        _add(
            candidates,
            category="agata_preferences",
            value=f"Agatas moegliche Eigenneigung oder Verhaltensrichtung ({area}): {safe}",
            key_hint=area,
            importance=4,
            scope=scope,
            confidence=confidence,
        )

    if any(marker in search for marker in ("zwischen uns", "wir beide", "gemeinsam", "unsere dynamik", "funktioniert zwischen")) and any(
        marker in search for marker in ("gut", "passt", "gefaellt", "gefällt", "funktioniert", "nicht funktioniert", "anders")
    ):
        scope, confidence = _scope_for_learning(search, base_confidence=0.72)
        _add(
            candidates,
            category="mutual_dynamics",
            value=f"Dynamik zwischen Nutzer und Agata ({area}): {safe}",
            key_hint=area,
            importance=4,
            scope=scope,
            confidence=confidence,
        )


def _extract_habits(raw: str, search: str, candidates: list[dict]) -> None:
    if any(marker in search for marker in ("jeden morgen", "jeden abend", "immer wenn", "normalerweise", "meistens", "nach der arbeit")):
        _add(
            candidates,
            category="habit",
            value=f"Nutzers Gewohnheit: {raw}",
            key_hint="routine",
            importance=4,
            scope="longterm",
            confidence=0.78,
        )


def _extract_projects(raw: str, search: str, candidates: list[dict]) -> None:
    if not any(marker in search for marker in ("homara", "exampleapp", "agata", "projekt")):
        return
    if any(marker in search for marker in ("umsetzen", "bauen", "fix", "testen", "plan", "naechster schritt", "next step", "architektur", "ui")):
        _add(
            candidates,
            category="project",
            value=f"Laufender Projektkontext: {raw}",
            key_hint=_project_key(search),
            importance=4,
            scope="longterm",
            confidence=0.76,
        )


def _extract_emotional_patterns(raw: str, search: str, candidates: list[dict]) -> None:
    if search in {"das nervt", "das nervt mich"} or any(marker in search for marker in ("mich stresst", "ich werde gestresst", "ich brauche ruhe", "ich bin erschoepft", "ich bin platt")):
        _add(
            candidates,
            category="emotional_pattern",
            value=f"Nutzers emotionales Signal im aktuellen Kontext: {raw}",
            key_hint="negative_feedback" if "nervt" in search else "regulation",
            importance=4,
            scope="longterm",
            confidence=0.74,
        )


def _extract_scene_continuity(raw: str, search: str, state: dict | None, candidates: list[dict]) -> None:
    state = state if isinstance(state, dict) else {}
    scene = state.get("scene") if isinstance(state.get("scene"), dict) else {}
    if _is_scene_continuity_candidate(search, scene):
        clean = sanitize_diary_text(raw, max_chars=260)
        _add(
            candidates,
            category="scene_continuity",
            value=f"Szenen-Kontinuitaet: {clean}. Beim Fortsetzen nicht neu anfangen, sondern an Ort, Haltung und Stimmung anknuepfen",
            key_hint="current_scene",
            importance=5,
            scope="longterm",
            confidence=0.84,
        )


def _extract_behavior_boundaries(raw: str, search: str, candidates: list[dict]) -> None:
    if any(marker in search for marker in ("mach das nie wieder", "nie wieder so", "nicht wiederholen", "mach das nicht mehr", "nicht mehr so", "so nicht mehr")):
        _add(
            candidates,
            category="avoid",
            value=f"Agata soll das nicht wiederholen: {raw}",
            key_hint="do_not_repeat",
            importance=5,
            scope="longterm",
            confidence=0.92,
        )


def _preference_key(search: str, *, negative: bool) -> str:
    if any(marker in search for marker in ("antwort", "chat", "ton", "stil", "kurz", "lang", "ruhig", "natuerlich")):
        return "agata_response_style"
    return "negative" if negative else "positive"


def _project_key(search: str) -> str:
    if "exampleapp" in search:
        return "exampleapp"
    if "homara" in search:
        return "homara"
    if "agata" in search:
        return "agata"
    return "general"


def _relationship_area(search: str) -> str:
    if any(marker in search for marker in ("antwort", "chat", "ton", "stil", "frage", "gegenfrage", "natuerlich", "natürlich")):
        return "communication"
    if any(marker in search for marker in ("todo", "termin", "kalender", "plan", "arbeit", "projekt", "aufgabe")):
        return "work_planning"
    if any(marker in search for marker in ("trösten", "troesten", "mitleid", "fuersorge", "fürsorge", "ruhe", "stress", "muede", "mued")):
        return "care"
    if any(marker in search for marker in ("lol", "frech", "humor", "neck", "spiel")):
        return "humor_play"
    if any(marker in search for marker in ("naehe", "nähe", "intim", "sex", "kuss", "bett", "lust", "begeh", "initiative", "aus sich")):
        return "intimacy"
    return "general"


def _scope_for_learning(search: str, *, base_confidence: float) -> tuple[str, float]:
    if any(marker in search for marker in ("gerade", "jetzt", "im moment", "heute", "erstmal", "erst mal")):
        return "temporary", min(base_confidence, 0.64)
    if any(marker in search for marker in ("immer", "grundsaetzlich", "grundsätzlich", "generell", "in zukunft")):
        return "longterm", max(base_confidence, 0.82)
    return "longterm", base_confidence


def _is_scene_continuity_candidate(search: str, scene: dict) -> bool:
    if _looks_like_question(search):
        return False
    if any(marker in search for marker in (
        "wo bin ich",
        "wo bist du",
        "woran denkst",
        "wie fuehlst du",
        "wie fühlst du",
        "haltestelle",
        "nordhafen",
        "schau doch erstmal wo ich bin",
    )):
        return False
    explicit_scene_markers = (
        "wir sitzen",
        "wir liegen",
        "wir stehen",
        "du sitzt",
        "du liegst",
        "du stehst",
        "ich sitze",
        "ich liege",
        "ich stehe",
        "auf dem sofa",
        "auf der couch",
        "im bett",
        "am bildschirm",
        "hinter user",
        "auf meinem schoss",
        "auf meinem schos",
        "neben mir",
        "bei mir",
    )
    scene_activity_markers = (
        "wir schauen",
        "wir machen",
        "wir trinken",
        "ich mache kaffee",
        "du machst kaffee",
        "fernsehen",
        "schauen fern",
    )
    if any(marker in search for marker in explicit_scene_markers + scene_activity_markers):
        return True
    if not scene.get("active"):
        return False
    continuation_markers = (
        "mach weiter",
        "weiter",
        "genau so",
        "mehr",
        "langsamer",
        "sanfter",
        "schneller",
        "intensiver",
    )
    return any(marker in search for marker in continuation_markers) and any(
        marker in search for marker in ("bett", "sofa", "neben", "bei mir", "haltung", "szene")
    )


def _looks_like_question(search: str) -> bool:
    clean = re.sub(r"\s+", " ", search or "").strip(" .!?")
    return clean.startswith(("wer ", "wie ", "was ", "woran ", "wo ", "wann ", "warum ", "welche ", "welcher ", "welches ", "bist du", "hast du", "willst du"))
