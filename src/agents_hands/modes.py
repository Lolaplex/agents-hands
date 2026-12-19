"""Operating modes, action types, and overlay annotations.

Mode enforcement is the package's hard invariant: ``guide`` and
``dry_run`` never invoke the actuator driver — annotations only.
"""
from __future__ import annotations

import time
import uuid
from dataclasses import dataclass, field
from typing import Literal, Protocol

OperatingMode = Literal["guide", "dry_run", "background", "drive"]
ActionKind = Literal["click", "type", "scroll", "hotkey", "focus", "navigate", "annotate"]
AnnotationKind = Literal["box", "arrow", "callout", "highlight"]

MODES: tuple[str, ...] = ("guide", "dry_run", "background", "drive")
NON_MUTATING_MODES: frozenset[str] = frozenset({"guide", "dry_run"})


@dataclass
class OverlayAnnotation:
    kind: AnnotationKind
    bounds: tuple[int, int, int, int]
    label: str = ""
    step: int | None = None

    def to_dict(self) -> dict:
        return {
            "kind": self.kind,
            "bounds": list(self.bounds),
            "label": self.label,
            "step": self.step,
        }


@dataclass
class ActionRequest:
    action_id: str
    kind: ActionKind
    target: str = ""
    text: str = ""
    coords: tuple[int, int] | None = None
    window_id: str = ""
    field_type: str = ""
    meta: dict = field(default_factory=dict)

    @classmethod
    def create(cls, kind: ActionKind, **kwargs) -> "ActionRequest":
        return cls(action_id=uuid.uuid4().hex[:12], kind=kind, **kwargs)

    def to_dict(self) -> dict:
        return {
            "action_id": self.action_id,
            "kind": self.kind,
            "target": self.target,
            "text": self.text,
            "coords": list(self.coords) if self.coords else None,
            "window_id": self.window_id,
            "field_type": self.field_type,
            "meta": dict(self.meta),
        }


@dataclass
class SixClockTelemetry:
    observation_ms: float = 0.0
    think_ms: float = 0.0
    gate_ms: float = 0.0
    dispatch_ms: float = 0.0
    settle_ms: float = 0.0
    total_ms: float = 0.0

    def to_dict(self) -> dict:
        return {
            "observation_ms": round(self.observation_ms, 3),
            "think_ms": round(self.think_ms, 3),
            "gate_ms": round(self.gate_ms, 3),
            "dispatch_ms": round(self.dispatch_ms, 3),
            "settle_ms": round(self.settle_ms, 3),
            "total_ms": round(self.total_ms, 3),
        }


@dataclass
class ActionResult:
    action_id: str
    mode: OperatingMode
    executed: bool
    annotations: list[OverlayAnnotation]
    telemetry: SixClockTelemetry
    blocked_reason: str = ""
    approval_required: bool = False

    def to_dict(self) -> dict:
        return {
            "action_id": self.action_id,
            "mode": self.mode,
            "executed": self.executed,
            "annotations": [a.to_dict() for a in self.annotations],
            "telemetry": self.telemetry.to_dict(),
            "blocked_reason": self.blocked_reason,
            "approval_required": self.approval_required,
        }


class ActuatorDriver(Protocol):
    """OS input actuation backend (Windows SendInput/UIA, macOS
    CGEvent/AX, Linux ydotool/portal). Tests inject fakes; guide/dry_run
    must NEVER reach this protocol."""

    def actuate(self, action: ActionRequest) -> bool:
        ...

    def actuate_background(self, action: ActionRequest) -> bool:
        ...


def driver_name() -> str:
    import sys
    return {
        "win32": "SendInput/UIA",
        "darwin": "CGEvent/AX",
    }.get(sys.platform, "ydotool/portal")


def annotations_for(action: ActionRequest, *, ghost: bool, step: int | None = None) -> list[OverlayAnnotation]:
    """Build overlay annotations for an action without mutating anything."""
    x, y = action.coords or (0, 0)
    w, h = 120, 40
    bounds = (max(0, x - w // 2), max(0, y - h // 2), w, h)
    if action.kind == "annotate":
        kind: AnnotationKind = "callout"
    elif action.kind in {"click", "type", "focus"}:
        kind = "highlight"
    elif action.kind in {"scroll", "navigate"}:
        kind = "arrow"
    else:
        kind = "box"
    label_prefix = "planned: " if ghost else ""
    label = f"{label_prefix}{action.kind}"
    if action.target:
        label = f"{label} → {action.target}"
    return [OverlayAnnotation(kind=kind, bounds=bounds, label=label, step=step)]


class ModeViolationError(RuntimeError):
    """A non-mutating mode attempted actuation — critical invariant breach."""


def enforce_never_actuate(mode: OperatingMode) -> None:
    if mode in NON_MUTATING_MODES:
        raise ModeViolationError(f"mode {mode!r} must never invoke the actuator driver")


def requires_window_target(mode: OperatingMode, action: ActionRequest) -> str:
    """Background mode requires a targeted window/handle."""
    if mode == "background" and not (action.window_id or action.meta.get("handle")):
        return "background mode requires a targeted window_id or handle"
    return ""


def now_ms() -> float:
    return time.perf_counter() * 1000.0
