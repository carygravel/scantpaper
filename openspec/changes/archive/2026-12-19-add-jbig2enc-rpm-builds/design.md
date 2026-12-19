# Design

## Context

See proposal.md - Why.

None of the five RPM targets packages `jbig2enc`; Fedora and openSUSE
ship only `jbig2dec`, the decoder. The Debian family packages the encoder
as `jbig2`/`jbig2enc` except jammy, which remains an accepted gap.

The existing RPM pipelines already carry locally built dependencies:

- `.github/workflows/fedora.yml` builds `python3-cysignals`,
  `python3-tesserocr`, `python3-iso639` and `python3-sane` in the
  `fedora:43`, `fedora:44` and `fedora:45` containers, caching each RPM
  under `cache/<name>` with a per-release key, then copies every built
  RPM into `artifacts/`.
- `packaging/opensuse/build.sh` is the single source of truth for the
  openSUSE builds. Leap 16 builds the Python dependency set; Tumbleweed
  builds only the patched python-sane and ScantPaper. `collect-runtime`
  publishes the `RUNTIME` entries, and both workflows also run clean-room
  installs of the published RPM set.
- `dev/make_release_bundle.py` packages all runtime RPMs it receives, so
  it needs no per-dependency special case.
- `src/scantpaper/dependencies.py` probes `jbig2 --version` on stderr and
  treats the encoder as optional. Both RPM spec templates currently omit
  any dependency on it because no package exists.

Upstream `jbig2enc` 0.32 requires C++17, autoconf 2.71 or newer, and
Leptonica 1.74 or newer. All supported RPM targets provide those
versions. Its Meson build requires Meson 1.10, which the targets do not
provide; the autotools build is the supported fallback and matches the
commands users currently run by hand.

## Goals / Non-Goals

**Goals:**

- Every Fedora and openSUSE release archive includes a target-built
  `jbig2enc` RPM providing the `jbig2` encoder.
- The encoder remains optional at runtime, with package metadata that
  matches the existing graceful fallback.
- Existing release-bundle mechanics and jammy's encoder-absent test
  coverage stay intact.

**Non-Goals:**

- Adding a jammy PPA package or changing Ubuntu packaging.
- Shipping a public `libjbig2enc` development package or Python bindings.
- Automating upstream version tracking for `jbig2enc`.
- Restructuring the release bundler or Fedora/openSUSE workflows.

## Decisions

- **Build upstream 0.32 from the GitHub tag tarball with autotools.**
  Alternatives were the Meson build (needs Meson 1.10, unavailable),
  distro packages (absent on all five targets), and prebuilt binaries
  (target/ABI-specific and less reproducible). The spec uses
  `autoreconf -fi`, `%configure` and `make`, with `autoconf`, `automake`
  and `libtool` added to the build environments.
- **Keep one spec per packaging family.** Add
  `packaging/fedora/jbig2enc.spec` and
  `packaging/opensuse/jbig2enc.spec`, following the existing split so
  each tree stays directly buildable with its own distro conventions.
- **Build one static-helper RPM per target.** Configure with
  `--disable-shared` so the internal helper library is linked into the
  `jbig2` executable, and package the executable and license in one
  `jbig2enc` RPM. No separate library or devel subpackage is needed for
  a bundled command-line tool; RPM auto-requires still records the
  runtime Leptonica library. Building per target keeps each archive
  tied to its release's library ABI and distribution label.
- **Recommend, don't require, the encoder.** Add `Recommends: jbig2enc`
  to both `scantpaper.spec` templates, mirroring Debian's optional
  `Recommends`. The archive install command lists every RPM explicitly,
  so users get the encoder in the normal transaction, while installing
  scantpaper alone or skipping weak dependencies keeps the existing
  startup-warning fallback.
- **Reuse the existing cache and collection paths.** Fedora gets a
  per-release `jbig2enc` cache entry keyed by its spec hash; Leap gets
  the same in `opensuse.yml`. Tumbleweed has no dependency cache today
  and the compile is small, so it builds on each run. Add `jbig2enc` to
  `ORDER`, `RUNTIME`, `spec_for` and `rpmname_for` in `build.sh`; the
  Fedora “copy packages” loop and openSUSE `collect-runtime` then
  include it without changes to `make_release_bundle.py`.
- **Verify the binary where packages are installed.** Fedora's build
  job checks `rpm -q jbig2enc` and `jbig2 --version`; openSUSE checks
  them in the build jobs and both clean-room installs. `jbig2 --version`
  writes to stderr, so verification captures both streams.
- **Leave jammy alone.** It stays on the PPA without an encoder, keeps
  `drop-test-depends = ["jbig2"]`, and continues to exercise the
  encoder-absent path in `.github/workflows/test.yml`.

## Risks / Trade-offs

- [The upstream tag archive has no generated `configure`; autotools
  regeneration may fail on a target] -> Add `autoconf`, `automake` and
  `libtool` explicitly; all targets have autoconf 2.72/2.73, above the
  required 2.71. The first CI run on each of the five targets validates
  the build.
- [`jbig2` needs a runtime library not present in the clean container]
  -> RPM auto-requires should capture Leptonica, which the OCR stack
  already installs; openSUSE clean-room installs fail loudly if any
  runtime dependency is missing. Add an explicit `Requires` only if the
  built RPM's metadata omits it.
- [A future distro release ships `jbig2enc`, colliding with the local
  package name] -> Use the upstream package name and the existing local
  package conventions; the local RPM can then be retired like other
  locally rebuilt packages once the distro version is sufficient.
- [The new `Recommends` or verification lines drift from the packaging
  scripts] -> Extend the release-asset tests to assert that the Fedora
  and openSUSE workflows build and verify `jbig2enc` and that the docs
  mention the bundled encoder.

## Migration Plan

No data migration. The next tag or dispatched rebuild produces archives
that include `jbig2enc`; existing releases and the jammy PPA are
unaffected. Rollback is removing the new specs, workflow/build-script
entries, `RUNTIME` entries and `Recommends` lines.
