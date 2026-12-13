# Proposal

## Why

The scan dialog treats every SANE option as a scalar. When a descriptor
declares a vector — for example a 256-entry gamma table with
`size = 1024` — the dialog builds an ordinary spin button or entry.
python-sane exposes only the first element and writes only one word into
a buffer sized for the whole vector, so editing that control sends
uninitialised memory to the scanner. The same misreading of `size`
(`opt.size < 2`) also suppresses widget refreshes after a device reload,
leaving stale ranges, choices and values. Upstream python-sane issue #69
has tracked the missing array support since 2021, so the dialog must stop
pretending these options are scalar while that dependency stays limited.

## What Changes

- Add one vector predicate to `Option`, derived from the SANE descriptor:
  an integer or fixed-point option whose `size` is more than one
  `SANE_WORD_SIZE`. A string's `size` is its maximum length, and a
  boolean's is one word, so neither is ever a vector.
- Build a disabled row for a vector option instead of an editable
  control: the option's title, a counted value label (for example
  "256 values") and the driver description as a tooltip.
- Refuse to send a value for a vector option, whether the request comes
  from a widget, a saved default or an imported profile, and log the
  refusal.
- Refresh scalar option widgets after a device reload using the same
  predicate: update the value, the spin-button range, the list entries
  and the sensitivity. Remove the `MULTI_VALUE_OPTION_SIZE` heuristic and
  the dead `isinstance(value, list)` branch.
- Correct the scan-dialog test fixture to SANE byte semantics and replace
  the fake-list vector test with checks against the real `test:0`
  descriptors, plus a reload-refresh test.
- Document the read-only vector rows in `README.md` and add the new
  translated strings through the usual catalog workflow.
- No change to profile storage, the config file format, or the scan
  pipeline.

## Capabilities

### New Capabilities

- `scan-option-widgets`: how the scan dialog turns SANE option
  descriptors into controls, including read-only presentation of vector
  options and the refresh of scalar controls after a device reload.

### Modified Capabilities

None. The profile editor already renders a stored list as comma-separated
values; no stored profile format or profile-editor requirement changes.

## Impact

- `src/scantpaper/scanner/options.py`: vector predicate and value count
  on `Option`.
- `src/scantpaper/dialog/sane.py`: replace the list-value branch with the
  disabled vector row; do not create editable controls for vectors.
- `src/scantpaper/dialog/scan.py`: use the predicate when refreshing
  options, drop `MULTI_VALUE_OPTION_SIZE`, and guard value application.
- Tests: `test_06098_dialog_scan.py` (fixture sizes),
  `test_0610_dialog_scan_sane.py` (fake-list test), and new coverage
  against the real test backend and the reload path.
- `README.md`: describe the read-only vector rows.
- Translations: one counted msgid for the value label, added as fuzzy.
- Dependency: python-sane stays as it is; issue #69 remains the blocker
  for ever making these options editable.
