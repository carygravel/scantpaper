# Tasks

## 1. Revive obsolete entries in the Rosetta import

- [x] 1.1 In `dev/rosetta_import.py`, make `merge_entry` match entries by
  source key (`msgctxt`, `msgid`, `msgid_plural`): look for an active entry
  first, then for the same key among obsolete entries; clear `obsolete` on a
  match, adopt the export's translation and plural forms, refresh
  `occurrences` on a revived entry, and when both forms exist keep the active
  entry and drop the obsolete duplicate. Verify the new tests in
  `dev/tests/test_rosetta_import.py` pass.
- [x] 1.2 Add regression tests for an obsolete-only entry, an active entry, a
  catalog containing both forms, and a repeated merge; the obsolete-only case
  must leave exactly one active entry and pass `msgfmt --check`. Verify with
  `python3 -m pytest dev/tests/test_rosetta_import.py -q`.

## 2. Revalidate Launchpad reads

- [x] 2.1 Add `Cache-Control: no-cache` to the request headers built for every
  HTTP(S) read in `dev/check_launchpad.py`, keeping the existing `User-Agent`,
  `Accept` and `If-None-Match` values; expose the header construction so a unit
  test can inspect it. Verify the header test passes.
- [x] 2.2 Add a test asserting that a conditional request still carries
  `If-None-Match` alongside the no-cache directive, so the `304` path is not
  lost. Verify with
  `python3 -m pytest dev/tests/test_launchpad.py -q -k cache`.

## 3. Record and use the pot's upload time

- [x] 3.1 Extend the import-queue parser in `dev/check_launchpad.py` to expose
  each entry's source name and upload timestamp, and add the pot's upload time
  to `ImportQueueState`. Verify a fixture test that reads a queue page and
  returns the recorded moment.
- [x] 3.2 Make `--record-pot` read the import queue best-effort and record the
  latest pot upload time not later than the stamp time as
  `uploaded_pot.uploaded_at`; an unreadable queue, an absent entry or a missing
  timestamp must still record the fingerprint and stamp time. Verify tests for
  the recorded value and each fallback.
- [x] 3.3 Make `_upload_lower_bound` prefer `uploaded_at`, then `recorded_at`,
  then `captured`, and add a regression test where the stamp time falls after
  the import while the upload time precedes it. Verify the fallout test
  reports the moved languages as expected fallout.
- [x] 3.4 Update `release_procedure.md` and `po/README.md` to say that
  `--record-pot` reads the public import queue for the upload time, falls back
  to the stamp time when it cannot, and keeps the optional field in
  `po/launchpad-state.json`. Verify the documented commands match the CLI help.

## 4. Integration checks

- [x] 4.1 Run `python3 -m pytest -q`, `ruff check .`,
  `ruff format --check .`, `ty check .` and
  `python3 dev/check_test_coverage.py`; verify all pass with the 99% coverage
  gate and no unexecuted statements.
- [x] 4.2 Run `openspec validate --changes --strict --no-interactive` and
  `openspec validate --archived --no-interactive`; verify both report no
  problems.

## Workflow follow-up

- Tick the last task only in the commit that also archives this change with
  `openspec archive`.
