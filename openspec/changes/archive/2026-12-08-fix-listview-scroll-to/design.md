# Design

## Context

`SimpleList` renders headed lists with `Gtk.ColumnView` and the headerless
thumbnail list with `Gtk.ListView`; `BaseDocument` selects the latter by
calling `set_headers_visible(visible=False)`. Both widgets gained
`scroll_to()` in GTK 4.12, but with different argument lists:

- `Gtk.ColumnView.scroll_to(position, column, flags, scroll)`
- `Gtk.ListView.scroll_to(position, flags, scroll)`

The current `scroll_to_row()` has a single `hasattr()` guard, so on GTK 4.12
and newer it always calls the ColumnView form. The GTK 4.6 floor has neither
method and uses `_scroll_to_row_fallback()`. See `proposal.md` - Why.

## Goals / Non-Goals

**Goals:**

- Choose the correct call for the widget that is actually rendering the rows.
- Preserve the runtime-detected fallback below GTK 4.12.
- Lock the headerless path in with a display-backed regression test.

**Non-Goals:**

- Changing `app_window._page_selection_changed_callback`, the thumbnail panel
  layout, or the scroll fallback's behaviour.
- Adding a toolkit-version table; the existing runtime detection stays.
- Specifying or reworking other list interactions.

## Decisions

### D1: Branch on the concrete list widget, then on method availability

`scroll_to_row()` will inspect `self._view`:

```python
view = self._view
if not hasattr(view, "scroll_to"):
    self._scroll_to_row_fallback(index)
    return
if isinstance(view, Gtk.ColumnView):
    view.scroll_to(index, None, Gtk.ListScrollFlags.NONE, None)
elif isinstance(view, Gtk.ListView):
    view.scroll_to(index, Gtk.ListScrollFlags.NONE, None)
else:
    self._scroll_to_row_fallback(index)
```

Rationale:

- Method availability is checked once, so the floor path is one guard rather
  than one per widget type.
- The widget type then selects the argument list; the two concrete view types
  are the only ones `_build_view()` produces.
- An unrecognised view falls through to the existing adjustment-based helper,
  so a future third widget is safe by default.

Alternatives considered:

- **Version check on `Gtk.get_minor_version()`:** duplicates knowledge of
  when each widget gained the method and would not tolerate backports.
- **Always use `_scroll_to_row_fallback()`:** avoids the signature entirely
  but drops the more robust widget-owned scrolling on every supported
  current release, and changes more behaviour than the bug requires.
- **Try/except around the ColumnView call:** hides programming errors and
  leaves the wrong signature in place.

The fallback docstring will be corrected to say it covers toolkits without
`scroll_to()` on either widget, not only `Gtk.ColumnView`.

### D2: Regression test the headerless list, not a mock

Add a test that creates a `SimpleList`, hides the headers (which builds a
real `Gtk.ListView`), presents it, and calls `scroll_to_row(0)`. Before the
fix it raises the reported `TypeError` on GTK 4.12 and newer; after the fix
it completes. The existing headed test keeps covering the `Gtk.ColumnView`
form. The `app_window` selection test uses a mock list and therefore cannot
catch this class of binding error.

## Risks / Trade-offs

- [A toolkit could provide `scroll_to()` on only one widget] -> the single
  availability check falls back for the widget that lacks it, while the other
  widget still uses its own method.
- [The regression test exercises only the API available on its runner] ->
  jammy (GTK 4.6) covers the fallback, while noble/latest exercise the real
  `Gtk.ListView` call and would catch this regression.
- [A future third list widget is added] -> it will fall through to the
  fallback unless it is explicitly handled, which is safe and visible in the
  branching.

## Migration Plan

Pure bug fix with no data or state migration. Revert by restoring the single
call if necessary; the supported-floor path is unchanged. Add a 4.1.1
changelog entry when implementing.
