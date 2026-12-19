# openSUSE packaging

This directory builds the openSUSE RPMs for ScantPaper. Leap 16 needs a
locally rebuilt dependency set; Tumbleweed provides every Python dependency
except the patched python-sane. Both targets also build `jbig2enc`, because
openSUSE does not package the JBIG2 encoder.

The build is driven by `build.sh`, which is the single source of truth for the
openSUSE build: the CI workflows (`.github/workflows/opensuse.yml` and
`.github/workflows/opensuse-tumbleweed.yml`) call the same script, so a local
build and a CI build behave identically.

## Layout

- `build.sh` - the build driver (setup / build / install / all / collect),
  with `TARGET=leap16` (default) or `TARGET=tumbleweed`.
- `*.spec` - the RPM spec for each package (ScantPaper plus its unpackaged
  Python dependencies and `jbig2enc`). `scantpaper.spec` is a template; the
  dependency specs are ordinary, directly buildable specs.
- `python3-sane-snap-params-cache.patch` - a local patch applied to python-sane.
  It keeps its `python3-` name because the same patch is shared with the
  Fedora tree; the package name follows the target's Python flavor.

On Leap 16, the dependency packages, in build order, are: cysignals,
setuptools-scm, hatch-vcs, tesserocr, iso639, sane, pdfminer.six, img2pdf,
ocrmypdf, jbig2enc, and finally scantpaper. Each later package needs the
earlier ones installed, which is why `all` builds and installs in this order.

## Tumbleweed target

`TARGET=tumbleweed` builds only `python-sane`, `jbig2enc` and `scantpaper`;
the rest of the Python stack comes from the Tumbleweed repositories. The sane
spec takes a `pyflavor` macro (default `313`), and `build.sh` passes the flavor
of the installed `python3` to both `rpmspec` and `rpmbuild`, so a
default-Python bump changes the package name and its dependencies together.

The Tumbleweed build also declares `Provides: python3-sane` and
`Provides: python3dist(python-sane)`, so replacing Tumbleweed's package
leaves other packages' requirements satisfiable. The `.0` version suffix
keeps the patched build above Tumbleweed's same-version package; a later
upstream `python-sane` release still wins.

## CI

`.github/workflows/opensuse.yml` builds Leap 16 and
`.github/workflows/opensuse-tumbleweed.yml` builds Tumbleweed. Both use the
same triggers (`push`, `pull_request` and `workflow_dispatch` with the
`source_ref` input). The Leap set is published in
`scantpaper-<version>-opensuse-leap-16.0.tar.gz` and the Tumbleweed set in
`scantpaper-<version>-opensuse-tumbleweed.tar.gz`. Both archives include the
locally built `jbig2enc` encoder. The CI artifacts keep the names
`scantpaper-opensuse-leap16` and `scantpaper-opensuse-tumbleweed`.

## Building locally

Run on the target release's machine (a container is fine) from a source
checkout. `TARGET` defaults to `leap16`; set `TARGET=tumbleweed` on every
command for the Tumbleweed target, including `collect-runtime`:

```sh
bash packaging/opensuse/build.sh all
TARGET=tumbleweed bash packaging/opensuse/build.sh all
```

This installs the toolchain, builds and installs every package in dependency
order, and leaves the RPMs in `~/rpmbuild/RPMS/`. The dependency packages
fetch their sdists; ScantPaper renders its spec and archives the selected
git commit instead (see below). To collect them into one directory:

```sh
bash packaging/opensuse/build.sh collect /tmp/rpms
```

`collect` copies everything (including the `-debuginfo`/`-debugsource` and
build-only helper packages). For a runnable set, use `collect-runtime`, which
copies only what a target system needs (no build-only helpers, no debug
packages):

```sh
bash packaging/opensuse/build.sh collect-runtime /tmp/rpms
```

The GitHub release archive is built from the `collect-runtime` set, so it
contains the runtime RPMs only. Both workflows pass that directory to
`dev/make_release_bundle.py`, which adds `SHA256SUMS` and `INSTALL.txt` and
writes the target archive.

To iterate on a single package (after `setup`, and once its dependencies are
installed):

```sh
bash packaging/opensuse/build.sh setup
bash packaging/opensuse/build.sh build ocrmypdf
bash packaging/opensuse/build.sh install ocrmypdf
```

## The ScantPaper spec is a template

`scantpaper.spec` contains `@VERSION@`, `@RELEASE@` and `@CHANGELOG@`
placeholders. It is not a valid RPM spec until `dev/prepare_rpm.py` renders it,
so a direct `rpmbuild -ba packaging/opensuse/scantpaper.spec` fails. Use
`build.sh`, which renders the spec and creates
`scantpaper-<version>.tar.gz` in `~/rpmbuild/SOURCES/` from a git revision:

```sh
bash packaging/opensuse/build.sh build scantpaper
```

The default revision is `HEAD`. Set `SOURCE_REF` to package another commit or
tag, including a published release:

```sh
SOURCE_REF=v3.0.24 bash packaging/opensuse/build.sh build scantpaper
```

The renderer needs full git history (it counts commits for the RPM release),
so do not use a shallow clone. It takes the version from the selected
commit's `pyproject.toml` and uses the working tree's template. The archive
contains tracked files from the selected commit only; modified and untracked
files are excluded.

RPM releases are `0.<commit-count>.g<short-sha>`, including tagged releases.
That keeps an upstream build below a distribution build at `Release: 1`
without adding an `Epoch`. The tag, not the RPM release field, identifies a
published ScantPaper release; only workflow runs started from a tag publish
assets.

## Install the built packages

On the target Leap 16 system, install the runtime packages in one transaction
so the dependency resolver can satisfy everything at once. Install only the
packages ScantPaper needs at run time; the build-only helper packages
(`python313-hatch-vcs`, `python313-setuptools-scm`) and the `-debuginfo` /
`-debugsource` packages can be left out:

```sh
sudo zypper install --allow-unsigned-rpm \
    scantpaper-*.rpm \
    jbig2enc-*.rpm \
    python313-cysignals-*.rpm \
    python313-img2pdf-*.rpm \
    python313-ocrmypdf-*.rpm \
    python313-pdfminer.six-*.rpm \
    python313-python-iso639-*.rpm \
    python313-sane-*.rpm \
    python313-tesserocr-*.rpm
```

`--allow-unsigned-rpm` is the only flag needed. The RPMs are unsigned because
CI builds them without signing keys. There is deliberately no
`--force-resolution` and no `--allow-downgrade`: the set installs cleanly with
no extra zypper flags, and forcing resolution would hide a genuine conflict
rather than fix it. A plain `file conflicts` failure means two packages own
the same path; resolve it by removing the offending installed package, not by
forcing the transaction through.

Do not expand the whole `*.rpm` directory: that also installs
`python313-hatch-vcs` and `python313-setuptools-scm`, which are only needed to
*build* the other packages. They pull their own Python dependencies from the
Leap backports repositories, and a few of those (e.g. `python313-hatchling`)
can be temporarily missing from a mirror, which then aborts the entire
transaction with a 404.

On Tumbleweed, install the runtime set in one transaction. The rest of the
Python stack comes from the distribution:

```sh
sudo zypper install --allow-unsigned-rpm \
    scantpaper-*.rpm \
    jbig2enc-*.rpm \
    python3*-sane-*.rpm
```

## Why the specs look the way they do

These are the openSUSE-specific decisions, each hard-won during bring-up.

- **No `%pyproject_*` macros.** openSUSE's Python macros differ from Fedora's,
  and the packages are built with a plain `pip wheel`/`pip install` pair. See
  the `%build`/`%install` sections of any spec for the pattern.
- **Never put `%` macro tokens in spec comments.** rpm expands macros even
  inside comments, so a literal `%pyproject_install` in a comment is an error.
- **One package per module, named for the target's Python flavor.** The name
  is derived from the PyPI project, not from the importable module. That is
  why `python-iso639` (which installs the `iso639` module) is packaged as
  `python313-python-iso639` on Leap. Leap 16 builds Python 3.13 modules under
  `python313-*`, so a dependency on `python3-sane` asked for a package that
  does not exist. Tumbleweed provides both the versioned and the unversioned
  names, so its target uses `python3-*` and the sane spec's `pyflavor` macro.
- **On Leap, no spec may hand-write `python3dist()` metadata, and no spec
  suppresses the pythondist dependency generator.** `python3dist(foo)` is a
  virtual provide that the generator emits from Python metadata in the
  buildroot.
  Nothing in Leap 16 provides it for every dependency, and the third-party
  OBS Python repositories do not provide it at all, so a package that
  *requires* one is unsatisfiable - zypper reports
  `nothing provides python3dist(...)` and refuses the transaction. Every spec
  therefore declares its dependencies by concrete `python313-*` name instead.

  No spec sets a suppression macro, because none is needed: Leap 16's
  `fileattrs/pythondist.attr` triggers the generator on a flat
  `site-packages/<name>.dist-info` *file*, but a PEP 427 wheel unpacks to a
  `<name>-<version>.dist-info/` *directory*, so the generator never fires for
  these pip-built specs. The built RPMs carry neither `python3dist()` requires
  nor provides, with or without a suppression macro - verified by rebuilding
  with the macro removed and getting identical metadata. CI asserts both
  halves of that for the Leap target: that no published RPM carries a
  `python3dist()` require, and that no Leap-expanded spec reintroduces
  hand-written `python3dist()` metadata or a suppression macro. Tumbleweed
  provides the `python3dist()` names and disables the requires generator, so
  its target depends on the distro packages directly and its sane package
  provides `python3dist(python-sane)` to replace the distro one.
- **The generated `%files` list owns site-packages directories.** Each
  spec appends a directory `find` for `%{python3_sitelib}` and
  `%{python3_sitearch}` to the file list. A wheel installs a
  version-named `<name>-<version>.dist-info/` directory; if RPM does not
  own it, an upgrade removes the old files but leaves the empty directory
  behind, and `importlib.metadata` can then report the package's version
  as `None`. Owning the directories lets RPM remove them on upgrade. Only
  the Python install tree is owned, so shared directories such as `/usr`,
  `/usr/lib` and `/usr/bin` stay unowned. Fedora does not need this
  because `%pyproject_save_files` already owns the directory, and dpkg
  tracks directories for the `.deb`.
- **`jbig2enc.spec` is not a Python package.** It builds the upstream 0.32
  encoder with autotools and installs only the `jbig2` executable, because
  openSUSE packages the `jbig2dec` decoder but not the encoder.
- **A `.0` version suffix, deliberately and with no epoch.** Three packages -
  the sane package (`2.9.2.0`), `python313-img2pdf` (`0.6.3.0`) and
  `python313-pdfminer.six` (`20260107.0`) - are also offered by a repository at
  the same upstream version. The rule is: *if a repository offers the package
  at the same upstream version, append a trailing segment to ours.* A trailing
  segment sorts after the same version and before any future release
  (`2.9.3` still wins), which is openSUSE's documented idiom, and it avoids an
  epoch, which the packaging guidelines discourage.
  Consequence: **`%{version}` is not the upstream version** - `2.9.2.0` is our
  `2.9.2`. Each of the three specs therefore defines `%define pkg_version` with
  the real upstream version and uses it for `Source0:` and the unpack
  directory; `%{version}` keeps the `.0`.
  This is what stops a system update from silently replacing our patched
  sane package with the distribution's unpatched `2.9.2`. To go back to the
  distribution's package, remove ours and reinstall the distro one (the name
  is `python313-sane` on Leap and `python%{pyflavor}-sane` on Tumbleweed):
  `sudo zypper remove python313-sane && sudo zypper install python313-sane`.
- **Installing the set replaces same-named packages from other
  repositories.** That is intended. Our builds carry fixes the repository
  builds do not - the `snap()` patch in the sane package is the important
  one - so they install as upgrades over them. The only caveat is that a
  machine whose rpmdb was left inconsistent by the earlier file-conflict bug
  may need the superseding third-party packages removed first; recover it
  with `zypper in artifacts/*.rpm`, or check for damaged files with `rpm -V`
  and the sane package name.
- **The Fedora tree differs in package naming, by design.**
  `packaging/fedora/` keeps the `python3-*` names, which are correct there,
  while this tree uses `python313-*` on Leap and `python3-*` on Tumbleweed.
  Do not "fix" that divergence: it is the packaging guidelines' requirement
  on openSUSE, not an oversight.
- **`%{dist}` is empty in the Leap 16 image**, so `setup` writes
  `%dist .lp160.1` to `/usr/lib/rpm/macros.d/macros.dist`. Tumbleweed
  packages carry no distribution suffix, so its target removes that file.
- **openSUSE's default `_topdir` is `/usr/src/packages`.** `setup` points it at
  `~/rpmbuild` via `~/.rpmmacros`.
- **No spectool/rpmdevtools.** For the dependency specs, `build.sh`
  expands the spec with `rpmspec -P` and reads the resolved `Source0:`
  URL to fetch the sdist. ScantPaper is the exception: its spec is a
  template and its source comes from `git archive`.
- **zypper flags come after the subcommand.** `zypper -n install
  --allow-unsigned-rpm artifacts/*.rpm` - options before `install` are
  rejected.
- **`%check` runs `cd /`** for the compiled-extension packages (tesserocr,
  sane) so the buildroot package shadows the source tree during import tests.
- **On Leap, ocrmypdf is pinned to 16.11.1.** Newer ocrmypdf needs packages
  (pypdfium2, fpdf2, uharfbuzz, pydantic, pikepdf >= 10) that are not
  available for Leap 16; `pi-heif` is dropped. Tumbleweed packages 17.4.2
  with the full dependency stack, so its target uses the distribution
  version.
