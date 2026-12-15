# Tasks

## 1. Inline the icon base path

- [x] 1.1 Delete the `hasattr(sys, "frozen")` branch and the `BASE_DIR`
  constant in `src/scantpaper/app.py`, and build the icon search path from
  `pathlib.Path(__file__).resolve().parent / "icons"` inside
  `Application.__init__`. Verify:
  `grep -n "BASE_DIR\|_MEIPASS\|pyinstaller\|frozen" src/scantpaper/app.py`
  returns nothing, and `PYTHONPATH=src python3 -c "import scantpaper.app"`
  succeeds.
- [x] 1.2 In `src/scantpaper/tests/test_app.py`, delete `test_pyinstaller_path`
  and `test_base_dir_frozen`, and remove the now-unused `import importlib` and
  `import sys`.
  Verify: `pytest src/scantpaper/tests/test_app.py` passes,
  `test_application_init_iconpath_in_package` and
  `test_application_init_real_icon_theme` still pass, and grepping
  `src/scantpaper/tests/test_app.py` for `BASE_DIR`, `_MEIPASS`,
  `test_base_dir_frozen`, or `test_pyinstaller_path` returns nothing.

## 2. Integration verification

- [x] 2.1 Run `ruff check .`, `ruff format --check .`, and `ty check .` and
  verify all report no issues.
- [x] 2.2 Run `pytest` and verify the full suite passes with no skips beyond
  the existing environment-dependent ones.
- [x] 2.3 Run `python3 dev/check_test_coverage.py` after the full test run and
  verify zero unexecuted statements and no ratchet regression.
- [x] 2.4 Run `openspec validate --changes --strict --no-interactive` and
  verify the change validates.

## Workflow follow-up

- Archive the change in the commit that ticks task 2.4.
- Run `openspec validate --archived --no-interactive` after archiving.
