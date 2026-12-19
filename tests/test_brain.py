"""3-speed brain: L0 grammar, L1 typed decider, L2 streaming parser."""
import time

import pytest

from agents_hands.brain import (
    FastDecider,
    TypedAnswer,
    parse_action_line,
    parse_l0_command,
    stream_plan_actions,
)
from agents_hands.modes import ActionRequest


class TestL0Grammar:
    @pytest.mark.parametrize("text", [
        "scroll down", "scroll up", "next tab", "prev tab",
        "zoom in", "zoom out", "click", "stop",
    ])
    def test_core_vocabulary_parses(self, text):
        action = parse_l0_command(text)
        assert action is not None, text

    def test_scroll_down(self):
        action = parse_l0_command("scroll down")
        assert action.kind == "scroll"
        assert action.meta["direction"] == "down"
        assert action.meta["amount"] > 0

    def test_scroll_up(self):
        action = parse_l0_command("scroll up")
        assert action.meta["direction"] == "up"

    def test_next_tab(self):
        action = parse_l0_command("next tab")
        assert action.kind == "hotkey"
        assert action.meta["keys"] == ["ctrl", "tab"]

    def test_prev_tab(self):
        action = parse_l0_command("prev tab")
        assert action.meta["keys"] == ["ctrl", "shift", "tab"]

    def test_zoom_in_out(self):
        assert parse_l0_command("zoom in").meta["keys"] == ["ctrl", "+"]
        assert parse_l0_command("zoom out").meta["keys"] == ["ctrl", "-"]

    def test_case_and_whitespace_insensitive(self):
        assert parse_l0_command("  Scroll   Down  ") is not None
        assert parse_l0_command("SCROLL UP") is not None

    def test_non_reflex_returns_none(self):
        assert parse_l0_command("please compose a thoughtful email to my landlord") is None
        assert parse_l0_command("") is None

    def test_again_repeats_last_action(self):
        last = ActionRequest.create("scroll", target="page", meta={"direction": "down", "amount": 720})
        action = parse_l0_command("again", last_action=last)
        assert action is not None
        assert action.kind == "scroll"
        assert action.meta["amount"] == 720
        assert action.action_id != last.action_id  # fresh id, no aliasing

    def test_again_without_last_action_returns_none(self):
        assert parse_l0_command("again") is None

    def test_a_little_more_small_scroll(self):
        last = ActionRequest.create("scroll", target="page", meta={"direction": "down", "amount": 720})
        action = parse_l0_command("a little more", last_action=last)
        assert action is not None
        assert action.kind == "scroll"
        assert action.meta["amount"] < 720  # smaller step

    def test_a_little_more_needs_scroll_context(self):
        assert parse_l0_command("a little more") is None
        click = ActionRequest.create("click")
        assert parse_l0_command("a little more", last_action=click) is None

    def test_stop(self):
        action = parse_l0_command("stop")
        assert action.meta.get("stop") is True

    def test_sub_millisecond_deterministic(self):
        """L0 must be fast: 1000 parses well under 100ms total (≪1ms each)."""
        start = time.perf_counter()
        for _ in range(1000):
            parse_l0_command("scroll down")
        elapsed_ms = (time.perf_counter() - start) * 1000
        assert elapsed_ms < 100.0  # generous CI margin over the 1ms/parse budget

    def test_zero_llm_calls(self, monkeypatch):
        """L0 must never touch a network or model — pure stdlib parse."""
        def boom(*args, **kwargs):
            raise AssertionError("L0 attempted an external call")

        monkeypatch.setattr("urllib.request.urlopen", boom)
        assert parse_l0_command("scroll down") is not None


class TestL1FastDecider:
    def decider(self, truthy_for=()):
        def fn(query, payload):
            return TypedAnswer(value=query in truthy_for, confidence=0.9)
        return fn

    def test_for_me(self):
        decider = FastDecider(decider_fn=self.decider({"for_me"}))
        answer = decider.for_me("scroll down for me")
        assert answer.value is True
        assert 0.0 <= answer.confidence <= 1.0

    def test_step_done(self):
        decider = FastDecider(decider_fn=self.decider({"step_done"}))
        assert decider.step_done({"screen": "saved"}).value is True

    def test_risky(self):
        decider = FastDecider(decider_fn=self.decider())
        action = ActionRequest.create("click", target="cancel button")
        assert decider.risky(action).value is False

    def test_plan_stale(self):
        decider = FastDecider(decider_fn=self.decider({"plan_stale"}))
        assert decider.plan_stale({"dom_changed": True}).value is True

    def test_unwired_decider_fails_loudly(self):
        decider = FastDecider()
        with pytest.raises(RuntimeError, match="decider_fn"):
            decider.for_me("hello")

    def test_typed_answer_serializes(self):
        data = TypedAnswer(value=True, confidence=0.9123).to_dict()
        assert data == {"value": True, "confidence": 0.912}


class TestL2StreamingParser:
    def test_parses_json_lines(self):
        lines = [
            '{"kind": "click", "target": "login"}',
            '{"kind": "type", "text": "hello", "target": "search"}',
        ]
        actions = list(stream_plan_actions(iter(lines)))
        assert len(actions) == 2
        assert actions[0].kind == "click"
        assert actions[1].text == "hello"

    def test_streaming_begins_at_line_one(self):
        """Dispatch can start before the stream ends: the first line is
        yielded before later lines are consumed."""
        consumed = []

        def lazy_stream():
            for i, line in enumerate([
                '{"kind": "click", "target": "one"}',
                '{"kind": "click", "target": "two"}',
                '{"kind": "click", "target": "three"}',
            ]):
                consumed.append(i)
                yield line

        iterator = stream_plan_actions(lazy_stream())
        first = next(iterator)
        assert first.target == "one"
        assert consumed == [0]  # line 1 yielded before line 2 was even read

    def test_blank_and_comment_lines_skipped(self):
        lines = ["", "   ", "# comment", '{"kind": "click"}']
        actions = list(stream_plan_actions(lines))
        assert len(actions) == 1

    def test_coords_and_window(self):
        line = '{"kind": "click", "coords": [10, 20], "window_id": "w1"}'
        action = parse_action_line(line)
        assert action.coords == (10, 20)
        assert action.window_id == "w1"

    def test_malformed_line_raises_loudly(self):
        with pytest.raises(ValueError):
            parse_action_line('["not", "an", "object"]')
        with pytest.raises(ValueError):
            parse_action_line('{"target": "no kind"}')

    def test_fresh_action_ids(self):
        lines = ['{"kind": "click"}', '{"kind": "click"}']
        actions = list(stream_plan_actions(lines))
        assert actions[0].action_id != actions[1].action_id
