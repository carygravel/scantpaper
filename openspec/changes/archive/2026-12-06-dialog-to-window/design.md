# Design

## Context

The `Dialog` base wraps `Gtk.Dialog` and provides `get_content_area`,
`add_button`, `response`, `hide_on_delete`, and close/Escape handling.
Subclasses rely on the action area and on the `response` code.
`Gtk.Dialog` is deprecated in GTK 4.10.

## Goals / Non-Goals

**Goals:** remove the deprecated dialog calls; keep the base API and the
close/Escape/default behaviour.

**Non-Goals:** changing the visible layout or the response codes.

## Decisions

- Build the base on `Gtk.Window` with a vertical `Gtk.Box` content area
  and an action area.
- Keep `get_content_area` and `add_button`; implement `response` as a
  method that emits a `response` GObject signal and hides or destroys the
  window.
- Keep the Escape `Gtk.EventControllerKey` and the default-widget
  activation.
- Keep the existing `.show()`/`.hide()` wrappers over `set_visible`.
- Alternative rejected: keep `Gtk.Dialog` and filter the warnings.

## Risks / Trade-offs

- Escape/default/response handling is easy to regress -> add regression
  tests for the close button, the default widget, and each response code.
- `transient_for` and modality behave differently -> verify each dialog
  in its test.

## Migration Plan

1. Reimplement the base.
2. Port the subclasses.
3. Remove the allowlist entries.
