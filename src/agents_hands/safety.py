"""Safety plane: kill switch, risk gate, and 6-clock telemetry."""
from __future__ import annotations

import time
from dataclasses import dataclass

from .modes import ActionRequest, SixClockTelemetry

__all__ = ["KillSwitch", "RiskGate", "ApprovalRequiredError", "SixClockTelemetry"]

DOUBLE_ESC_WINDOW_S = 1.0


class KillSwitch:
    """Physical-input vigilance: double-Esc hard kill, human input pause.

    ``resume()`` clears a pause but NEVER a hard kill — that requires an
    explicit ``reset()``.
    """

    def __init__(self, *, clock=None):
        self._clock = clock or time.monotonic
        self.killed = False
        self.paused = False
        self._last_esc_ts: float | None = None

    def on_escape(self, ts: float | None = None) -> bool:
        """Register an Esc press. Two presses within <= 1.0s = hard kill."""
        ts = self._clock() if ts is None else ts
        if self._last_esc_ts is not None and (ts - self._last_esc_ts) <= DOUBLE_ESC_WINDOW_S:
            self.killed = True
            self.paused = True
        self._last_esc_ts = ts
        return self.killed

    def on_human_input(self, kind: str) -> None:
        """Physical mouse move or key press = instant pause."""
        if kind in {"mouse_move", "key_press", "mouse", "key"}:
            self.paused = True

    def resume(self) -> None:
        """Clear the pause. Never clears a hard kill."""
        if not self.killed:
            self.paused = False

    def reset(self) -> None:
        """Explicit operator reset — the only way to clear a hard kill."""
        self.killed = False
        self.paused = False
        self._last_esc_ts = None

    def status(self) -> dict:
        return {"killed": self.killed, "paused": self.paused}


class ApprovalRequiredError(RuntimeError):
    def __init__(self, action: ActionRequest, reason: str):
        self.action = action
        self.reason = reason
        super().__init__(f"approval required for {action.kind!r}: {reason}")

    def to_dict(self) -> dict:
        return {
            "error": "approval_required",
            "reason": self.reason,
            "action": self.action.to_dict(),
        }


SECRET_FIELD_TYPES = {"password", "secret", "pin", "otp"}
SECRET_TARGET_HINTS = ("password", "passwd", "pin", "otp", "secret", "credential", "2fa", "totp")
DESTRUCTIVE_HINTS = ("delete", "remove", "wipe", "format", "rm ", "rm-", "rmdir", "destroy", "drop table")
EXTERNAL_SEND_KINDS = {"send", "submit_email", "post_message"}
EXTERNAL_SEND_HINTS = ("send email", "send message", "post message", "submit_email", "post_message")
PAYMENT_HINTS = ("pay", "checkout", "transfer", "purchase", "buy", "payment", "credit card", "iban")


@dataclass
class RiskVerdict:
    requires_approval: bool
    reason: str = ""

    def to_dict(self) -> dict:
        return {"requires_approval": self.requires_approval, "reason": self.reason}


class RiskGate:
    """Inspect actions; risky ones require mandatory approval."""

    def __init__(self, approved_ids: set[str] | None = None):
        self._approved: set[str] = approved_ids if approved_ids is not None else set()

    def approve(self, action_id: str) -> None:
        self._approved.add(action_id)

    def is_approved(self, action_id: str) -> bool:
        return action_id in self._approved

    def inspect(self, action: ActionRequest) -> RiskVerdict:
        if action.action_id in self._approved:
            return RiskVerdict(requires_approval=False, reason="approved")
        haystack = " ".join(
            part for part in (action.kind, action.target, action.text,
                              action.window_id, action.field_type) if part
        ).lower()

        if action.field_type.lower() in SECRET_FIELD_TYPES:
            return RiskVerdict(True, f"typing into secret field type {action.field_type!r}")
        if action.kind == "type" and any(h in haystack for h in SECRET_TARGET_HINTS):
            return RiskVerdict(True, "target looks like a password/secret field")
        if action.kind in EXTERNAL_SEND_KINDS or any(h in haystack for h in EXTERNAL_SEND_HINTS):
            return RiskVerdict(True, "sending external messages/emails requires approval")
        if any(h in haystack for h in PAYMENT_HINTS):
            return RiskVerdict(True, "financial/payment action requires approval")
        if any(h in haystack for h in DESTRUCTIVE_HINTS):
            return RiskVerdict(True, "destructive action requires approval")
        return RiskVerdict(requires_approval=False)

    def enforce(self, action: ActionRequest) -> None:
        verdict = self.inspect(action)
        if verdict.requires_approval:
            raise ApprovalRequiredError(action, verdict.reason)
