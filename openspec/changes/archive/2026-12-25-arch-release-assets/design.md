# Design

## Context

See `proposal.md` for motivation and the delta specs for the required
behavior. The existing `.github/workflows/arch.yml` builds the AUR
dependency stack in `/home/builder/aur` and both committed recipes in
`/home/builder/arch`, verifies the installation, and uploads only the two
committed recipe packages as the `scantpaper-arch` Actions artifact. It has
`contents: read` and no release step.

The Fedora and openSUSE workflows already stage a complete package set and
call `dev/make_release_bundle.py` to create a target archive with
`SHA256SUMS` and `INSTALL.txt`, then attach it with a tag-only
`softprops/action-gh-release` step using `.github/release-notes.md`.
`dev/make_release_bundle.py` currently assumes RPM filenames and RPM install
commands.

## Goals / Non-Goals

**Goals:**

- Produce one self-contained Arch runtime archive from the packages CI
  already builds, with the same checksum/install-note contract as the RPM
  archives.
- Publish it only from a tag push through the same release workflow pattern.
- Remove the AUR publication/install path from documentation and specs.

**Non-Goals:**

- No change to the Arch package payload, dependency names, or source-build
  recipes.
- No signing of the Arch packages; local `pacman -U` installation works
  without a repository signature.
- No attempt to delete or modify the unrelated third-party `scantpaper` AUR
  entry.
- No change to the rolling-release rebuild model already used by the other
  targets.

## Decisions

### One archive target `arch-x86_64`

Use `scantpaper-<version>-arch-x86_64.tar.gz`, matching the RPM targets'
`<project>-<version>-<target>.tar.gz` convention. The top-level directory is
`scantpaper-<version>-arch-x86_64/`. The target identifier names the
architecture because `python-sane-snap` is `x86_64` while `scantpaper` is
`any`. Alternative: a separate asset per package; rejected because the
dependency set must be installed in one transaction and the other targets
already use one archive per target.

### Stage every non-debug package CI builds

Extend the copy step to gather non-debug `.pkg.tar.zst` files from both
`/home/builder/aur` and `/home/builder/arch`: `scantpaper`,
`python-sane-snap`, `python-python-iso639`, `python-tesserocr`,
`python-fpdf2`, `ocrmypdf` and `jbig2enc`. Debug packages (`*-debug-*`) and
build-only artifacts are excluded. These are the same packages the workflow
installs and verifies today, so the archive is a complete runtime set
without introducing a new dependency-resolution path in CI.

### Generalize the existing bundle builder

Extend `dev/make_release_bundle.py` with an `arch-x86_64` target rather than
adding a second copy of the staging, checksum, install-note and tar-writing
code. The target selects:

- input suffix `.pkg.tar.zst` instead of `.rpm`;
- debug marker `-debug-` instead of `-debuginfo-`/`-debugsource-`;
- Arch package filename parsing: `scantpaper-<pkgver>-<pkgrel>-any.pkg.tar.zst`
  yields the version from the second hyphen-separated field;
- install command `sudo pacman -U ./*.pkg.tar.zst`;
- package noun in the verification line (`packages` rather than `RPMs`).

A shared tar writer keeps the archive normalized (uid/gid 0, mtime 0) as
the RPM targets require.

### Tag-only release attachment

Give `arch.yml` `contents: write` and add, after the bundle build, a
`softprops/action-gh-release@v3` step with
`if: github.ref_type == 'tag'`, `files: dist/*.tar.gz` and
`body_path: .github/release-notes.md`. Keep the existing Actions artifact
upload for CI. The workflow already runs on `push`, `pull_request` and
dispatch; branches and PRs never reach the release step, and a dispatched
rebuild from `main` with `source_ref` is a branch run that the maintainer
replaces manually, like the other targets.

Add a tag-only assertion that the installed `scantpaper --version` equals
`scantpaper ${GITHUB_REF_NAME#v}`, mirroring the Fedora workflow, so a wrong
tag cannot publish an archive with a mismatched identity.

### Docs and release procedure

Add an Arch section to `.github/release-notes.md` with the `arch-x86_64`
archive extraction and single `pacman -U` command, and mention that the
archive includes the patched `python-sane-snap` companion and `jbig2enc`.
Replace the AUR install instructions in `README.md` and the AUR publication
steps in `packaging/arch/README.md` with the GitHub archive route, retaining
the local `makepkg` notes and the AUR-dependency warning for local builds.
In `release_procedure.md`, remove the AUR publication step and add Arch to
the rebuild-dispatch list with the release asset to replace.

Update the existing `arch-packaging` main-spec purpose line (which names AUR
recipes) when the change is applied, since delta specs do not carry a
purpose for an existing capability.

## Risks / Trade-offs

- [Old Arch archives can break after a rolling release soname or Python
  bump] -> Same accepted trade-off as Tumbleweed and Debian testing; the
  README states the caveat and a tag can be rebuilt and its asset replaced.
- [Installing the archive replaces distribution packages such as
  `python-sane`] -> Intended: the archive supplies the patched companion and
  rebuilt AUR dependencies that the official repositories do not provide.
  The install note tells the user to install the whole set in one
  transaction, and unpacking the archive keeps the files identifiable.
- [Bundle builder regression for RPM targets] -> Keep the existing RPM
  target behavior and tests, and add Arch-target tests instead of rewriting
  the existing paths.
- [Tag build publishes before verification finishes] -> The release step
  runs after the existing install, import, metadata and namcap checks; add
  the tag-version assertion before packaging.
- [CI `makepkg` builds depend on the current `archlinux:latest` image] ->
  Accepted rolling-release behavior; rebuilds resolve dependencies from
  current Arch repositories.

## Migration Plan

1. Land the bundler target, workflow publishing step, docs, specs and tests
   together so a tag push produces the archive immediately.
2. No application or user-data migration is needed. Existing AUR users keep
   their installed package; new documentation points to the GitHub archive.
3. Rollback is a normal revert: remove the release step and restore the AUR
   instructions. No persisted state is created.
