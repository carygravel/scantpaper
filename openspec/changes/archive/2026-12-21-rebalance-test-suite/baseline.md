# Pre-change baseline

Recorded before adding the `integration` marker (2026-12-21):

- Collected tests: 3,466 (626 under `dev/tests/`, 2,840 under
  `src/scantpaper/tests/`).
- `slow`-marked tests: 7 (1 in `test_canvas.py`, 2 in `test_page.py`, 4 in
  `test_savethread.py`).
- Fast lane: does not exist yet; `pytest -m "not integration"` matches the
  whole suite because the marker is not registered.
- Full `pytest -q --no-cov --durations=0`: 3,463 passed, 1 xfailed, 2 xpassed
  in 246.26s (a second run measured 250.63s).
- Parsed duration phases (entries at least 0.005s): call 190.2s, setup 8.7s,
  teardown 32.7s.
- Ten slowest test files:

  | Seconds | File |
  |--------:|------|
  | 30.2 | `src/scantpaper/tests/test_dialog_scan_sane.py` |
  | 25.8 | `src/scantpaper/tests/test_docthread.py` |
  | 25.1 | `src/scantpaper/tests/test_savethread.py` |
  | 11.8 | `src/scantpaper/tests/test_tools.py` |
  | 11.5 | `src/scantpaper/tests/test_dialog_scan.py` |
  | 8.8 | `src/scantpaper/tests/test_po_files.py` |
  | 8.6 | `src/scantpaper/tests/test_document.py` |
  | 8.4 | `src/scantpaper/tests/test_app_window.py` |
  | 6.8 | `src/scantpaper/tests/test_frontend_image_sane.py` |
  | 6.8 | `src/scantpaper/tests/test_save_multipage_pdf.py` |

## Phase 1 classification

After adding the `integration` marker and classifying tests:

- Unmarked fast-lane tests: 1,112; integration-marked: 2,354; total: 3,466.
- `slow` selection remains 7 tests, all also marked `integration`.
- `env -u DISPLAY pytest -p no:xvfb -m "not integration"` passed in about
  9.4s without constructing GTK widgets, starting workers, opening SQLite,
  or spawning subprocesses (verified with a guard that rejects those calls
  during the run).


## Phase 2-5 measurements

After teardown fixes, deterministic waits, policy/orchestration extraction,
and handler seam extraction (2026-12-21):

- `test_dialog_scan_sane.py` alone: 95 passed in 3.94s (baseline full-run
  duration 30.2s); full-run duration 3.84s.
- `test_dialog_scan.py` full-run duration 2.53s (baseline 11.5s).
- `test_docthread.py::test_init_race_condition` call 0.14s (previously a fixed
  3s sleep).
- `test_po_files.py` full-run duration 4.34s (baseline 8.8s);
  `test_fail_on_skip.py` 5.83s; `dev/tests/test_launchpad.py` 0.04s.
- Save/import files: `test_savethread.py` 23.71s (baseline 25.1s),
  `test_save_multipage_pdf.py` 6.82s (baseline 6.8s, within variance),
  `test_save_djvu.py` 4.01s, `test_importthread.py` 0.01s.

## Final verification

After completing all phases (2026-12-21):

- Collected tests: 3,585 (1,339 fast-lane unmarked, 2,246 `integration`);
  `slow` selection remains 7 tests, all also marked `integration`.
- Fast lane: `env -u DISPLAY pytest -p no:xvfb -m "not integration"` passed
  1,339 tests in 10.89s (wall time 12.32s), with no display-dependent
  facilities invoked.
- Full `pytest --no-cov -q --durations=0`: 3,582 passed, 1 xfailed, 2 xpassed
  in 177.22s (baseline 246.26s). Parsed phases: call 158.75s, setup 8.83s,
  teardown 0.01s (baseline teardown 32.7s).
- Full `pytest` with coverage: 3,582 passed, 1 xfailed, 2 xpassed in 186.97s;
  total coverage 99.27% against the 99% gate.
- `python3 dev/check_test_coverage.py`: 126 test modules, 0 unexecuted
  statements, 73 partial branches (baseline lowered from 74 to 73); 61
  application modules, 0 unexecuted statements, 170 partial branches locally
  (application baseline kept at 172 for cross-environment variance).
- `ruff check .`, `ruff format --check .`, `ty check .`: clean.
