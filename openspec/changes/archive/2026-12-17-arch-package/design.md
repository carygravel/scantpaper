# Design

## Context

See `proposal.md` - Why. The constraints that shape the approach:

- Existing packaging trees are one directory per distribution
  (`packaging/debian`, `packaging/fedora`, `packaging/opensuse`); openSUSE
  also keeps dependency specs beside the application spec, and the same
  `python-sane` patch is maintained separately in the Fedora and openSUSE
  trees.
- The repository's build steps (gettext catalogs, metadata join, help2man)
  are scripted in `dev/` and already used unchanged by all three packages.
  `dev/join_metadata.py` needs the system AppStream ITS rules (the `appstream`
  package) and `msgfmt` (`gettext`).
- Releases are tagged `v<version>` and `[project] version` in
  `pyproject.toml` is the single stored version; `dev/release.py` owns the
  release-version files.
- An AUR source package is a plain PKGBUILD with a literal `pkgver` and
  either literal checksums or VCS sources; AUR hosts each package in its own
  git repository, so `packaging/arch/` is the source from which the
  maintainer copies.
- Arch has no release to target: `arch=('any')` with unversioned dependencies
  follows the rolling repositories. Manjaro `stable` is a snapshot that can
  lag behind a version floor; EndeavourOS uses the Arch repositories directly.

## Goals / Non-Goals

**Goals:**

- One committed recipe per AUR package (`scantpaper` and `python-sane-snap`)
  that is valid at the release tag without post-tag edits.
- Runtime payload and scanner-patch parity with the Fedora and openSUSE
  packages, minus the pandoc HTML documentation.
- CI that builds the full AUR stack from scratch in an Arch container.
- Release-time `pkgver` parity enforced by tooling and a test.

**Non-Goals:**

- Flathub/Flatpak packaging, AppImage, or any sandboxed distribution.
- `scantpaper-git` or `scantpaper-bin` AUR variants.
- Upstreaming the `python-sane` patch.
- Publishing to the AUR from CI, which needs maintainer SSH credentials.
- Generated HTML documentation, which would require pandoc.
- Changing the GitHub release assets, the release-notes Downloads section, or
  the existing Debian and RPM recipes.

## Decisions

### Decision: one directory per AUR package

`packaging/arch/scantpaper/PKGBUILD` and
`packaging/arch/python-sane-snap/PKGBUILD` with its patch file
`python-sane-snap-params-cache.patch`, plus `packaging/arch/README.md`.
Each directory maps to one AUR repository and is copied as a whole.

Alternatives rejected:

- A flat `packaging/arch/PKGBUILD` beside a sibling file: the companion's
  patch file would not map cleanly to its AUR repository.
- A single directory with multiple specs (the openSUSE layout): AUR packages
  live in separate repositories, so the split layout is the native one.

### Decision: VCS source pinned to the release tag

The service PKGBUILD uses
`source=("git+https://github.com/carygravel/scantpaper.git#tag=v$pkgver")`
with `git` in `makedepends`. `makepkg` requires no checksums for VCS
sources, so the committed PKGBUILD is valid the moment the tag exists: no
post-tag checksum commit and no release-time renderer. `dev/release.py` only
bumps `pkgver` and resets `pkgrel`.

Alternatives rejected:

- GitHub tag archive with literal sha256sums: the checksum only exists after
  the tag is pushed, so it would need a second commit or a renderer plus a
  release artifact to copy.
- A `prepare_arch.py` renderer like the RPM one: nothing is unknown at
  release-commit time when using the tag, so a renderer would add a moving
  part for no gain.
- A `scantpaper-git` rolling package: unstable version, excluded as a
  non-goal.

### Decision: `python-sane-snap` as a provides/conflicts package

The patch lives beside the companion PKGBUILD. The package declares
`provides=('python-sane')` and `conflicts=('python-sane')`, while the
`scantpaper` recipe depends on plain `python-sane`, so either the
distribution package or the companion satisfies the dependency. A test
asserts the Arch patch copy is byte-identical to the Fedora and openSUSE
copies so the three never drift.

Alternatives rejected:

- Always depending on the patched package: it would force every user,
  including those with unaffected scanners, to replace an official repository
  package.
- Leaving `python-sane` unpatched with a README note: Epson `epsonscan2`
  users would lose behaviour the other distributions already provide.
- Upstreaming the patch first: right in the long term, but separate; the
  companion simply becomes a no-op once upstream includes it.

### Decision: unversioned dependencies with minimal floors

Dependencies use plain package names; the only version floor is
`ocrmypdf>=16.10.0` from `pyproject.toml`, which is old enough to be
satisfied everywhere. No `python3xx-*` names or Python minor versions appear.
The recipe names `python-python-iso639`, and the README tells users to remove
the unrelated AUR `python-iso639` package.

Alternatives rejected:

- Tight version pins for reproducibility: they would break on Manjaro
  `stable` lag and need constant updates.
- Pinning the Python flavour: it would need a rename on each Python minor
  bump.

### Decision: payload matches Fedora minus `documentation.html`

Build the wheel with `python -m build --wheel --no-isolation`, install with
`python -m installer --destdir="$pkgdir"`, then run the existing `dev/`
scripts for the approved catalogs and joined metadata, install the icons and
generate the man page with `help2man`. The wheel is built from a `git archive`
export of the tag rather than from the git checkout: an ambient
`setuptools-scm` plugin, installed with another AUR package's build
dependencies, otherwise treats every tracked file as package data and ships
the test suite, which would add an undeclared `pytest` dependency. No
`check()` function is declared, for the same reason as the Fedora spec: the
test suite needs a display and optional tools, and `test.yml` already runs it.

HTML documentation is omitted: pandoc would be a heavy makedependency, and
the openSUSE Tumbleweed package made the same decision.

Alternatives rejected:

- Running pytest in `check()`: duplicates `test.yml`, needs Xvfb and optional
  tools, and burdens every AUR build.
- Requiring pandoc: the documentation page is optional at runtime (the Help
  menu hides the entry when the file is absent).

### Decision: CI builds the AUR dependency set itself

`arch.yml` runs in an `archlinux` container, creates a non-root builder
(`makepkg` refuses to run as root), builds the AUR dependencies
(`python-python-iso639`, `python-tesserocr`, `python-fpdf2`, `ocrmypdf`) from
their AUR repositories, and builds both Arch recipes. It installs scantpaper
with the distribution `python-sane`, then replaces that package with
`python-sane-snap` and repeats the version check, so both dependency routes
are exercised. The install check removes the container's `NoExtract` rules
for locale, man and documentation files before installing, then checks the
payload, imports the runtime modules, validates the desktop entry and
metainfo, and runs `namcap`.

Alternatives rejected:

- Bootstrapping an AUR helper binary: more bootstrap surface than a loop of
  `git clone` and `makepkg`.
- Not building the AUR dependencies: the job would depend on host state and
  would not prove a clean install.

### Decision: version parity through the release tooling

`dev/release.py` treats the PKGBUILD as a fourth release-version file, and
`src/scantpaper/tests/test_packaging_arch.py` asserts `pkgver` equals
`[project] version` at the checked-out commit. The release procedure lists
the AUR step.

Alternatives rejected:

- Template placeholder rendered at build time: not submittable to the AUR.
- Manual bump with only a test: the test would catch drift after the fact,
  while the release tool already applies the same version to every other
  file atomically.

## Risks / Trade-offs

- [Manjaro `stable` lags an AUR dependency's version floor] -> Keep the
  recipe's floors to the project minimum, document the caveat, and let the
  branch sync resolve it; no branch-specific package.
- [AUR dependency packages can break independently] -> The workflow rebuilds
  them on every run, catching a broken dependency; a job comment notes that
  an AUR dependency failure is not necessarily a scantpaper regression.
- [AUR `python-iso639` is a different library with the same module name] ->
  Explicit dependency on `python-python-iso639`, a README removal instruction
  and a test assertion.
- [Three patch copies can drift] -> A test asserts all copies are
  byte-identical.
- [Publishing still needs maintainer credentials] -> CI uploads nothing to
  the AUR; `packaging/arch/README.md` documents the manual copy and
  `.SRCINFO` generation.
- [A Python minor bump breaks compiled AUR dependencies until rebuilt] ->
  Standard AUR behaviour; `python-tesserocr` is the compiled dependency and
  the README names it.
