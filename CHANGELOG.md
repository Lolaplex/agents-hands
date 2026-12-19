# Changelog

## 0.1.0 — unreleased

- Initial scaffold: 4 operating modes (guide/dry_run/background/drive)
  with hard mode-enforcement invariants.
- 3-speed brain: L0 deterministic sub-ms reflex grammar, L1 typed
  decider queries, L2 streaming line-by-line action parser.
- Kill switch (double-Esc hard kill, human-input instant pause) and
  risk gate (password/destructive/send/payment approval).
- 6-clock latency telemetry on every dispatch; audit log in the engine.
- CLI (`agents-hands status|guide|dry-run|parse|serve`) with
  `--help-json` contract.
- FastMCP server with `hands_*` tools.
