# Design

## Context

See proposal.md - Why. The shared `_add_udt_combobox()` helper in
`scan_menu_item_mixins.py` builds a `DropDown` for both the scan dialog and
the Tools → User-defined dialog. `_update_list_user_defined_tools()` in
`edit_menu_mixins.py` refills the scan and Tools selectors after Preferences
changes. Both paths call `set_active_index()` or `set_active_by_text()` with
the stored `current_udt`, which defaults to `None`. In the `DropDown` wrapper,
an unset selection leaves `_active` at `-1` even though `Gtk.DropDown` still
shows row 0, so `get_active_text()` returns `None`.

Scan options are assembled in `_new_scan_callback()`, which currently passes
`current_udt` whenever `udt_on_scan` is true. In `document.py`,
`_post_process_scan()` dispatches to `_post_process_udt()` when the `udt`
option is truthy. `_post_process_udt()` copies the scan options for the
user-defined-tool request, including the scan-wide `finished_callback`; unlike
the rotate, unpaper, threshold and auto-rotate steps it does not remove that
callback from the copied options.

## Goals / Non-Goals

**Goals:**

- Make the displayed user-defined tool the active selection in every selector,
  including after a Preferences-driven refresh.
- Prevent null, empty or non-string commands from being sent as a scan option.
- Report scan completion only after the whole postprocessing chain finishes.

**Non-Goals:**

- Adding an interactive editor workflow, an explicit Continue prompt, or a
  per-tool interactive flag for tools such as GIMP.
- Changing how a user-defined tool is executed, including `%i`, `%o`, `%r`,
  batch mode, cancellation or copy-back behaviour.
- Changing the `current_udt` or `udt_on_scan` configuration keys or their
  defaults.
- Changing the post-save hook selection rules fixed for issue #140.

## Decisions

### Activate the displayed row in the shared selector setup and refresh paths

When a selector has rows, set row 0 active and then, only if the stored
selection is not `None`, call `set_active_by_text()` with it. A matching stored
tool replaces row 0; an absent or stale stored tool leaves row 0 active and
displayed. When no rows exist, clear the stored selection. The scan button and
the Tools dialog already store `get_active_text()`, so they then persist the
active tool. Apply the same selection rule after
`_update_list_user_defined_tools()` refills the selectors.

- Alternative: only change the scan button callback to read row 0 when
  `get_active_text()` is `None`. Rejected because the Tools dialog and the
  Preferences refresh would still use mismatched selection state, and it
  duplicates dropdown semantics at the consumer.
- Alternative: add a placeholder row for "no selection". Rejected for the same
  reason as the post-save selector: when the option is enabled the displayed
  tool should be the command that runs, and the existing sensitivity rules
  already disable the control when no tools exist.

### Guard the scan option at the producer

Only include `udt` in the import-scan options when the option is enabled and
the stored value is a non-empty string. Missing, null, empty or non-string
values are logged and left out, allowing `_post_process_scan()` to continue to
OCR or finish normally. `_post_process_scan()` keeps its truthiness check as a
defensive fallback for callers that construct options directly.

- Alternative: validate only in `_post_process_scan()`. Rejected because a
  null or malformed value should not be propagated through the scan chain in
  the first place, and aligning with the post-save hook's option guard keeps
  the two selector-backed features consistent.
- Alternative: report an error when the option is enabled without a command.
  Rejected because that state can only arise from a stale or hand-edited
  setting once the selector invariant is fixed, and skipping it is the
  existing safe behaviour.

### Let the postprocessing chain, not the tool request, report scan completion

Remove `finished_callback` from the options passed to `user_defined()` in
`_post_process_udt()`, matching the other scan postprocessing steps. The
outer options retain the scan completion callback, which is invoked when the
updated-page callback re-enters `_post_process_scan()` and no further step
remains.

- Alternative: pass a different callback to the tool request. Rejected because
  the tool step has no reason to receive the scan-wide completion callback at
  all; the updated-page callback already drives progression.
- Alternative: only clear the callback when OCR is enabled. Rejected because a
  tool-only scan would still report completion through the tool request instead
  of the chain, and a tool followed by other future steps would regress.

## Risks / Trade-offs

- [Existing dialog tests mock the dropdown and do not exercise `_active`] →
  Add integration tests using the real `DropDown` for fresh selection, stale
  selection, tool-list refresh and empty-list clearing, following the
  post-save regression tests.
- [Removing the tool request's completion callback could stall a tool-only
  scan if the page-update callback were not invoked] → Cover a tool as the
  final postprocessing step in `_post_process_udt()`/`import_scan()` tests and
  assert completion is invoked exactly once through the chain.
- [Clearing the stored command when the tool list becomes empty changes saved
  settings] → This is intended: a removed tool must not leave a stale command
  that could run if the option is later re-enabled; the next configured tool
  is selected automatically when tools are added again.
- [The refresh path passes `None` for selectors that have not been created] →
  Keep the existing `None` guards when applying selection rules and verify the
  refresh tests still pass.

## Migration Plan

No data migration is needed. Configurations with `"current_udt": null` select
the first configured tool when the scan or Tools dialog is built, and stale
values are replaced on the next refresh or confirmation. When the tool list is
empty, the stored selection is cleared on the next refresh. Update README and
the 4.3.1 changelog entry with the user-visible selection and completion
behaviour.
