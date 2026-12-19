# Design

## Context

See `proposal.md` - Why. The stack builder
(`packaging/ubuntu/build_ppa_stack.sh`) fetches Ubuntu source packages,
applies per-package `customize_*` hooks, chooses the source version with
`ppa_version_*`, drafts a changelog with `ppa_changelog_*`, and signs the
source package with `debuild -S -sa`. It already carries a vendored quilt
patch for `pillow-sane` from `packaging/ubuntu/`.

The Breeze `GtkGizmo` warning comes from scrollbar stylesheet metrics. GTK
clamps the negative minimum to zero after warning, so the warning is not
itself a memory error. The issue #132 SIGSEGV that originally appeared
alongside Breeze was a draw-time CSS style use-after-free in scantpaper's
ImageView and Canvas snapshot path, fixed in the application; applying this
Breeze scrollbar patch did not stop that crash. This change is therefore
warning cleanup only. Upstream commit `b4ec02d8` (milestone 6.9) changes 16
SCSS files. Only its scrollbar hunks are needed to remove the warning.

## Goals / Non-Goals

**Goals:**

- Remove the negative minimum-size warning from the Breeze and Breeze-Dark
  themes installed by the PPA on resolute and stonking.
- Keep the carried patch small, tracked, reviewable, and attributable to
  upstream.
- Make the PPA package outrank the Ubuntu archive package at the same
  upstream version.

**Non-Goals:**

- Fixing `breeze-gtk` in the upstream project or Ubuntu archive.
- Carrying the full 16-file visual update from `b4ec02d8`.
- Fixing the issue #132 SIGSEGV, which is fixed in scantpaper rather than by
  a Breeze theme patch, or changing the documented Adwaita workaround for
  older versions.
- Building `breeze-gtk` for unaffected series.
- Automating the upload.

## Decisions

### Decision: minimal scrollbar-only backport

The patch carries only the dimension changes from the two scrollbar hunks in
`b4ec02d8`, omitting the comment and header edits. It changes the scrollbar
padding, trough margins and minimum sizes, and slider minimum sizes in both
`src/gtk3/widgets/_scrollbar.scss` and
`src/gtk4/widgets/_scrollbar.scss`. The two files are identical in 6.6.4 and
6.7.5, so one patch applies to both series.

The rest of `b4ec02d8` is a broad visual alignment for Plasma 6.9 (buttons,
checkboxes, menus, notebooks, scale, spin buttons, switches). Carrying it
would change many widgets that do not produce the warning and have not been
tested with scantpaper. The scale slider also uses negative margins but its
computed minimum is zero and it has not produced the warning, so it is left
untouched.

### Decision: tracked patch registered by a customize hook

The patch lives at
`packaging/ubuntu/breeze-gtk-scrollbar-minimum-size.patch` with an
`Origin` and `Description` header naming upstream `b4ec02d8`. The
`customize_breeze-gtk` hook follows `customize_pillow-sane`: it creates
`debian/patches` if absent, copies the patch in, and appends the filename to
`debian/patches/series`. Neither archive source ships a `debian/patches`
directory.

Tracking the patch as a file keeps the diff reviewable and reproducible. The
alternative of letting `dpkg-source --commit` generate a patch from modified
files would bury the source edits in the hook and make the exact change
harder to review.

### Decision: append `+ppa` to the full archive version

The default stack version `<upstream>-0~ppaN<series>` sorts below Ubuntu's
`-0ubuntu1` revision. The same problem was already solved for `pillow-sane`:
keep the archive's full version and append `+ppa<revision><series>`.

- resolute: `6.6.4-0ubuntu1+ppa1resolute`
- stonking: `6.7.5-0ubuntu1+ppa1stonking`

Each sorts above the matching archive package and below a later upstream
version such as `6.7.6-0ubuntu1`. The `ppa_version_breeze-gtk` hook derives
the version from the `.dsc` version plus the suffix, so incrementing
`PPAREV` or changing the archive version keeps the ordering.

### Decision: gate Breeze to resolute and stonking

Only resolute and stonking ship the Breeze 6.6.4 and 6.7.5 themes paired with
GTK 4.22/4.24 that emit the warning. The script selects the archive version
per series and adds the `breeze-gtk` entry only for those two, avoiding a
third-party theme override on jammy, noble, or questing. When either archive
updates its package, updating its pinned version is a normal package-list
edit.

### Decision: verify with real builds in series containers

The stack script has no unit-test harness and its build path needs archive
sources and build-dependencies. Verification builds the source package and
binary `.deb` for both series in matching containers, installs the result,
and runs the widget warning harness under Breeze and Breeze-Dark. Version
ordering is checked with `dpkg --compare-versions`. The existing test suite
runs unchanged.

## Risks / Trade-offs

- **The patch is unrelated to the issue #132 SIGSEGV**: applying the patched
  Breeze package did not stop that crash; the application fix did. Keep the
  README clear that this override removes only the warning, and keep the
  crash diagnosis and older-version workaround separate.
- **Scrollbar appearance changes**: the new metrics are upstream's, but they
  have not been visually reviewed in every GTK app. Limit the delta to the
  scrollbar hunks and inspect the theme before upload.
- **The PPA theme temporarily replaces Ubuntu's theme**: every GTK app on a
  PPA user's resolute or stonking system receives the patched
  `breeze-gtk-theme`. This is the existing stack-builder model, and a newer
  archive version supersedes the `+ppa` build.
- **An override remains for a warning**: the crash is fixed in scantpaper,
  so shipping a third-party theme package is optional cleanup. Drop the
  package and patch if maintaining the override is not worthwhile or once
  Ubuntu ships the upstream fix.
- **Pinned archive versions can go stale**: when Ubuntu updates
  `breeze-gtk`, the stack entry still fetches the pinned version. Updating
  the pinned version and checking whether upstream's fix is included is a
  routine maintainer step; if fixed upstream, drop the package and patch.

## Migration Plan

1. Add the tracked patch, package entry, and hooks; dry-run both series and
   inspect the generated source trees.
2. Build and install the binary packages in both series containers; confirm
   zero `GtkGizmo` warnings for Breeze and Breeze-Dark.
3. Upload the source packages for resolute and stonking with the maintainer's
   signing key and confirm Launchpad publishes them.
4. Keep the PPA fix only to remove the warning until Ubuntu ships an
   upstream release. The crash reported as issue #132 is handled by the
   scantpaper fix, not by this package; users on older versions should use
   the Adwaita workaround.

Rollback: upload a higher `+ppa` revision with the patch reverted, or delete
the package from the PPA. Removing the package entry alone does not withdraw
an already-published version.
