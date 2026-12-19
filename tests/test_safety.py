"""Kill switch + risk gate."""
import pytest

from agents_hands.engine import HandsEngine, KilledError, PausedError
from agents_hands.modes import ActionRequest
from agents_hands.safety import ApprovalRequiredError, KillSwitch, RiskGate


class TestKillSwitch:
    def test_double_esc_within_one_second_hard_kills(self):
        ks = KillSwitch()
        assert ks.on_escape(ts=100.0) is False
        assert ks.on_escape(ts=100.8) is True  # 0.8s <= 1.0s
        assert ks.killed is True

    def test_esc_exactly_at_boundary_kills(self):
        ks = KillSwitch()
        ks.on_escape(ts=100.0)
        assert ks.on_escape(ts=101.0) is True  # <= 1.0s inclusive

    def test_esc_beyond_one_second_does_not_kill(self):
        ks = KillSwitch()
        ks.on_escape(ts=100.0)
        assert ks.on_escape(ts=101.2) is False  # 1.2s > 1.0s window
        assert ks.killed is False

    def test_single_esc_never_kills(self):
        ks = KillSwitch()
        ks.on_escape(ts=1.0)
        assert ks.killed is False

    def test_human_mouse_input_pauses_instantly(self):
        ks = KillSwitch()
        ks.on_human_input("mouse_move")
        assert ks.paused is True

    def test_human_key_press_pauses_instantly(self):
        ks = KillSwitch()
        ks.on_human_input("key_press")
        assert ks.paused is True

    def test_resume_clears_pause(self):
        ks = KillSwitch()
        ks.on_human_input("mouse_move")
        ks.resume()
        assert ks.paused is False

    def test_resume_never_clears_hard_kill(self):
        ks = KillSwitch()
        ks.on_escape(ts=0.0)
        ks.on_escape(ts=0.5)
        assert ks.killed is True
        ks.resume()
        assert ks.killed is True  # still hard-killed
        assert ks.paused is True

    def test_reset_is_the_only_kill_clear(self):
        ks = KillSwitch()
        ks.on_escape(ts=0.0)
        ks.on_escape(ts=0.5)
        ks.reset()
        assert ks.killed is False
        assert ks.paused is False

    def test_hard_kill_blocks_engine_dispatch(self):
        ks = KillSwitch()
        ks.on_escape(ts=0.0)
        ks.on_escape(ts=0.5)
        engine = HandsEngine(mode="guide", kill_switch=ks)
        with pytest.raises(KilledError):
            engine.dispatch(ActionRequest.create("click"))

    def test_pause_blocks_engine_dispatch(self):
        ks = KillSwitch()
        ks.on_human_input("mouse_move")
        engine = HandsEngine(mode="guide", kill_switch=ks)
        with pytest.raises(PausedError):
            engine.dispatch(ActionRequest.create("click"))
        ks.resume()
        result = engine.dispatch(ActionRequest.create("click"))
        assert result is not None  # dispatchable again after resume


class TestRiskGate:
    def gate(self):
        return RiskGate()

    def test_password_field_type_requires_approval(self):
        action = ActionRequest.create("type", target="login", text="hunter2", field_type="password")
        verdict = self.gate().inspect(action)
        assert verdict.requires_approval is True
        assert "secret" in verdict.reason or "password" in verdict.reason.lower()

    def test_secret_field_type(self):
        action = ActionRequest.create("type", text="x", field_type="secret")
        assert self.gate().inspect(action).requires_approval is True

    def test_target_mentioning_password(self):
        action = ActionRequest.create("type", target="Password input", text="pw")
        assert self.gate().inspect(action).requires_approval is True

    def test_target_mentioning_otp_pin(self):
        for hint in ("OTP field", "enter pin here"):
            action = ActionRequest.create("type", target=hint, text="123456")
            assert self.gate().inspect(action).requires_approval is True, hint

    def test_destructive_delete(self):
        action = ActionRequest.create("click", target="Delete repository")
        assert self.gate().inspect(action).requires_approval is True

    def test_destructive_rm_wipe_format(self):
        for hint in ("rm -rf build", "wipe disk", "format drive", "remove account"):
            action = ActionRequest.create("type", text=hint)
            assert self.gate().inspect(action).requires_approval is True, hint

    def test_external_send_email(self):
        action = ActionRequest.create("click", target="Send email")
        assert self.gate().inspect(action).requires_approval is True

    def test_post_message(self):
        action = ActionRequest.create("click", target="post_message button")
        assert self.gate().inspect(action).requires_approval is True

    def test_payment_actions(self):
        for hint in ("Pay now", "checkout", "transfer funds", "purchase item"):
            action = ActionRequest.create("click", target=hint)
            assert self.gate().inspect(action).requires_approval is True, hint

    def test_benign_action_passes(self):
        action = ActionRequest.create("click", target="Save button")
        assert self.gate().inspect(action).requires_approval is False

    def test_benign_scroll_passes(self):
        action = ActionRequest.create("scroll", target="page")
        assert self.gate().inspect(action).requires_approval is False

    def test_approval_unblocks_action(self):
        gate = self.gate()
        action = ActionRequest.create("click", target="Delete repository")
        assert gate.inspect(action).requires_approval is True
        gate.approve(action.action_id)
        assert gate.inspect(action).requires_approval is False

    def test_enforce_raises(self):
        action = ActionRequest.create("click", target="Pay now")
        with pytest.raises(ApprovalRequiredError) as err:
            self.gate().enforce(action)
        assert err.value.action is action
        assert err.value.to_dict()["error"] == "approval_required"

    def test_engine_marks_approval_required_without_executing(self):
        class SpyDriver:
            def actuate(self, action):
                raise AssertionError("driver must not run for unapproved risky actions")
            def actuate_background(self, action):
                raise AssertionError("driver must not run for unapproved risky actions")

        engine = HandsEngine(mode="drive", driver=SpyDriver())
        action = ActionRequest.create("click", target="Pay now")
        result = engine.dispatch(action)
        assert result.executed is False
        assert result.approval_required is True
        assert result.blocked_reason

    def test_engine_executes_after_approval(self):
        calls = []

        class Driver:
            def actuate(self, action):
                calls.append(action.action_id)
                return True
            def actuate_background(self, action):
                return True

        engine = HandsEngine(mode="drive", driver=Driver())
        action = ActionRequest.create("click", target="Pay now")
        engine.risk_gate.approve(action.action_id)
        result = engine.dispatch(action)
        assert result.executed is True
        assert result.approval_required is False
        assert calls == [action.action_id]
