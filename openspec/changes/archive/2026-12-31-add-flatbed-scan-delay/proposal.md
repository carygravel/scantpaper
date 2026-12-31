# Proposal

## Why

Flatbed batch scanning starts the next acquisition immediately after the
previous page completes, so users scanning loose pages, such as passport
pages, cannot remove one page and position the next before the scanner starts
again. A configurable pause between pages lets them keep using an automatic
flatbed batch without racing the scanner.

## What Changes

- Add a **Delay between flatbed scans** integer-seconds preference, defaulting
  to `0` (off), next to **Allow batch scanning from flatbed** in Preferences.
- Disable the delay control while flatbed batch scanning is disabled.
- Wait the configured number of seconds between consecutive pages of an
  automatic multi-page flatbed batch, without delaying the first page or
  document-feeder scans.
- Show that scanning is waiting before the next page, and make **Cancel** end
  the wait promptly without acquiring another page.
- Persist the preference in the user configuration and document it in
  `README.md`.

## Capabilities

### New Capabilities

- `flatbed-scan-delay`: The user-configurable pause between automatic pages
  of a flatbed scan batch, including its preference, scanning behaviour,
  progress indication, cancellation and persistence.

### Modified Capabilities

None.

## Impact

- Preferences dialog and its settings propagation to an open scan dialog.
- Configuration defaults and type normalisation for the new integer setting.
- Scan dialog progress reporting and `SaneThread` batch scheduling and
  cancellation.
- `README.md` scan and Preferences documentation.
