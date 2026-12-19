# Tasks

## 1. Track and wire the scrollbar backport

- [x] 1.1 Add `packaging/ubuntu/breeze-gtk-scrollbar-minimum-size.patch` with
  an `Origin` and `Description` header, changing only the scrollbar dimension
  rules in `src/gtk3/widgets/_scrollbar.scss` and
  `src/gtk4/widgets/_scrollbar.scss` to the upstream `b4ec02d8` values.
- [x] 1.2 Teach `packaging/ubuntu/build_ppa_stack.sh` to select archive
  versions `6.6.4-0ubuntu1` for resolute and `6.7.5-0ubuntu1` for stonking and
  add `breeze-gtk` from `universe/b/breeze-gtk` to `PACKAGES` for those two
  series only.
- [x] 1.3 Add `customize_breeze-gtk` to create `debian/patches` and its
  `series` file when absent, copy the tracked patch into
  `debian/patches/`, and append its filename to the series.
- [x] 1.4 Add `ppa_version_breeze-gtk` returning the archive version plus
  `+ppa${PPAREV}${RELEASE}` and `ppa_changelog_breeze-gtk` describing the
  scrollbar backport.

## 2. Verify patch, versions, and packages

- [x] 2.1 Confirm the patch applies with `patch -p1` to extracted
  `breeze-gtk` 6.6.4 and 6.7.5 sources without fuzz or rejects and that its
  headers name only the two scrollbar stylesheets.
- [x] 2.2 Run `bash -n packaging/ubuntu/build_ppa_stack.sh` and
  `build_ppa_stack.sh --dry-run --only breeze-gtk` with `RELEASE=resolute` and
  `RELEASE=stonking`; confirm the reported source versions, distributions,
  and `debian/patches/series` entries, and that jammy, noble, and questing do
  not select `breeze-gtk`.
- [x] 2.3 Verify with `dpkg --compare-versions` that each
  `+ppa1<series>` version sorts above its archive version and below a later
  upstream release.
- [x] 2.4 Build the source packages and binary `.deb` files for resolute and
  stonking in matching containers and install them; run the widget warning
  harness under `GTK_THEME=Breeze` and `GTK_THEME=Breeze-Dark`; confirm zero
  `GtkGizmo` warnings.

## 3. Document the PPA fix

- [x] 3.1 Update the Breeze section of `README.md` to state that PPA builds
  for resolute (26.04) and stonking (26.10) carry the patched theme, which
  removes the separate `GtkGizmo` warning, without presenting it as a crash
  fix.
- [x] 3.2 Confirm the Adwaita workaround instructions remain correct for
  older versions and still explain that an empty `GTK_THEME` selects Breeze.

## 4. Quality gates

- [x] 4.1 Run `pytest`, `ruff format --check .`, `ruff check .`,
  `ty check .`, and `python3 dev/check_test_coverage.py`; confirm they pass
  without new unexecuted statements.
- [x] 4.2 Run `openspec validate --specs --strict --no-interactive`,
  `openspec validate --changes --strict --no-interactive`, and
  `openspec validate backport-breeze-gtk-scrollbar --strict --no-interactive`.

## Workflow follow-up

After review, the maintainer uploads the patched sources for resolute and
stonking (if not already published) and confirms Launchpad publishes them.
The patched stonking package was retested against issue #132 and did not fix
that crash; the separate application fix did, so no further crash retest
depends on this PPA package.
