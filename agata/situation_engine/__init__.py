"""Situation Engine for Agata.

The situation engine is a read-first layer.  It does not generate replies and
does not execute tools.  It builds a compact world picture with confidence
markers before Ollama receives the prompt.
"""

from .confidence import default_confidence_state, format_confidence_state, normalize_confidence_state
from .engine import apply_to_session, evaluate, format_for_prompt
from .rhythm import infer_rhythm

__all__ = [
    "apply_to_session",
    "default_confidence_state",
    "evaluate",
    "format_confidence_state",
    "format_for_prompt",
    "infer_rhythm",
    "normalize_confidence_state",
]
