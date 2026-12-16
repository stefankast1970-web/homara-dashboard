"""Critic layer for Agata replies."""

from __future__ import annotations

import re

from . import natural
from . import validation


def evaluate(reply: str, *, ctx: dict | None = None, plan: dict | None = None) -> dict:
    ctx = ctx if isinstance(ctx, dict) else {}
    issues = []
    clean = validation.normalize_agata_reply(reply)
    if not clean:
        issues.append("empty")
    if validation.has_foreign_script(clean) or validation.has_english_leak(clean):
        issues.append("language_not_clean_german")
    if validation.is_meta_agata_reply(clean) or validation.has_internal_process_language(clean):
        issues.append("meta_or_internal_language")
    if _quotes_chat_context(clean):
        issues.append("quotes_chat_or_roles")
    if validation.has_self_name_confusion(clean):
        issues.append("self_name_confusion")
    if validation.has_sensual_role_confusion(clean, ctx):
        issues.append("role_confusion")
    if validation.has_sensual_user_takeover(clean, ctx):
        issues.append("user_action_takeover")
    if validation.has_sensual_subject_reversal(clean, ctx):
        issues.append("subject_reversal")
    if validation.has_passive_assistant_tone(clean) and not ctx.get("sensual_mode"):
        issues.append("passive_assistant_tone")
    cleaned_prompt = str(ctx.get("cleaned") or "")
    if cleaned_prompt and validation.has_user_prompt_echo(clean, cleaned_prompt):
        issues.append("prompt_echo")
    recent_replies = ctx.get("recent_replies") if isinstance(ctx.get("recent_replies"), list) else []
    if recent_replies and validation.is_repetitive_reply(clean, recent_replies):
        issues.append("repetitive")
    if validation.needs_present_tense_retry(clean, ctx):
        issues.append("tense_drift")
    natural_result = natural.evaluate(clean, ctx=ctx)
    issues.extend(issue for issue in natural_result.get("issues") or [] if issue not in issues)
    if _claims_false_action(clean):
        issues.append("claims_unverified_action")
    return {
        "ok": not issues,
        "issues": issues,
        "clean": clean,
        "retry_instruction": retry_instruction(issues, plan=plan),
    }


def retry_instruction(issues: list[str], *, plan: dict | None = None) -> str:
    if not issues:
        return ""
    bits = ["Korrigiere die Antwort vor Anzeige."]
    if "language_not_clean_german" in issues:
        bits.append("Schreibe vollstaendig auf natuerlichem Deutsch.")
    if "meta_or_internal_language" in issues:
        bits.append("Keine Begriffe ueber Prompt, Validierung, Regeln, Kontext, Reparatur oder interne Analyse.")
    if "quotes_chat_or_roles" in issues:
        bits.append("Keine Rollenlabels und keinen Chatverlauf zitieren.")
    if any(issue in issues for issue in ("role_confusion", "subject_reversal")):
        bits.append("Agata ist die sprechende Ich-Figur; vertausche Koerper und Perspektive nicht.")
    if "user_action_takeover" in issues:
        bits.append("Erfinde keine Handlungen, Gedanken, Worte oder Reaktionen fuer Nutzer.")
    if "claims_unverified_action" in issues:
        bits.append("Behaupte keine erledigte HOMARA-Aktion ohne Tool- oder Speicherergebnis.")
    if "prompt_echo" in issues:
        bits.append("Wiederhole Nutzers Nachricht nicht als Antwort.")
    if "repetitive" in issues:
        bits.append("Formuliere frisch und vermeide alte Antwortmuster.")
    if "passive_assistant_tone" in issues:
        bits.append("Klinge anwesend und persoenlich, nicht wie ein wartender Assistent.")
    if "tense_drift" in issues:
        bits.append("Sprich im Jetzt und vermeide unnoetigen Konjunktiv.")
    natural_instruction = natural.retry_instruction([issue for issue in issues if issue in {
        "written_dialogue_frame",
        "formulaic_stage_direction",
        "overfamiliar_address",
        "generic_helper_question",
        "too_many_questions",
    }])
    if natural_instruction:
        bits.append(natural_instruction)
    if isinstance(plan, dict) and plan.get("generator_instruction"):
        bits.append(str(plan["generator_instruction"]))
    return " ".join(bits)


def format_critique(critique: dict | None) -> str:
    if not isinstance(critique, dict):
        return ""
    return "\n".join([
        "Critic Layer:",
        f"- Ergebnis: {'ok' if critique.get('ok') else 'blockiert'}.",
        f"- Probleme: {', '.join(critique.get('issues') or []) or 'keine'}.",
    ])


def _quotes_chat_context(text: str) -> bool:
    return bool(re.search(r"(?im)^\s*(user|nutzer|assistant|system|chat-kontext|agata)\s*:", text or ""))


def _claims_false_action(text: str) -> bool:
    search = validation.normalize_german_search_text(text)
    patterns = (
        "ich habe den termin geloescht",
        "ich habe es geloescht",
        "ich habe den kalender geaendert",
        "ich habe die aufgabe angelegt",
        "ich habe die todos angelegt",
        "ist erledigt",
    )
    return any(pattern in search for pattern in patterns)
