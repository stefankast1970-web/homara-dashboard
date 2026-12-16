"""Agata runtime entry point.

This module is the single deterministic door for a chat turn.  Flask still
owns HTTP, persistence and Ollama I/O, but the runtime owns the structured
turn frame: perception, world state, situation, policy and response plan.
"""

from __future__ import annotations

import copy
import re
from datetime import datetime

from . import affect as affect_model
from . import intent as intent_model
from . import intent_slots
from . import memory_system
from . import perception as perception_model
from . import policy
from . import response_planner
from . import signal_interpreter
from . import situation_engine
from . import temporal as temporal_model
from . import turn_analysis
from . import world_state
from .validation import strip_invisible_text


def clean_prompt(prompt: str) -> str:
    return re.sub(r"\s+", " ", strip_invisible_text(prompt)).strip()


def build_turn(
    *,
    prompt: str,
    history=None,
    session_state: dict | None = None,
    current_place: dict | None = None,
    pending_action: dict | None = None,
    last_action_result: dict | None = None,
    working_memory: dict | None = None,
    memory_text: str = "",
    knowledge_text: str = "",
    idea_pool_text: str = "",
    brain_intent: dict | None = None,
    affect: dict | None = None,
    uncertainty: dict | None = None,
    research_candidate: dict | None = None,
    direct_candidate: bool = False,
    turn_analysis_data: dict | None = None,
    slot_frame: dict | None = None,
    perception_data: dict | None = None,
    now: datetime | None = None,
) -> dict:
    cleaned = clean_prompt(prompt)
    history = history if isinstance(history, list) else []
    session_state = copy.deepcopy(session_state) if isinstance(session_state, dict) else {}
    current_place = current_place if isinstance(current_place, dict) else {}
    pending_action = pending_action if isinstance(pending_action, dict) and pending_action else None
    working_memory = working_memory if isinstance(working_memory, dict) else {}
    last_action_result = last_action_result if isinstance(last_action_result, dict) else {}
    brain_intent = brain_intent if isinstance(brain_intent, dict) else intent_model.classify(cleaned, has_pending_action=bool(pending_action))
    temporal = temporal_model.analyze(cleaned, history=history, now=now)
    turn = turn_analysis_data if isinstance(turn_analysis_data, dict) else turn_analysis.analyze(
        cleaned,
        history=history,
        has_pending_action=bool(pending_action),
    )
    frame = slot_frame if isinstance(slot_frame, dict) else intent_slots.analyze(
        cleaned,
        turn,
        has_pending_action=bool(pending_action),
    )
    perceived = perception_data if isinstance(perception_data, dict) else perception_model.analyze(
        cleaned,
        history=history,
        turn=turn,
        place=current_place,
        intent_frame=frame,
    )
    affect = affect if isinstance(affect, dict) else affect_model.analyze(cleaned, history, brain_intent)
    memory_map = memory_system.build_map(
        memory_text=memory_text,
        knowledge_text=knowledge_text,
        idea_pool_text=idea_pool_text,
        working_memory=working_memory,
        session_state=session_state,
    )
    world = world_state.build(
        perception=perceived,
        session_state=session_state,
        place=current_place,
        pending_action=pending_action,
        last_action_result=last_action_result,
        working_memory=working_memory,
    )
    decision = policy.decide(
        perception=perceived,
        world=world,
        pending_action=pending_action,
        research_candidate=research_candidate,
        direct_candidate=direct_candidate,
    )
    active_state = world_state.update_active(
        session_state,
        world,
        perception=perceived,
        policy=decision,
        last_action_result=last_action_result,
        now=(now.isoformat(timespec="seconds") if isinstance(now, datetime) else None),
    )
    situation = situation_engine.evaluate(
        prompt=cleaned,
        history=history,
        session_state=active_state,
        world=world,
        memory_map=memory_map,
        perception=perceived,
        current_place=current_place,
        temporal=temporal,
        now=now,
    )
    active_state = situation_engine.apply_to_session(active_state, situation)
    signal = signal_interpreter.analyze(
        cleaned,
        history=history,
        memory_map=memory_map,
        situation=situation,
    )
    plan = response_planner.plan(
        perception=perceived,
        world=world,
        policy=decision,
        memory_map=memory_map,
        situation=situation,
        signal=signal,
        temporal=temporal,
    )
    return {
        "cleaned": cleaned,
        "brain_intent": brain_intent,
        "turn_analysis": turn,
        "turn_analysis_text": turn_analysis.format_for_prompt(turn),
        "slot_frame": frame,
        "slot_frame_text": intent_slots.format_for_prompt(frame),
        "perception": perceived,
        "perception_text": perception_model.format_perception(perceived),
        "temporal": temporal,
        "temporal_text": temporal_model.format_for_prompt(temporal),
        "affect": affect,
        "memory_map": memory_map,
        "memory_map_text": memory_system.format_memory_map(memory_map),
        "world_state": world,
        "world_text": world_state.format_world(world),
        "policy_decision": decision,
        "policy_text": policy.format_decision(decision),
        "active_world_state": active_state.get("active_world") if isinstance(active_state, dict) else {},
        "active_world_text": world_state.format_active(active_state.get("active_world") if isinstance(active_state, dict) else {}),
        "situation": situation,
        "situation_text": situation_engine.format_for_prompt(situation),
        "confidence_state": situation.get("confidence_state") if isinstance(situation, dict) else {},
        "signal": signal,
        "signal_text": signal_interpreter.format_for_prompt(signal),
        "response_plan": plan,
        "response_plan_text": response_planner.format_plan(plan),
        "session_state": active_state,
        "uncertainty": uncertainty if isinstance(uncertainty, dict) else {},
    }


def format_turn_debug(turn: dict | None) -> str:
    if not isinstance(turn, dict):
        return ""
    blocks = []
    for key in (
        "turn_analysis_text",
        "perception_text",
        "temporal_text",
        "world_text",
        "situation_text",
        "signal_text",
        "policy_text",
        "response_plan_text",
    ):
        text = str(turn.get(key) or "").strip()
        if text:
            blocks.append(text)
    return "\n\n".join(blocks)
