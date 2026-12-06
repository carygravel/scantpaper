# Design

## Context

See `proposal.md` for motivation. The constraints that shape the approach:

- The supported floor is GTK 4.6 / PyGObject 3.42 (jammy). The 10
  floor-pinned warnings need a newer toolkit or libglycin; the 75
  legacy-widget warnings are deferred to follow-up changes.
- `pyproject.toml` requires `ocrmypdf>=16.10.0`, which requires
  `pikepdf>=8.10.1`; `Page.get_images()` arrives in pikepdf 10.9.
- `pyproject.toml` already carries a `filterwarnings` list for third-party
  noise, and the suite runs under `pytest-xvfb`.
- The 275 figure is a test×location count, not 275 call sites: there are
  97 distinct locations and 100+ static `.show()`/`.hide()` sites.

The contract this design implements is in
`specs/platform-compatibility/spec.md`.

## Goals / Non-Goals

**Goals:**

- No deprecation warning from shipped code outside the documented
  allowlist.
- Preserve UI behaviour and PDF output.
- Keep the GTK 4.6 / PyGObject 3.42 floor unchanged.
- Make the remaining warning backlog explicit and reviewable.

**Non-Goals:**

- Raising the toolkit floor or adding libglycin.
- Fixing warnings emitted by third-party libraries that our code does not
  trigger.
- Migrating the legacy widgets in this change; the five follow-up changes
  own that.

## Decisions

### 1. pikepdf fallback helper

Add a module-level helper in `savethread.py`:

```python
def page_images(page: pikepdf.Page) -> _ObjectMapping:
    if hasattr(page, "get_images"):
        return page.get_images(recursive=False)
    return page.images
```

- `hasattr` is the availability probe, because `get_images()` is 10.9 and
  the dependency floor is 8.10.1.
- `recursive=False` preserves the old set: `page.images` reports only
  images referenced directly by the page. The default `recursive=True`
  would also re-encode images inside form XObjects and change PDF output.
- The tests call the same helper, so one implementation covers shipped
  code and test fixtures.
- Alternatives rejected: bumping `pikepdf>=10.9` (raises the dependency
  floor for a warning-only fix); the recursive default (a behaviour change
  belongs in its own change).

### 2. Warning budget with two kinds of entry

Implement `pytest_warning_recorded` in `conftest.py`, accumulate the
deprecated symbol named in each warning, and fail in
`pytest_sessionfinish` for a symbol not in `ALLOWED_DEPRECATIONS`. The
allowlist names the API, its replacement, and either:

- the version that provides the replacement (floor-pinned), or
- the follow-up change that removes the deprecation (deferred).

- Key on the symbol, not the file. A warning raised inside a PyGObject
  override still names the deprecated call, so it is attributed to us.
- Deferred entries keep the gate useful before phase 3 lands: a new
  deprecation fails, while the tracked backlog is explicit.
- When a follow-up change lands, it removes its entries; the gate then
  fails if that family reappears.
- The existing `filterwarnings` ignores unrelated third-party noise before
  the hook sees it.
- Alternative rejected: `filterwarnings = ["error::DeprecationWarning"]`.
  It cannot distinguish our calls from third-party ones and cannot carry
  the replacement/version or the follow-up change next to each exception.

### 3. Mechanical sweep

- `.show()` / `.hide()` → `set_visible(True)` / `set_visible(False)`.
- `style.add_class(x)` / `style.has_class(x)` →
  `widget.add_css_class(x)` / `widget.has_css_class(x)`;
  `style.save()` / `restore()` disappear because the class is removed
  explicitly.
- `widget.get_allocation()` → `widget_allocation(widget)`, a
  `Gdk.Rectangle` built from `get_width()` and `get_height()`.
- `widget.get_allocated_width()` → `get_width()`.

All are GTK 4.0 APIs. The sweep covers every static site, not only the
two the suite happens to exercise.

The `Dialog` base gains non-deprecated `show()`/`hide()` wrappers that
call `set_visible`, because `ScanDialog` overrides `hide()` to capture its
window size before GTK zeroes it. Callers keep using `self.hide()`, which
now dispatches to the wrapper or the override, never to GTK's deprecated
method.

### 4. The cairo pixbuf source stays allowlisted

`Gdk.cairo_set_source_pixbuf` is deprecated in 4.20. Its documented
replacement is `cairo_set_source_surface()` plus
`Gdk.Texture.download()`, but building the texture from a `GdkPixbuf`
uses `Gdk.Texture.new_for_pixbuf`, which is also deprecated in 4.20; the
non-deprecated path is libglycin. Keep the call and allowlist it until the
`cairo-render-to-snapshot` follow-up replaces the draw path.

- Alternative rejected: `Gdk.MemoryTexture` plus a hand-written
  premultiplied RGBA copy. It is rendering-critical and easy to get
  subtly wrong.
- Alternative rejected: round-trip through PNG bytes. Too slow for a
  per-page surface.

### 5. Date entry signal migration

`Gtk.Editable::insert-text` is marshalled through `g_value_get_int` on the
supported PyGObject build, which emits a GLib critical whenever the entry
is changed programmatically. Move the date entry to:

- `Gtk.EventControllerKey` for `+`/`-` day stepping, and
- `Gtk.EntryBuffer::inserted-text` for character filtering.

Both avoid the broken marshalling, preserve the existing editing
behaviour, and are available at GTK 4.0. A regression test asserts that
setting the text emits no `g_value_get_int` warning.

### 6. Follow-up changes for the legacy widgets

Each migrated family gets its own change, with its own spec delta and
tests, and removes its entries from `ALLOWED_DEPRECATIONS`:

- `tree-view-to-list-view`: `TreeView`, `TreeModel`, `TreeSelection`,
  `TreePath`, `TreeIter`, `TreeViewColumn`, `ListStore`,
  `CellLayout`, and the `TiedList`/`TiedRow` wrapper.
- `combo-box-to-drop-down`: `ComboBox`/`ComboBoxText` to `Gtk.DropDown`.
- `dialog-to-window`: `Gtk.Dialog` to `Gtk.Window` plus `Gtk.Box`.
- `entry-completion-popover`: `Gtk.EntryCompletion` to a custom
  `Gtk.Popover` (there is no direct replacement).
- `cairo-render-to-snapshot`: `render_background`/`render_frame` to a
  `snapshot` vfunc.

## Risks / Trade-offs

- **Deferred entries could become permanent** → each names a change and
  a removal task; the follow-ups own that task.
- **The warning audit is brittle across toolkit versions** → key on the
  deprecated symbol, not the message text; a floor entry records the
  replacement version.
- **The pikepdf fallback hides the form-XObject difference** →
  `recursive=False` preserves the old set; a fixture with an image inside
  a form XObject asserts the helper still reports only direct images.
- **The date-entry rewrite changes an input path** → the existing date
  tests plus a no-warning regression test cover the migration.

## Migration Plan

1. Land this change: pikepdf helper, mechanical sweep, date-entry signal
   migration, and the warning budget with floor and deferred entries. The
   report should fall from 275 to about 87 warnings.
2. Land the five follow-up changes one at a time; each removes its
   allowlist entries and its warnings.
3. The gate fails on any deprecation that is neither floor-pinned nor
   attached to an active follow-up.

Rollback is per commit; no data or configuration migration is involved.
