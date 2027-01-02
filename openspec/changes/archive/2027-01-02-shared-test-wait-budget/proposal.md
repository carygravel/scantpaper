# Proposal

## Why

CI test jobs fail intermittently on tight, per-test GLib safety timeouts and
have to be rerun. A recent jammy failure timed out in
`test_error_in_process_chain2`, which uses `safe_mainloop(5000)` around a real
Tesseract OCR chain; the same test passes on rerun. The suite has many such
short caps: 27 `requires_tool` tests still use a 2-second wait, three use
5 seconds, and only two use 10 seconds. Raising one test at a time has already
been needed (`test_process_chain` moved from 2 s to 10 s), so the next slow
runner will simply fail a different test.

## What Changes

- Define shared test-wait budgets: a short budget for pure in-process event
  waits and a generous budget for chains that run real external tools or
  subprocesses.
- Migrate the GLib main-loop wrappers, `wait_until`, `mainloop_with_timeout`
  and the duplicated local `_wait_for` helpers onto those budgets, replacing
  the scattered 2 s/5 s/10 s literals.
- Keep deliberately short waits that test timeout behaviour explicit, and keep
  pytest's 300-second per-test limit as the last-resort hang killer.
- Document the wait-budget contract in the testing documentation.
- Investigate and fix any worker-thread leakage that lets logs from a previous
  test appear in the next test's captured output.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `test-suite-pyramid`: the waiting requirement gains shared wait budgets for
  in-process waits and real-tool integration waits, with explicit exceptions
  for tests that exercise timeout behaviour.

## Impact

- Test infrastructure: `src/scantpaper/loop_helpers.py`,
  `src/scantpaper/conftest.py`, and the local `_wait_for` helpers.
- Tests under `src/scantpaper/tests/` that pass short timeouts to
  `safe_mainloop`, `wait_until`, or `mainloop_with_timeout`.
- Testing documentation in `README.md` (and contribution guidance where it
  names test wait behaviour).
- No application behaviour or runtime dependency changes.
