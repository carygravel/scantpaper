# Tasks

## 1. Resolver and early validation

- [x] 1.1 Add `SCANTPAPER_TEST_FONT`, `resolve_test_font_path()` and
  `load_font_from(path, size)` to `src/scantpaper/conftest.py`. The
  resolver validates a set override, otherwise tries `_FONT_PATHS`, then
  `fc-match`, then returns `None`; `load_font_from` applies Pillow's
  default with the size-then-bitmap fallback. Verify with the unit tests
  added in 1.4.
- [x] 1.2 Extend `pytest_configure` to validate a set
  `SCANTPAPER_TEST_FONT` and raise `pytest.UsageError` naming the
  variable and path when it is missing, unreadable or not a font. Verify
  with `test_pytest_configure_rejects_bad_override` and a valid-override
  case.
- [x] 1.3 Add the session-scoped `test_font_path` fixture returning
  `resolve_test_font_path()`. Verify it is discovered by a test in
  `src/scantpaper/tests/` and returns the environment override when one
  is set for the process.
- [x] 1.4 Add unit tests in
  `src/scantpaper/tests/test_conftest_helpers.py` covering: a valid
  override, a missing override file, an unloadable override file, a
  known path that loads, a known path that fails, an `fc-match` result, a
  missing `fc-match` binary or timeout, and both Pillow default branches.
  Mock `ImageFont.truetype`, `ImageFont.load_default` and
  `subprocess.run`; run `pytest
  src/scantpaper/tests/test_conftest_helpers.py` and confirm it passes
  with no real system font.

## 2. Qbfox image

- [x] 2.1 Give `_create_qbfox_image` a `font_path: str | None = None`
  parameter, load through `load_font_from`, and make the
  `rotated_qbfox_pnm` fixture request `test_font_path`. Verify
  `pytest src/scantpaper/tests/test_conftest_helpers.py` and
  `pytest src/scantpaper/tests/test_51_process_chain.py -k
  "error_in_process_chain"` pass in the canonical environment.
- [x] 2.2 Update the `_create_qbfox_image` tests to pass `font_path=None`
  or a mocked path and mock the loader, so they no longer need a real
  DejaVu file. Verify the tests pass with no system font installed.

## 3. Bilevel canary

- [x] 3.1 In `src/scantpaper/tests/test_1111_save_pdf.py`, remove
  `_FONT_PATHS`, `_try_font` and `_load_font`, import `load_font_from`,
  give `_create_large_bilevel_image` a `font_path: str | None = None`
  parameter, and make `large_bilevel_pbm` request `test_font_path`.
  Verify `pytest src/scantpaper/tests/test_1111_save_pdf.py -m "not
  slow"` passes.
- [x] 3.2 Delete the three `test_load_font_*` tests, whose cases are now
  covered by 1.4, and keep
  `test_create_large_bilevel_image_is_page_sized`. Verify `pytest
  src/scantpaper/tests/test_1111_save_pdf.py -m "not slow"` passes and
  `pytest src/scantpaper/tests/test_1111_save_pdf.py -m slow` passes in
  the canonical environment.
- [x] 3.3 Remove imports left unused by the refactor and verify `ruff
  check src/scantpaper` and `ty check .` report no diagnostics.

## 4. Documentation

- [x] 4.1 Add `SCANTPAPER_TEST_FONT` to the README's "Complete test
  environment" section: it names a font file, an invalid value fails the
  run instead of falling back, and an unset value keeps the
  system-path, `fc-match` and Pillow order. Include an example command
  and verify it with a real font path, for example
  `SCANTPAPER_TEST_FONT="$(fc-match --format=%{file} sans)" pytest
  src/scantpaper/tests/test_conftest_helpers.py`.
- [x] 4.2 Note that a packager can set the variable instead of patching
  the test files, and that `fc-match` still honours `FONTCONFIG_FILE`
  when the variable is unset. Verify the README names both paths.

## 5. Integration checks

- [x] 5.1 Run the full suite with no override and confirm no new skips,
  failures or coverage loss: `pytest`, then
  `python3 dev/check_test_coverage.py`.
- [x] 5.2 Run the suite with `SCANTPAPER_TEST_FONT` set to a real font
  file and confirm the qbfox and canary fixtures use it.
- [x] 5.3 Run `pytest` with `SCANTPAPER_TEST_FONT` set to a nonexistent
  path and confirm the run fails before any test runs, names the
  variable and path, and runs no tests.
- [x] 5.4 Confirm `grep -rn "/usr/share/fonts" src/scantpaper` finds the
  paths only in the `_FONT_PATHS` fallback in `conftest.py`, not in any
  test module.
- [x] 5.5 Run `ruff check .`, `ruff format --check .`, `ty check .`,
  `pytest --fail-on-skip` in the canonical environment, and `openspec
  validate --changes --strict --no-interactive`.

## Workflow follow-up

- Archive the change in the commit that ticks its last task, after
  review.
- Nixpkgs can drop its `substituteInPlace` patches and export
  `SCANTPAPER_TEST_FONT` in `preCheck` once a release contains this
  change. That follow-up lives outside this repository.
