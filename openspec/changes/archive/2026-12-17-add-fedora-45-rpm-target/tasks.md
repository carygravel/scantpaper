# Tasks

## 1. Add Fedora 45 to the target lists

- [x] 1.1 Add 45 to the `fedora` matrix in `.github/workflows/fedora.yml`
  and verify `pytest src/scantpaper/tests/test_release_assets.py` still
  passes and the workflow names `fedora-${{ matrix.fedora }}` for both
  the artifact name and the release asset.
- [x] 1.2 Add `fedora-45` to the target map in `dev/make_release_bundle.py`
  and cover it in `dev/tests/test_make_release_bundle.py`; verify
  `pytest dev/tests/test_make_release_bundle.py` passes and the bundle
  for `fedora-45` contains `INSTALL.txt`, `SHA256SUMS` and the RPMs.
- [x] 1.3 Name `fedora-45` in `.github/release-notes.md`, the Fedora RPM
  section of `README.md` and the rebuild target list in
  `release_procedure.md`; add `fedora-45` to the target tuple in
  `src/scantpaper/tests/test_release_assets.py` and verify
  `pytest src/scantpaper/tests/test_release_assets.py` passes.

## 2. Validate the Fedora 45 build

- [x] 2.1 Run the Fedora workflow for `fedora:45` (dispatch on the
  branch) and verify the locally rebuilt `python3-sane`,
  `python3-cysignals`, `python3-tesserocr` and `python3-iso639` RPMs
  build on Python 3.15 and the `scantpaper-fedora-45` artifact is
  produced; if a dependency fails, adjust its spec or source pin and
  verify the job passes.
- [x] 2.2 Download the `scantpaper-fedora-45` artifact, extract it and
  verify it contains `scantpaper`, the dependency RPMs, `SHA256SUMS`
  and `INSTALL.txt`; confirm `sha256sum -c SHA256SUMS` passes.
- [x] 2.3 Run `pytest -m "not slow"`, `ruff check .`, `ruff format
  --check .` and `ty check .` and verify they pass.

## Workflow follow-up

- Archive the change in the commit that ticks its last task.
- After merging, rebuild the release or cut the next tag so the
  `fedora-45` archive is attached to the release.
