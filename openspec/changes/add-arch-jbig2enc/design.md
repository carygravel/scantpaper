# Design

## Context

See proposal.md - Why.

The Arch repositories provide only `jbig2dec`, the decoder. The AUR already
has `jbig2enc` 0.32-2, which installs `/usr/bin/jbig2`, the same upstream
release the Fedora and openSUSE specs build locally. Its recipe needs only
`automake`, `libtool` and `gzip` to build, all present through `base-devel`,
and `leptonica>=1.74`, which the Arch CI container already installs for the
OCR stack.

The committed `packaging/arch/scantpaper/PKGBUILD` already lists every
external runtime tool it can probe, including optional ones such as `qpdf`,
`unpaper` and `imagemagick`, as hard `depends`. The Arch spec permits
dependencies from `extra`, `core` or the AUR. `.github/workflows/arch.yml`
clones each AUR dependency package, builds it with
`makepkg --nodeps --noconfirm`, installs it and later verifies the installed
payload. `packaging/arch/README.md` documents that plain `makepkg -si` only
resolves repository packages, so AUR dependencies must already be installed.

## Goals / Non-Goals

**Goals:**

- Installing `scantpaper` with an AUR helper installs a working `jbig2`
  encoder without a separate user action.
- Arch CI proves the committed recipe can resolve, build and run with the
  AUR `jbig2enc` package.
- Users building with plain `makepkg -si` know to preinstall `jbig2enc`.

**Non-Goals:**

- Changing application dependency probing or the graceful fallback when
  `jbig2` is absent.
- Building a bundled `jbig2enc` package, as Fedora and openSUSE do.
- Publishing or adopting the AUR `jbig2enc` recipe; it remains maintained
  upstream in the AUR.
- Changing the Manjaro `stable` guidance; `jbig2enc` is an AUR package and
  is not part of the repository snapshot lag.

## Decisions

- **Use the existing AUR `jbig2enc` package.** Arch does not need a private
  spec like the RPM targets, and the AUR package name is already taken by an
  actively maintained recipe at the same 0.32 release. Maintaining another
  package under a different name would split `/usr/bin/jbig2` ownership and
  duplicate that work. Bundling inside `scantpaper` would also conflict with
  users who already have AUR `jbig2enc`.
- **Depend on it as a hard dependency.** Arch has no `Recommends`; the
  closest match to the RPM `Recommends: jbig2enc` is a `depends` entry, which
  AUR helpers resolve automatically. Using `optdepends` would make `yay` and
  `paru` prompt instead of installing by default, leaving users on the
  startup-warning path. A `depends` entry also matches how the recipe treats
  the other external tools.
- **Exercise it in the existing AUR stack step.** Add `jbig2enc` to the
  `packages` array in `.github/workflows/arch.yml`; the existing loop clones
  the AUR repository, builds it and installs the non-debug package.
  Installation order does not matter because every package is built with
  `--nodeps` and installed before verification. Add explicit
  `pacman -Q jbig2enc` and `jbig2 --version` checks alongside the existing
  runtime imports.
- **Document both install routes.** `README.md`'s Arch section should say
  the AUR helper pulls `jbig2enc` for JBIG2 compression. The
  `packaging/arch/README.md` local-build section must add `jbig2enc` to the
  AUR package list that has to be installed before `makepkg -si`.
- **Keep the spec assertions in `test_packaging_arch.py`.** Extend the
  dependency test to require `jbig2enc`, and the workflow test to require
  its build and verification, so the packaging contract is enforced in the
  same suite as the other Arch requirements.

## Risks / Trade-offs

- [The workflow builds the current AUR `jbig2enc` recipe, so AUR breakage
  fails Arch CI] -> This matches the existing exposure for `ocrmypdf`,
  `python-tesserocr` and the other AUR dependencies; CI validates the
  actual package users install, and a stale recipe can be reported to the
  AUR maintainer.
- [A future Arch repository starts shipping `jbig2enc`, colliding with the
  AUR name] -> The recipe dependency already names `jbig2enc`, so it
  continues to resolve to the repository package; users can drop the AUR
  package. No recipe change is required.
- [Plain `makepkg -si` users miss the new AUR dependency] -> The Arch
  README lists it explicitly and the CI check mirrors the helper route;
  the runtime still degrades gracefully with the existing warning.

## Migration Plan

No data migration. The next AUR package update makes `jbig2enc` a hard
dependency; AUR helpers install it alongside `scantpaper`. Rollback removes
the dependency entry, the workflow package and verification lines, and the
documentation sentences.
