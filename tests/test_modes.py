"""Operating mode enforcement — the package's hard invariant."""
import pytest

from agents_hands.engine import HandsEngine
from agents_hands.modes import (
    ActionRequest,
    annotations_for,
    requires_window_target,
)


class SpyDriver:
    def __init__(self, succeed=True):
        self.calls = []
        self.succeed = succeed

    def actuate(self, action):
        self.calls.append(("actuate", action.action_id))
        return self.succeed

    def actuate_background(self, action):
        self.calls.append(("actuate_background", action.action_id))
        return self.succeed


def click_action(**kwargs):
    return ActionRequest.create("click", target="Save button", **kwargs)


class TestGuideMode:
    def test_never_invokes_driver(self):
        driver = SpyDriver()
        engine = HandsEngine(mode="guide", driver=driver)
        result = engine.dispatch(click_action())
        assert result.executed is False
        assert driver.calls == []  # hard invariant

    def test_emits_annotations(self):
        engine = HandsEngine(mode="guide")
        result = engine.dispatch(click_action())
        assert len(result.annotations) >= 1
        assert result.mode == "guide"
        assert result.annotations[0].kind in {"box", "arrow", "callout", "highlight"}

    def test_works_without_driver(self):
        engine = HandsEngine(mode="guide", driver=None)
        result = engine.dispatch(click_action())
        assert result.executed is False
        assert result.blocked_reason == ""


class TestDryRunMode:
    def test_never_invokes_driver(self):
        driver = SpyDriver()
        engine = HandsEngine(mode="dry_run", driver=driver)
        result = engine.dispatch(click_action())
        assert result.executed is False
        assert driver.calls == []  # hard invariant

    def test_ghost_labels_planned(self):
        engine = HandsEngine(mode="dry_run")
        result = engine.dispatch(click_action())
        assert any("planned" in a.label for a in result.annotations)

    def test_guide_labels_not_planned(self):
        engine = HandsEngine(mode="guide")
        result = engine.dispatch(click_action())
        assert all("planned" not in a.label for a in result.annotations)


class TestBackgroundMode:
    def test_requires_window_target(self):
        driver = SpyDriver()
        engine = HandsEngine(mode="background", driver=driver)
        result = engine.dispatch(click_action())  # no window_id
        assert result.executed is False
        assert "window" in result.blocked_reason.lower()
        assert driver.calls == []

    def test_executes_with_window_id(self):
        driver = SpyDriver()
        engine = HandsEngine(mode="background", driver=driver)
        result = engine.dispatch(click_action(window_id="win-42"))
        assert result.executed is True
        assert driver.calls and driver.calls[0][0] == "actuate_background"
        assert not any(c[0] == "actuate" for c in driver.calls)  # never primary-pointer path

    def test_handle_meta_counts_as_target(self):
        driver = SpyDriver()
        engine = HandsEngine(mode="background", driver=driver)
        action = click_action()
        action.meta["handle"] = "a11y-node-7"
        result = engine.dispatch(action)
        assert result.executed is True

    def test_no_driver_blocks_honestly(self):
        engine = HandsEngine(mode="background", driver=None)
        result = engine.dispatch(click_action(window_id="win-1"))
        assert result.executed is False
        assert "driver" in result.blocked_reason.lower()


class TestDriveMode:
    def test_invokes_driver(self):
        driver = SpyDriver()
        engine = HandsEngine(mode="drive", driver=driver)
        result = engine.dispatch(click_action())
        assert result.executed is True
        assert driver.calls == [("actuate", result.action_id)]

    def test_no_driver_blocks_honestly(self):
        engine = HandsEngine(mode="drive", driver=None)
        result = engine.dispatch(click_action())
        assert result.executed is False
        assert "driver" in result.blocked_reason.lower()

    def test_driver_failure_reported(self):
        driver = SpyDriver(succeed=False)
        engine = HandsEngine(mode="drive", driver=driver)
        result = engine.dispatch(click_action())
        assert result.executed is False  # honest: driver said no


class TestTelemetry:
    def test_six_clock_present_on_every_result(self):
        engine = HandsEngine(mode="guide")
        result = engine.dispatch(click_action())
        data = result.telemetry.to_dict()
        for key in ("observation_ms", "think_ms", "gate_ms", "dispatch_ms", "settle_ms", "total_ms"):
            assert key in data, key
            assert data[key] >= 0.0
        assert data["total_ms"] >= 0.0

    def test_telemetry_present_when_blocked(self):
        engine = HandsEngine(mode="background")
        result = engine.dispatch(click_action())  # blocked: no window
        assert result.telemetry.total_ms >= 0.0

    def test_telemetry_present_when_approval_required(self):
        engine = HandsEngine(mode="drive", driver=SpyDriver())
        action = ActionRequest.create("type", target="password field", text="x", field_type="password")
        result = engine.dispatch(action)
        assert result.approval_required is True
        assert result.telemetry.gate_ms >= 0.0

    def test_audit_log_records_every_dispatch(self):
        engine = HandsEngine(mode="guide")
        engine.dispatch(click_action())
        engine.dispatch(click_action())
        assert len(engine.audit_log) == 2
        entry = engine.audit_log[0]
        assert entry["mode"] == "guide"
        assert "telemetry" in entry
        assert entry["action"]["kind"] == "click"


class TestAnnotations:
    def test_bounds_centered_on_coords(self):
        action = click_action(coords=(500, 300))
        ann = annotations_for(action, ghost=False)[0]
        x, y, w, h = ann.bounds
        assert x + w // 2 == 500
        assert y + h // 2 == 300

    def test_step_numbering(self):
        engine = HandsEngine(mode="guide")
        r1 = engine.dispatch(click_action())
        r2 = engine.dispatch(click_action())
        assert r1.annotations[0].step == 1
        assert r2.annotations[0].step == 2

    def test_requires_window_target_helper(self):
        assert requires_window_target("background", click_action())
        assert not requires_window_target("background", click_action(window_id="w"))
        assert not requires_window_target("drive", click_action())

    def test_invalid_mode_rejected(self):
        with pytest.raises(ValueError):
            HandsEngine(mode="telekinesis")


class TestLastAction:
    def test_last_action_tracked(self):
        engine = HandsEngine(mode="guide")
        action = click_action()
        engine.dispatch(action)
        assert engine.last_action is action

    def test_serializes_result(self):
        engine = HandsEngine(mode="guide")
        data = engine.dispatch(click_action()).to_dict()
        for key in ("action_id", "mode", "executed", "annotations",
                    "telemetry", "blocked_reason", "approval_required"):
            assert key in data
