import json

from agents_hands.mcp_server import (
    hands_dry_run,
    hands_execute,
    hands_guide,
    hands_kill_switch,
    hands_l0_parse,
    hands_status,
    mcp,
)


class TestToolSurface:
    def test_exactly_six_tools(self):
        expected = {
            "hands_status", "hands_guide", "hands_dry_run",
            "hands_execute", "hands_l0_parse", "hands_kill_switch",
        }
        assert set(mcp._tools) == expected


class TestStatus:
    def test_shape(self):
        data = json.loads(hands_status())
        assert data["ok"]
        assert data["modes"] == ["guide", "dry_run", "background", "drive"]
        assert data["brain_levels"] == ["L0", "L1", "L2"]
        assert "kill_switch" in data


class TestGuideDryRun:
    def test_guide_never_executes(self):
        data = json.loads(hands_guide("click", target="Save"))
        assert data["ok"]
        assert data["result"]["executed"] is False
        assert data["result"]["annotations"]

    def test_dry_run_never_executes_and_ghosts(self):
        data = json.loads(hands_dry_run("click", target="Save"))
        assert data["ok"]
        assert data["result"]["executed"] is False
        assert any("planned" in a["label"] for a in data["result"]["annotations"])

    def test_telemetry_present(self):
        data = json.loads(hands_guide("click"))
        telemetry = data["result"]["telemetry"]
        for key in ("observation_ms", "think_ms", "gate_ms", "dispatch_ms", "settle_ms", "total_ms"):
            assert key in telemetry, key


class TestExecute:
    def test_background_requires_window(self):
        data = json.loads(hands_execute("click", mode="background"))
        assert data["ok"] is False
        assert "window" in data["result"]["blocked_reason"].lower()

    def test_rejects_annotation_modes(self):
        data = json.loads(hands_execute("click", mode="guide"))
        assert data["ok"] is False
        assert "mode" in data["error"]

    def test_risky_action_approval_required(self):
        data = json.loads(hands_execute("click", mode="drive", target="Pay now"))
        assert data["result"]["approval_required"] is True
        assert data["result"]["executed"] is False

    def test_no_driver_blocks_honestly(self):
        data = json.loads(hands_execute("click", mode="drive", target="Save"))
        assert data["result"]["executed"] is False
        assert "driver" in data["result"]["blocked_reason"].lower()


class TestL0Parse:
    def test_match(self):
        data = json.loads(hands_l0_parse("next tab"))
        assert data["matched"] is True
        assert data["action"]["meta"]["keys"] == ["ctrl", "tab"]

    def test_no_match(self):
        data = json.loads(hands_l0_parse("compose a symphony"))
        assert data["matched"] is False


class TestKillSwitchTool:
    def test_double_escape_kills_and_blocks_execute(self):
        json.loads(hands_kill_switch("reset"))
        json.loads(hands_kill_switch("escape"))
        data = json.loads(hands_kill_switch("escape"))
        assert data["killed"] is True
        blocked = json.loads(hands_execute("click", mode="drive", target="Save"))
        assert blocked["ok"] is False
        assert "kill" in blocked["error"].lower()
        json.loads(hands_kill_switch("reset"))  # leave server state clean

    def test_human_input_pauses(self):
        json.loads(hands_kill_switch("reset"))
        data = json.loads(hands_kill_switch("mouse_move"))
        assert data["paused"] is True
        resumed = json.loads(hands_kill_switch("resume"))
        assert resumed["paused"] is False

    def test_unknown_event(self):
        data = json.loads(hands_kill_switch("explode"))
        assert data["ok"] is False
