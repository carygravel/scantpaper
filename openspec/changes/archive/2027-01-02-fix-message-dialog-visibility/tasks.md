# Tasks

## 1. Keep the message column visible and wrapping

- [x] 1.1 Add the shared message-column minimum-width constant to
  `src/scantpaper/const.py` and configure `MultipleMessage`'s scrolled window
  with horizontal policy `NEVER`, the message label with
  `Pango.WrapMode.WORD_CHAR`, and the message label's minimum width; verify
  with structural tests in `test_dialog.py` covering the policy, wrap mode,
  and requested minimum width.
- [x] 1.2 Add Xvfb layout tests for a narrow stored width, wider localized
  header/metadata labels, and a long unbroken path or URL; wait for layout and
  verify the message column and label stay inside the scrolled window
  viewport with no horizontal overflow and the long token breaks to fit.
- [x] 1.3 Run the focused dialog tests with
  `pytest src/scantpaper/tests/test_dialog.py -k "multiple_message or message"`
  and verify they pass.

## 2. Fit message height to content within the monitor limit

- [x] 2.1 Enable natural-height propagation on the message scrolled window,
  add a `MultipleMessage` operation that derives the maximum content height
  from the parent display's monitor height with a fixed fallback, and apply
  it through `set_max_content_height()`; verify unit tests cover the fallback,
  a normal monitor cap, and a dialog taller than its content still giving
  surplus height to the list.
- [x] 2.2 Add layout tests showing that a wrapped single message is fully
  visible on open, a taller message list scrolls vertically while the dialog
  stays within the cap, and the global hide control and action buttons remain
  visible; verify the tests pass with the project's `wait_until` helper.
- [x] 2.3 Remove `message_window_height` from `config.DEFAULTS` and from both
  message-dialog size-persistence paths while retaining
  `message_window_width`; update config and size-persistence tests and verify
  `pytest src/scantpaper/tests/test_config.py` plus the affected app-window
  and helper tests pass.

## 3. Apply the shared sizing in both dialog entry points

- [x] 3.1 Update `app_window._show_message_dialog` and
  `helpers.show_message_dialog` to apply only the stored/default width as the
  default size, call the content-fit/monitor-cap operation after adding
  messages and before presenting the dialog, and keep persisting width only;
  verify with tests in `test_app_window.py` and `test_helpers.py` that a small
  stored height no longer clips the message and that width is still updated
  after close.
- [x] 3.2 Document the visible message-dialog behaviour in `README.md` and add
  a changelog entry; verify the docs describe the message column, wrapping,
  content-fit height, monitor-height cap, and width-only size persistence
  accurately.
- [x] 3.3 Add or update integration coverage that exercises the real
  `MultipleMessage` from the app-window and helper entry points and verify the
  message text can be read without resizing; run the focused tests and verify
  they pass.

## 4. Full verification

- [x] 4.1 Run `ruff format --check .`, `ruff check .`, `ty check .`,
  `python3 dev/check_explicit_any.py`, and `pytest`; verify all pass with the
  coverage gate satisfied and no new `pyproject.toml` suppressions.
- [x] 4.2 Run `python3 dev/check_test_coverage.py` and verify zero
  unexecuted shipped/test statements with partial branches no worse than the
  recorded baselines, applying any `[RATCHET]` baseline update only as
  reported.
- [x] 4.3 Run
  `openspec validate --specs --strict --no-interactive`,
  `openspec validate --changes --strict --no-interactive`,
  `openspec validate --archived --no-interactive`,
  `python3 dev/check_change_archive.py`, and
  `python3 dev/check_generated_instructions.py`; verify all pass while the
  change is active.

## Workflow follow-up

- Archive the change after review and all tasks are complete, then verify the
  archived result with `openspec validate --archived --no-interactive`.
