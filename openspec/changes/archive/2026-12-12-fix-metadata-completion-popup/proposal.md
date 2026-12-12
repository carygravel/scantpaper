# Proposal

## Why

Since the entry-completion popover migration (`0c782cd4`), the save dialog's
Title, Author, Subject, and Keywords fields compute matches but never show
them. The popover is gated on `Gtk.Entry.has_focus()`, which is always false
in GTK4 because a `Gtk.Entry` delegates keyboard focus to its internal
`Gtk.Text`. Users see no suggestions at all, contradicting both the
documented autocompletion and the scenario added by the migration itself.

## What Changes

- Present the suggestion popover when the entry (or the child that holds its
  delegated focus) has keyboard focus and at least one suggestion matches, so
  typing shows the list again.
- Never offer an empty saved suggestion. Empty strings are dropped when
  suggestions are added, which also clears the blank rows already stored in
  users' rc files the next time the dialog loads them.
- Replace the tests that mock `has_focus()` with a regression test that grabs
  real focus in a mapped window and asserts the popover becomes visible.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `platform-compatibility`: the entry-completion requirement now pins that
  typing presents the popup while the field has keyboard focus, and that an
  empty saved suggestion is not listed.

## Impact

- Shipped code: `src/scantpaper/entry_completion.py`.
- Tests: `src/scantpaper/tests/test_09_entry_completion.py`.
- User-visible behaviour: metadata autocompletion works again; blank
  suggestion rows disappear from the popup.
- Dependencies: none.
