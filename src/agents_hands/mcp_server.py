"""FastMCP server for agents-hands — 4-mode computer-use tools."""
from __future__ import annotations

import json

try:
    from agents_workspace.mcpserve import MCPServer as FastMCP
except ImportError:  # pragma: no cover - legacy fallback
    from mcp.server.fastmcp import FastMCP

from . import __version__
from .brain import parse_l0_command
from .engine import HandsEngine, KilledError, PausedError
from .modes import ActionRequest

mcp = FastMCP("agents-hands")

# One shared engine per server process so kill-switch state persists.
_ENGINE = HandsEngine(mode="guide")
_KILL_SWITCH = _ENGINE.kill_switch


def _error(exc: Exception) -> str:
    payload = {"ok": False, "error": str(exc)}
    if hasattr(exc, "to_dict"):
        payload.update(exc.to_dict())
    return json.dumps(payload, sort_keys=True)


@mcp.tool()
def hands_status() -> str:
    """Report agents-hands readiness: version, mode, driver, kill switch."""
    return json.dumps({
        "ok": True,
        "version": __version__,
        "modes": ["guide", "dry_run", "background", "drive"],
        "brain_levels": ["L0", "L1", "L2"],
        **_ENGINE.status(),
    }, sort_keys=True)


@mcp.tool()
def hands_guide(kind: str, target: str = "", text: str = "", x: int = 0, y: int = 0) -> str:
    """Annotate an action as overlay guidance — NEVER mutates OS input."""
    action = ActionRequest.create(
        kind, target=target, text=text, coords=(x, y) if (x or y) else None,
    )
    try:
        result = HandsEngine(mode="guide", kill_switch=_KILL_SWITCH).dispatch(action)
        return json.dumps({"ok": True, "result": result.to_dict()}, sort_keys=True)
    except (KilledError, PausedError) as exc:
        return _error(exc)


@mcp.tool()
def hands_dry_run(kind: str, target: str = "", text: str = "", x: int = 0, y: int = 0) -> str:
    """Ghost-annotate the planned action — NEVER mutates OS input."""
    action = ActionRequest.create(
        kind, target=target, text=text, coords=(x, y) if (x or y) else None,
    )
    try:
        result = HandsEngine(mode="dry_run", kill_switch=_KILL_SWITCH).dispatch(action)
        return json.dumps({"ok": True, "result": result.to_dict()}, sort_keys=True)
    except (KilledError, PausedError) as exc:
        return _error(exc)


@mcp.tool()
def hands_execute(kind: str, mode: str = "background", target: str = "",
                  text: str = "", window_id: str = "", x: int = 0, y: int = 0) -> str:
    """Execute an action in background/drive mode. Risk-gated: password
    fields, destructive actions, sends, and payments require approval."""
    action = ActionRequest.create(
        kind, target=target, text=text, window_id=window_id,
        coords=(x, y) if (x or y) else None,
    )
    if mode not in {"background", "drive"}:
        return json.dumps({"ok": False, "error": "hands_execute mode must be 'background' or 'drive'"}, sort_keys=True)
    try:
        engine = HandsEngine(mode=mode, kill_switch=_KILL_SWITCH)  # no driver wired on the server by default
        result = engine.dispatch(action)
        return json.dumps({"ok": result.executed, "result": result.to_dict()}, sort_keys=True)
    except (KilledError, PausedError) as exc:
        return _error(exc)
    except Exception as exc:  # noqa: BLE001 - tools report errors as data
        return _error(exc)


@mcp.tool()
def hands_l0_parse(text: str) -> str:
    """Parse a reflex utterance with the deterministic L0 grammar."""
    action = parse_l0_command(text, last_action=_ENGINE.last_action)
    if action is None:
        return json.dumps({"ok": False, "matched": False, "utterance": text}, sort_keys=True)
    return json.dumps({"ok": True, "matched": True, "action": action.to_dict()}, sort_keys=True)


@mcp.tool()
def hands_kill_switch(event: str = "") -> str:
    """Feed kill-switch events ('escape', 'mouse_move', 'key_press',
    'resume', 'reset') and report the resulting state."""
    if event == "escape":
        _KILL_SWITCH.on_escape()
    elif event in {"mouse_move", "key_press", "mouse", "key"}:
        _KILL_SWITCH.on_human_input(event)
    elif event == "resume":
        _KILL_SWITCH.resume()
    elif event == "reset":
        _KILL_SWITCH.reset()
    elif event:
        return json.dumps({"ok": False, "error": f"unknown kill-switch event {event!r}"}, sort_keys=True)
    return json.dumps({"ok": True, **_KILL_SWITCH.status()}, sort_keys=True)


def serve() -> int:
    mcp.run()
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(serve())
