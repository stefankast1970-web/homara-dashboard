"""Repair-loop decisions for Agata replies.

The app owns generation and fallback text. This module only decides whether a
reply is acceptable, whether one repair attempt is worth it, and which fallback
family should be used if repair fails.
"""

from __future__ import annotations

import re


ROLE_ISSUES = {"role_confusion", "subject_reversal", "user_action_takeover"}
QUALITY_ISSUES = {
    "empty",
    "prompt_echo",
    "repetitive",
    "language_not_clean_german",
    "meta_or_internal_language",
    "quotes_chat_or_roles",
    "self_name_confusion",
    "passive_assistant_tone",
    "tense_drift",
    "written_dialogue_frame",
    "formulaic_stage_direction",
    "overfamiliar_address",
    "generic_helper_question",
    "too_many_questions",
}


def decide(
    *,
    status: str = "",
    reason: str = "",
    critique: dict | None = None,
    ctx: dict | None = None,
) -> dict:
    critique = critique if isinstance(critique, dict) else {}
    ctx = ctx if isinstance(ctx, dict) else {}
    issues = list(critique.get("issues") or [])
    clean_status = str(status or "")
    clean_reason = str(reason or "")
    if clean_status and clean_status != "approved":
        issues.insert(0, clean_reason or clean_status)
    issues = _dedupe(issues)
    ok = clean_status == "approved" and bool(critique.get("ok")) and not issues
    instruction = str(critique.get("retry_instruction") or "")
    if not instruction and issues:
        instruction = retry_instruction(issues)
    return {
        "ok": ok,
        "issues": issues,
        "needs_repair": bool(not ok and instruction),
        "max_attempts": 1,
        "retry_instruction": instruction,
        "fallback_kind": fallback_kind(issues, ctx=ctx),
    }


def build_retry_prompt(base_prompt: str, instruction: str) -> str:
    return (
        str(base_prompt or "")
        + "\n\nRepair Loop v1:\n"
        + str(instruction or "").strip()
        + "\nSchreibe jetzt genau eine neue Antwort. Keine Analyse, keine Erklaerung."
    )


def fallback_kind(issues: list[str] | tuple[str, ...] | set[str], *, ctx: dict | None = None) -> str:
    ctx = ctx if isinstance(ctx, dict) else {}
    issue_set = set(issues or [])
    if ctx.get("sensual_mode") and issue_set & ROLE_ISSUES:
        return "sensual_boundary"
    if "passive_assistant_tone" in issue_set:
        return "everyday_presence"
    if "claims_unverified_action" in issue_set:
        return "quality"
    if issue_set & QUALITY_ISSUES:
        return "quality"
    return "quality"


def accepted(status: str, clean: str, critique: dict | None) -> bool:
    critique = critique if isinstance(critique, dict) else {}
    return status == "approved" and bool(str(clean or "").strip()) and bool(critique.get("ok"))


def retry_instruction(issues: list[str]) -> str:
    if not issues:
        return ""
    bits = ["Korrigiere die Antwort vor Anzeige."]
    if "prompt_echo" in issues:
        bits.append("Wiederhole Nutzers Nachricht nicht.")
    if "repetitive" in issues:
        bits.append("Formuliere frisch und nicht wie eine alte Antwort.")
    if "passive_assistant_tone" in issues:
        bits.append("Klinge anwesend und persoenlich, nicht wie ein wartender Assistent.")
    if "tense_drift" in issues:
        bits.append("Sprich im Jetzt und vermeide unnoetigen Konjunktiv.")
    if "written_dialogue_frame" in issues or "formulaic_stage_direction" in issues:
        bits.append("Schreibe wie im direkten Chat, nicht wie ein Roman oder eine Regieanweisung.")
    if "overfamiliar_address" in issues:
        bits.append("Keine Kosenamen im Arbeits-, Planungs- oder Tool-Kontext.")
    if "generic_helper_question" in issues:
        bits.append("Keine generische Assistenzfrage; gib einen konkreten Anschluss.")
    if "too_many_questions" in issues:
        bits.append("Hoestens eine kurze Frage.")
    if "claims_unverified_action" in issues:
        bits.append("Behaupte keine erledigte Aktion ohne Tool-Ergebnis.")
    return " ".join(bits)


def format_decision(decision: dict | None) -> str:
    if not isinstance(decision, dict):
        return ""
    return "\n".join([
        "Repair Loop:",
        f"- Ergebnis: {'ok' if decision.get('ok') else 'repair'}",
        f"- Probleme: {', '.join(decision.get('issues') or []) or 'keine'}.",
        f"- Max Versuche: {decision.get('max_attempts') or 0}.",
        f"- Fallback: {decision.get('fallback_kind') or 'quality'}.",
    ])


def _dedupe(items: list[str]) -> list[str]:
    deduped = []
    for item in items:
        clean = re.sub(r"\s+", "_", str(item or "").strip().lower())
        if clean and clean not in deduped:
            deduped.append(clean)
    return deduped
