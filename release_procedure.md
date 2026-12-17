# Release procedure:

1. Test scan in lineart, greyscale and colour.
1. New screendump required? Print screen creates screenshot.png in Desktop.
1. Check for upstream translation changes
   ```sh
   python3 dev/check_launchpad.py
   ```
   This reports whether anything moved on
   [Launchpad](https://translations.launchpad.net/scantpaper) since the last
   sync: the template (the message set / `.pot`) and any language whose
   last-changed time is newer than the baseline in
   [po/launchpad-state.json](po/launchpad-state.json). It also reports whether
   the local template is stale relative to the last pot uploaded to Launchpad
   (a `Local pot is stale:` line listing the added and removed strings). The
   scheduled [translations-check workflow](.github/workflows/translations-check.yml)
   runs the same check daily and files one issue when it detects upstream
   changes and a separate one when new strings are ready to upload. A pot or
   catalog upload from this project is reported separately as
   `Expected upload import (no action)` and does not count as an upstream
   change, so only real translator activity files the issue. A "could not
   determine" result (non-zero exit) means the check could not read Launchpad
   or regenerate the local template, not that nothing changed, so the download
   below is still needed.
1. Download new translations (https://translations.launchpad.net/scantpaper)
1. Import the downloaded `.po` files and refresh the catalogs
   ```sh
   python3 dev/rosetta_import.py --import ~/Downloads/de.po \
       --language de --apply
   PYTHONPATH=src python3 dev/merge_po.py
   python3 dev/summarise_po.py --pot po/scantpaper/scantpaper.pot
   ```
   A non-fuzzy entry without a valid approval in
   [po/approvals/](po/approvals/) falls back to
   English. The packaging build passes that ledger to `dev/compile_mo.py` and
   writes `translation-report.json` with per-language coverage and fallbacks.
   The same build joins the approved catalogs into the installed AppStream
   metainfo and desktop entry with `dev/join_metadata.py`, so the metadata
   follows the same ledger as the application.
   See [po/README.md](po/README.md) for the full translation workflow.
1. Advance the translation baseline to the state the catalogs were just
   synced from, so the next check compares against the downloaded state. The
   post-upload settle step below advances it again once the upload has landed.
   ```sh
   python3 dev/check_launchpad.py --update
   ```
1. Update translators in credits (https://launchpad.net/scantpaper/+topcontributors)
1. Prepare the four version files. This bumps the version in pyproject.toml,
   stamps the current `changelog.md` section with the release date, adds the
   dated `<release>` element to
   [org.scantpaper.desktop.metainfo.xml](org.scantpaper.desktop.metainfo.xml),
   and sets `pkgver` in
   [packaging/arch/scantpaper/PKGBUILD](packaging/arch/scantpaper/PKGBUILD),
   resetting `pkgrel` to `1`. The version is taken from the `(unreleased)`
   heading in `changelog.md`; the same date is written to both the changelog
   and the metainfo file. The RPM specs are build-time templates and are not
   changed by this step.
   ```sh
   python3 dev/release.py --dry-run  # preview the changes
   python3 dev/release.py            # write them
   ```
1. Upload the template and the catalogs
   ```sh
   python3 dev/generate_pot.py
   python3 dev/rosetta_tarball.py --out dist/scantpaper-po.tar.gz
   ```
   Upload `dist/scantpaper-po.tar.gz` at the
   [scantpaper template upload page](https://translations.launchpad.net/scantpaper/trunk/+pots/scantpaper/+upload),
   not from the project or series page. The template page attaches the
   `scantpaper` template to every file in the tarball, so Launchpad can approve
   the pot and the catalogs without a per-entry template selection. A project
   or series upload records no import target and leaves every entry as **Needs
   Review**; a template upload may also do so until the gardener's next pass,
   but needs no manual selection.
   It carries the new pot and every catalog, not just the pot, so the
   translations merged or corrected locally reach Rosetta along with the new
   strings. `dist/` is ignored by git.
   After the upload, record the template's message set as the baseline for the
   local staleness check, then wait for Launchpad's import queue to settle and
   advance the upstream baseline, so the next run reports neither a stale pot
   nor our own import as upstream work
   ```sh
   python3 dev/check_launchpad.py --record-pot
   python3 dev/check_launchpad.py --update --wait
   ```
   `--record-pot` also records the pot's public upload time, read from the
   import queue, as `uploaded_pot.uploaded_at`; the stamp time is the fallback
   when the queue cannot be read or does not list the pot. The settle window
   starts at that upload time, so recording after the import does not hide it.
   If new entries still need review, `--update --wait` prints the filtered
   queue URL; resolve them and rerun the command.
1. Tag the release and push the tag. The tag is what identifies a release:
   the RPM workflows render the spec and source archive from the pushed tag,
   with no release-time spec edit.
   ```sh
   git status
   git tag vx.x.x
   git push origin main --tags
   ```
   RPM builds use `Release: 0.<commit-count>.g<short-sha>%{?dist}`, including
   tagged releases. This keeps every upstream build below a distribution
   package at `Release: 1`, without an `Epoch`. Only builds launched from a tag
   are attached to a GitHub release; branch and pull-request builds are not
   published.
1. Publish the AUR packages after the tag is pushed. Copy the committed
   recipes into their AUR repositories, generate `.SRCINFO`, and push both:
   ```sh
   git clone ssh://aur@aur.archlinux.org/scantpaper.git ~/aur/scantpaper
   cp packaging/arch/scantpaper/PKGBUILD ~/aur/scantpaper/
   cd ~/aur/scantpaper
   makepkg --printsrcinfo > .SRCINFO
   git add PKGBUILD .SRCINFO
   git commit -m "Update to $(sed -n 's/^pkgver=//p' PKGBUILD)"
   git push
   ```
   Repeat for `python-sane-snap`, also copying
   `python-sane-snap-params-cache.patch`. The source is the pushed
   `vx.x.x` tag, so no checksum update is needed. CI builds the recipes but
   never pushes to the AUR; see
   [packaging/arch/README.md](packaging/arch/README.md).
1. Rebuild an already-tagged release. Dispatch the Fedora, openSUSE Leap,
   openSUSE Tumbleweed and Debian workflows from `main` with
   `source_ref=vx.x.x`. The dispatch input
   defaults to `github.sha`; setting it makes the renderer read the version,
   source and commit date from the selected tag instead of `main`. The run is
   a branch run, so its artifacts are not attached automatically; download
   each target's archive (`fedora-43`, `fedora-44`, `fedora-45`,
   `opensuse-leap-16.0` and `opensuse-tumbleweed`) and replace the
   corresponding archive on the release. Replace the Debian `.deb` on its
   own. The release body is static and needs no edit.
1. The Debian `.deb` attached to the release is built by
   [deb.yml](.github/workflows/deb.yml) from the pushed tag, in the same way.
   Its packaging is maintained in
   [packaging/debian/](packaging/debian/README.md) and rendered into
   `build/deb/`, so the workflow authors no packaging file and the repository
   root stays free of a `debian/` directory. Do not add `/debian/` to
   `.gitignore`: that file ships in the source tarball, where the rule would
   hide newly added files in salsa's own `debian/` directory. The rendered
   version is `<version>-0.<commit-count>.g<short-sha>`, which sorts below the
   distro package at revision `1`. The workflow builds it in a Debian unstable
   container and then runs lintian and autopkgtest on it there; unstable
   provides the `debhelper` the packaging requires and resolves the
   dependencies without the PPA. To reproduce the artifact locally, follow
   `packaging/debian/README.md`.
1. Build package for Debian. Update the salsa repo and sync the packaging:
   ```sh
   gbp import-orig --pristine-tar --uscan
   python3 dev/sync_salsa.py
   # edit debian/changelog if the drafted entry needs wording
   ```
   The tool copies `packaging/debian/` into `debian/`, deletes files the
   previous release had and the new packaging does not, and refuses anything
   in `debian/` other than the changelog. The previous release must carry its
   `debian/<version>` tag, which `debcommit -r` creates. The first release
   after the packaging moved upstream has no earlier `packaging/debian` to
   compare against: remove everything under `debian/` except the changelog
   once, then run the sync. The tool prints the build, test, commit and upload
   commands; run them:
   ```sh
   debuild -S -sa
   # or
   sbuild -sc sid-amd64-sbuild
   lintian -iI --pedantic ../scantpaper_<version>_source.changes
   autopkgtest ../scantpaper_<version>_source.changes -- unshare --release sid
   # check contents with dpkg-deb --contents
   # test dist sudo dpkg -i scantpaper_x.x.x_all.deb
   git add -p
   debcommit -r
   git push --set-upstream git@salsa.debian.org:python-team/packages/scantpaper.git : --tags
   dput ftp-master ../scantpaper_<version>_source.changes
   ```
1. Build packages for Ubuntu. The series and their settings are in
   [packaging/ubuntu/suites.toml](packaging/ubuntu/suites.toml); each is named
   `-0~ppa1<series>`, where series is an Ubuntu release from
   [the releases page](https://wiki.ubuntu.com/Releases). When a release is
   added or dropped, update that file and the PPA's series list. After the
   Debian sync is committed:
   ```sh
   python3 dev/build_ppa.py --all --verify
   ```
   The tool prepares each series from the committed branch, refuses
   uncommitted packaging changes, and signs each source package as it builds
   it. It collects the `dput` commands and prints them together at the end,
   one per series, including any series that finished before a later failure.
   Upload them:

   ```sh
   dput gscan2pdf-ppa build/ppa/<series>/scantpaper_<version>_source.changes
   ```

   Watch them [build](https://launchpad.net/~jeffreyratcliffe/+archive). The
   series are stonking (until 2027-07), resolute (until 2031-05), noble (until
   2029-06) and jammy (until 2027-06); `--verify` checks each configured
   `debhelper-compat` against its archive.

   Note: when we drop jammy, we can bump target-version & requires-python and
   drop the tomli conditional (;python_version<'3.11')

### When jammy is dropped: modernise GTK4

Until jammy is dropped in 2027-06, the compatibility floor is GTK 4.6 and
PyGObject 3.42 (the versions in Ubuntu 22.04). Code and tests must use only
APIs available there; a newer toolkit API may be used only when it is
detected at runtime and has a working fallback. The `jammy` CI job runs on
Ubuntu 22.04 and enforces this floor.

The GTK3→GTK4 port deliberately kept the already-deprecated GTK4 widgets so
it runs on jammy's GTK 4.6.9. Once jammy (GTK 4.6) is dropped, the CI floor
rises to noble (GTK 4.14), which unlocks GTK4 widgets introduced after 4.6
and lets us clear the deprecations. Each item below becomes available only
after the floor moves; they are independent and can be done one per release.

- Raise the minimum supported distro to noble and drop jammy from the PPA
  build list (and the `jammy` CI job).
- Bump `requires-python` / `target-version` and drop every Python 3.10
  compatibility path: the `;python_version<'3.11'` tomli conditional, the
  `tomllib`/`tomli` branches in `src/scantpaper/const.py` and the `dev/`
  scripts, and the `fromisoformat` workaround in `src/scantpaper/document.py`
  together with the test that mocks the 3.10 path.
- Remove `python3-tomli` from `Build-Depends-Indep` and from `Depends`; with
  Python 3.11 the app uses `tomllib` and the explicit dependency is no longer
  needed.
- Drop the PPA's `python3-typing-extensions` backport; jammy's archive version
  (3.10) is too old for the app (`override`, 4.4) and for the PPA's
  `python3-rich` (`Self`, 4.0).
- Switch `datetime.timezone.utc` to `datetime.UTC` (3.11+) across the
  codebase; `dev/sync_salsa.py` and its test use the longer spelling only
  because jammy's Python has no `datetime.UTC`.
- Replace `Gtk.Dialog` usage with `Gtk.AlertDialog` / plain `Gtk.Window`
  (deprecated since 4.10).
- Replace `Gtk.ComboBox` / `Gtk.ComboBoxText` with `Gtk.DropDown` +
  `Gtk.StringList` (4.10 / 4.4).
- Replace `Gtk.EntryCompletion` with the list-model completion / `Gtk.DropDown`.
- Replace `Gtk.TreeView` / `Gtk.ListStore` / cell renderers with
  `Gtk.ListView` + `Gtk.ListItemFactory` (or `Gtk.ColumnView`) where a
  columned list is wanted.
- Replace `Gtk.Notebook` with `Gtk.Stack` + `Gtk.StackSwitcher` (or keep
  Notebook if preferred - it still exists, only deprecated).
- Optionally move the custom canvas/imageview rendering from the Cairo
  `set_draw_func` path to the snapshot / `GtkGLArea` API; only if a
  rendering feature requires it.
- Optionally drop the local `graphene.Rect` wrapper (if introduced during
  the port) now that the floor is newer.
- Remove the corresponding `gi.require_version` workarounds introduced to
  stay on 4.6-compatible APIs, and clear any GTK4 deprecation warnings.
- Replace the `placeholder-text` property assignment on the parameter
  browser's filter with `Gtk.SearchEntry.set_placeholder_text()` again. The
  property is used only because jammy's GTK 4.6 lacks that method.
- Revisit the context-menu tool radio group: GTK 4.6 (and 4.24) exposes
  generated `GtkPopoverMenu` items as menu items, not radio items, even though
  the radio indicator and checked state render correctly. Once the floor
  moves, check whether a newer GTK exposes the radio accessible role; if not,
  the generated tool items need a custom accessible presentation. Until then
  the checked state remains visual.

A release that ships a GTK4 widget must drop jammy in the same release, so a
jammy user never installs a build that requires a widget its GTK4 cannot
provide.


1. Announce the release. This opens your desktop mail composer (Thunderbird
   through `xdg-email`) with the newest changelog section, the announcement
   and support lists and sane-devel already filled in:
   ```sh
   python3 dev/announce.py
   ```
   Review the draft and send it. Use `--version X.Y.Z` to announce an older
   section, and `--dry-run` to print the message without opening the composer.
1. To interactively debug in the schroot:
   Duplicate the config file, typically in /etc/schroot/chroot.d/, changing
   the sbuild profile to desktop
   ```sh
   schroot -c sid-amd64-desktop -u root
   apt-get build-dep scantpaper
   su - <user>
   pytest
   ```
