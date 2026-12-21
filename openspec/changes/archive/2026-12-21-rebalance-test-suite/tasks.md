# Tasks

## 1. Baseline, markers, and fast lane

- [x] 1.1 Record the pre-change baseline: collected test count, marked count,
  full `pytest --no-cov --durations=0` wall time, and the ten slowest files.
  Verify the numbers are written in the pull-request/change notes and the fast
  lane does not yet exist as a baseline.
- [x] 1.2 Register the `integration` marker in `pyproject.toml` alongside the
  existing `slow` marker. Verify `pytest --markers` lists both markers and
  `pytest -m "not integration"` still collects the full suite before
  classification.
- [x] 1.3 Mark tests that require a display/window/main loop, live worker
  thread, SQLite session, external tool, or subprocess with
  `@pytest.mark.integration`; keep `@pytest.mark.slow` on real-toolchain
  canaries and mark those canaries `integration` too. Verify canary selection
  (`pytest --collect-only -q -m slow`) still lists the same canaries and no
  unmarked test constructs a GTK window, starts a worker, opens a session, or
  spawns a subprocess.
- [x] 1.4 Verify the fast lane is display-independent by running
  `env -u DISPLAY pytest -p no:xvfb -m "not integration"`: it must pass without
  starting Xvfb, constructing GTK windows, opening SQLite sessions, or spawning
  external tools, and its wall time must be recorded and lower than the
  baseline.
- [x] 1.5 Document the `integration` and `slow` markers, the unit/integration
  boundary, and both `pytest` and `pytest -m "not integration"` commands in
  `README.md` and `AGENTS.md`. Verify the Markdown line-length test passes and
  the documented fast-lane command runs as written.

## 2. Teardown hygiene and deterministic waits

- [x] 2.1 Make worker-thread cleanup release its GLib sources, pipe
  descriptors, and object reference without relying on a later GLib main loop,
  and add a unit regression test that creates and stops a worker without
  pumping the loop. Verify no dead worker remains in `BaseThread.LiveThreads`
  after teardown and `pytest src/scantpaper/tests/test_basethread.py` passes.
- [x] 2.2 Fix test fixtures that retain GTK dialogs/widgets or live SANE
  threads between tests, using worker doubles where the live thread is not
  under test and explicit destruction otherwise. Verify
  `pytest src/scantpaper/tests/test_dialog_scan_sane.py --no-cov --durations=0`
  has no growing teardown cost and the suite's full-run teardown drops
  measurably against task 1.1.
- [x] 2.3 Replace fixed sleeps and full-timeout-as-pass waits in
  `test_dialog_scan.py`, `test_docthread.py`, and shared main-loop helpers with
  event, callback, or signal waits that fail promptly with a diagnostic when
  unmet. Verify the affected tests pass and the slow tests from task 1.1 no
  longer spend their time in fixed waits.
- [x] 2.4 Reduce repeated subprocess startup in the self-check tests
  (`test_po_files.py`, `test_fail_on_skip.py`, and `test_launchpad.py`) with
  session-scoped fixtures or combined invocations where the scenario checks
  remain distinct, keeping them marked `integration`. Verify each file's
  duration drops against task 1.1 and its existing assertions still pass.
- [x] 2.5 Add or update unit coverage for the changed cleanup and waiting
  helpers so `pytest src/scantpaper/tests/test_basethread.py` and
  `pytest src/scantpaper/tests/test_conftest_helpers.py` pass without a
  display and the coverage audit reports no new missing statements or partial
  branches.

## 3. Extract scan dialog policy

- [x] 3.1 Extract scan option coercion/convergence, profile selection and
  application, paper-size rules, flatbed page limits, page-count rules, and
  busy-state transitions from `dialog/scan.py` and `dialog/sane.py` into
  plain-Python model/controller interfaces with no GTK dependencies. Verify
  the new module imports and tests run without constructing GTK objects or a
  `SaneScanDialog`.
- [x] 3.2 Add unmarked unit tests for every extracted policy branch,
  substituting option, profile, and device data directly instead of mocking
  GTK widgets. Verify the new tests pass with
  `pytest -m "not integration"` and cover the extracted branches.
- [x] 3.3 Rewire `Scan` and `SaneScanDialog` to delegate to the extracted
  policy while keeping their signals and widget updates themselves, and move
  or delete now-duplicated policy assertions from the integration tests while
  retaining widget, signal, and menu/layout tests marked `integration`.
  Verify `test_dialog_scan.py` and `test_dialog_scan_sane.py` pass, the
  coverage gate stays at or above 99%, and `dev/check_test_coverage.py`
  reports no missing statements in the touched modules.

## 4. Extract save and import orchestration

- [x] 4.1 Introduce an injectable external-tool boundary in `savethread.py`
  and `importthread.py` covering conversion, OCR/text embedding, and
  verification commands, while preserving progress and cancellation
  semantics. Verify orchestration tests can substitute the boundary and run
  synchronously without spawning a process.
- [x] 4.2 Add unmarked unit tests for save/import sequencing, metadata,
  progress, cancellation, and format decisions using the substituted boundary
  and the existing `TestOcrmypdfVersionGate` pattern. Verify these tests pass
  with `pytest -m "not integration"` and do not start `ocrmypdf`,
  Ghostscript, `qpdf`, `djvulibre`, or `pdftotext`.
- [x] 4.3 Migrate existing save/import tests that only assert orchestration
  state to the synchronous boundary-substituted form; keep genuine real-tool
  fidelity tests marked `integration` and `slow` where they are canaries.
  Verify `test_savethread.py`, `test_save_multipage_pdf.py`, `test_save_djvu.py`,
  and `test_importthread.py` pass, file wall times drop against task 1.1, and
  the coverage gate and audit stay green.

## 5. Extract window, canvas, and handler seams

- [x] 5.1 Move menu/action dispatch and state-tracking logic that does not
  require widget rendering out of `ApplicationWindow` into plain collaborator
  interfaces, and test it with lightweight fakes without constructing a
  `Gtk.Application` or `ApplicationWindow`. Verify the new tests are unmarked
  and `test_app_window.py` retains only integration-marked widget/wiring tests
  that still pass.
- [x] 5.2 Extract bbox, navigation, hit-testing, and layout calculations from
  `Canvas` into plain geometry helpers and add focused unit tests. Verify the
  new tests pass in the fast lane while existing Cairo/render/widget tests are
  marked `integration` and still pass.
- [x] 5.3 Extract pure transformation/validation logic from `DocThread` and
  `Document` that does not require storage semantics, adding unit tests for
  it; keep SQLite persistence tests as marked integration tests. Verify the
  new unit tests pass in the fast lane and `test_docthread.py` and
  `test_document.py` retain their storage coverage with the audit green.

## 6. Integration verification

- [x] 6.1 Run the complete suite with coverage (`pytest`), the audit
  (`python3 dev/check_test_coverage.py`), `ruff check .`,
  `ruff format --check .`, and `ty check .`; verify all pass and the 99%
  coverage gate and partial-branch ratchets are unchanged.
- [x] 6.2 Run `env -u DISPLAY pytest -p no:xvfb -m "not integration"` and the
  full `pytest --no-cov` and compare against task 1.1: verify the fast lane
  grows in unmarked test count, runs substantially faster, and the full run's
  time and history-dependent teardown cost drop.
- [x] 6.3 Run the OpenSpec validation commands for specs, archived changes,
  and active changes, plus the change-archive and generated-instruction gates;
  verify the change validates strictly and all tasks recorded as complete
  match the implemented work.

## Workflow follow-up

- Archive this change in the commit that ticks its last task, then verify the
  archived specification and validation checks.
