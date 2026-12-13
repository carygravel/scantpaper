# Proposal

## Why

The last step of the release procedure is a bare list of three mailing-list
addresses. The announcement itself is assembled by hand from `changelog.md`,
pasted into Thunderbird, and reflowed because the changelog's hard wraps do
not match Thunderbird's wrap width. That is easy to get wrong: a stale
section, a missing list, or a body that no longer matches the changelog.

The body is mechanically reproducible from the changelog's bullets: the
archived announcements wrapped them for plain-text mail, and the tool can
wrap them at 72 columns with a two-space hanging indent.

## What Changes

- Add `dev/announce.py`, which:
  - reads the newest dated `## X.Y.Z (date)` section from `changelog.md`;
  - takes the next heading as the previous release;
  - unwraps each bullet and rewraps it at 72 columns with a two-space
    hanging indent, leaving long URLs unbroken;
  - builds the established subject and the "Available on Github" / PPA
    footer;
  - hands the recipients, subject and body to `xdg-email`, which opens
    Thunderbird's plain-text composer.
- Add `--version` to select an older release, `--dry-run` to print the
  message without opening the composer, and `--width` to override the wrap
  column.
- Launch the composer asynchronously so the tool does not block when
  Thunderbird is not already running, and print the body if `xdg-email` is
  unavailable or fails.
- Guard against a changelog backslash, which xdg-email's shell path can
  mangle, rather than silently corrupting the draft.
- Replace the address-only step in `release_procedure.md` with the helper
  invocation and a short review instruction.
- Add tests under `dev/tests/`.

No application runtime code, data model or Python dependency changes. The
helper uses the desktop's existing `xdg-email` command.

## Capabilities

### New Capabilities

- `release-announcement`: composing the release announcement from the newest
  changelog section, wrapping it in the established format, and opening it in
  the desktop mail composer for review.

### Modified Capabilities

None. The existing `release-tooling` capability remains scoped to the three
release-version files, which this change does not touch.

## Impact

- `dev/announce.py` (new)
- `dev/tests/test_announce.py` (new)
- `release_procedure.md` (announcement step)
- External command: `xdg-email` from `xdg-utils`, already present on the
  maintainer's desktop. It is not a Python package dependency.
