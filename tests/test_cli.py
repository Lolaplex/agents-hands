import json
import subprocess
import sys

from agents_hands.__main__ import help_json, main


def run_cli(*argv):
    return subprocess.run(
        [sys.executable, "-m", "agents_hands", *argv],
        capture_output=True, text=True, timeout=30,
    )


class TestHelpJson:
    def test_contract(self):
        proc = run_cli("--help-json")
        assert proc.returncode == 0
        data = json.loads(proc.stdout)
        assert data["name"] == "agents-hands"
        for verb in ("status", "parse", "guide", "dry-run", "serve"):
            assert verb in data["commands"], verb

    def test_annotation_modes_are_read_only(self):
        data = help_json()
        assert data["commands"]["guide"]["side_effects"] == "read-only"
        assert data["commands"]["dry-run"]["side_effects"] == "read-only"
        assert data["commands"]["status"]["side_effects"] == "read-only"
        assert data["commands"]["parse"]["side_effects"] == "read-only"

    def test_contract_note_explains_modes(self):
        data = help_json()
        assert "side_effects" in data["contract"]["rule"]


class TestStatusCli:
    def test_status_shape(self):
        proc = run_cli("status")
        assert proc.returncode == 0
        data = json.loads(proc.stdout)
        assert data["ok"]
        assert data["modes"] == ["guide", "dry_run", "background", "drive"]
        assert data["brain_levels"] == ["L0", "L1", "L2"]
        assert "scroll down" in data["l0_vocabulary"]
        assert data["driver_backend"]


class TestParseCli:
    def test_parse_scroll_down(self):
        proc = run_cli("parse", "scroll down")
        assert proc.returncode == 0
        data = json.loads(proc.stdout)
        assert data["matched"] is True
        assert data["action"]["kind"] == "scroll"

    def test_parse_non_reflex(self):
        proc = run_cli("parse", "write me a poem")
        assert proc.returncode == 1
        data = json.loads(proc.stdout)
        assert data["matched"] is False
        assert "vocabulary" in data


class TestGuideDryRunCli:
    def test_guide_never_executes(self):
        proc = run_cli("guide", "--kind", "click", "--target", "Save")
        assert proc.returncode == 0
        data = json.loads(proc.stdout)
        assert data["ok"]
        assert data["result"]["executed"] is False
        assert data["result"]["mode"] == "guide"
        assert len(data["result"]["annotations"]) >= 1
        assert "telemetry" in data["result"]

    def test_dry_run_ghost(self):
        proc = run_cli("dry-run", "--kind", "type", "--text", "hello", "--target", "box")
        assert proc.returncode == 0
        data = json.loads(proc.stdout)
        assert data["result"]["executed"] is False
        assert data["result"]["mode"] == "dry_run"
        assert any("planned" in a["label"] for a in data["result"]["annotations"])

    def test_guide_telemetry_present(self):
        proc = run_cli("guide", "--kind", "click")
        data = json.loads(proc.stdout)
        telemetry = data["result"]["telemetry"]
        for key in ("observation_ms", "think_ms", "gate_ms", "dispatch_ms", "settle_ms", "total_ms"):
            assert key in telemetry, key


def test_no_args_prints_help(capsys):
    rc = main([])
    assert rc == 2
    assert "usage" in capsys.readouterr().out.lower()
