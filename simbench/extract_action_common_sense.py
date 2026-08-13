"""Derive common-sense actions for an object name via gpt-5.6-luna.

Used by AssetDB.add_object() the first time an object name enters the
database. The prompt (skills/action_common_sense.md) instructs the model to
reason step by step and self-verify; this module then re-verifies the output
in code and retries with the error attached if the model slipped.

CLI (for testing single names): scripts/extract_action_common_sense.py
"""

from __future__ import annotations

from .db import ACTION_RE
from .llm import MODEL, call_skill

SKILL = "action_common_sense"
N_ACTIONS = 3
MAX_TRIES = 3


def _check(actions: list[str], exclude: set[str]) -> str | None:
    """Return an error message, or None if the action list is valid."""
    if len(actions) != N_ACTIONS:
        return f"expected exactly {N_ACTIONS} actions, got {len(actions)}"
    if len(set(actions)) != N_ACTIONS:
        return f"duplicate actions in {actions}"
    for a in actions:
        if not ACTION_RE.match(a):
            return f"malformed action {a!r} (want <verb>_s, <verb>_o, or 'place')"
        if a in exclude:
            return f"action {a!r} is in exclude_actions"
    return None


def derive_common_sense_actions(obj_name: str, exclude: set[str],
                                hints: dict | None = None) -> tuple[list[str], str]:
    """Return (3 validated actions, source string 'common_sense_<model>').

    `hints` carries instance-specific context (e.g. {"dims_cm": [32, 17, 5]})
    so two assets of the same name can be reasoned about individually.
    """
    payload = {"object_name": obj_name, "exclude_actions": sorted(exclude)}
    if hints:
        payload["instance_info"] = hints
    error = None
    for _ in range(MAX_TRIES):
        if error:
            payload["previous_error"] = f"your last answer was rejected: {error}. Fix it."
        out = call_skill(SKILL, payload)
        actions = list(out.get("actions", []))
        error = _check(actions, exclude)
        if error is None:
            return actions, f"common_sense_{MODEL}"
    raise ValueError(f"common-sense derivation failed for {obj_name!r}: {error}")
