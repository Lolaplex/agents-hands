"""CLI entry point for agents-hands."""
from __future__ import annotations

import argparse
import json

from . import __version__
from .brain import L0_VOCABULARY, parse_l0_command
from .engine import HandsEngine, KilledError, PausedError
from .modes import ActionRequest, driver_name

READ_ONLY = "read-only"
MUTATING = "mutating"

_CONTRACT_NOTE = {
    "field": "side_effects",
    "rule": (
        "Read commands[name].side_effects. "
        "Missing side_effects metadata means mutating. "
        "guide/dry_run NEVER mutate OS input (overlay annotations only). "
        "status/parse are pure inspection verbs. serve exposes hands_execute "
        "which may actuate under risk-gate + kill-switch supervision."
    ),
}


def _cmd(summary: str, *, side_effects: str, args: list | None = None) -> dict:
    return {"summary": summary, "side_effects": side_effects, "args": args or []}


def help_json() -> dict:
    return {
        "name": "agents-hands",
        "version": __version__,
        "description": "4-mode computer use with a 3-speed brain, kill switch, and risk gate.",
        "contract": _CONTRACT_NOTE,
        "commands": {
            "status": _cmd("engine readiness: mode, driver, kill switch, vocabulary", side_effects=READ_ONLY),
            "parse": _cmd("parse a reflex utterance with the deterministic L0 grammar", side_effects=READ_ONLY,
                          args=[{"name": "text", "help": "utterance, e.g. 'scroll down'"}]),
            "guide": _cmd("annotate an action as overlay guidance — never mutates OS input", side_effects=READ_ONLY,
                          args=[{"name": "--kind", "help": "click|type|scroll|hotkey|focus|navigate|annotate"},
                                {"name": "--target", "help": "target label"},
                                {"name": "--text", "help": "text payload"}]),
            "dry-run": _cmd("ghost-annotate the planned action — never mutates OS input", side_effects=READ_ONLY,
                            args=[{"name": "--kind", "help": "action kind"},
                                  {"name": "--target", "help": "target label"},
                                  {"name": "--text", "help": "text payload"}]),
            "serve": _cmd("run the FastMCP server", side_effects=MUTATING,
                          args=[{"name": "", "help": "exposes hands_execute (actuation under risk-gate/kill-switch supervision)"}]),
        },
        "flags": ["--help-json"],
    }


def _print_json(payload) -> None:
    print(json.dumps(payload, indent=2, sort_keys=True))


def _cmd_status(_args) -> int:
    engine = HandsEngine(mode="guide")
    _print_json({
        "ok": True,
        "version": __version__,
        **engine.status(),
        "modes": ["guide", "dry_run", "background", "drive"],
        "brain_levels": ["L0", "L1", "L2"],
        "l0_vocabulary": list(L0_VOCABULARY),
        "driver_backend": driver_name(),
    })
    return 0


def _cmd_parse(args) -> int:
    action = parse_l0_command(args.text)
    if action is None:
        _print_json({"ok": False, "matched": False, "utterance": args.text,
                     "vocabulary": list(L0_VOCABULARY)})
        return 1
    _print_json({"ok": True, "matched": True, "action": action.to_dict()})
    return 0


def _run_annotation_mode(mode: str, args) -> int:
    action = ActionRequest.create(
        args.kind, target=args.target or "", text=args.text or "",
        coords=(args.x, args.y) if (args.x or args.y) else None,
    )
    try:
        result = HandsEngine(mode=mode).dispatch(action)
    except (KilledError, PausedError) as exc:
        _print_json({"ok": False, "error": str(exc)})
        return 1
    _print_json({"ok": True, "result": result.to_dict()})
    return 0


def _cmd_guide(args) -> int:
    return _run_annotation_mode("guide", args)


def _cmd_dry_run(args) -> int:
    return _run_annotation_mode("dry_run", args)


def _cmd_serve(_args) -> int:
    from .mcp_server import serve
    return int(serve() or 0)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="agents-hands",
        description="4-mode computer use with a 3-speed brain for AI coding agents.",
    )
    parser.add_argument("--help-json", action="store_true",
                        help="Emit the machine-readable CLI contract as JSON.")
    parser.add_argument("--version", action="version", version=f"agents-hands {__version__}")
    sub = parser.add_subparsers(dest="command")

    sub.add_parser("status", help="engine readiness")

    pa = sub.add_parser("parse", help="L0-parse a reflex utterance")
    pa.add_argument("text")

    for name in ("guide", "dry-run"):
        cmd = sub.add_parser(name, help=f"{name} mode annotation")
        cmd.add_argument("--kind", default="click")
        cmd.add_argument("--target", default="")
        cmd.add_argument("--text", default="")
        cmd.add_argument("--x", type=int, default=0)
        cmd.add_argument("--y", type=int, default=0)

    sub.add_parser("serve", help="run the FastMCP server")
    return parser


_COMMANDS = {
    "status": _cmd_status,
    "parse": _cmd_parse,
    "guide": _cmd_guide,
    "dry-run": _cmd_dry_run,
    "serve": _cmd_serve,
}


def main(argv: list | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if getattr(args, "help_json", False):
        _print_json(help_json())
        return 0
    handler = _COMMANDS.get(args.command or "")
    if handler is None:
        parser.print_help()
        return 2
    return int(handler(args) or 0)


if __name__ == "__main__":
    raise SystemExit(main())
