# Platform Compatibility

## Purpose

Defines the oldest Linux distribution and toolkit versions that a released
scantpaper build must run on, so packaging and CI do not silently drift onto
newer APIs while jammy is still supported.

## Requirements

### Requirement: Supported platform floor

Released builds SHALL run with Python 3.10, GTK 4.6 and PyGObject 3.42, the
versions provided by Ubuntu 22.04 (jammy). Jammy SHALL remain supported until
2027-06. Ubuntu 24.04 (noble), Debian and newer toolchains SHALL also remain
supported.

The application and its test suite SHALL use only GTK and PyGObject APIs
available at that floor. An API introduced after the floor MAY be used only
when the application detects its availability at runtime and has a working
fallback for older versions.

#### Scenario: Application starts on jammy

- **WHEN** scantpaper is started on Ubuntu 22.04 with GTK 4.6.9 and
  PyGObject 3.42.1
- **THEN** the main window SHALL open with its menu bar and page view
- **AND** no GtkBuilder or missing-method error SHALL prevent startup

#### Scenario: Test suite passes on both LTS runners

- **WHEN** the test suite runs on Ubuntu 22.04 and Ubuntu 24.04
- **THEN** every test SHALL pass on both runners without skips for missing
  toolkit APIs

#### Scenario: Newer API is used only with a fallback

- **WHEN** a code path uses a GTK or PyGObject API newer than the supported
  floor
- **THEN** the path SHALL check for that API at runtime
- **AND** it SHALL use a supported alternative when the API is absent

### Requirement: Thumbnail stylesheet loads at the toolkit floor

The thumbnail stylesheet SHALL be loaded with a `Gtk.CssProvider` method that
exists on GTK 4.6, and the application SHALL keep the rule that pins the
thumbnail icon size to the generated pixbuf size. The test suite SHALL verify
the installed rule without using a PyGObject binding that crashes at the floor.

#### Scenario: Thumbnail rule is installed on jammy

- **WHEN** the thumbnail list is prepared on GTK 4.6.9 and PyGObject 3.42.1
- **THEN** the stylesheet SHALL load through `load_from_data`
- **AND** the provider SHALL report the 100px `-gtk-icon-size` rule
- **AND** the test SHALL NOT call `Gtk.Widget.snapshot_child` when PyGObject
  cannot marshal `Gtk.Snapshot` safely

#### Scenario: Painted thumbnail is checked on newer PyGObject

- **WHEN** the test runs on PyGObject 3.48.2 or newer
- **THEN** it SHALL also inspect the render tree and assert a thumbnail is
  painted at its generated size

### Requirement: Fractional spin buttons commit at the toolkit floor

Fractional spin buttons SHALL commit their entry value when the user presses
Return or Enter, including on GTK 4.6 where the `Gtk.SpinButton::activate`
signal does not exist.

#### Scenario: Enter commits a fractional value on jammy

- **WHEN** the user types a fractional value in a preferences, unpaper or scan
  spin button on GTK 4.6.9 and PyGObject 3.42.1
- **THEN** pressing Return or KP_Enter SHALL invoke the validation callback
- **AND** the value SHALL be applied without an `activate` signal connection

#### Scenario: Enter commits a fractional value on noble

- **WHEN** the same operation is performed on GTK 4.14.5 and PyGObject 3.48.2
- **THEN** the key controller SHALL provide the same commit behaviour

### Requirement: Release procedure records the support window

The release procedure SHALL state the jammy support end date and the
GTK/PyGObject versions that define the compatibility floor, so dropping jammy
is a deliberate release decision rather than an accidental consequence of an
API upgrade.

#### Scenario: Floor is visible to a releaser

- **WHEN** a maintainer follows the release procedure
- **THEN** the procedure SHALL name jammy's end date and the oldest supported
  GTK and PyGObject versions

### Requirement: Deprecation warnings are bounded by a documented allowlist

A full test run SHALL report no deprecation warning emitted by shipped
code, except a warning listed in one documented allowlist. A deprecation
warning that is not on the allowlist SHALL fail the run.

#### Scenario: An unlisted deprecation fails the run

- **WHEN** shipped code calls an API that the installed toolkit reports
  as deprecated and the warning is not on the allowlist
- **THEN** the test run SHALL fail and name the warning and its call site

#### Scenario: An allowlisted deprecation does not fail the run

- **WHEN** the suite exercises a call that is on the allowlist
- **THEN** the warning SHALL be reported against the allowlist
- **AND** the run SHALL NOT fail because of that warning

### Requirement: Each allowlist entry names its resolution

Each allowlist entry SHALL name the deprecated API and exactly one of:
the replacement and the version that provides it, when that version is
newer than the supported floor; or the follow-up change that removes the
deprecation. A deferred entry SHALL be removed by the change it names
once that change lands.

#### Scenario: A floor-pinned entry names its replacement version

- **WHEN** an entry's replacement is newer than the supported floor
- **THEN** the entry SHALL name the replacement and its version

#### Scenario: A deferred entry names its follow-up change

- **WHEN** a migration is scheduled for a follow-up change
- **THEN** the entry SHALL name that change
- **AND** the run SHALL fail if a deprecation without an entry appears

#### Scenario: A follow-up change prunes the allowlist

- **WHEN** the change named by a deferred entry lands
- **THEN** the entry SHALL be removed from the allowlist
- **AND** the call SHALL be migrated to the replacement
- **AND** the run SHALL fail if that deprecation reappears

#### Scenario: A floor rise prunes the allowlist

- **WHEN** the toolkit or dependency floor rises to the version that
  provides an allowlisted replacement
- **THEN** the corresponding entry SHALL be removed from the allowlist
- **AND** the call SHALL be migrated to the replacement

### Requirement: Newer third-party APIs are used behind a fallback

When a third-party runtime dependency deprecates an API and its
replacement is newer than the version supported at the platform floor,
the application SHALL select the replacement only when it is available
at runtime, and SHALL otherwise use the supported API. The selection
SHALL NOT itself emit a deprecation warning on a dependency that still
provides the old API.

#### Scenario: A dependency that provides the replacement

- **WHEN** the installed dependency provides the replacement accessor for
  a page's images
- **THEN** the application SHALL use that accessor
- **AND** it SHALL NOT access the deprecated property

#### Scenario: A dependency that lacks the replacement

- **WHEN** the installed dependency does not provide the replacement
  accessor
- **THEN** the application SHALL use the supported property
- **AND** PDF saving SHALL continue to work

#### Scenario: The fallback preserves the reported images

- **WHEN** the helper runs against a page whose images are all referenced
  directly by the page
- **THEN** it SHALL report the same images as the deprecated property
- **AND** the saved PDF's image encoding SHALL be unchanged

### Requirement: The deprecated combo widgets are not used

The application SHALL render its drop-downs with `Gtk.DropDown` and
`Gtk.StringList` and SHALL NOT call the deprecated `Gtk.ComboBox` or
`Gtk.ComboBoxText` APIs.

#### Scenario: A drop-down keeps its selection behaviour

- **WHEN** a dialog sets or reads a combo value
- **THEN** the value SHALL be selected by index or text as before
- **AND** the `changed` callback SHALL still fire

#### Scenario: No combo deprecation warning remains

- **WHEN** the full test suite runs after the migration
- **THEN** it SHALL emit no combo deprecation warning
- **AND** the combo entries SHALL be absent from the warning allowlist

### Requirement: The deprecated entry completion is not used

The application SHALL provide metadata suggestions with a `Gtk.Popover`
and SHALL NOT call the deprecated `Gtk.EntryCompletion` APIs.

#### Scenario: Suggestions match and insert

- **WHEN** the user types into a metadata field
- **THEN** the popup SHALL list the matching suggestions
- **AND** activating one SHALL insert the same value as before

#### Scenario: Typing shows the popup

- **WHEN** the user types into a metadata field that has matching
  suggestions
- **THEN** the popup SHALL be presented while the field has keyboard
  focus
- **AND** it SHALL stay visible as typing continues

#### Scenario: The popup does not take keyboard focus

- **WHEN** the popup is shown while the user types
- **THEN** the field SHALL keep the keyboard focus
- **AND** the user SHALL be able to keep typing without dismissing it

#### Scenario: An empty saved suggestion is not listed

- **WHEN** a saved suggestion is an empty string
- **THEN** the popup SHALL NOT list it

#### Scenario: Keyboard navigation works

- **WHEN** the popup is open and the user presses Up, Down, Enter, or
  Escape
- **THEN** the selection SHALL move, accept, or dismiss as before

#### Scenario: No completion deprecation warning remains

- **WHEN** the full test suite runs after the migration
- **THEN** it SHALL emit no entry-completion deprecation warning
- **AND** the completion entries SHALL be absent from the allowlist

### Requirement: The deprecated dialog widget is not used

The application SHALL build its dialogs on `Gtk.Window` and SHALL NOT
call the deprecated `Gtk.Dialog` APIs.

#### Scenario: A dialog returns a response

- **WHEN** the user confirms or cancels a dialog
- **THEN** the waiting caller SHALL receive the same response code
- **AND** the dialog SHALL hide or destroy as before

#### Scenario: Escape and the default widget still work

- **WHEN** the user presses Escape or activates the default widget
- **THEN** the dialog SHALL close or confirm as before

#### Scenario: No dialog deprecation warning remains

- **WHEN** the full test suite runs after the migration
- **THEN** it SHALL emit no dialog deprecation warning
- **AND** the dialog entries SHALL be absent from the warning allowlist

### Requirement: The CSS-styled rubberband keeps its floor-pinned drawing

The canvas and image view SHALL keep drawing the selection rubberband
with the CSS-styled background and frame while the supported floor lacks
a computed-colour API, so the shipped and user `.rubberband` rules keep
working. The corresponding deprecations SHALL be listed as floor-pinned
entries with their replacement and the version or dependency that
provides it.

#### Scenario: The shipped rubberband rule still paints

- **WHEN** a selection is drawn on the canvas or image view
- **THEN** the `.rubberband` background and border SHALL paint

#### Scenario: A user rubberband rule still wins

- **WHEN** the user supplies a higher-priority `.rubberband` rule
- **THEN** the selection SHALL use the user's colour

#### Scenario: The allowlist records the floor pin

- **WHEN** the warning budget reports the render or pixbuf deprecations
- **THEN** each SHALL be a floor-pinned entry naming its replacement and
  the version or dependency that provides it

### Requirement: The deprecated tree and list widgets are not used

The application SHALL render its lists with the supported
`Gtk.ListView`/`Gtk.ColumnView` widgets over `Gio.ListStore` and SHALL
NOT call the deprecated `Gtk.TreeView`, `Gtk.TreeModel`,
`Gtk.TreeSelection`, `Gtk.TreePath`, `Gtk.TreeViewColumn`, or
`Gtk.ListStore` APIs.

#### Scenario: A list renders and selects

- **WHEN** the application shows a page, paper, tesseract, or session
  list
- **THEN** the rows SHALL render through the list view
- **AND** selection and editing SHALL keep the existing behaviour

#### Scenario: Drag reorder and sorting keep working

- **WHEN** the user reorders pages or sorts the paper list
- **THEN** the list SHALL reorder or sort as before

#### Scenario: No tree deprecation warning remains

- **WHEN** the full test suite runs after the migration
- **THEN** it SHALL emit no tree/list deprecation warning
- **AND** the tree/list entries SHALL be absent from the allowlist

### Requirement: Row scrolling matches the rendering list widget

Selecting a row SHALL scroll it into view with the argument list belonging to
the widget that renders the rows. The application SHALL keep the
adjustment-based fallback for toolkits without `scroll_to()`. A scroll call
SHALL NOT stop the selected row from being processed.

#### Scenario: Headerless thumbnail list selection

- **WHEN** the user selects a page in the headerless thumbnail list on a
  toolkit that provides `scroll_to()`
- **THEN** the row SHALL be scrolled into view with the `Gtk.ListView`
  argument list
- **AND** the selected page SHALL still be displayed
- **AND** no `TypeError` SHALL escape the selection handler

#### Scenario: Headed list selection

- **WHEN** the user selects a row in a list with visible column headers on a
  toolkit that provides `scroll_to()`
- **THEN** the row SHALL be scrolled into view with the
  `Gtk.ColumnView` argument list

#### Scenario: Scrolling at the toolkit floor

- **WHEN** a row is scrolled into view on GTK 4.6, which does not provide
  `scroll_to()`
- **THEN** the adjustment-based fallback SHALL scroll the row into view
- **AND** row selection SHALL continue normally

### Requirement: Draw-time style state stays on the GTK floor

Temporary CSS classes used by custom Cairo draw callbacks SHALL be applied
through saved `Gtk.StyleContext` state available on GTK 4.6 and restored
before the callback returns. The corresponding GTK 4.10 deprecations for the
widget style context, its saved state and the render helpers SHALL be listed
as floor-pinned allowlist entries naming their replacement or migration
direction.

#### Scenario: Saved style state works on the jammy floor

- **WHEN** an ImageView or Canvas paints with the temporary style classes on
  GTK 4.6.9 and PyGObject 3.42.1
- **THEN** saving the style context, adding a class, rendering and restoring
  SHALL all succeed without a missing-method error

#### Scenario: Style-context deprecations are allowlisted

- **WHEN** the full test suite runs on GTK 4.24
- **THEN** warnings from `Gtk.StyleContext.save`,
  `Gtk.StyleContext.add_class` and `Gtk.StyleContext.restore` SHALL match
  floor-pinned allowlist entries alongside the render helpers
- **AND** they SHALL NOT cause an unallowlisted deprecation failure or be
  suppressed by a filter
