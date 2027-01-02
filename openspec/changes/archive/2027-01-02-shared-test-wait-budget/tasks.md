# Tasks

## 1. Shared wait budgets and helpers

- [x] 1.1 Add `IN_PROCESS_WAIT_MS = 10_000` and `REAL_TOOL_WAIT_MS = 60_000`
  to `src/scantpaper/const.py`, replace `SAFETY_TIMEOUT` in
  `src/scantpaper/loop_helpers.py` with the in-process default, and update the
  timeout diagnostic to name both budgets; verify with unit tests in
  `test_loop_helpers.py` that `safe_mainloop()` uses the in-process budget and
  that the timeout message names the budgets.
- [x] 1.2 Update `wait_until` in `src/scantpaper/conftest.py` to default to
  `IN_PROCESS_WAIT_MS`, and make the blocking fixtures (`import_in_mainloop`,
  the `*_in_mainloop` helpers, `get_page_sync`, `set_device_wait_reload`, and
  `mainloop_with_timeout`) accept an optional timeout defaulting to the
  in-process budget; verify that passing `REAL_TOOL_WAIT_MS` applies the
  generous timeout.
- [x] 1.3 Remove the custom `config.timeout = 10000` assignment from
  `pytest_configure` and update `test_conftest_helpers.py` to assert the
  fixture default budget and timeout behaviour instead of the removed config
  attribute; verify with
  `PYTHONPATH=src pytest src/scantpaper/tests/test_conftest_helpers.py`.

## 2. Real-tool waits

- [x] 2.1 Migrate process-chain, OCR and unpaper waits to
  `REAL_TOOL_WAIT_MS` in `test_process_chain.py`, `test_tesseract.py` and
  `test_unpaper.py`, including the fixture timeout where the awaited operation
  runs Tesseract or unpaper; verify with
  `PYTHONPATH=src pytest src/scantpaper/tests/test_process_chain.py`,
  `PYTHONPATH=src pytest src/scantpaper/tests/test_tesseract.py`, and
  `PYTHONPATH=src pytest src/scantpaper/tests/test_unpaper.py`.
- [x] 2.2 Migrate conversion and save waits to `REAL_TOOL_WAIT_MS` in
  `test_import_djvu.py`, `test_import_multipage_pdf.py`,
  `test_import_hocr.py`, `test_import_tiff.py`, `test_save_djvu.py`,
  `test_save_multipage_pdf.py`, `test_savethread.py`, `test_user_defined.py`
  and `test_tools.py`, plus any other test whose awaited operation invokes
  `convert`, djvulibre, qpdf, OCRmyPDF, Ghostscript, a user-defined tool or a
  post-save hook; verify the affected files pass with
  `PYTHONPATH=src pytest` and that each `@requires_tool` test uses the
  generous budget for its tool wait.

## 3. Remaining timeouts and local wait helpers

- [x] 3.1 Replace the remaining literal `2000`, `5000`, `4000`, `3000` and
  `10000` wait caps in tests with `IN_PROCESS_WAIT_MS`, leaving deliberate
  timeout tests such as `wait_until(..., timeout=1)` and explicit short
  frame/settle sweeps untouched; verify with an AST or grep audit that no
  scattered millisecond wait literal remains except deliberate cases.
- [x] 3.2 Replace the duplicated `_wait_for` helpers in `test_listview.py`,
  `test_dialog_paperlist.py` and `test_thumbnail_display.py` with the shared
  `wait_until` fixture so an unmet condition raises `TimeoutError`, using a
  frame-tick or idle condition for the intentional paint-cycle waits; verify
  these three test modules pass with `PYTHONPATH=src pytest`.

## 4. Documentation

- [x] 4.1 Document the shared in-process and real-tool wait budgets, the
  explicit-timeout exception for timeout behaviour tests, and pytest's
  300-second last-resort limit in the `README.md` testing section and in
  `AGENTS.md`; verify the Markdown line-length rule and that
  `PYTHONPATH=src pytest -m "not integration"` still matches the described
  fast-lane command.

## 5. Stray worker log

- [x] 5.1 Reproduce the `delete_pages` `Specify page_ids` log around
  `test_error_in_process_chain1` followed by `test_error_in_process_chain2`
  with log capture, determine whether it is expected in-test output or a late
  worker response, and either fix teardown so a worker cannot begin new queued
  work after its test or assert/capture the expected error in the originating
  test; verify with the two-test sequence and a regression test that no
  previous-test log reaches the following test.

## 6. Integration checks

- [x] 6.1 Run the complete suite with
  `PYTHONPATH=src pytest --durations=40`, confirm the coverage gate and
  timeout behaviour, and run the required lint/type/spec gates:
  `ruff format --check .`, `ruff check .`, `ty check .`,
  `python3 dev/check_explicit_any.py`,
  `python3 dev/check_test_coverage.py`, and
  `openspec validate --changes --strict --no-interactive`.

## Workflow follow-up

- Archive the change in the commit that ticks its last task.
