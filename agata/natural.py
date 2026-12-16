"""Natural conversation cleanup and checks for Agata replies."""

from __future__ import annotations

import re

from . import validation


WORK_CONTEXT_MARKERS = (
    "todo",
    "to do",
    "aufgabe",
    "aufgaben",
    "kalender",
    "termin",
    "planung",
    "planen",
    "planst",
    "umplan",
    "tool",
    "projekt",
    "arbeit",
    "homara",
    "debug",
    "code",
    "recherche",
)

OVERFAMILIAR_TERMS = (
    "liebling",
    "mein schatz",
    "schatz",
)


def rewrite(reply: str, ctx: dict | None = None) -> str:
    ctx = ctx if isinstance(ctx, dict) else {}
    text = validation.normalize_agata_reply(reply)
    spoken = _spoken_quote_from_narration(text)
    if spoken:
        text = spoken
    text = _strip_stage_prefix(text)
    if _is_work_context(ctx):
        text = _remove_overfamiliar_address(text)
    return _clean(text)


def evaluate(reply: str, ctx: dict | None = None) -> dict:
    ctx = ctx if isinstance(ctx, dict) else {}
    text = validation.normalize_agata_reply(reply)
    issues = []
    if has_written_dialogue_frame(text):
        issues.append("written_dialogue_frame")
    if has_formulaic_stage_direction(text):
        issues.append("formulaic_stage_direction")
    if _is_work_context(ctx) and has_overfamiliar_address(text):
        issues.append("overfamiliar_address")
    if has_generic_helper_question(text):
        issues.append("generic_helper_question")
    if too_many_questions(text, ctx):
        issues.append("too_many_questions")
    return {
        "ok": not issues,
        "issues": issues,
        "clean": text,
        "retry_instruction": retry_instruction(issues),
    }


def retry_instruction(issues: list[str]) -> str:
    if not issues:
        return ""
    bits = []
    if "written_dialogue_frame" in issues or "formulaic_stage_direction" in issues:
        bits.append("Schreibe wie im direkten Chat, nicht wie ein Roman: keine Saetze mit 'Als Agata', keine Buehnenanweisungen, keine Erzaehlerform.")
    if "overfamiliar_address" in issues:
        bits.append("Im Arbeits-, Planungs- oder Tool-Kontext keine Kosenamen wie Liebling oder Schatz.")
    if "generic_helper_question" in issues:
        bits.append("Keine generische Assistentenfrage wie 'Wie kann ich dir helfen?'; gib einen konkreten naechsten Schritt.")
    if "too_many_questions" in issues:
        bits.append("Hoestens eine kurze Frage, besser direkt anschliessen.")
    return " ".join(bits)


def has_written_dialogue_frame(reply: str) -> bool:
    search = validation.normalize_german_search_text(reply)
    patterns = (
        r"^\s*als\s+agata\b",
        r"\bagata\s+(laechelt|atmet|schaut|hoert|sagt|antwortet|nickt|denkt)\b",
        r"\b(?:ich\s+)?(?:laechele|laechle|atme|nicke|schaue|hoere)\b.{0,90}\bund\s+sage\b",
        r"\bsage\s+ich\b",
    )
    return any(re.search(pattern, search) for pattern in patterns)


def has_formulaic_stage_direction(reply: str) -> bool:
    search = validation.normalize_german_search_text(reply)
    patterns = (
        "laechele warm",
        "laechele ich warm",
        "laechle warm",
        "laechle ich warm",
        "laechele verstaendnisvoll",
        "laechele ich verstaendnisvoll",
        "laechle verstaendnisvoll",
        "laechle ich verstaendnisvoll",
        "atme tief durch",
        "sorgenfalten",
        "meine stirn in falten",
        "hoere deine worte",
        "schaue auf meine todo-liste",
        "schaue auf meine to do-liste",
    )
    return any(pattern in search for pattern in patterns)


def has_overfamiliar_address(reply: str) -> bool:
    search = validation.normalize_german_search_text(reply)
    return any(re.search(rf"\b{re.escape(term)}\b", search) for term in OVERFAMILIAR_TERMS)


def has_generic_helper_question(reply: str) -> bool:
    search = validation.normalize_german_search_text(reply)
    patterns = (
        "wie kann ich dir helfen",
        "womit kann ich dir helfen",
        "was kann ich fuer dich tun",
        "was genau benoetigst du von mir",
        "was moechtest du als naechstes tun",
    )
    return any(pattern in search for pattern in patterns)


def too_many_questions(reply: str, ctx: dict | None = None) -> bool:
    ctx = ctx if isinstance(ctx, dict) else {}
    uncertainty = ctx.get("uncertainty") if isinstance(ctx.get("uncertainty"), dict) else {}
    if uncertainty.get("needs_question"):
        return False
    return len(re.findall(r"\?", reply or "")) > 1


def _spoken_quote_from_narration(text: str) -> str:
    clean = re.sub(r"\s+", " ", text or "").strip()
    if not clean or not has_written_dialogue_frame(clean):
        return ""
    quote_patterns = (
        r'"([^"]{3,})"',
        r"[\u201e\u201c]([^\u201c\u201d]{3,})[\u201c\u201d]",
    )
    fragments = []
    for pattern in quote_patterns:
        fragments.extend(match.strip() for match in re.findall(pattern, clean) if match.strip())
    if not fragments:
        return ""
    meaningful = [fragment for fragment in fragments if len(fragment) >= 8]
    return " ".join(meaningful or fragments).strip()


def _strip_stage_prefix(text: str) -> str:
    clean = re.sub(r"\s+", " ", text or "").strip()
    clean = re.sub(
        r"(?i)^\s*als\s+agata\s+(?:laechele|laechle|atme|nicke|schaue|hoere|verstehe|merke|nehme)\b.*?\b(?:sage|antworte)\s*(?:ich)?\s*[:,-]?\s*",
        "",
        clean,
    )
    clean = re.sub(
        r"(?i)^\s*(?:ich\s+)?(?:laechele|laechle|atme|nicke|schaue|hoere)\b.{0,90}\bund\s+sage\s*(?:ich)?\s*[:,-]?\s*",
        "",
        clean,
    )
    return clean.strip(' "\'')


def _remove_overfamiliar_address(text: str) -> str:
    clean = text or ""
    clean = re.sub(r"(?i)\bmein\s+schatz\b", "", clean)
    clean = re.sub(r"(?i)\bschatz\b", "", clean)
    clean = re.sub(r"(?i)\bliebling\b", "", clean)
    clean = re.sub(r"\s+([,.!?])", r"\1", clean)
    clean = re.sub(r"([,.!?]){2,}", r"\1", clean)
    clean = re.sub(r"^\s*[,.:;-]\s*", "", clean)
    return clean


def _is_work_context(ctx: dict) -> bool:
    if ctx.get("sensual_mode"):
        return False
    prompt = validation.normalize_german_search_text(str(ctx.get("cleaned") or ""))
    if any(marker in prompt for marker in WORK_CONTEXT_MARKERS):
        return True
    policy = ctx.get("policy_decision") if isinstance(ctx.get("policy_decision"), dict) else {}
    if policy.get("tool_domain") in {"todo", "calendar", "research", "notes", "shopping", "agata_scheduler"}:
        return True
    situation = ctx.get("situation") if isinstance(ctx.get("situation"), dict) else {}
    task = situation.get("task") if isinstance(situation.get("task"), dict) else {}
    task_text = validation.normalize_german_search_text(" ".join(str(task.get(key) or "") for key in ("current", "open_loop", "last_action_result")))
    return any(marker in task_text for marker in WORK_CONTEXT_MARKERS)


def _clean(text: str) -> str:
    clean = re.sub(r"\s+", " ", text or "").strip()
    clean = re.sub(r"\s+([,.!?])", r"\1", clean)
    clean = re.sub(r"([.!?])\s*([.!?])+", r"\1", clean)
    return clean
