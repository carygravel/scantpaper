# Nix packaging

This directory holds the Nix recipe for ScantPaper. The repository root's
`flake.nix` pins `nixpkgs` in `flake.lock` and exposes `scantpaper` and
`default` packages (and a `checks` entry) for `x86_64-linux` and
`aarch64-linux`.

## Layout

- `flake.nix` - pins `nixos-unstable`, reads the package version from
  `pyproject.toml`, and calls `packaging/nix/package.nix` with the flake's
  own source tree.
- `flake.lock` - the committed nixpkgs revision used by CI and users.
- `package.nix` - the `buildPythonApplication` recipe: GTK4 and GObject
  wrapping, runtime tool wrapper, patched `python-sane`, metadata and
  translation generation, full install payload, and the sandbox test setup.

Build and test the current checkout with:

```sh
nix build .#scantpaper -L
nix flake check
```

## Relationship to nixpkgs

The recipe is derived from [nixpkgs PR
#588469](https://github.com/NixOS/nixpkgs/pull/588469), which updates the
nixpkgs package from 3.0.11 to the 4.x GTK4 line. The dependency list,
wrapGAppsHook4 setup, runtime tools and test environment follow that PR.
Deliberate differences kept here:

- The version comes from `pyproject.toml` and the source is the flake's
  checkout; the nixpkgs copy fetches a tagged tarball.
- The build runs `dev/generate_pot.py`, `dev/compile_mo.py` (with
  `--approvals po/approvals`) and `dev/join_metadata.py` (with the AppStream
  ITS rules) and installs the joined desktop entry, AppStream metainfo,
  compiled locales, all icons, README and man page.
- It builds `python-sane` 2.9.2 with the shared
  `packaging/fedora/python3-sane-snap-params-cache.patch` for the Epson
  `epsonscan2` `snap()` fix.
- The test-font fix (`SCANTPAPER_TEST_FONT`) that PR carries as a `fetchpatch`
  is already upstream; the recipe runs `test_fail_on_skip.py` after making
  its helper preserve an existing `PYTHONPATH` instead of replacing it. That
  upstream test fix can be shared with the nixpkgs maintainer.
- `dateparser`, added upstream after 4.0.5, is included in the Python
  dependencies.

## Install from the flake

```sh
nix profile install github:carygravel/scantpaper
```

or add the repository as a flake input and put
`inputs.scantpaper.packages.${pkgs.system}.default` in
`environment.systemPackages`. CI publishes no binary, so Nix builds
ScantPaper and the patched `python-sane` locally while fetching all other
dependencies from `cache.nixos.org`. On NixOS, enable `hardware.sane.enable`
and add your user to the `scanner` group for scanner access.
