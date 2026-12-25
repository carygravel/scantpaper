# Tasks

## 1. PKGBUILD source-reference override

- [x] 1.1 In `packaging/arch/scantpaper/PKGBUILD`, add
  `_source_ref=${_source_ref:-tag=v$pkgver}` and construct the source as
  `git+https://github.com/carygravel/scantpaper.git#${_source_ref}`; verify
  with `bash -n`, shell expansion with the variable unset (tag) and set
  (`commit=...`), and an Arch-container `makepkg --printsrcinfo` showing the
  unchanged tag-pinned source.
- [x] 1.2 Update `src/scantpaper/tests/test_packaging_arch.py` to assert the
  default tag-pinned source expression, the `${_source_ref}` source
  construction and that no hard-coded commit enters the committed recipe;
  verify `pytest src/scantpaper/tests/test_packaging_arch.py -q`.

## 2. Arch CI builds the selected commit

- [x] 2.1 Update `.github/workflows/arch.yml` to resolve
  `source_commit=$(git -C "$GITHUB_WORKSPACE" rev-parse HEAD)` and pass
  `_source_ref="commit=${source_commit}"` only to the scantpaper `makepkg`
  invocation, leaving `python-sane-snap` unchanged; verify the workflow YAML
  parses and its contract tests pass.
- [x] 2.2 Extend `src/scantpaper/tests/test_packaging_arch.py` workflow
  assertions for `git rev-parse HEAD`, `_source_ref=commit=`, the existing
  `source_ref` checkout and the no-inline-PKGBUILD rule; verify
  `pytest src/scantpaper/tests/test_packaging_arch.py -q`.
- [x] 2.3 Update `packaging/arch/README.md` to explain that CI builds the
  selected commit through `_source_ref` while the committed AUR recipe
  remains tag-pinned and is published after the release tag; add or extend
  README assertions in `test_packaging_arch.py` and verify with pytest.

## 3. Verification of untagged and pull-request builds

- [x] 3.1 Run the Arch workflow for an untagged version-bump commit (push or
  `workflow_dispatch` before pushing the tag) and verify `makepkg` builds the
  commit and `scantpaper --version` reports the bumped version.
- [x] 3.2 Run or wait for a `pull_request` workflow run and verify the
  `#commit=` fetch succeeds for the PR merge commit; if GitHub rejects that
  SHA, implement the local-mirror source-URL fallback in the PKGBUILD,
  workflow and tests and re-verify.
- [x] 3.3 Run the quality gates: `pytest -m "not slow"`, `pytest`,
  `ruff check .`, `ruff format --check .`, `ty check .`,
  `python3 dev/check_test_coverage.py`, and OpenSpec validation:
  `openspec validate --specs --strict --no-interactive`,
  `openspec validate --archived --no-interactive`,
  `openspec validate --changes --strict --no-interactive`,
  `python3 dev/check_change_archive.py` and
  `python3 dev/check_generated_instructions.py`.

## Workflow follow-up

- Archive this change in the commit that ticks its last task, per AGENTS.md.
- No new AUR publication step is needed: maintainers still publish after the
  release tag using `packaging/arch/README.md`.
