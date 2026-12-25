# Proposal

## Why

Bumping the project version before pushing the release tag breaks Arch CI:
the committed PKGBUILD pins its VCS source to `#tag=v$pkgver`, so `makepkg`
aborts with `invalid reference: vX.Y.Z` until the tag exists. On ordinary
untagged commits after a release the same recipe silently builds the previous
tag rather than the commit under test, so pushing, pull requests and
dispatched refs do not actually verify the selected revision.

## What Changes

- Allow CI to override the scantpaper PKGBUILD's source reference while keeping
  the committed AUR default pinned to `tag=v$pkgver`. CI passes the exact
  checked-out commit, so untagged version-bump commits and PR merges build.
- Pass the resolved checkout SHA into the scantpaper `makepkg` build in
  `.github/workflows/arch.yml` for pushes, pull requests and dispatched
  `source_ref` runs.
- Keep the package version at the committed `pkgver` with no commit-derived
  snapshot suffix, so `scantpaper --version` continues to match the package
  version and the release versioning contract is unchanged.
- Extend the Arch packaging tests and `packaging/arch/README.md` to cover the
  CI override and clarify that the AUR recipe remains tag-pinned while CI
  verifies the selected commit.

## Capabilities

### New Capabilities

### Modified Capabilities

- `arch-packaging`: the committed recipe remains tag-pinned for AUR users, CI
  can build the selected commit before its tag exists, and the selected ref is
  actually honoured by the Arch workflow.

## Impact

- Updated: `packaging/arch/scantpaper/PKGBUILD`,
  `.github/workflows/arch.yml`,
  `src/scantpaper/tests/test_packaging_arch.py` and
  `packaging/arch/README.md`, plus the `arch-packaging` spec delta.
- Unchanged: `dev/release.py`, runtime code, dependencies, snapshot version
  suffixes, AUR publication steps and other distribution workflows.
- Arch CI continues to upload only its workflow artifact; nothing is
  published to the AUR or GitHub releases from this change.
