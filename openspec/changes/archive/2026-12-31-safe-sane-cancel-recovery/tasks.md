# Tasks

## 1. Worker-owned cancellation and setup-phase cancels

- [x] 1.1 Add acquisition phase tracking to `SaneThread.do_scan_page()` so
  setup (`start()`/`get_parameters()`) and transfer (`snap()`) are
  distinguishable, and verify with unit tests that `_scan_phase` reaches
  transfer only once `snap()` is entered.
- [x] 1.2 Make `do_scan_page()` check `_cancel_requested` after `start()` and
  after `get_parameters()` and abort before `snap()` when cancelled; verify
  with a unit/integration test that a cancel during setup imports no page and
  does not call `snap()`.
- [x] 1.3 Restrict the main-thread best-effort `device_handle.cancel()` in
  `_request_device_cancel()` to the transfer phase and keep session teardown
  on the queued `cancel` request handled by the worker; verify with tests that
  setup-phase cancels do not call the handle from the main thread.

## 2. Safe retirement of an abandoned SANE worker

- [x] 2.1 Replace `abandon_batch()`'s helper-thread
  `_close_device_best_effort()` with a retirement flag that drops the
  abandoned scan callbacks, leaves the handle alone, and lets the owning
  worker cancel/close the session itself
  once the in-flight request returns; verify with unit tests that retirement
  never calls `handle.close()` from a non-worker thread and never opens a new
  worker/handle while the old request is in flight.
- [x] 2.2 Have the retiring worker release its device session and GLib
  resources and report completion through the response queue (or equivalent
  main-loop callback) without importing or re-queuing a late page; verify with
  tests that a late-returning abandoned page is ignored and that the old
  worker exits and reports retirement.
- [x] 2.3 Remove the now-unused `_device_recovery_needed` flag or repurpose it
  as the retirement state, and verify `ty check .` and `ruff check .` report
  no issue.

## 3. Deferred dialog recovery

- [x] 3.1 Change `SaneScanDialog._cancel_watchdog()` so a timeout reports the
  failure, clears the running scan state, and requests worker retirement
  without closing the handle or creating/opening a new worker; verify with
  dialog unit tests that scan remains unavailable and no new `SaneThread` or
  `scan_options()` call occurs at timeout.
- [x] 3.2 Make `_recover_after_cancel()` run only from the observed retirement
  callback, create the new `SaneThread`, and reopen the device then; verify
  with tests that the new worker starts only after retirement and a
  subsequent scan succeeds, and that a destroyed dialog ignores a late
  retirement callback.
- [x] 3.3 Update the existing cancel/watchdog/recovery tests to assert the new
  contract (no concurrent close/reopen, pages kept, failure reported, scan
  re-enabled after retirement); verify the targeted test modules pass.

## 4. Regression coverage and user-facing documentation

- [x] 4.1 Add a scanner-like fake-backend regression test where `snap()` blocks
  past the recovery timeout and then returns, verifying the application stays
  responsive, no crash or concurrent handle teardown occurs, the late page is
  discarded, and a later scan acquires pages; verify it passes in the
  integration test suite.
- [x] 4.2 Document the corrected cancel behaviour (a stuck scanner backend is
  reported and the document stays usable rather than the application
  crashing) in `README.md` and `changelog.md`, wrapping Markdown lines at 80
  columns.
- [x] 4.3 Run `pytest`, `ruff check .`, `ruff format --check .`, `ty check .`,
  and `python3 dev/check_test_coverage.py`; verify all pass with no new
  uncovered statements and no lint/type diagnostics.

## Workflow follow-up

- Run the OpenSpec validation commands for the change before review, then
  archive the change in the commit that ticks the final task.
