# Proposal

## Why

`app.py` carries a `hasattr(sys, "frozen")` branch that was added in
`e3ce82ac` ("enable the app to be installed system-wide") to support a
PyInstaller bundle. No build script, `.spec` file, CI job, or documentation
has ever accompanied it, and the src-layout move (`28756026`) removed the only
consumer it was written for (`sys.path.insert`). What remains is a speculative
branch that resolves icons to `<_MEIPASS>/icons`, while the package ships them
at `scantpaper/icons`; for a frozen build that contradicts the existing
`icon-loading` spec, which requires resolution from within the installed
package. After the branch goes, `BASE_DIR` has a single use, so the constant
can be inlined too.

## What Changes

- Inline `BASE_DIR` at its only use site in `Application.__init__`: the icon
  directory becomes `Path(__file__).resolve().parent / "icons"`.
- Delete the `hasattr(sys, "frozen")` / `sys._MEIPASS` branch and the
  `BASE_DIR` module constant.
- Delete `test_base_dir_frozen` and `test_pyinstaller_path` from
  `src/scantpaper/tests/test_app.py`: the first tests the deleted branch, and
  the second duplicates `test_application_init_iconpath_in_package` once
  `BASE_DIR` is gone.
- No user-visible change, so no README edit.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

None. The `icon-loading` spec already requires icons to resolve from within the
installed package; this change makes the frozen code path agree with that
requirement rather than changing it. `.openspec.yaml` sets `skip_specs: true`
for this reason.

## Impact

- `src/scantpaper/app.py` (the branch at lines 21-25 and the use at line 58)
- `src/scantpaper/tests/test_app.py` (`test_pyinstaller_path`,
  `test_base_dir_frozen` deleted)
- No dependencies, APIs, packaging, or user-visible behaviour change.
