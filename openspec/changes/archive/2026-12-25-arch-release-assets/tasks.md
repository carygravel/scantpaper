# Tasks

## 1. Arch release bundle target

- [x] 1.1 Extend `dev/make_release_bundle.py` with an `arch-x86_64` target that
  accepts `.pkg.tar.zst` inputs, derives the version from
  `scantpaper-<pkgver>-<pkgrel>-any.pkg.tar.zst`, excludes `-debug-` packages,
  writes `SHA256SUMS` and an `INSTALL.txt` naming
  `sudo pacman -U ./*.pkg.tar.zst`, and preserves existing RPM behavior. Add
  and update tests in `dev/tests/test_make_release_bundle.py` covering the
  Arch filename, debug exclusion, checksum, install note and RPM regression;
  verify they pass with `pytest dev/tests/test_make_release_bundle.py`.
- [x] 1.2 Verify an extracted Arch bundle has canonical package filenames
  under `scantpaper-<version>-arch-x86_64/`, `sha256sum -c SHA256SUMS` passes,
  and `INSTALL.txt` installs the whole set in one transaction, using the
  bundle test fixture; verify via
  `pytest dev/tests/test_make_release_bundle.py`.

## 2. Arch workflow publishes the archive

- [x] 2.1 Update `.github/workflows/arch.yml` to grant `contents: write`, copy
  every non-debug `.pkg.tar.zst` built in `/home/builder/aur` and
  `/home/builder/arch` into the artifacts directory, upload the complete set
  as `scantpaper-arch`, build `dist/*.tar.gz` with
  `dev/make_release_bundle.py --target arch-x86_64`, assert the tagged version
  matches `scantpaper --version`, and add a tag-only
  `softprops/action-gh-release@v3` step with `files: dist/*.tar.gz` and
  `body_path: .github/release-notes.md`. Update
  `src/scantpaper/tests/test_packaging_arch.py` and
  `src/scantpaper/tests/test_release_assets.py` (including adding `arch.yml`
  to the release-workflow list) and verify with
  `pytest src/scantpaper/tests/test_packaging_arch.py
  src/scantpaper/tests/test_release_assets.py`.
- [x] 2.2 Add the Arch section to `.github/release-notes.md` with
  `tar -xf scantpaper-*-arch-x86_64.tar.gz` and
  `sudo pacman -U scantpaper-*-arch-x86_64/*.pkg.tar.zst`, and state that the
  archive includes the patched `python-sane-snap` companion and `jbig2enc`.
  Verify the release-body assertions in `test_release_assets.py` pass and that
  no version-specific archive name is added.

## 3. Replace AUR documentation with the archive route

- [x] 3.1 Rewrite the Arch section of `README.md` to install from the GitHub
  `arch-x86_64` archive with the `pacman -U` command, explain the bundled
  package set, `python-sane-snap` companion and `jbig2enc`, keep the
  `python-iso639` removal warning, and state the rolling-release caveat.
  Update the documentation assertions in
  `src/scantpaper/tests/test_packaging_arch.py`; verify with
  `pytest src/scantpaper/tests/test_packaging_arch.py`.
- [x] 3.2 Rewrite the publication section of `packaging/arch/README.md` to
  describe the tag-built archive, its `SHA256SUMS`/`INSTALL.txt`, replacing
  the asset on a tag rebuild, and keep the local `makepkg` dependency notes.
  Remove AUR cloning, `.SRCINFO` and AUR push instructions; update
  `test_packaging_arch.py` assertions and verify with
  `pytest src/scantpaper/tests/test_packaging_arch.py`.
- [x] 3.3 Remove the AUR publication step from `release_procedure.md` and add
  the Arch workflow and `arch-x86_64` asset to the already-tagged rebuild
  instructions. Verify that `ssh://aur@aur.archlinux.org` and the AUR push
  steps no longer appear in `release_procedure.md`, `packaging/arch/README.md`
  or `README.md` with `grep -rn 'aur.archlinux.org' -- ...` and that the
  documented commands match the workflow.
- [x] 3.4 Update the `arch-packaging` main-spec purpose sentence to remove the
  "AUR recipes" wording and describe committed Arch recipes and the GitHub
  binary archive. Verify with
  `openspec show "arch-packaging" --type spec --json --no-scenarios`.

## 4. Integration verification

- [x] 4.1 Run the full quality gates: `pytest`, `ruff check .`,
  `ruff format --check .`, `ty check .` and
  `openspec validate --changes --strict --no-interactive`; verify all pass
  with no new uncovered or partially covered lines.
- [x] 4.2 Confirm the release bundle target and workflow satisfy every delta
  scenario in `specs/release-assets/spec.md` and
  `specs/arch-packaging/spec.md`; verify with
  `openspec validate --changes --strict --no-interactive` and a review of the
  updated workflow and tests.

## Workflow follow-up

- Tick the last task and archive the change in the same commit after review
  and implementation are complete.
- Run `openspec validate --specs --strict --no-interactive` and
  `openspec validate --archived --no-interactive` after archiving, as required
  by AGENTS.md.
- After the next tag push, confirm the GitHub release carries
  `scantpaper-<version>-arch-x86_64.tar.gz` and the `scantpaper-arch` Actions
  artifact is still present.
