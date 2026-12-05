# Tasks

## 1. Baseline upload time

- [x] 1.1 Extend `--record-pot` to write `recorded_at` (an ISO-8601 UTC
  timestamp) inside `uploaded_pot` beside the fingerprint, and preserve the
  field when `--update` rewrites the baseline. Verify with a
  `dev/tests/test_launchpad.py` test that stamps a pot, asserts the field is
  present and UTC, and confirms a second run still reports no local pot
  change.
- [x] 1.2 Add a baseline helper that returns the lower bound of the import
  window: `uploaded_pot.recorded_at` when present, otherwise `captured` only
  when the live template count matches the recorded pot. Verify with unit
  tests for the recorded time, the fallback, and the no-fallback mismatch.

## 2. Import-fallout classification

- [x] 2.1 Implement the self-upload classification in `run_check`: a template
  change is expected when its `message_count` equals
  `uploaded_pot.msgid_count`; a language change or new language is expected
  when its `last_changed` lies between the upload lower bound and the live
  template's `date_last_updated` plus the settle margin. Verify with tests
  covering a slow import, a real change after the window, a new language on
  either side of the window, and a template whose count differs.
- [x] 2.2 Add `import_fallout` to `CheckResult`, the `--json` payload and the
  human-readable report, and keep the top-level and per-language `changed`
  flags false for expected fallout. Verify with a payload test and a report
  test that the fallout languages are named under the expected-import heading
  while `changed` is false.
- [x] 2.3 Make the current stale baseline produce a truthful report: with no
  `recorded_at`, the 2026-11-27 fixture imports are fallout and only the
  later `ru`/`ie` activity is upstream. Verify with a fixture baseline that
  lacks `recorded_at` and a series page containing both the inside-window and
  outside-window timestamps.
- [x] 2.4 Confirm expected fallout alone files no upstream issue: verify the
  workflow test still reads `changed` from the payload and add a test that the
  payload has `changed: false` when only fallout is present.

## 3. Settle-aware baseline advance

- [x] 3.1 Add a public import-queue page parser that classifies entries as
  pending (`Approved`), settled (`Imported`, `Deleted`) or unsuccessful
  (`Failed`, `Blocked`, `Needs review`, `Needs information`), and reports an
  unparseable page as not determined. Verify with saved page fixtures for each
  status and for the empty queue.
- [x] 3.2 Make `--update` refuse while the queue has pending entries, and add
  `--wait` with poll interval and timeout options that polls the queue and the
  template until the queue is empty and `message_count` equals the recorded
  pot, then writes the settled baseline. Verify with `file://` fixtures that
  the refusal leaves the baseline unchanged, the wait success writes it, and a
  timeout or malformed queue leaves it unchanged with a non-zero exit.
- [x] 3.3 Keep the reporting mode bounded: verify a normal run still issues
  exactly one template request and one series-page request, and that only
  `--update`/`--wait` reads the import queue.
- [x] 3.4 Cover the unsuccessful queue states: a failed or blocked import
  must not be advanced over; verify `--wait` exits non-zero and names the
  status while leaving the baseline unchanged.

## 4. Documentation

- [x] 4.1 Update `README.md` to describe the expected-import fallout section,
  the truthful `changed` flag, and the `--wait` settle option. Verify the
  documented commands and option names match `--help`.
- [x] 4.2 Update `release_procedure.md`: keep the advance that records the
  downloaded state, then after the upload run `--record-pot` followed by
  `--update --wait`, and explain why the baseline must settle before it is
  advanced. Verify the procedure names the same commands the tool provides.
- [x] 4.3 Update `po/README.md` to document `uploaded_pot.recorded_at` and the
  settle step, and update `AGENTS.md` where it names the baseline commands.
  Verify with a search for the old command sequence.
- [x] 4.4 Leave `.github/workflows/translations-check.yml` unchanged unless
  the payload shape requires it; verify its workflow test still passes and it
  files the upstream issue only from `changed`.

## 5. Integration verification

- [x] 5.1 Run `pytest` and `python3 dev/check_test_coverage.py`; verify all
  tests pass and no new uncovered or partially covered lines appear.
- [x] 5.2 Run `ruff format --check .`, `ruff check .` and `ty check .`; verify
  all three are clean.
- [x] 5.3 Run `openspec validate --specs --strict --no-interactive` and
  `openspec validate --changes --strict --no-interactive`; verify both pass.
- [x] 5.4 Run `PYTHONPATH=src python3 dev/check_launchpad.py --json` against
  the live state; verify the 2026-11-27 import languages are under
  `import_fallout` and only `ru` and `ie` remain upstream changes.

## Workflow follow-up

- Archive the change in the commit that ticks its last task, after the review
  requirements are satisfied.
- Re-run the five OpenSpec commands from `AGENTS.md` before pushing.
