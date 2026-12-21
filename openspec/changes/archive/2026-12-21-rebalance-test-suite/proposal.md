# Proposal

## Why

A full `pytest --no-cov` run now takes about 4m10s for 3,466 tests and 86k
lines of test code. That is up from the 2,650 tests recorded by the archived
`2026-11-22-speed-up-test-suite` change, whose remaining follow-ups were
deferred. Most of the cost sits in integration-style tests: real GTK
dialogs/windows and main loops, worker threads, SQLite/session handlers, real
external tools, and subprocess harnesses. Only seven tests carry the `slow`
marker, so `-m "not slow"` is not a usable fast feedback lane, and the
previously deferred follow-ups never addressed the rest of the pyramid.

The suite also accumulates runtime cost as it progresses: the 95-test
`test_dialog_scan_sane.py` file takes 11s alone (6.6s teardown) but 30s in the
full run (25.6s teardown), and its tests leave 90 dead `SaneThread` objects in
`BaseThread.LiveThreads` because cleanup is scheduled through a GLib idle
callback that never runs. The result is slow, history-dependent feedback and
too many behaviour checks asserted through the full widget/thread/tool stack.

## What Changes

- Define explicit test layers: an unmarked fast unit layer, an `integration`
  marker for tests that require GTK windows/event loops, live worker threads,
  SQLite, external tools, or subprocesses, and the existing `slow` marker for
  real-toolchain canaries. Default `pytest` still runs everything; the fast
  lane is selectable with `-m "not integration"`.
- Extract logic from widget and worker classes into plain-Python seams and
  convert the corresponding tests into unit tests: scan option/profile/paper
  policy from `Scan` and `SaneScanDialog`; save/import sequencing and metadata
  decisions from `SaveThread`; window action/state from `ApplicationWindow`;
  and eligible canvas/geometry logic. Keep focused integration tests for
  wiring and a small set of real-tool canaries.
- Remove test-infrastructure overhead: stop worker-thread cleanup from
  stranding GLib idle callbacks and retained objects, replace fixed sleeps and
  long blind main-loop waits with deterministic synchronization, and reduce
  repeated subprocess spawns and per-test GTK construction where it is not
  what the test is proving.
- Update `README.md` and `AGENTS.md` to document the layers and the fast-lane
  selection, while keeping the coverage gate and test-code audit unchanged.

## Capabilities

### New Capabilities

- `test-suite-pyramid`: how the test suite separates fast unit tests from
  marked integration tests, how the fast lane is selected, and how behaviour
  is tested below the widget/thread/tool boundary.

### Modified Capabilities

None. The existing `test-suite-layering` capability remains the save-PDF codec
canary contract.

## Impact

- `pyproject.toml` marker configuration and test fixtures under
  `src/scantpaper/tests/` and `dev/tests/`.
- Seams extracted from `dialog/scan.py`, `dialog/sane.py`, `savethread.py`,
  `app_window.py`, `canvas.py`, and `docthread.py`; `basethread.py` for
  teardown cleanup.
- `README.md` and `AGENTS.md` testing documentation; no user-visible behaviour
  or dependency changes.
