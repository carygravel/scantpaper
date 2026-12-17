# Tasks

## 1. Arch recipes and companion package

- [x] 1.1 Create `packaging/arch/scantpaper/PKGBUILD` with `pkgname`,
  `pkgver` equal to `pyproject.toml`'s version, `pkgrel=1`, `arch=('any')`,
  `license=('GPL-3.0-only')`, the runtime dependencies (`python`,
  `python-sane`, `python-tesserocr`, `ocrmypdf>=16.10.0`, `img2pdf`,
  `python-pikepdf`, `python-python-iso639`, `python-gobject`,
  `python-cairo`, `python-pillow`, `python-typing_extensions`, `tesseract`,
  `ghostscript`, `qpdf`, `unpaper`, `sane`, `libtiff`, `poppler`,
  `imagemagick`, `djvulibre`, `xdg-utils`, `file`, `gtk4`,
  `gobject-introspection`, `librsvg`), `makedepends` (`python-build`,
  `python-installer`, `python-setuptools`, `python-wheel`, `help2man`,
  `gettext`, `python-polib`, `appstream`, `git`), the tag-pinned
  VCS source, and `build()`/`package()` that install the wheel with
  `python -m installer --destdir="$pkgdir"`, compile approved catalogs with
  `dev/compile_mo.py`, join metadata with `dev/join_metadata.py`, install
  icons, and generate the man page with `help2man`; declare no `check()` and
  do not generate `documentation.html`. Verify with `bash -n` and, in an Arch
  container, `makepkg --printsrcinfo` and a `makepkg` build.
- [x] 1.2 Create `packaging/arch/python-sane-snap/PKGBUILD` rebuilding
  `python-sane` with the `snap()` patch, `provides=('python-sane')` and
  `conflicts=('python-sane')`, and copy the patch from
  `packaging/fedora/python3-sane-snap-params-cache.patch` to
  `packaging/arch/python-sane-snap/python-sane-snap-params-cache.patch`.
  Verify in an Arch container that `makepkg` builds the patched package and
  `pacman -U` installs it as a `python-sane` provider.
- [x] 1.3 Write `packaging/arch/README.md` describing the AUR publication
  steps (`makepkg --printsrcinfo > .SRCINFO`, copying each package directory
  to its AUR repository), the `python-iso639` removal instruction, the
  `python-sane-snap` package for Epson `epsonscan2` scanners, and the Manjaro
  `stable` lag caveat. Verify the named commands and package names appear in
  the file.
- [x] 1.4 Add `src/scantpaper/tests/test_packaging_arch.py` asserting the
  recipe shape: package name, `arch=('any')`, license, unversioned dependency
  names with no Python flavour pins and no floor beyond
  `pyproject.toml`'s, `python-python-iso639` instead of `python-iso639`,
  companion `provides`/`conflicts`, byte-identical patch copies across
  Fedora, openSUSE and Arch, the install steps, no `documentation.html` and
  no `check()`, and the README content. Verify with
  `pytest src/scantpaper/tests/test_packaging_arch.py -q`.

## 2. Release version parity

- [x] 2.1 Extend `dev/release.py` to read and rewrite `pkgver` (and reset
  `pkgrel` to `1`) in `packaging/arch/scantpaper/PKGBUILD`, including it in
  the validation-before-write, all-or-nothing and `--dry-run` path, and update
  its module docstring. Verify with `pytest dev/tests/test_release.py -q`.
- [x] 2.2 Add `dev/tests/test_release.py` cases for the PKGBUILD update:
  `pkgver` bumped and `pkgrel` reset with all other lines unchanged, a missing
  `pkgver=` fails without writing any of the four files, and `--dry-run`
  leaves the PKGBUILD unchanged. Verify with
  `pytest dev/tests/test_release.py -q`.
- [x] 2.3 Add a `pkgver` parity test to
  `src/scantpaper/tests/test_packaging_arch.py` comparing
  `packaging/arch/scantpaper/PKGBUILD` with `pyproject.toml`, and update
  `release_procedure.md` to list the PKGBUILD among the release files and the
  AUR publication step. Verify with `pytest src/scantpaper/tests/ -q -k
  packaging_arch` and check the procedure text.

## 3. Arch CI workflow

- [x] 3.1 Add `.github/workflows/arch.yml` triggered on `push`,
  `pull_request` and `workflow_dispatch` with the `source_ref` input,
  running in an `archlinux` container with a non-root builder that builds
  the AUR dependencies (`python-python-iso639`, `python-tesserocr`,
  `python-fpdf2`, `ocrmypdf`) from their AUR repositories, builds both Arch
  recipes with `makepkg`, installs scantpaper once with the distribution
  `python-sane`, then replaces it with `python-sane-snap` and repeats the
  version check, imports `scantpaper`, `ocrmypdf`, `tesserocr`, `sane` and
  `pikepdf`, verifies the installed payload, and runs `desktop-file-validate`,
  `appstreamcli validate` and `namcap`. Verify the workflow's first run on the
  branch succeeds and fails when a recipe is broken.
- [x] 3.2 Add workflow assertions to
  `src/scantpaper/tests/test_packaging_arch.py` covering the triggers, the
  `source_ref` input, the container image, the AUR dependency builds, both
  recipes, the install and version/import/metadata checks, and that no
  PKGBUILD content is written inline. Verify with
  `pytest src/scantpaper/tests/test_packaging_arch.py -q`.

## 4. Installation documentation

- [x] 4.1 Update `README.md` with an Arch Linux / Manjaro / EndeavourOS
  section giving the AUR install command, `python-sane-snap` for affected
  Epson scanners, the `python-iso639` removal note and the Manjaro `stable`
  caveat, linking `packaging/arch/README.md` for maintainers. Verify the
  documented commands match the recipe names and the packaging test.
- [x] 4.2 Extend the README assertions in
  `src/scantpaper/tests/test_packaging_arch.py` so the install section is
  covered. Verify with `pytest src/scantpaper/tests/test_packaging_arch.py
  -q`.

## 5. Integration checks

- [x] 5.1 Run the full gates and fix any findings: `pytest -m "not slow"`,
  `ruff check .`, `ruff format --check .`, `ty check .`,
  `python3 dev/check_test_coverage.py`, and
  `openspec validate --specs --strict --no-interactive`,
  `openspec validate --archived --no-interactive`,
  `openspec validate --changes --strict --no-interactive`.

## Workflow follow-up

- Publish `python-sane-snap` and `scantpaper` to their AUR repositories using
  the steps in `packaging/arch/README.md` after a tagged release.
- Archive this change in the commit that ticks its last task.
