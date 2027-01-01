# Tasks

## 1. Require the openSUSE OSD data package

- [x] 1.1 Replace `Recommends: tesseract-ocr-traineddata-osd` with
  `Requires: tesseract-ocr-traineddata-osd` in
  `packaging/opensuse/scantpaper.spec` and verify the rendered spec carries
  the `Requires` line for both openSUSE targets.
- [x] 1.2 Update the openSUSE packaging test in
  `src/scantpaper/tests/test_packaging_versions.py` to assert the `Requires`
  line and verify the targeted packaging tests pass.
- [x] 1.3 Update the openSUSE install notes in `README.md` and the
  `changelog.md` entry to say the OSD data package is required and installed
  automatically; verify the text no longer calls it a weak dependency.
- [x] 1.4 Run `ruff check .`, `ruff format --check .`, `ty check .`,
  `python3 dev/check_explicit_any.py` and the targeted packaging, OpenSpec
  and markdown tests; verify all pass.
- [x] 1.5 Run the OpenSpec validation commands and `check_change_archive.py`;
  verify they pass before archiving.

## Workflow follow-up

- Archive the change in the commit that ticks its last task, then rerun the
  OpenSpec validation commands against the archived tree.
