# Design

See `proposal.md` for motivation and the delta spec for the requirements.

## Context

`EntryCompletion` already matches and ranks suggestions and presents them in a
`Gtk.Popover` (see `fix-metadata-completion-popup` for the focus gate). It has
no inline preview since the deprecated `Gtk.EntryCompletion` was replaced.

The deprecated widget implemented its inline completion as suffix autofill:
the default `insert-prefix` handler appended the unmatched part of the common
prefix to the entry and selected it (`gtk_editable_insert_text()` followed by
`gtk_editable_select_region()`), and its `activate`/focus-out handlers moved
the cursor to the end, committing the text. There is no non-deprecated GTK
widget that provides this; the primitive it used is still supported.

The project supports GTK 4.6, so the 4.10-only `Gtk.Text` delegate helpers
are unavailable; `Gtk.Editable` methods are available on the floor.

## Goals / Non-Goals

**Goals:** restore an inline preview using only supported `Gtk.Editable`
calls; keep the popup's matching and ranking; make the preview commit and
discard rules explicit and testable.

**Non-Goals:** changing the ranking or the suggestion storage; rendering the
preview in a dimmed style (a selected suffix is the same presentation the old
widget used); previewing mid-text (substring-only) matches.

## Decisions

- **Append and select the suffix.** Reuse the mechanism the deprecated widget
  used: insert the unmatched remainder at the end and select it. This works
  on the supported floor and needs no new widget, overlay or Pango
  measurement.
  - Alternative rejected: overlay a dimmed `Gtk.Label` behind the caret. The
    caret position needs `Gtk.Text.compute_cursor_extents()` (public only from
    GTK 4.10) or hand-rolled Pango measurement plus scroll/RTL handling.
  - Alternative rejected: a one-line `Gtk.TextView` with a `Gtk.TextBuffer`
    tag. It renders true ghost text but replaces the entry widget and loses
    `placeholder-text` and entry styling.
  - Alternative rejected: allowlist `Gtk.EntryCompletion` again. It is the
    deprecated call the project just removed.
- **Preview the highest-ranked prefix match, not the common prefix.** The
  popup already ranks exact, then prefix, then substring matches; previewing
  the best prefix match makes the field agree with the first usable row.
  Compare case-insensitively and show the suggestion's own spelling, so typing
  "jo" turns the field into "John Smith" with "hn Smith" selected. That needs
  the typed prefix to be rewritten when only its case differs; an exact-case
  prefix is completed by appending alone.
  - Alternative rejected: the old common-prefix rule, which can preview less
    than the best suggestion and has no counterpart in the popup ordering.
  - Alternative rejected: an exact-case prefix only. It would never preview a
    capitalised name for a lower-case keystroke, which is the common way to
    type.
- **Measure the typed text, not the field text.** While a preview is shown,
  the field contains the completed value. Track the appended suffix, strip it
  before matching, and guard the `changed` handler while appending so the
  preview is not rebuilt from the completed text.
  - Alternative rejected: matching against the displayed text. The exact match
    would collapse the popup to one row and a second append would duplicate
    the suffix.
- **Preview user insertions only, while the field has focus.** Gate on the
  delegated-focus check introduced by `fix-metadata-completion-popup`, so a
  value loaded from `settings` or set by a `meta_*` setter is shown as-is.
- **Commit on Enter and focus-out.** This is what the deprecated widget did
  (its activate and focus-out handlers moved the cursor to the end) and it
  keeps the visible value and the saved value identical: clicking Save moves
  focus away and commits the completion first.
- **Escape discards the preview and the popup.** This deviates from the
  deprecated widget, which left the inline text in place. The save dialog
  closes on Escape, so without this the first Escape would only hide the
  popup and a second would close the dialog with a value the user never
  chose. Discarding gives a single, predictable escape hatch.
- **Enter must not be swallowed by an open popup.** Today Return is consumed
  whenever the popover is visible. When no row is selected but a preview
  exists, commit the preview and return `False` so `activates_default` still
  runs; a selected row keeps the existing accept-and-consume behaviour.
- **Apply the preview after the keystroke.** `GtkText` emits
  `inserted-text` from inside its key handler and then collapses the cursor to
  the insertion point, which would wipe out a selection set synchronously.
  Schedule the preview from a coalesced `GLib.PRIORITY_HIGH` idle so it runs
  after the keystroke has finished, and cancel the idle on another insertion,
  Enter, Escape, focus-out, row acceptance and destroy.
  - Alternative rejected: set the selection a second time from a `notify`
    handler. It still races the cursor placement and needs the same idle.
- **Never preview a mid-text match.** A substring-only match has no suffix to
  append; the popup still lists it.

## Risks / Trade-offs

- **Double append or re-entrancy** → track the appended length, guard the
  handler while appending, and assert the field text after repeated changes.
- **Backspace on a selected preview removes the suffix before deleting a
  typed character** → this is standard selection behaviour and the spec pins
  it; a follow-up can special-case it if it feels wrong in use.
- **A preview committed by a mouse click on Save** → intended: the user sees
  the completed value when saving. Test the focus-out path.
- **Escape now has dialog-level consequences** → test that one Escape keeps
  the save dialog open and only removes the preview.
- **Input-method preedit** can arrive as buffer insertions; appending a
  preview mid-composition would corrupt the preedit → skip previewing while a
  preedit is active and cover it with a test if the toolkit exposes the
  signal on the supported floor.
- **The selection API is also used by `_accept()`** (a clicked row) → after
  accepting a row the cursor goes to the end, which keeps the two paths
  consistent.

## Migration Plan

1. Apply `fix-metadata-completion-popup` first (focus gate and visible popup).
2. Add the preview helper and wire it to insertions.
3. Add commit/discard handling and the interaction tests.
4. Update README and the changelog.

Rollback removes the preview wiring and leaves the popup path untouched; no
data migration.
