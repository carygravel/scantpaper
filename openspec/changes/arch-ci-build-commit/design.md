# Design

## Context

See `proposal.md` - Why. `packaging/arch/scantpaper/PKGBUILD` currently
declares:

```sh
source=("git+https://github.com/carygravel/scantpaper.git#tag=v$pkgver")
```

`dev/release.py` bumps `pkgver` in the same commit that bumps
`pyproject.toml`, before the maintainer pushes the `v$pkgver` tag.
`.github/workflows/arch.yml` copies the committed recipe and runs `makepkg`,
which resolves that remote tag; an untagged bump commit fails with
`invalid reference`, and later commits with the unchanged `pkgver` build the
previous release tag instead of the checked-out ref.

The Fedora and openSUSE workflows render a spec and archive from `source_ref`
(`dev/prepare_rpm.py`), Debian renders its tree (`dev/prepare_deb.py`), and
the Nix flake builds the checkout directly. Arch deliberately has no renderer
because its AUR recipe is tag-pinned and needs no release-time checksum
commit. The same goal therefore needs a small, explicit bridge between the
tag-pinned recipe and the commit CI checks out.

## Goals / Non-Goals

**Goals:**

- Build the exact checked-out commit in Arch CI for `push`, `pull_request`
  and `workflow_dispatch`, including version-bump commits whose tag does not
  exist yet.
- Leave the AUR default source pinned to `tag=v$pkgver` so users and
  `.SRCINFO` see no change and no release-time edit is needed.
- Keep `pkgver` equal to `[project] version`, with no snapshot suffix, so the
  installed `scantpaper --version` check remains unchanged.

**Non-Goals:**

- Adding an Arch renderer, a `scantpaper-git` AUR variant, or a snapshot
  version scheme matching RPM/Debian.
- Changing `dev/release.py`, release procedures, AUR publication steps,
  runtime code, dependencies or other packaging workflows.
- Publishing Arch artifacts automatically.

## Decisions

### Decision: Opt-in source-reference override in the PKGBUILD

The recipe keeps its tag default and accepts a `_source_ref` override:

```sh
_source_ref=${_source_ref:-tag=v$pkgver}
source=("git+https://github.com/carygravel/scantpaper.git#${_source_ref}")
```

The `_` prefix follows the PKGBUILD(5) custom-variable convention. With the
variable unset, the source expands to the existing `#tag=v$pkgver` value, so
AUR builds and `makepkg --printsrcinfo` output are unchanged. `makepkg` runs
the PKGBUILD with the environment from its caller, so CI can set
`_source_ref="commit=<sha>"` without editing the copied recipe.

Alternatives rejected:

- Editing the copied PKGBUILD in the workflow: violates the existing
  "workflow builds the committed recipe" contract and its no-`sed` checks.
- Creating a local tag or rewriting the Git URL in the workflow: opaque,
  needs a maintainer-visible mirror dance, and hides whether the real tag
  exists.
- Using `#branch=main`: builds the wrong tree for pull requests and older
  dispatched refs, and would make the AUR recipe non-reproducible.
- A `dev/prepare_arch.py` renderer: unnecessary machinery for changing one
  source reference; the existing arch-packaging design rejected a renderer.

### Decision: CI resolves the checkout and passes its commit

After `actions/checkout` has checked out
`ref: ${{ inputs.source_ref || github.sha }}`, the build step resolves the
exact commit and passes it only to the scantpaper `makepkg` invocation:

```sh
source_commit=$(git -C "$GITHUB_WORKSPACE" rev-parse HEAD)
runuser -u builder -- env HOME=/home/builder \
  _source_ref="commit=${source_commit}" \
  makepkg --noconfirm --nodeps \
  --dir /home/builder/arch/scantpaper
```

`python-sane-snap` keeps its normal invocation because its source is a PyPI
tarball. `commit` is a supported fragment for Git VCS sources in PKGBUILD(5),
so `makepkg` fetches and checks out the exact commit; `build()` then exports
that working copy with `git archive HEAD`. Resolving `HEAD` makes a
dispatched `source_ref` (tag, branch or commit) build the same commit that
the checkout selected.

### Decision: Keep the packaged version equal to `pkgver`

The build uses the checked-out PKGBUILD's `pkgver`, which already matches
`[project] version` in `pyproject.toml`. No commit-derived suffix is added.
Alternatives considered: mirroring the RPM/Debian snapshot version would
conflict with the Arch version-parity requirement, make
`scantpaper --version` differ from the package version, and change a
user-visible contract for artifacts that CI never publishes.

### Decision: Update packaging tests and maintainer documentation

`src/scantpaper/tests/test_packaging_arch.py` will assert the default
`tag=v$pkgver` expansion, the `_source_ref` contract, the workflow's
`git rev-parse HEAD` and `_source_ref=commit=` wiring, and the existing
no-inline-recipe rule. `packaging/arch/README.md` will note that CI builds the
selected commit through the override while the AUR recipe remains tag-pinned
and is published after the release tag. The main `README.md` and
`release_procedure.md` need no change because users install the same AUR
package and maintainers follow the same tag-then-publish steps.

## Risks / Trade-offs

- [GitHub may refuse `makepkg`'s fetch of a synthetic pull-request merge
  commit by SHA] -> Verify on the first `pull_request` run; if rejected,
  extend the same opt-in pattern with a source-URL override feeding a
  builder-owned local mirror of the checkout, without changing the AUR
  default or the spec.
- [The override could be missed or leak into the companion build] -> Scope
  the environment to the scantpaper `makepkg` call and assert the wiring in
  the packaging tests.
- [An untagged commit packages under the next release's version, e.g.
  `4.3.0-1`] -> Accepted for CI artifacts because the Arch workflow only
  uploads its job artifact and never publishes to the AUR or GitHub
  releases; the AUR publication step still runs after the tag.
- [Someone could set `_source_ref` in their local environment] -> It is
  opt-in, undocumented for users and absent from `.SRCINFO`; unset it always
  means the tag source.
