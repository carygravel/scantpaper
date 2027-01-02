# Design

## Context

See `proposal.md` for why the short per-test waits cause CI reruns. The current
test infrastructure spreads timeout policy across several places:

- `src/scantpaper/loop_helpers.py` defines `SAFETY_TIMEOUT = 2000` and makes
  `safe_mainloop()` default to it.
- Tests pass literal caps from `100` to `10000` ms: 165 calls use `2000`, 70
  use `5000`, 19 use the default, and 9 use `10000`.
- `src/scantpaper/conftest.py` sets a custom `config.timeout = 10000` only for
  `mainloop_with_timeout`, while `wait_until` defaults to `2000` ms. Blocking
  fixtures such as `import_in_mainloop` and `get_page_sync` use the default
  `safe_mainloop()`.
- Three test modules duplicate a local `_wait_for` helper whose timeout simply
  returns and lets the test continue, unlike `wait_until`, which raises
  `TimeoutError` with a description.
- Real-tool tests drive OCR, conversion, PDF/DjVu saving, user-defined tools
  and post-save hooks through worker threads. A single operation can exceed
  the short cap on a loaded CI runner while remaining well inside pytest's
  300-second per-test limit.

## Goals / Non-Goals

**Goals:**

- Give tests two shared wait budgets: a short budget for in-process event
  waits and a generous budget for operations that run real external tools or
  subprocesses.
- Make every shared wait helper and fixture accept and default to those
  budgets, with call sites choosing the generous budget only where external
  work is part of the awaited operation.
- Make local wait helpers fail on an unmet condition instead of silently
  returning, matching `wait_until`.
- Keep deliberate timeout tests explicit and unchanged in intent.
- Document the budgets in the testing documentation.

**Non-Goals:**

- Changing application runtime timeouts, worker behaviour, or shipped code
  outside the test wait helper module.
- Replacing real-tool tests with mocks or reducing OCR/conversion coverage.
- Changing pytest's `--timeout=300` last-resort limit.
- Inferring a budget automatically from pytest markers. The `integration`
  marker covers GTK, SQLite and thread tests as well as real tools, so it
  cannot distinguish the two budgets reliably.

## Decisions

### Shared constants live in `const.py`

Define `IN_PROCESS_WAIT_MS = 10_000` and `REAL_TOOL_WAIT_MS = 60_000` in
`src/scantpaper/const.py`, following the project rule that constants used
across modules and tests have a single definition there. `loop_helpers.py`,
`conftest.py` and tests import them from `scantpaper.const`.

`SAFETY_TIMEOUT` is replaced by `IN_PROCESS_WAIT_MS` as the default for
`safe_mainloop`. The timeout message names both budget constants instead of
telling readers to edit `SAFETY_TIMEOUT`.

Ten seconds preserves the existing `mainloop_with_timeout` practice and gives
slow CI runners room to deliver an in-process callback without making a genuine
in-process hang slow to diagnose. Sixty seconds covers cold OCR, Ghostscript,
DjVu and user-tool chains while leaving ample room under the 300-second
per-test limit. A constant alias for the old name is unnecessary because the
wrapper is test infrastructure and has no external callers.

### Budget choice is explicit at the operation being awaited

A wait uses `REAL_TOOL_WAIT_MS` when the operation it waits on can spawn an
external tool or subprocess: Tesseract/tesserocr OCR, unpaper, ImageMagick,
DjVu/cjb2, qpdf, OCRmyPDF/Ghostscript, user-defined tools, post-save hooks,
and PDF/hOCR/TIFF imports that invoke converters. Every other callback,
signal, layout or SQLite/thread condition uses `IN_PROCESS_WAIT_MS`.

Mixed tests choose per wait: an in-process setup step keeps the short budget
even when a later save or OCR step uses the generous one. A test whose subject
is timeout behaviour keeps an explicit short literal timeout, such as the
`1` ms `wait_until` test.

Choosing at the call site rather than from a marker keeps the decision tied to
the real dependency. It also avoids a new marker or hook that could silently
misclassify a test.

### Shared helpers and fixtures take an optional budget

- `safe_mainloop(timeout=IN_PROCESS_WAIT_MS, description=None)`.
- `wait_until(..., timeout=IN_PROCESS_WAIT_MS, description=None)`.
- Blocking fixtures in `conftest.py` (`import_in_mainloop`, the
  `*_in_mainloop` helpers, `get_page_sync`, and `mainloop_with_timeout`) accept
  an optional timeout defaulting to `IN_PROCESS_WAIT_MS`. Call sites whose
  awaited operation invokes an external tool pass `REAL_TOOL_WAIT_MS`.
- `mainloop_with_timeout` no longer reads the custom `config.timeout`
  attribute. The `pytest_configure` assignment and the assertions that check
  it are removed; `pytest_configure` remains responsible only for font
  validation and font-path resolution.

### Duplicated local wait helpers are removed

The three local `_wait_for` helpers in `test_listview.py`,
`test_dialog_paperlist.py` and `test_thumbnail_display.py` silently return when
the condition is still false. Their condition waits move to the shared
`wait_until` fixture, which fails with a diagnostic and cleans up its poll
source. The few tests that deliberately let a frame cycle run wait on a frame
tick or idle condition with `wait_until` instead of using a fixed expiry as a
successful wait; tests that intentionally prove a timeout still use an
explicit short timeout and assert `TimeoutError`.

### The stray worker log is investigated separately

The `delete_pages` `ValueError: Specify page_ids` line in the failing CI log
cannot come from `test_error_in_process_chain2`, which never deletes a page.
It is either late output from the expected `delete_selection` path in a sibling
process-chain test or a worker that outlived its test. The implementation first
reproduces the two-test sequence with log capture. If a previous test's worker
is still draining queued work, teardown (`quit_lingering_threads`) is changed
so a worker cannot begin new queued requests after its test ends and is given
a bounded chance to stop before resources are released; a regression test
checks that the next test's captured log is clean. If the line is instead
emitted inside the same test's expected error path, that test captures or
asserts its expected error directly and no teardown delay is added.

## Risks / Trade-offs

- [Genuine hangs take longer to surface] → The in-process default moves from
  2 s to 10 s and real-tool waits cap at 60 s, but both still fail with a named
  `TimeoutError`, and pytest's 300-second limit remains the final bound.
- [A real-tool wait is misclassified as in-process] → The migration audits
  every `requires_tool` test and every wait whose operation reaches conversion
  or saving code; the call-site rule names the tools to look for. The generous
  budget does not slow passing tests because the loop quits on the callback.
- [Removing custom `config.timeout` changes fixture behaviour] →
  `mainloop_with_timeout` defaults to the same 10-second in-process budget and
  the conftest helper tests are updated to assert the wrapper timeout and
  budget defaults instead of the removed config attribute.
- [Wide test-only migration risks accidental behaviour changes] → Changes stay
  under test infrastructure and tests; the full suite and coverage gate run
  before the change is archived.

## Migration Plan

Implement the constants, helper defaults and fixture changes first with their
tests. Migrate real-tool call sites next, then the remaining literal timeouts
and duplicated `_wait_for` helpers, then update the testing documentation and
resolve the stray-log investigation. Each stage is independently revertible
and leaves the suite runnable; later tuning of either budget only changes the
two constants in `const.py`.
