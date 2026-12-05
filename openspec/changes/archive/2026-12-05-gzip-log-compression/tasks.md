# Tasks

## 1. Exit hook and tests

- [x] 1.1 Replace the `lzma` import in `src/scantpaper/app.py` with `gzip`
  and extract a module-level
  `_compress_log(log_path: pathlib.Path) -> None` helper. The helper SHALL
  call `logging.shutdown()` first, write `<log_path>.gz`, remove the plain
  log only after a successful compression, delete a partial archive on
  failure, and write the failure to `sys.stderr`. Register it with
  `atexit.register(_compress_log, pathlib.Path(args.log))` instead of the
  current closure. Verify with `ruff check src/scantpaper/app.py` and
  `PYTHONPATH=src python3 -c "from scantpaper.app import
  _compress_log"`.
- [x] 1.2 Add unit tests for `_compress_log` in
  `src/scantpaper/tests/test_app.py` using `tmp_path` and real gzip I/O:
  a successful run leaves only `log.gz` whose decompressed text matches the
  original, and `logging.shutdown` is recorded before the log is opened; an
  archive write failure keeps the plain log, removes the partial archive and
  reports on stderr; an unlink failure after compression leaves both files
  and reports on stderr. Patch `scantpaper.app.logging.shutdown` so the test
  does not close pytest's handlers. Verify with
  `pytest src/scantpaper/tests/test_app.py -k "compress_log"`.
- [x] 1.3 Update the `mock_deps` fixture and
  `test_parse_arguments_log_file` in `src/scantpaper/tests/test_app.py`:
  remove the `lzma` mock, and assert that `_parse_arguments` registers
  `_compress_log` with the resolved log path instead of calling the old
  closure. Keep the `logging.basicConfig` filename and debug-level
  assertions. Verify with
  `pytest src/scantpaper/tests/test_app.py -k "parse_arguments_log"`.

## 2. Documentation and changelog

- [x] 2.1 Update `README.md` so the `--log` command-line option and the
  Reporting Bugs section say the log is compressed to `<log-file>.gz` and
  `log.gz` respectively. Verify with `rg -n "log.*\\.xz|\\.xz.*log"
  README.md` returning nothing and both sections naming `.gz`.
- [x] 2.2 Add an entry under `## 4.1.0 (unreleased)` in `changelog.md`
  describing the gzip artifact and the exit-hook fix: the log is closed
  before compression so the archive is complete and removable. Verify the
  entry is wrapped at 80 columns and names `log.gz`.

## 3. Integration verification

- [x] 3.1 Run the complete test suite with `pytest` and confirm it passes
  with no new uncovered or partially covered lines.
- [x] 3.2 Run `python3 dev/check_test_coverage.py` after the complete run and
  confirm the unexecuted and partial branches are at or below the recorded
  baseline.
- [x] 3.3 Run `ruff format --check .`, `ruff check .` and `ty check .` and
  confirm all are clean.
- [x] 3.4 Run `openspec validate --changes --strict --no-interactive` and
  confirm the change validates; also run
  `python3 dev/check_change_archive.py` and
  `python3 dev/check_generated_instructions.py` and confirm both pass.

## Workflow follow-up

- Archive the change in the commit that ticks its last task, per AGENTS.md.
- After archiving, run `openspec validate --archived --no-interactive`.
