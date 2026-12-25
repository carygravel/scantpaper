# Arch packaging

This directory holds the committed Arch recipes for Arch Linux, Manjaro and
EndeavourOS. They are the build inputs for the tag-built GitHub release
archive and can also be built locally.

## Layout

- `scantpaper/PKGBUILD` builds the release tag `v$pkgver` with the
  distribution's Python and installs the same payload as the Fedora package,
  without the pandoc HTML documentation.
- `python-sane-snap/PKGBUILD` rebuilds `python-sane` with the `snap()`
  cached-parameters fix for Epson `epsonscan2` scanners. Its
  `python-sane-snap-params-cache.patch` carries the same patch as the Fedora
  and openSUSE trees, and it declares `provides=('python-sane')` and
  `conflicts=('python-sane')`.
- `README.md` is this file; it is not part of any package.

## Installing the release archive

The GitHub release publishes
`scantpaper-<version>-arch-x86_64.tar.gz` containing `scantpaper`,
`python-sane-snap`, `python-tesserocr`, `python-python-iso639`,
`python-fpdf2`, `ocrmypdf` and `jbig2enc`, plus `SHA256SUMS` and
`INSTALL.txt`:

```sh
tar -xf scantpaper-*-arch-x86_64.tar.gz
cd scantpaper-*-arch-x86_64
sha256sum -c SHA256SUMS
sudo pacman -U ./*.pkg.tar.zst
```

The patched `python-sane-snap` companion provides `python-sane` and replaces
the distribution package, giving Epson `epsonscan2` scanners the `snap()`
fix. `jbig2enc` provides the `jbig2` encoder. Installing the whole archive
set in one transaction supplies every dependency the recipes need.

Arch is a rolling-release distribution, so a later repository update can
outpace a release archive (for example after a Python or library soname
bump). Download the latest release again or build the recipes locally if a
dependency no longer matches.

### The other `python-iso639`

The AUR `python-iso639` package is an unrelated, unmaintained 0.4.5 library
that installs the same `iso639` module. scantpaper needs the modern API from
PyPI `python-iso639`, packaged as `python-python-iso639`. Remove the old
package if it is installed:

```sh
sudo pacman -R python-iso639
```

### Manjaro stable

Manjaro `stable` is a snapshot of the Arch repositories. An AUR dependency
can lag a version floor until the next branch sync; currently the only floor
is `ocrmypdf>=16.10.0`. Wait for the sync or build the dependency from the
AUR rather than adding a Manjaro-specific variant.

## Building locally

`makepkg` refuses to run as root and writes its work directories beside the
PKGBUILD, so build from a copy of each package directory:

```sh
cp -a packaging/arch/scantpaper /tmp/scantpaper-aur
cd /tmp/scantpaper-aur
makepkg -si
```

The AUR dependencies (`python-python-iso639`, `python-tesserocr`,
`python-fpdf2`, `jbig2enc` and `ocrmypdf`) must already be installed;
`makepkg` resolves only repository packages. `jbig2enc` is a hard dependency
from the AUR, so a plain `makepkg -si` build must install it beforehand. An
AUR helper is simpler. The GitHub workflow builds the whole dependency stack
in a clean `archlinux` container, so it is the reference for a reproducible
build.

## Publishing a release

`pkgver` in `scantpaper/PKGBUILD` must equal `[project] version` in
`pyproject.toml`; `src/scantpaper/tests/test_packaging_arch.py` fails when the
two drift. `dev/release.py` updates `pkgver` and resets `pkgrel` to `1`
together with the other release-version files, so publish after the release
tag exists.

The source is the tag `v$pkgver`, not a checksummed tarball, so the committed
PKGBUILD becomes buildable as soon as the tag is pushed and needs no post-tag
checksum commit. The committed recipe remains tag-pinned for local builds,
but CI builds the selected checked-out commit by setting
`_source_ref=commit=<sha>` in the environment when it runs `makepkg`. This
lets CI verify untagged version-bump commits and pull requests before the
release tag exists. Local builds still use the default `tag=v$pkgver` source.

On a tag push, `.github/workflows/arch.yml` builds the AUR dependency stack
and both recipes in an `archlinux:latest` container, verifies the installed
payload, and stages every non-debug package built for the target. It then
runs `dev/make_release_bundle.py --target arch-x86_64` to create
`dist/scantpaper-<version>-arch-x86_64.tar.gz` with `SHA256SUMS` and
`INSTALL.txt`, and attaches it to the GitHub release. Branch and pull-request
runs keep the packages in the `scantpaper-arch` Actions artifact and do not
publish.

To rebuild an already-tagged release, dispatch the workflow from `main` with
`source_ref=vx.x.x`. The dispatch run is a branch run, so it does not attach
the asset automatically. Download the `scantpaper-arch` artifact, run

```sh
python3 dev/make_release_bundle.py --target arch-x86_64 \
  --input <downloaded-artifact-directory> --output dist
```

and replace the release's `scantpaper-<version>-arch-x86_64.tar.gz` asset with
the generated archive.
