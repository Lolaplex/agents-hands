# agents-hands

4-mode computer use for AI coding agents — the hands of the Lolaplex
suite (sibling to agents-eyes, agents-ears, agents-voice, agents-compute).

## Operating modes

| mode | behavior |
| --- | --- |
| `guide` | overlay annotations ONLY — never touches OS input |
| `dry_run` | ghost annotations of the planned action — never touches OS input |
| `background` | executes against a targeted window/browser/a11y handle without hijacking the primary pointer |
| `drive` | full OS input driving (Windows SendInput/UIA, macOS CGEvent/AX, Linux ydotool/portal) behind an injectable actuator driver |

`guide` and `dry_run` are hard-guaranteed mutation-free: the driver is
never invoked.

## 3-speed brain

- **L0** — deterministic sub-millisecond grammar for reflex utterances
  (`scroll down`, `next tab`, `zoom in`, `again`, `a little more`,
  `stop`). Zero LLM calls.
- **L1** — bounded typed decider queries (`for_me`, `step_done`,
  `risky`, `plan_stale`) returning bool+confidence.
- **L2** — streaming plan parser: newline-delimited action specs are
  dispatched line-by-line as soon as they arrive.

## Safety

- **Kill switch** — double `Esc` within one second = hard kill; any
  physical mouse/key input = instant pause. `resume()` never clears a
  hard kill (explicit `reset()` required).
- **Risk gate** — password/secret fields, destructive actions,
  external message sends, and payments always require approval first.
- **6-clock telemetry** — observation/think/gate/dispatch/settle/total
  latency recorded on every dispatch.

## Install

```bash
pip install -e .          # core, zero heavy deps
pip install -e .[mcp]     # FastMCP transport
pip install -e .[test]    # pytest
```

## CLI

```bash
agents-hands --help-json
agents-hands status
agents-hands parse "scroll down"
agents-hands guide --kind click --target "Save button"
agents-hands dry-run --kind type --text "hello" --target "search box"
agents-hands serve
```
