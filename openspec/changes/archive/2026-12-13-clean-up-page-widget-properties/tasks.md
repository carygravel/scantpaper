# Tasks

## 1. Retire the `PageRange` property

- [x] 1.1 In `src/scantpaper/pagerange.py`, remove the
      `GObject.Property(type=str, ...)` declaration for `active` and make
      it a plain class attribute defaulting to `"selected"`. Replace the
      stale `TypeModule.register_enum` TODO with a short note that a
      GType enum needs PyGObject 3.52 and would add nothing to an internal
      widget. Verify with
      `pytest src/scantpaper/tests/test_6_pagerange.py` and
      `grep -n "GObject.Property\|TypeModule" src/scantpaper/pagerange.py`
      (expect no output for the removed property and TODO; `GObject` must
      stay imported for `SignalFlags`).
- [x] 1.2 Confirm the property has no external observer before finishing:
      `grep -rn "notify::active\|get_property(\"active\")" src/scantpaper`
      reports nothing for `PageRange`, and the `changed` signal handlers
      in `src/scantpaper/dialog/__init__.py` still connect and update
      `Dialog.page_range` as before. Verify with
      `pytest src/scantpaper/tests/test_6_pagerange.py` and
      `pytest src/scantpaper/tests/test_pagecontrols.py`.

## 2. Add the scan-side enums and convert `PageControls`

- [x] 2.1 In `src/scantpaper/const.py`, add `Sided` (`SINGLE = "single"`,
      `DOUBLE = "double"`) and `SideToScan` (`FACING = "facing"`,
      `REVERSE = "reverse"`) as `str`-mixin `Enum` subclasses with
      docstrings. Verify with
      `python3 -c "from scantpaper.const import Sided, SideToScan"`,
      `pytest src/scantpaper/tests/test_pagecontrols.py -k side`,
      `ruff check src/scantpaper/const.py` and
      `ty check src/scantpaper/const.py`.
- [x] 2.2 In `src/scantpaper/dialog/pagecontrols.py`, replace the
      `sided` and `side_to_scan` `GObject.Property` declarations with
      plain Python properties that store `Sided` and `SideToScan` and
      coerce their setters. Preserve the
      `Invalid value for side-to-scan: {value}` message by wrapping
      `SideToScan(value)` and re-raising; delete the two TODO comments.
      Verify with
      `pytest src/scantpaper/tests/test_pagecontrols.py -k side`.
- [x] 2.3 Extend `src/scantpaper/tests/test_pagecontrols.py` with a
      `sided` invalid-value test and with assignments of enum members as
      well as raw strings to both setters, so the coercion path is fully
      covered. In `test_side_to_scan_invalid_value`, replace
      `vars(PageControls.side_to_scan)["fset"]` with
      `PageControls.side_to_scan.fset` (a plain `property` has no
      `__dict__`) and keep the pinned error message. Verify with
      `pytest src/scantpaper/tests/test_pagecontrols.py` and
      `python3 dev/check_test_coverage.py` (no unexecuted statements in
      the new code).
- [x] 2.4 Update the internal comparisons in `pagecontrols.py` to use
      `Sided.DOUBLE`, `Sided.SINGLE`, `SideToScan.FACING` and
      `SideToScan.REVERSE`, leaving the signal argument type as `(str,)`.
      Locate every remaining `sided` reference with
      `grep -n sided src/scantpaper/dialog/pagecontrols.py` and confirm
      comparisons use members; the raw words may remain only in button
      labels, the error message and docstrings. Run
      `pytest src/scantpaper/tests/test_dialog_scan.py -k sided`.

## 3. Update cross-module comparisons

- [x] 3.1 In `src/scantpaper/dialog/scan.py`,
      `src/scantpaper/dialog/sane.py` and
      `src/scantpaper/session_mixins.py`, replace the scan-sidedness
      string comparisons with `Sided`/`SideToScan` members. Do not touch
      the unrelated `"facing"`/`"reverse"` values in
      `postprocess_controls.py` or the `"single"`/`"double"` layout values
      in `unpaper.py`. Verify with
      `pytest src/scantpaper/tests/test_pagecontrols.py` and
      `pytest src/scantpaper/tests -k scan`.
- [x] 3.2 Confirm the signal payload is still a plain `str` on the
      supported floor: the `changed-side-to-scan` handler tests in
      `test_0610_dialog_scan_sane.py` compare the received value with
      `"reverse"`, and `_insert_target()` still returns strings. Verify
      with
      `pytest src/scantpaper/tests -k "changed_side or insert_target"`.

## 4. Integration checks

- [x] 4.1 Run the complete suite with `pytest` and confirm it passes; if
      the run skips tests because the environment lacks the optional
      toolkit or third-party tools, note which and do not treat them as
      failures.
- [x] 4.2 Run `ruff check .`, `ruff format --check .` and `ty check .`;
      confirm all three are clean without new suppressions.
- [x] 4.3 Run `python3 dev/check_test_coverage.py`; confirm there are no
      unexecuted statements in shipped or test code. If it reports a
      `[RATCHET]` advisory for partial branches, include the suggested
      baseline change in the test-results summary rather than editing the
      baseline silently.
- [x] 4.4 Run `openspec validate --changes --strict --no-interactive` and
      confirm the change validates while its tasks are still unticked.
- [x] 4.5 Confirm no stale enum TODO remains:
      `grep -rn "TypeModule\|now we can use an enum" src/scantpaper`
      returns nothing.

## Workflow follow-up

- Archive the change in the commit that ticks its last task, per
  `AGENTS.md`.
