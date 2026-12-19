# Proposal

## Why

Fedora 43, Fedora 44, Fedora 45, openSUSE Leap 16.0 and openSUSE
Tumbleweed do not package the `jbig2` encoder from `jbig2enc`, so users
who install ScantPaper from the RPM release archives cannot select
lossless JBIG2 PDF compression. The application already treats the
encoder as optional, degrades to Group 4, and warns at startup, but these
users must clone and build `jbig2enc` by hand to enable the feature.

The Debian and modern Ubuntu archives provide `jbig2`; jammy deliberately
does not and remains out of scope (YAGNI).

## What Changes

- Build `jbig2enc` 0.32 from its upstream source as a locally packaged
  RPM for every Fedora and openSUSE release target.
- Include the target-built `jbig2enc` RPM in each Fedora and openSUSE
  release archive and verify the installed `jbig2` binary in CI.
- Add `Recommends: jbig2enc` to the Fedora and openSUSE ScantPaper spec
  templates, keeping the encoder optional at runtime.
- Document that the RPM archives supply the JBIG2 encoder.
- Keep jammy, Debian and Ubuntu packaging unchanged: jammy continues to
  cover the encoder-absent fallback and does not gain a PPA package.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `release-assets`: RPM archives must include a target-built `jbig2enc`
  RPM providing the `jbig2` encoder.
- `opensuse-packaging`: the minimal Tumbleweed local-build exception and
  the Leap dependency set gain `jbig2enc`, and clean-room installs verify
  the installed encoder.

## Impact

- New specs: `packaging/fedora/jbig2enc.spec` and
  `packaging/opensuse/jbig2enc.spec`.
- `.github/workflows/fedora.yml`, `.github/workflows/opensuse.yml`,
  `.github/workflows/opensuse-tumbleweed.yml`.
- `packaging/opensuse/build.sh` and `packaging/opensuse/README.md`.
- `packaging/fedora/scantpaper.spec` and
  `packaging/opensuse/scantpaper.spec`.
- `README.md`, `.github/release-notes.md` and `changelog.md`.
- Release-asset tests covering the bundled encoder and install notes.
- No application code changes and no changelog entry for jammy.
