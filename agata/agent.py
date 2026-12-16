"""Agata agent orchestration contracts.

The concrete Flask/Ollama wiring remains in app.py for now. This module names
the target flow so future extraction can move one stage at a time.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable


@dataclass
class AgentHooks:
    perceive: Callable[[str, object], dict]
    update: Callable[[str, str, object], dict]
    generate: Callable[[dict], str]
    validate: Callable[[str, dict, object], str]
    remember: Callable[[str, str], None]


def run_turn(prompt: str, history, hooks: AgentHooks) -> tuple[str, dict]:
    ctx = hooks.perceive(prompt, history)
    raw_reply = hooks.generate(ctx)
    reply = hooks.validate(raw_reply, ctx, history)
    hooks.remember(prompt, reply)
    state = hooks.update(prompt, reply, history)
    return reply, state
