# Proposal

## Why

The Arch repositories ship only `jbig2dec`, the decoder, not the `jbig2enc`
encoder that ScantPaper uses for lossless JBIG2 PDF compression. The Fedora
and openSUSE RPM archives now bundle `jbig2enc` because those distributions
do not package it. Arch users installing `scantpaper` from the AUR get the
startup warning and no JBIG2 option unless they separately find and install
the AUR `jbig2enc` package.

The AUR already carries a maintained `jbig2enc` 0.32 recipe, the same
upstream release the RPMs build, so Arch does not need a bundled copy like
the RPM targets. The AUR package only needs to be declared as a dependency
and exercised by the Arch CI.

## What Changes

- Add the AUR `jbig2enc` package to the `depends` array of
  `packaging/arch/scantpaper/PKGBUILD` so AUR helpers install the `jbig2`
  encoder with ScantPaper.
- Extend `.github/workflows/arch.yml` to build and install the AUR
  `jbig2enc` package alongside the existing dependency stack and verify
  `jbig2 --version`.
- Update `README.md` and `packaging/arch/README.md` so Arch users know
  `jbig2enc` is an AUR dependency and `makepkg -si` users must preinstall
  it.
- Extend `src/scantpaper/tests/test_packaging_arch.py` to cover the
  dependency and workflow verification.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `arch-packaging`: require the `scantpaper` recipe to depend on the AUR
  `jbig2enc` package, require Arch CI to build and verify the encoder, and
  document the dependency for AUR-helper and plain-`makepkg` users.

## Impact

- `packaging/arch/scantpaper/PKGBUILD` gains one AUR dependency.
- `.github/workflows/arch.yml` clones and builds one more AUR recipe and
  checks the installed encoder.
- `README.md`, `packaging/arch/README.md` and
  `src/scantpaper/tests/test_packaging_arch.py` are updated.
- No application code or runtime dependency probing changes; the encoder
  remains optional at runtime.
