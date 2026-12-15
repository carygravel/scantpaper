# Design

## Context

See `proposal.md` - Why. Two facts shape the approach:

- `BASE_DIR` is a module constant in `app.py` with one consumer, the icon
  search path built in `Application.__init__`.
- The `icon-loading` spec requires icons to resolve from within the installed
  package, never from a path outside it. `pyproject.toml` ships the icons as
  package data (`scantpaper = ["app.ui", "icons/**/*"]`).

## Goals / Non-Goals

**Goals:**

- Remove the unbacked PyInstaller branch and the single-use constant.
- Keep icon resolution identical for every supported mode (source checkout,
  wheel, distro package).
- Keep existing icon-search-path assertions covering the inlined path.

**Non-Goals:**

- Changing where icons are installed or how the distro fallback path works.
- Adding a PyInstaller build. If one is ever added, its `.spec` file owns the
  resource layout, and this code can be revisited with a real bundle to test.

## Decisions

### D1. Inline `Path(__file__).resolve().parent` at the use site

`BASE_DIR` exists only to feed `Path(BASE_DIR) / "icons"`. Inlining removes a
module-level name whose meaning is not obvious from its definition and whose
scope invites reuse from other modules. The alternative - keeping the constant
and only deleting the branch - leaves a one-use indirection.

Rejected alternative: keep `BASE_DIR` because tests patch it. No test needs
the indirection: the in-package and real-theme tests already compute the same
path from `__file__`.

### D2. Delete the `sys.frozen` branch rather than fix it

If a frozen build were supported, the correct base would be
`Path(__file__).parent` (the `scantpaper/` directory inside the bundle), not
`sys._MEIPASS` (the bundle root), because package data lives under the package
directory. Since no frozen build exists, fixing the branch would encode a
layout assumption that no `.spec` file validates. Deleting it makes the
non-frozen path the only path, and that path is already correct for a frozen
build.

Rejected alternative: replace `_MEIPASS` with `Path(__file__).parent` inside
the branch. That collapses both arms to the same expression, leaving dead
code.

### D3. Delete both PyInstaller-related tests with no replacement

- `test_base_dir_frozen` reloads `app_module` to assert `BASE_DIR ==
  sys._MEIPASS`; both the constant and the branch are going, so it has no
  subject.
- `test_pyinstaller_path` patches `BASE_DIR` to `/fake/meipass` and asserts
  `set_search_path(["/fake/meipass/icons"])`. With `BASE_DIR` gone it would
  have to patch `app_module.__file__`, at which point it asserts exactly what
  `test_application_init_iconpath_in_package` already asserts from the same
  expression. The synthetic base directory added no information once the
  frozen path is gone.

No new test is needed. Existing coverage already exercises the inlined
statement and both arms of the `is_dir` branch:

- Every `Application()` call executes the inlined path expression.
- `test_application_init_iconpath_fallback` covers the `is_dir` false arm.
- `test_application_init_iconpath_in_package` covers the true arm and asserts
  `set_search_path` receives the package icon path.
- `test_application_init_real_icon_theme` asserts the real theme gets that
  path first.

Deleting `test_base_dir_frozen` also leaves `import importlib` and `import
sys` unused in `test_app.py`; remove both with the test. `test_handle_exception`
patches `"sys.__excepthook__"` by string, so it does not need the module
import.

## Risks / Trade-offs

- **A future frozen build silently loses its hook** -> none exists today; a
  real bundle is the right place to reintroduce one, with a `.spec` file and a
  test that builds it.
- **Coverage gate** -> deleting two statements and two tests cannot lower the
  percentage; the three existing `__init__` icon tests still execute the
  inlined statement and both `is_dir` branches. `dev/check_test_coverage.py`
  should stay at zero unexecuted statements.

## Migration Plan

Single commit: inline the expression, delete the branch, constant, and both
obsolete tests (plus the unused `importlib` and `sys` imports), then run
`ruff`, `ty`, `pytest`, and the coverage audit. No rollback concerns; the
change is internal.
