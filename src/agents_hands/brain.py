"""3-speed brain: L0 reflex grammar, L1 typed decider, L2 streaming parser.

L0 is deterministic and sub-millisecond — zero LLM calls. L1 is a small
typed-query surface. L2 streams newline-delimited action specs so
dispatch begins as soon as the first line arrives.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Callable, Iterator

from .modes import ActionRequest

# ---------------------------------------------------------------- L0

_SCROLL_AMOUNT_SMALL = 240
_SCROLL_AMOUNT = 720

L0_VOCABULARY = (
    "scroll down", "scroll up", "next tab", "prev tab",
    "zoom in", "zoom out", "click", "again", "a little more", "stop",
)


def parse_l0_command(text: str, last_action: ActionRequest | None = None) -> ActionRequest | None:
    """Parse a reflex utterance into an action — deterministic, <1ms,
    zero LLM calls. Returns None when the utterance is not L0."""
    normalized = " ".join(text.strip().lower().split())
    if not normalized:
        return None

    if normalized == "scroll down":
        return ActionRequest.create("scroll", target="page", meta={"direction": "down", "amount": _SCROLL_AMOUNT})
    if normalized == "scroll up":
        return ActionRequest.create("scroll", target="page", meta={"direction": "up", "amount": _SCROLL_AMOUNT})
    if normalized == "next tab":
        return ActionRequest.create("hotkey", target="tab", meta={"keys": ["ctrl", "tab"]})
    if normalized == "prev tab":
        return ActionRequest.create("hotkey", target="tab", meta={"keys": ["ctrl", "shift", "tab"]})
    if normalized == "zoom in":
        return ActionRequest.create("hotkey", target="zoom", meta={"keys": ["ctrl", "+"]})
    if normalized == "zoom out":
        return ActionRequest.create("hotkey", target="zoom", meta={"keys": ["ctrl", "-"]})
    if normalized == "click":
        return ActionRequest.create("click", meta={})
    if normalized == "again":
        if last_action is None:
            return None
        return ActionRequest.create(
            last_action.kind, target=last_action.target, text=last_action.text,
            coords=last_action.coords, window_id=last_action.window_id,
            field_type=last_action.field_type, meta=dict(last_action.meta),
        )
    if normalized == "a little more":
        if last_action is None or last_action.kind != "scroll":
            return None
        return ActionRequest.create(
            "scroll", target=last_action.target or "page",
            meta={"direction": last_action.meta.get("direction", "down"), "amount": _SCROLL_AMOUNT_SMALL},
        )
    if normalized == "stop":
        return ActionRequest.create("annotate", target="__stop__", meta={"stop": True})
    return None


# ---------------------------------------------------------------- L1

@dataclass
class TypedAnswer:
    value: bool
    confidence: float

    def to_dict(self) -> dict:
        return {"value": self.value, "confidence": round(self.confidence, 3)}


def _default_decider(query: str, payload: dict) -> TypedAnswer:
    raise RuntimeError(
        "no L1 decider wired — pass decider_fn to FastDecider "
        "(bounded typed queries only, never free-form generation)"
    )


class FastDecider:
    """Bounded typed queries over an injectable small-model decider."""

    def __init__(self, decider_fn: Callable[[str, dict], TypedAnswer] | None = None):
        self.decider_fn = decider_fn or _default_decider

    def for_me(self, utterance: str) -> TypedAnswer:
        return self.decider_fn("for_me", {"utterance": utterance})

    def step_done(self, obs: dict) -> TypedAnswer:
        return self.decider_fn("step_done", {"obs": obs})

    def risky(self, action: ActionRequest) -> TypedAnswer:
        return self.decider_fn("risky", {"action": action.to_dict()})

    def plan_stale(self, obs: dict) -> TypedAnswer:
        return self.decider_fn("plan_stale", {"obs": obs})


# ---------------------------------------------------------------- L2

def parse_action_line(line: str) -> ActionRequest | None:
    """Parse one newline-delimited action spec (JSON object)."""
    stripped = line.strip()
    if not stripped or stripped.startswith("#"):
        return None
    data = json.loads(stripped)
    if not isinstance(data, dict):
        raise ValueError(f"action spec must be a JSON object, got {type(data).__name__}")
    kind = data.get("kind")
    if not kind:
        raise ValueError("action spec missing 'kind'")
    coords = data.get("coords")
    return ActionRequest.create(
        kind,
        target=str(data.get("target", "")),
        text=str(data.get("text", "")),
        coords=tuple(coords) if coords else None,
        window_id=str(data.get("window_id", "")),
        field_type=str(data.get("field_type", "")),
        meta=dict(data.get("meta", {})),
    )


def stream_plan_actions(line_stream) -> Iterator[ActionRequest]:
    """Yield actions line-by-line as they arrive — dispatch can begin as
    soon as line 1 is available, never waiting for the full plan."""
    for line in line_stream:
        action = parse_action_line(line)
        if action is not None:
            yield action
