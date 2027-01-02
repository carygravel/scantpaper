# Design

## Context

See `proposal.md` for motivation. `MultipleMessage` in
`src/scantpaper/dialog/__init__.py` builds a five-column `Gtk.Grid` inside a
`Gtk.ScrolledWindow` with `vexpand=True` and `valign=START`. The message label
is selectable, expands horizontally, and uses `Gtk.Label.set_wrap(True)`,
which wraps at word boundaries only. The scrolled window uses the default
horizontal and vertical `AUTOMATIC` policies.

Both `app_window._show_message_dialog` and `helpers.show_message_dialog`
create `MultipleMessage`, pass
`message_window_width`/`message_window_height` to `set_default_size`, and
write the measured dialog size back after closing. The defaults are
`600 x 200`. A saved width or height smaller than the current content is
therefore reused on every later dialog.

Existing `dialog-layout` requirements keep the global hide control outside the
scrolling list, let the list consume surplus height, keep rows at natural
height, and prevent horizontal or vertical clipping of the global control.
They remain in force.

## Goals / Non-Goals

**Goals:**

- Keep the message column inside the visible list viewport on all supported
  widths, fonts, translations, and long unbroken tokens.
- Open a message dialog with the current message content visible without
  manual resizing when it fits within the display monitor limit.
- Preserve vertical scrolling and the fixed global hide control when content
  exceeds the monitor limit.
- Keep both message-dialog entry points consistent and document the change.

**Non-Goals:**

- Changing the five-column message table into a different per-message layout.
- Changing message filtering, splitting, duplicate suppression, or stored
  response behavior.
- Adding horizontal scrolling or a different placement for the global hide
  control.
- Preventing the user from manually resizing the dialog while it is open.

## Decisions

### Keep the five-column grid and reserve message-column width

Retain the existing `Gtk.Grid` columns so header alignment, per-message hide
checkboxes, and existing tests remain intact. Disable horizontal scrolling on
the message list with
`set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)`, and give the
message label a minimum width constant stored in `src/scantpaper/const.py` so
both source and tests use the same value. This makes the grid minimum width
part of the window minimum width; GTK then widens a dialog that was stored
too narrow instead of pushing the message column out of view.

A modest minimum (around 280 px) keeps the whole dialog near the existing
600 px default while still giving the message readable lines. The alternative
of letting the scrolled window shrink columns or adding horizontal scrolling
was rejected because it leaves the message hidden or forces manual scrolling
to read an error.

### Wrap long tokens at character boundaries

Set the message label's wrap mode to `Pango.WrapMode.WORD_CHAR` instead of the
current word-only wrapping. Normal prose still wraps at words, while a long
path, URL, or compiler token without spaces breaks within the message column
instead of raising the grid's minimum width.

### Fit the dialog height to content and cap it to the monitor height

Set `propagate_natural_height=True` on the scrolled window and keep
`vexpand=True`, so GTK requests the current content height and still hands the
list any surplus height when the dialog is explicitly taller. Add a shared
operation on `MultipleMessage` that computes a maximum content height from
the parent's monitor geometry height (leaving room for the title bar, margins,
global hide row, and action area), with a conservative fixed fallback when no
monitor or display is available, and assigns it through
`set_max_content_height()`. The portable `Gdk.Monitor.get_geometry()` API is
used because the X11-only work-area accessor is not available on all GTK4
backends and is deprecated. This preserves the existing spec behavior for tall
dialogs and scrolling when content exceeds the list viewport.

Callers set only the default width (stored width or default 600) and omit a
fixed height; GTK then lets the propagated natural height determine the
initial dialog height up to the cap. The alternative of a bigger fixed default
height was rejected because it would still clip longer error messages, while
`max-content-height` alone without natural propagation would not grow the
dialog at all.

### Persist only the message dialog width

Remove `message_window_height` from `config.DEFAULTS` and stop saving or
applying a stored dialog height. `message_window_width` remains persisted and
is still written after closing; the new minimum column width and GTK window
minimum clamp any undersized saved width upward. Unused config keys are
already dropped by `add_defaults`, so old files need no dedicated migration.

A grow-only height rule (`max(stored, content)`) was rejected because it
would calculate height twice, keep stale tall windows, and make dialogs drift
upward across sessions. Resizing while open still lets a user choose a shorter
scrollable dialog for that session.

### Share the sizing behavior between both callers

Keep the layout rules and the monitor-height cap inside `MultipleMessage` and
call the fit operation after rows are added and before the dialog is presented
in both `app_window._show_message_dialog` and `helpers.show_message_dialog`.
`window_contract` continues to describe the app-window hook.

## Risks / Trade-offs

- **Different GTK versions and themes report different font metrics.** Tests
  assert structural properties (no horizontal policy, wrap mode, minimum
  width, natural-height propagation, bounded content height) plus relative
  allocation bounds, not exact pixel sizes. The Xvfb layout tests use the
  project's `wait_until` pattern.
- **The dialog minimum width can exceed a very small display.** The message
  column minimum is deliberately moderate and capped layouts remain
  vertically scrollable; the trade-off keeps error text readable rather than
  hiding it.
- **Monitor detection may be unavailable during early startup or headless
  tests.** The fixed fallback keeps sizing deterministic and prevents an
  unconstrained tall window.
- **Auto-fitting height changes the remembered height behavior.** Users can
  still resize a dialog while it is open, but the next dialog fits its own
  content. The width preference is retained, and the change removes a stored
  setting that existed only to carry an undersized height forward.
- **Very long messages still need vertical scrolling when they exceed the
  screen cap.** This is intentional so the dialog and its action buttons stay
  usable; the full message remains reachable by scrolling.

## Migration Plan

No data or API migration is required. Existing configurations containing
`message_window_height` lose that ignored key the next time defaults are
applied; `message_window_width` continues to be read and written. Reverting
the change restores the previous layout and saved-size behavior without
affecting stored messages.
