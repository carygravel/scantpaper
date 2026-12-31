# Proposal

## Why

Cancelling a flatbed scan batch with the progress bar's Cancel button can
crash the whole application with a native segmentation fault on scanners whose
backend does not return promptly from an in-flight transfer (reported in
issue #150 with a Canon PIXMA MG3600). The pages already scanned are already
imported, so the crash is not a scanning failure: it is caused by the cancel
recovery path operating on the SANE device handle from several threads at
once.

## What Changes

- Make the SANE worker the sole owner of its device handle. A cancel or
  recovery timeout SHALL NOT close the handle from another thread, and the
  application SHALL NOT open a new worker/device session while the previous
  worker may still be inside a SANE call.
- Make a cancel that lands during the setup phase of a page (between starting
  the device and beginning the transfer) stop before reading the page, rather
  than running the whole next flatbed page.
- When a backend ignores a cancel and an in-flight transfer stays stuck beyond
  the recovery timeout, report the failure and keep the application usable
  with the pages already scanned, without tearing down the live handle.
- Retire and clean up the stuck worker only once its in-flight call returns;
  its session is then closed on that worker thread and a later scan can start
  normally.
- Remove the background helper-thread close and the unsafe worker-replacement
  path introduced with the flatbed batch cancel fix.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `sane-page-acquisition`: cancel during a page transfer and recovery from an
  unresponsive backend must not close or replace a handle that is still in
  use, must honour cancels during page setup, and must report a stuck backend
  without crashing or corrupting the device session.
- `background-job-cancellation`: cancelling a scan batch must keep the
  application usable even when the SANE backend does not return promptly; a
  new scan starts once the previous worker has safely released the device.

## Impact

- `src/scantpaper/frontend/image_sane.py`: worker lifecycle, cancel/recovery
  state, handle ownership, abandoned-worker cleanup.
- `src/scantpaper/dialog/sane.py`: cancel watchdog, recovery handling, scan
  availability while a worker is being retired.
- Tests for SANE cancel/recovery and scan dialog watchdog behaviour.
- User-visible behaviour: Cancel no longer segfaults; a permanently stuck
  backend leaves the existing document usable and reports that the scanner
  did not respond instead of reopening the device unsafely.
