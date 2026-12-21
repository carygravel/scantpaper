# Tasks

## 1. Arch recipe and CI

- [x] 1.1 Add `jbig2enc` to the `depends` array in
  `packaging/arch/scantpaper/PKGBUILD`; verify `makepkg --printsrcinfo` lists
  it as a dependency and the recipe still names no version floor or private
  jbig2enc source.
- [x] 1.2 Add `jbig2enc` to the AUR `packages` array in
  `.github/workflows/arch.yml`, and add checks that `pacman -Q jbig2enc`
  succeeds and `jbig2 --version` reports the installed encoder version;
  verify the workflow builds, installs and probes it in the same dependency
  step as the other AUR packages.

## 2. Documentation and tests

- [x] 2.1 Update the Arch installation section in `README.md` and the
  dependency/local-build notes in `packaging/arch/README.md` to name AUR
  `jbig2enc`, say AUR helpers install it with `scantpaper`, and list it
  among the packages plain `makepkg -si` users must preinstall; verify the
  documented names match the recipe and workflow.
- [x] 2.2 Extend `src/scantpaper/tests/test_packaging_arch.py` to assert the
  `jbig2enc` dependency, the workflow's AUR build and verification lines,
  and the documentation; verify the Arch packaging tests pass.

## 3. Validation

- [x] 3.1 Run `pytest`, `ruff check`, `ruff format --check` and
  `ty check .`; verify all pass with no new uncovered or partially covered
  lines.
- [x] 3.2 Run `openspec validate --changes --strict --no-interactive` and
  `openspec validate --specs --strict --no-interactive`; verify both pass.

## Workflow follow-up

- Push the branch and confirm the `Build Arch packages` workflow's clean
  `archlinux:latest` container builds AUR `jbig2enc`, installs it and runs
  the `jbig2 --version` and installed-payload checks successfully.
- Archive the change once the Arch build has been confirmed and review is
  satisfied.
