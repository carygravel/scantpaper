# Design

## Context

See proposal.md for motivation. The save dialog's post-save selector is a
`DropDown` wrapper (`src/scantpaper/dropdown.py`) that tracks its own active
index separately from `Gtk.DropDown`. `Gtk.DropDown` always shows a selection
when its model is non-empty, while the wrapper deliberately suppresses the
selection signal while the list is being filled, leaving its active index at
`-1` when the stored command is `None`. The dialog builds `options` for each
save format in `file_menu_mixins.py`, and `_post_save_hook()` in
`savethread.py` runs the command.

## Goals / Non-Goals

**Goals:**

- The post-save command shown in the save dialog is the command stored and
  run.
- A stale stored command cannot run after the tool list stops offering it.
- The save path never calls `.split()` on a missing or non-string command.

**Non-Goals:**

- Changing the `post_save_hook` boolean or `current_psh` config keys, or their
  migration in `config.py`.
- Changing how user-defined tools are run on pages.
- Investigating why issue #140 described the checkbox as unticked; the
  unticked path already skips the hook.

## Decisions

### Fix both the dialog producer and the save-thread consumer

The dialog fix establishes the invariant that the visible tool is the active
tool for future saves. The save-thread guard protects sessions that already
hold `current_psh = None` or a non-string value from a rescued config.

- Alternative: guard only. Rejected because the dialog would still promise a
  command it does not store, and the next save would silently skip the hook
  the user enabled.
- Alternative: dialog only. Rejected because it does not protect against an
  existing session or a hand-edited config supplying a null or non-string
  command.

### Activate the displayed tool instead of adding a placeholder row

After refilling the selector, `_update_post_save_hooks()` sets row `0` active
when the stored command is absent or does not match an eligible tool, then
selects the stored command when it does match and is not `None`. Row `0`
becomes the stored command on save. When the eligible list is empty, the
wrapper reports no active row (`-1`) and the selector remains empty.

- Alternative: add a "No selection" placeholder row. Rejected because the
  hook is enabled, so a visible "no selection" value would either mislead or
  need its own fallback; the rule "the displayed tool is the command" is
  simpler.
- Alternative: resolve the fallback only in `_save_button_clicked_callback()`
  by reading the widget's text. Rejected because it duplicates what the
  widget already displays and keeps the active index and the visible row out
  of sync.

### Clear the stored command when no eligible tool remains

When `_update_post_save_hooks()` finds no eligible tool, it sets
`settings["current_psh"]` to `None`; the save callback also stores `None` when
no row is active. This makes the existing stale-command case unreachable
rather than relying only on the save-thread guard, which cannot distinguish a
stale valid-looking string from a current one.

- Alternative: leave `current_psh` untouched and rely on truthiness in
  `_post_save_hook()`. Rejected because the old string is truthy and would
  still run a tool that now uses `%o`.

### Add one option builder and a type-checking guard

The five save methods repeat
`if self.settings["post_save_hook"]: options["post_save_hook"] = ...`. Replace
that pattern with a small helper that returns the command only when the hook
is enabled and `current_psh` is a non-empty string, so `None` is no longer
placed in `options`. `_post_save_hook()` additionally reads the command with
`options.get("post_save_hook")` and returns early unless it is a non-empty
string, logging that the hook is skipped at debug level.

- Alternative: only test truthiness of `options.get("post_save_hook")` in the
  save thread. Rejected because a truthy non-string (for example a boolean
  from a rescued config) would still reach `.split()`.

## Risks / Trade-offs

- [Settings mutation from `_update_post_save_hooks()` may affect the tools
  edit flow] -> `_update_list_user_defined_tools()` already calls it, and
  deliberately setting `current_psh = None` when all tools become ineligible
  is the desired stored state; add a test for that flow.
- [Mocks in existing file-menu tests do not implement the new dropdown calls]
  -> update the shared fixture and mocks alongside the implementation; the
  module's tests are integration-marked, so real `DropDown` behaviour is
  exercised there.
- [The save-thread guard is now the only runtime barrier against odd option
  values] -> cover missing, `None`, empty-string, non-string and valid
  commands in the fast `test_savethread.py` lane.

## Migration Plan

No data migration. Existing configs with `"current_psh": null` are fixed on
the next save dialog open; an ineligible stored command is cleared on the next
refresh of the post-save tool list.

## Open Questions

- Whether the reporter's "Run after saving" wording refers to a different
  label or an older version can be clarified with the reporter later; it does
  not change the specs or tasks.
