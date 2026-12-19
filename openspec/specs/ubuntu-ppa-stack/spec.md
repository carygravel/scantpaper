# ubuntu-ppa-stack Specification

## Purpose

Defines the Ubuntu PPA dependency-stack builder's handling of a minimal
`breeze-gtk` scrollbar backport for the Ubuntu series whose Breeze GTK themes
emit the scrollbar minimum-size warning.

## Requirements

### Requirement: Series with the warning carry the patched Breeze theme

The stack builder SHALL include a `breeze-gtk` source package for resolute and
stonking only, built from that series' archive source with the tracked
scrollbar backport applied before compilation. It SHALL NOT include
`breeze-gtk` for other series.

#### Scenario: Resolute selects Breeze 6.6.4

- **WHEN** the stack builder runs for resolute
- **THEN** it fetches `breeze-gtk` 6.6.4-0ubuntu1 from the Ubuntu archive and
  registers the scrollbar patch in its quilt series

#### Scenario: Stonking selects Breeze 6.7.5

- **WHEN** the stack builder runs for stonking
- **THEN** it fetches `breeze-gtk` 6.7.5-0ubuntu1 from the Ubuntu archive and
  registers the scrollbar patch in its quilt series

#### Scenario: Other series do not carry Breeze

- **WHEN** the stack builder runs for jammy, noble, or questing
- **THEN** its package list does not include `breeze-gtk`

### Requirement: Patched Breeze version outranks the archive

The `breeze-gtk` source version SHALL be the archive's full version with
`+ppa<revision><series>` appended. The version SHALL sort above the archive
package at the same upstream version and below a later upstream version.

#### Scenario: Resolute version ordering

- **WHEN** the PPA revision is 1 and the series is resolute
- **THEN** the source version is `6.6.4-0ubuntu1+ppa1resolute`, which sorts
  above `6.6.4-0ubuntu1`

#### Scenario: Stonking version ordering

- **WHEN** the PPA revision is 1 and the series is stonking
- **THEN** the source version is `6.7.5-0ubuntu1+ppa1stonking`, which sorts
  above `6.7.5-0ubuntu1`

#### Scenario: Later upstream release still wins

- **WHEN** Ubuntu publishes a later upstream `breeze-gtk` version such as
  `6.7.6-0ubuntu1` for stonking
- **THEN** that archive version sorts above the PPA build

### Requirement: Backport is minimal and tracked

The Breeze fix SHALL be a tracked patch under `packaging/ubuntu/` that applies
with `patch -p1` to both 6.6.4 and 6.7.5 and changes only
`src/gtk3/widgets/_scrollbar.scss` and
`src/gtk4/widgets/_scrollbar.scss`. The build hook SHALL copy the patch into
`debian/patches/` and append it to `debian/patches/series`, creating the
directory and series file when the archive source has neither.

#### Scenario: Patch scope is scrollbar stylesheets only

- **WHEN** the tracked patch is inspected
- **THEN** its file headers name only the GTK3 and GTK4 `_scrollbar.scss`
  stylesheets

#### Scenario: Patch applies to both affected releases

- **WHEN** the patch is applied with `-p1` to extracted `breeze-gtk` 6.6.4 or
  6.7.5 sources
- **THEN** it applies without fuzz or rejects

#### Scenario: Patch is registered for the build

- **WHEN** the `breeze-gtk` customize hook runs on a source tree without a
  `debian/patches` directory
- **THEN** `debian/patches/series` exists and names the copied patch

### Requirement: Patched theme has no negative minimum-size warning

The Breeze and Breeze-Dark themes generated from the patched source SHALL
produce no `GtkGizmo` negative minimum width or height warning on the series'
GTK toolkit.

#### Scenario: Breeze theme is warning-free

- **WHEN** a widget harness using the generated Breeze theme runs on the
  series' GTK toolkit
- **THEN** no `GtkGizmo` reported minimum size warning is logged

#### Scenario: Breeze-Dark theme is warning-free

- **WHEN** a widget harness using the generated Breeze-Dark theme runs on the
  series' GTK toolkit
- **THEN** no `GtkGizmo` reported minimum size warning is logged
