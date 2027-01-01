# Tasks

## 1. Declare and test the OSD recommendations

- [x] 1.1 Add `Recommends: tesseract-osd` to
  `packaging/fedora/scantpaper.spec` and verify the rendered spec keeps the
  line when built with `dev/prepare_rpm.py`.
- [x] 1.2 Add `Recommends: tesseract-ocr-traineddata-osd` to
  `packaging/opensuse/scantpaper.spec` and verify the line is present in both
  the Leap 16.0 and Tumbleweed dependency branches.
- [x] 1.3 Extend `src/scantpaper/tests/test_packaging_versions.py` to assert
  both recommendations and verify the targeted packaging tests pass.
- [x] 1.4 Update the Fedora and openSUSE weak-dependency notes in `README.md`
  to name their OSD package and how to install it when weak dependencies are
  disabled; verify the package names match the spec templates.
- [x] 1.5 Add a `changelog.md` entry under 4.4.0 closing #151 and naming both
  RPM targets; verify the entry is present.

## 2. Verify the installed RPM workflows

- [x] 2.1 Extend the Fedora tag-build installation check in
  `.github/workflows/fedora.yml` to assert `rpm -q tesseract-osd` and that
  `scantpaper.tesseract.osd_available()` returns true; verify the workflow
  YAML parses.
- [x] 2.2 Extend the Leap 16.0 verification step in
  `.github/workflows/opensuse.yml` to assert
  `rpm -q tesseract-ocr-traineddata-osd` and that
  `scantpaper.tesseract.osd_available()` returns true; verify the workflow
  YAML parses.
- [x] 2.3 Extend both Tumbleweed verification steps in
  `.github/workflows/opensuse-tumbleweed.yml` to assert
  `rpm -q tesseract-ocr-traineddata-osd` and that
  `scantpaper.tesseract.osd_available()` returns true; verify the workflow
  YAML parses.

## 3. Run the integration gates

- [x] 3.1 Run `ruff check .`, `ruff format --check .`, `ty check .`,
  `python3 dev/check_explicit_any.py` and `PYTHONPATH=src pytest` and verify
  all pass with no new uncovered lines.
- [x] 3.2 Run `openspec validate --specs --strict --no-interactive`,
  `openspec validate --archived --no-interactive`,
  `openspec validate --changes --strict --no-interactive`,
  `python3 dev/check_generated_instructions.py` and
  `python3 dev/check_change_archive.py`; verify each passes before archiving.

## Workflow follow-up

- Archive the change in the commit that ticks its last task, then rerun the
  OpenSpec validation commands against the archived tree.
