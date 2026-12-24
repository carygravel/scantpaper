# Design

## Context

See `proposal.md` for motivation. Relevant current state:

- `nixpkgs` master still carries Scantpaper `3.0.11` (GTK3 era). PR
  [#588469](https://github.com/NixOS/nixpkgs/pull/588469) updates it to
  `4.0.5`; it is already behind `4.2.0`/4.3.0 (for example the unreleased
  `dateparser` dependency) and carries a `fetchpatch` for the test-font
  configurable commit that is already in this repository.
- That PR works around Nix sandbox specifics by adding gsettings/icon paths
  and a German locale to the test environment, and by disabling `dev/tests`,
  `test_openspec_specs.py` and `test_fail_on_skip.py`.
- `packaging/debian`, `packaging/fedora` and `packaging/opensuse` already
  generate translations and joined desktop/AppStream metadata at build time;
  the `desktop-metadata-translation` spec requires every packaging path to do
  the same. The nixpkgs recipe currently installs the English-only source
  files.
- `nixpkgs` has `ocrmypdf` 17.13 on unstable (and 26.11), `tesserocr`,
  `dateparser`, `pikepdf`, `pillow`, `python-iso639` and the GTK4 runtime
  stack. Its `python-sane` is still 2.9.1 and unpatched.
- No Nix is installed on this development machine, so the implementation must
  verify the flake through a CI-capable Nix install; the packaging tests in
  pytest cover the static contract.

## Goals / Non-Goals

**Goals:**

- A `nix build .#` that builds ScantPaper from the current tree, runs the
  functionality suite, and installs the same generated metadata/translations
  as the other packaging paths.
- CI catches recipe drift on every push/PR and can rebuild a selected ref.
- A recipe that stays close enough to the nixpkgs PR that its maintainer can
  copy or diff the shared parts.
- Upstream test portability fixes that reduce nixpkgs exclusions.

**Non-Goals:**

- Publishing binaries or setting up Cachix. CI only verifies the build.
- Replacing or updating the nixpkgs package from this repository.
- Packaging NixOS scanner modules; users configure `hardware.sane`.
- Reproducing Debian's generated HTML documentation.

## Decisions

### Flake in this repo with a committed lock

`flake.nix` pins `nixpkgs` (`nixos-unstable`) in `flake.lock` and exposes
`packages.<system>.scantpaper` and `.default` for `x86_64-linux` and
`aarch64-linux`, plus a `checks` entry for the package and an
`nixfmt-rfc-style` formatter. The package source is the flake's own tree, so
builds test the working revision rather than a published tag.

Alternatives considered: relying only on the nixpkgs PR (no early drift
signal, no way to test upstream changes before a nixpkgs PR) and fetching a
release tarball in the flake (would not verify the current tree).

### Recipe layout and version source

The derivation lives in `packaging/nix/package.nix`, matching the existing
`packaging/<distro>/` layout, and is called from `flake.nix`. It reads the
version from `pyproject.toml` (`builtins.fromTOML` or passed in by the flake)
instead of hardcoding it, so version bumps need no Nix edit. `pyproject.toml`
exposes the package through the flake; the nixpkgs copy can keep its own
`version`/`fetchFromGitHub` arguments.

The recipe follows PR #588469 for dependencies, GTK4 wrapping
(`wrapGAppsHook4`, `gobject-introspection`), runtime `PATH` wrapping and
`pytestCheckHook` setup. Additions required by this repository's own specs:

- `dateparser`, `pikepdf`, `pillow`, `typing-extensions`;
- the shared patched `python-sane`;
- translation/metadata generation and full install payload;
- `test_fail_on_skip.py` runs after the PYTHONPATH fix.

### Patched python-sane

The flake overrides nixpkgs' `sane` package to version 2.9.2 and applies
`packaging/fedora/python3-sane-snap-params-cache.patch`, then passes that
derivation into the package dependencies. 2.9.2 is the release the patch was
written against; patching nixpkgs' 2.9.1 would need a rebased patch, so
updating the dependency is simpler. Reusing the existing patch file keeps the
Fedora/openSUSE/Nix fix identical. This means CI compiles a small C extension
locally instead of substituting it from `cache.nixos.org`; acceptable for a
few-second build, and it can be raised to the nixpkgs maintainer.

### Build-time metadata and translations

The build mirrors the RPM spec install steps using the same scripts:

1. `dev/generate_pot.py` (needs `gettext` and `polib` in the build inputs);
2. `dev/compile_mo.py --src po --out ... --domain scantpaper --approvals
   po/approvals --pot ... --report ...`;
3. `dev/join_metadata.py --mo ... --out-dir ...`.

Compiled catalogs are installed under the installed `scantpaper/locale`
directory because `i18n.py` searches its package directory before
`/usr/share/locale`, which NixOS does not populate. Joined
`org.scantpaper.desktop` and `org.scantpaper.desktop.metainfo.xml` are
installed into `$out/share/applications` and `$out/share/metainfo`; all icons
from `src/scantpaper/icons/hicolor` are installed to `$out/share/icons/hicolor`.
README and a `help2man`-generated man page are installed like the RPMs;
`help2man` needs the application importable at build time, so the build
inputs include the GTK4/typelib setup. If `help2man` proves impractical in
the sandbox, it is the only payload piece that can be dropped without
affecting application behaviour (and the spec says it must be present, so a
workable invocation is preferred).

### Tests inside the Nix build

`pytestCheckHook` runs the suite with `--fail-on-skip` (or
`SCANTPAPER_FAIL_ON_SKIP=1`). Native test inputs mirror the nixpkgs PR:
`pytest-cov-stub` (ignores the coverage options; the coverage gate remains in
`test.yml`), `pytest-mock`, `pytest-xvfb`, `pytest-timeout`, `polib`, `tomli`,
Xvfb, `imagemagickBig`, `appstream`, the runtime tools and the DE locale plus
gsettings/adwaita data paths. `disabledTestPaths` contains only `dev/tests`
(agentic/developer-tooling tests and tests needing `coverage`/OpenSpec) and
`test_openspec_specs.py` (needs the `openspec` Node CLI).

`test_fail_on_skip.py` is runnable after changing its `_run` helper to
prepend `REPO_ROOT/src` to an existing `PYTHONPATH` instead of overwriting it,
the same pattern used by `test_po_files.py` and `test_draw_style_snapshot.py`.
This is an upstream improvement we can point the nixpkgs maintainer at, so
their exclusion list can shrink on the next version bump.

### CI without publishing

`.github/workflows/nix.yml` mirrors the other package workflows (`push`,
`pull_request`, `workflow_dispatch` with optional `source_ref`, read-only
permissions). Steps checkout the selected ref, install Nix, run
`nix build .#scantpaper -L` (which builds the package and runs its tests),
and optionally check formatting. It has no `upload-artifact`, no
`softprops/action-gh-release`, and no Cachix step. Dependencies come from
`cache.nixos.org`; only the local package and patched `python-sane` build.
If CI runtime becomes an issue, an actions cache for the Nix store can be
added later without changing the user-facing contract.

Dispatch handling is simpler than the RPM renderers: checkout the requested
ref directly, so the flake's source and version come from that ref. No
separate renderer is needed because the version is read from `pyproject.toml`
at the checked-out revision.

### Installation story

Users install with `nix profile install github:carygravel/scantpaper` (or
`nix run`), or add the repository as a flake input and put
`inputs.scantpaper.packages.${pkgs.system}.default` in
`environment.systemPackages`. On NixOS they enable `hardware.sane.enable` and
join the `scanner` group. Because no binary is published, Nix builds
ScantPaper (and `python-sane`) from source while all other dependencies are
fetched as prebuilt store paths. The nixpkgs package, once updated, remains
the cached alternative.

## Risks / Trade-offs

- **Nix sandbox test environment fragility** → keep the test inputs aligned
  with PR #588469, run the suite in CI on every push, and keep exclusions
  limited to developer tooling.
- **Recipe drift from nixpkgs** → keep dependencies, wrapper list and test
  setup structurally identical; document the deliberate differences
  (translations/metainfo, patched sane, PYTHONPATH fix) in
  `packaging/nix/README.md` for the maintainer.
- **`help2man` needs a runnable GTK app at build time** → build it with
  `wrapGAppsHook4`'s environment and fall back to removing only that payload
  item if the sandbox cannot run it.
- **Patched `python-sane` compiled on every CI run** → small C extension;
  revisit store caching only if build time becomes noticeable.
- **Nixpkgs input updates can change dependency versions** → `flake.lock` is
  committed and only updated deliberately; CI uses the locked input.
- **Users may expect a downloaded binary** → README explicitly explains the
  local source build and points at the nixpkgs package for cached builds.
