# AGENTS.md — agents-hands Developer Guidelines

## Architecture Principles

- **Hands for coding agents**: 4-mode computer use (guide / dry_run /
  background / drive) with a 3-speed brain (L0 reflex grammar, L1 typed
  decider, L2 streaming planner) as MCP server and CLI.
- **Mode honesty is a hard invariant**: `guide` and `dry_run` NEVER
  invoke the actuator driver — they emit overlay annotations only. Any
  code path that mutates OS input from those modes is a critical bug.
- **Background never hijacks**: `background` mode requires a targeted
  `window_id`/handle and must not move the primary pointer.
- **Kill switch beats everything**: double-Esc within one second is a
  hard kill (explicit `reset()` required to clear); physical human input
  is an instant pause. `resume()` never clears a hard kill.
- **Risk gate fails toward approval**: password/secret fields,
  destructive actions, external sends, and payments require approval —
  never executed silently.
- **Zero heavy dependencies**: pure Python standard library core
  + `agents-workspace>=0.3.0,<1`. All OS actuation is behind the
  injectable `ActuatorDriver` protocol. `mcp` is an optional extra.
- **Deterministic tests**: the driver, kill-switch timestamps, decider,
  and planner streams are all injectable. CI never touches a real
  display, input device, or LLM.
- **Telemetry always**: every dispatch carries 6-clock latency
  (observation/think/gate/dispatch/settle/total).

## Commands

- Tests: `python -m pytest -q`
- Contract: `python -m agents_hands --help-json`
- Status: `python -m agents_hands status`
- Parse: `python -m agents_hands parse "scroll down"`
- Guide: `python -m agents_hands guide --kind click --target X`
- Dry-run: `python -m agents_hands dry-run --kind type --text T`
- FastMCP: `python -m agents_hands serve`

## MCP Tools

- `hands_status`, `hands_guide`, `hands_dry_run`, `hands_execute`,
  `hands_l0_parse`, `hands_kill_switch`.

## Git

Base branch: `dev`. PRs target `dev`; never push directly to `dev` or `main`.
