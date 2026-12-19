# Proposal

## Why

Kubuntu 26.04 and 26.10 ship Breeze GTK releases whose scrollbar styles set
minimum slider sizes and margins that GTK computes as a negative minimum.
GTK logs

`GtkGizmo (slider) reported min width/height -2, but sizes must be >= 0`

when painting the theme. The upstream `breeze-gtk` fix (commit `b4ec02d8`,
merged for Plasma 6.9) is not in the 6.6.4 and 6.7.5 themes shipped by those
series.

The issue #132 SIGSEGV that was originally reported alongside Breeze was
later traced to a draw-time CSS style use-after-free in scantpaper, not to
these scrollbar metrics, and is fixed in the application. Applying this
Breeze patch did not fix that crash. The PPA already builds patched
third-party packages for the series it serves, so carrying the minimal
scrollbar backport removes the warning without changing scantpaper or the
rest of Breeze. It is warning cleanup only and makes no claim to fix issue
#132.

## What Changes

- Add `packaging/ubuntu/breeze-gtk-scrollbar-minimum-size.patch`, a minimal
  quilt patch that backports only the scrollbar dimension changes from
  upstream `breeze-gtk` commit `b4ec02d8` to `src/gtk3/widgets/_scrollbar.scss`
  and `src/gtk4/widgets/_scrollbar.scss`.
- Teach `packaging/ubuntu/build_ppa_stack.sh` to build `breeze-gtk` from the
  Ubuntu archive for resolute (`6.6.4-0ubuntu1`) and stonking
  (`6.7.5-0ubuntu1`) only. A `customize_breeze-gtk` hook copies the tracked
  patch into `debian/patches/` and adds it to the quilt series.
- Version the patched source package as the archive's full version plus
  `+ppa<revision><series>` (for example `6.6.4-0ubuntu1+ppa1resolute`), so it
  outranks the archive package while still sorting below a later upstream
  release.
- Update the Breeze section of `README.md` to note that the PPA builds for
  26.04 and 26.10 carry the patched theme, which removes the separate
  `GtkGizmo` warning; the issue #132 crash fix and the Adwaita workaround for
  older versions are documented separately.

Not changing: application code, the issue #132 crash fix, other Ubuntu
series, or the rest of upstream `b4ec02d8`.

## Capabilities

### New Capabilities

- `ubuntu-ppa-stack`: builds per-series third-party dependency source packages
  for the PPA, carrying a minimal Breeze GTK scrollbar backport for the two
  series that emit the warning and versioning it above the archive package.

### Modified Capabilities

None.

## Impact

- `packaging/ubuntu/build_ppa_stack.sh`: new conditional package entry, patch
  hook, version override and changelog text.
- `packaging/ubuntu/breeze-gtk-scrollbar-minimum-size.patch`: new tracked
  patch.
- `README.md`: the Breeze diagnostics section documents the PPA scrollbar
  warning fix alongside the separate crash fix and older-version workaround.
- PPA users on resolute and stonking receive the PPA's `breeze-gtk-theme` in
  place of Ubuntu's until a newer archive version supersedes it.
- No new dependencies: the archive build-dependencies needed by `breeze-gtk`
  are already available in both series.
- Publishing the patched source packages is a maintainer upload after the
  change is implemented and reviewed.
