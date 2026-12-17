# Design

## Context

See proposal.md - Why.

The Fedora target list is repeated across a handful of places:

- `.github/workflows/fedora.yml` builds one job per `fedora` matrix entry
  inside `fedora:${{ matrix.fedora }}`, with a per-release cache namespace
  for the locally rebuilt dependency RPMs (`python3-cysignals`,
  `python3-tesserocr`, `python3-iso639`, `python3-sane`).
- `dev/make_release_bundle.py` maps each target name to its install
  command.
- `src/scantpaper/tests/test_release_assets.py` asserts the release body
  names every target and that the docs describe the archives.
- `.github/release-notes.md`, `README.md` and `release_procedure.md`
  enumerate the archives in prose.

The build has no version-specific logic; each matrix entry runs the same
steps against a different Fedora container image.

## Goals / Non-Goals

**Goals:**

- A tagged release publishes a `fedora-45` archive built the same way as
  `fedora-43` and `fedora-44`, containing the locally rebuilt dependency
  RPMs including the `python3-sane` `snap()` patch.
- Every place that enumerates Fedora targets names Fedora 45.

**Non-Goals:**

- Changing how the wheel or pip install path obtains `python-sane`; that
  remains the separate concern from issue #133.
- Retiring Fedora 43 in this change.
- Restructuring the Fedora workflow or bundler; only target lists change.

## Decisions

- **Add Fedora 45 alongside 43 and 44.** The existing targets stay, so
  users on earlier releases keep their archives; the spec requirement's
  supported target list grows by one. Alternative: replace 43 with 45
  (Fedora keeps two releases). Rejected for now because the user asked
  for 45 to be added, and dropping a target is a separate policy call.
- **Reuse the per-release cache key.** The cache key already includes
  `matrix.fedora`, so `fedora45-*` namespaces start empty and rebuild the
  dependency RPMs against Fedora 45 without extra workflow logic.
- **Test the new target through the existing assertions.** The release
  asset test iterates a target tuple; adding `fedora-45` there keeps the
  body, bundle map and docs in sync without new test machinery.

## Risks / Trade-offs

- [Fedora 45 ships Python 3.15 and GTK 4.24; the locally rebuilt
  dependency RPMs may fail to build or their tests may fail] -> The first
  `fedora:45` CI run is the validation; adjust the spec/source pins or
  patch only as the build requires, and report any incompatibility that
  needs a design change.
- [Distro package names or versions differ on Fedora 45, e.g.
  `python3-Cython`, `tesseract-devel`, `ocrmypdf`] -> Fix the workflow's
  install list or spec build requirements in the same change if the
  container reports them missing.
- [Prose lists drift out of sync with the matrix] -> The release asset
  test asserts every target name appears in the release body; extend it
  to the README and release procedure where practical.

## Migration Plan

No data migration. After the change lands, a tag release (or a dispatched
rebuild) produces the `fedora-45` archive; existing releases are
unaffected until rebuilt.

## Open Questions

- When Fedora 43 reaches end of life, should it be dropped from the
  matrix? Deferred; no effect on this change.
