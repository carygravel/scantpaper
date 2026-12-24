# Proposal

## Why

NixOS and Nix users currently depend on a stale nixpkgs recipe (`3.0.11`,
pre-GTK4). The open nixpkgs PR updating it to 4.x is already behind
`4.2.0`/4.3.0 and has to carry environment workarounds, while this repository
has no Nix build of its own to catch drift early or prove a recipe works
before a release. Providing an in-repo flake built by CI gives Nix users a
current install path and gives the nixpkgs maintainer a tested reference
recipe and upstream test fixes.

## What Changes

- Add `flake.nix` and a committed `flake.lock` pinning `nixpkgs`, exposing
  `scantpaper`/`default` packages and checks for `x86_64-linux` and
  `aarch64-linux`, built from the repository tree with the version read from
  `pyproject.toml`.
- Add `packaging/nix/package.nix`, adapted from nixpkgs PR #588469: GTK4
  runtime wrapping, the full runtime tool set, the shared patched
  `python-sane`, build-time generated translations and joined desktop/AppStream
  metadata, icons, README and man page, and the upstream test suite under the
  Nix sandbox with fail-on-skip enabled.
- Add `.github/workflows/nix.yml` to build and test the flake on `push`,
  `pull_request` and `workflow_dispatch` (with `source_ref`), without
  publishing binaries or release assets.
- Make the `test_fail_on_skip.py` helper preserve an existing `PYTHONPATH` so
  the Nix package can run that test file, reducing workarounds the nixpkgs
  maintainer must carry.
- Extend the packaging ledger-path test to cover the Nix recipe, add packaging
  tests for the flake/CI/docs contract, and document installation from the
  flake in `README.md` and `packaging/nix/README.md`.

## Capabilities

### New Capabilities

- `nix-packaging`: how the repository flake builds and tests ScantPaper for
  Nix, how CI verifies it without publishing binaries, and how users install
  it.

### Modified Capabilities

- `desktop-metadata-translation`: every supported packaging path, now
  including the Nix flake package, installs the joined desktop entry and
  AppStream metainfo generated from the approval-gated catalogs.

## Impact

- New: `flake.nix`, `flake.lock`, `packaging/nix/package.nix`,
  `packaging/nix/README.md`, `.github/workflows/nix.yml`.
- Updated: `README.md`, test packaging expectations and the split-ledger
  packaging check; `test_fail_on_skip.py`'s subprocess environment helper.
- Reuses the shared `packaging/fedora/python3-sane-snap-params-cache.patch`.
- Users need Nix with flakes enabled; CI produces no binary artifacts, so the
  application (and patched `python-sane`) builds locally while other
  dependencies come from `cache.nixos.org`.
- No new Python runtime dependencies.
