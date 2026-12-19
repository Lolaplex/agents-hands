"""HandsEngine — orchestrates safety gates, mode execution, telemetry,
and the audit log for every dispatched action."""
from __future__ import annotations

import time

from .modes import (
    ActionRequest,
    ActionResult,
    OperatingMode,
    SixClockTelemetry,
    annotations_for,
    driver_name,
    now_ms,
    requires_window_target,
)
from .safety import KillSwitch, RiskGate


class KilledError(RuntimeError):
    pass


class PausedError(RuntimeError):
    pass


class NoDriverError(RuntimeError):
    def __init__(self, mode: str):
        super().__init__(
            f"mode {mode!r} requires an actuator driver — none wired. "
            f"Platform backend would be {driver_name()}."
        )


class HandsEngine:
    def __init__(
        self,
        mode: OperatingMode = "guide",
        driver=None,
        kill_switch: KillSwitch | None = None,
        risk_gate: RiskGate | None = None,
        step_counter_start: int = 0,
    ):
        if mode not in {"guide", "dry_run", "background", "drive"}:
            raise ValueError(f"unknown operating mode {mode!r}")
        self.mode: OperatingMode = mode
        self.driver = driver
        self.kill_switch = kill_switch or KillSwitch()
        self.risk_gate = risk_gate or RiskGate()
        self._step = step_counter_start
        self.audit_log: list[dict] = []
        self.last_action: ActionRequest | None = None

    # ------------------------------------------------------------ core

    def dispatch(self, action: ActionRequest) -> ActionResult:
        """Run one action through observation -> gate -> mode execution
        with full 6-clock telemetry. Never raises for approval blocks —
        they return honest results; hard kill/pause raise loudly."""
        clocks: dict[str, float] = {}
        t0 = now_ms()

        # observation clock: kill-switch vigilance + mode validation
        if self.kill_switch.killed:
            raise KilledError("kill switch engaged — reset() required before any dispatch")
        if self.kill_switch.paused:
            raise PausedError("human input detected — engine paused; resume() to continue")
        window_error = requires_window_target(self.mode, action)
        clocks["observation_ms"] = now_ms() - t0

        # think clock: annotation planning (the only "thinking" the engine does)
        t_think = now_ms()
        self._step += 1
        ghost = self.mode == "dry_run"
        annotations = annotations_for(action, ghost=ghost, step=self._step)
        clocks["think_ms"] = now_ms() - t_think

        # gate clock: risk inspection
        t_gate = now_ms()
        verdict = self.risk_gate.inspect(action)
        clocks["gate_ms"] = now_ms() - t_gate

        if window_error:
            return self._finish(action, False, annotations, clocks, t0, blocked_reason=window_error)
        if verdict.requires_approval:
            return self._finish(
                action, False, annotations, clocks, t0,
                blocked_reason=verdict.reason, approval_required=True,
            )

        # dispatch clock: mode execution
        t_dispatch = now_ms()
        executed = False
        blocked = ""
        try:
            if self.mode in {"guide", "dry_run"}:
                # hard invariant: driver is NEVER invoked in these modes
                executed = False
            elif self.mode == "background":
                if self.driver is None:
                    raise NoDriverError(self.mode)
                executed = bool(self.driver.actuate_background(action))
            elif self.mode == "drive":
                if self.driver is None:
                    raise NoDriverError(self.mode)
                executed = bool(self.driver.actuate(action))
        except NoDriverError as exc:
            blocked = str(exc)
        clocks["dispatch_ms"] = now_ms() - t_dispatch

        # settle clock: post-action bookkeeping
        t_settle = now_ms()
        if executed or self.mode in {"guide", "dry_run"}:
            self.last_action = action
        clocks["settle_ms"] = now_ms() - t_settle

        return self._finish(action, executed, annotations, clocks, t0, blocked_reason=blocked)

    def _finish(self, action, executed, annotations, clocks, t0, *, blocked_reason="", approval_required=False) -> ActionResult:
        telemetry = SixClockTelemetry(
            observation_ms=clocks.get("observation_ms", 0.0),
            think_ms=clocks.get("think_ms", 0.0),
            gate_ms=clocks.get("gate_ms", 0.0),
            dispatch_ms=clocks.get("dispatch_ms", 0.0),
            settle_ms=clocks.get("settle_ms", 0.0),
            total_ms=now_ms() - t0,
        )
        result = ActionResult(
            action_id=action.action_id,
            mode=self.mode,
            executed=executed,
            annotations=annotations,
            telemetry=telemetry,
            blocked_reason=blocked_reason,
            approval_required=approval_required,
        )
        self.audit_log.append({
            "ts": time.time(),
            "mode": self.mode,
            "action": action.to_dict(),
            "executed": executed,
            "blocked_reason": blocked_reason,
            "approval_required": approval_required,
            "telemetry": telemetry.to_dict(),
        })
        return result

    # ------------------------------------------------------------ sugar

    def guide(self, kind: str, target: str = "", text: str = "",
              coords=None, step: int | None = None) -> ActionResult:
        action = ActionRequest.create(kind, target=target, text=text, coords=coords)
        return self.dispatch(action)

    def status(self) -> dict:
        return {
            "mode": self.mode,
            "driver": driver_name(),
            "driver_wired": self.driver is not None,
            "kill_switch": self.kill_switch.status(),
            "steps": self._step,
            "audit_entries": len(self.audit_log),
        }
