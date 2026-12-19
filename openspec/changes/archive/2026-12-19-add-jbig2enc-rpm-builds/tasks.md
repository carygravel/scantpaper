# Tasks

## 1. Package the encoder

- [x] 1.1 Add `packaging/fedora/jbig2enc.spec` building upstream 0.32
  from its GitHub tag tarball with `autoreconf -fi`, `%configure
  --disable-shared` and `make`, packaging the `jbig2` executable and
  license and running `jbig2 --version` in `%check`; verify with
  `rpmbuild -ba` in a Fedora container that the RPM installs and the
  binary reports `jbig2enc 0.32`.
- [x] 1.2 Add `packaging/opensuse/jbig2enc.spec` with the same pinned
  source and build approach adapted to the openSUSE spec conventions;
  verify `rpmbuild -ba` in an openSUSE Leap 16.0 container that the RPM
  installs and `jbig2 --version` reports `jbig2enc 0.32`.
- [x] 1.3 Add `Recommends: jbig2enc` to
  `packaging/fedora/scantpaper.spec` and
  `packaging/opensuse/scantpaper.spec`; verify both templates name the
  recommendation and `pytest dev/tests/test_prepare_rpm.py` still passes.

## 2. Wire the RPM pipelines, tests and documentation

- [x] 2.1 Update `.github/workflows/fedora.yml` to install `autoconf`,
  `automake` and `libtool`, restore a per-release `jbig2enc` cache
  keyed on the spec hash, build and install `jbig2enc`, and verify
  `rpm -q jbig2enc` and `jbig2 --version` in the build job; verify the
  workflow parses as YAML and the cache/build steps are present for
  every matrix entry.
- [x] 2.2 Update `packaging/opensuse/build.sh` to map `jbig2enc` in
  `spec_for` and `rpmname_for`, add it to `ORDER` and `RUNTIME` for
  both `leap16` and `tumbleweed`, and add `autoconf`, `automake` and
  `libtool` to `do_setup`; verify `bash -n packaging/opensuse/build.sh`
  and build/install `jbig2enc` with both `TARGET=leap16` and
  `TARGET=tumbleweed`.
- [x] 2.3 Update `.github/workflows/opensuse.yml` and
  `.github/workflows/opensuse-tumbleweed.yml` to build and install
  `jbig2enc` (with a cache on Leap, no new cache on Tumbleweed), verify
  `rpm -q jbig2enc` and `jbig2 --version` in the build jobs and in both
  clean-room install checks, and confirm `collect-runtime artifacts`
  includes the encoder RPM.
- [x] 2.4 Extend the release-asset tests, including
  `src/scantpaper/tests/test_release_assets.py`, to assert that the
  Fedora and openSUSE workflows build and verify `jbig2enc` and that the
  documentation describes the bundled encoder; verify the targeted tests
  pass.
- [x] 2.5 Update `README.md` (Fedora 43/44/45, Leap 16.0 and Tumbleweed
  install sections and optional dependency wording),
  `.github/release-notes.md`, `packaging/opensuse/README.md` and
  `changelog.md` to say the RPM archives include `jbig2enc`; verify
  `pytest src/scantpaper/tests/test_release_assets.py` passes.

## 3. Validate end to end

- [x] 3.1 Run the Fedora, openSUSE Leap and openSUSE Tumbleweed workflows
  on a branch and verify `jbig2enc` 0.32 builds and installs on Fedora
  43, 44, 45, Leap 16.0 and Tumbleweed, and that each CI artifact
  contains the target-built `jbig2enc` RPM.
- [x] 3.2 Download each release bundle, extract it, verify
  `sha256sum -c SHA256SUMS` and confirm each contains its own
  target-built `jbig2enc-*.rpm` with no encoder from another target;
  install the set in clean target containers and verify `jbig2 --version`
  succeeds and `rpm -qp --recommends` on the ScantPaper RPM names
  `jbig2enc`.
- [x] 3.3 Run `pytest`, `python3 dev/check_test_coverage.py`,
  `ruff check .`, `ruff format --check .`, `ty check .` and
  `openspec validate --changes --strict --no-interactive`; verify all
  pass.

## Workflow follow-up

- Archive the change in the commit that ticks its last task.
- After merging, rebuild the release or cut the next tag so the Fedora
  and openSUSE archives include `jbig2enc`; jammy stays unchanged.
