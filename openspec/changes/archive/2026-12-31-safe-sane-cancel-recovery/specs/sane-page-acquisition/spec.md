## MODIFIED Requirements

### Requirement: User cancel terminates the session
When the user cancels a scan, the device session SHALL be terminated promptly:
a page transfer already in progress SHALL be interrupted rather than allowed
to run to completion, a cancel arriving during page setup SHALL stop before
the next page transfer begins, and scan requests that have not yet started
SHALL be dropped. A page whose transfer completed before the cancel SHALL
still be imported, and no further page of the cancelled batch SHALL be
acquired or queued after the cancel.

#### Scenario: Cancel during a page transfer
- **WHEN** the user presses cancel while a page is being transferred
- **THEN** the device session SHALL be terminated promptly and the transfer
  SHALL be interrupted
- **AND** the partial page SHALL NOT be added to the document

#### Scenario: Cancel drops queued pages
- **WHEN** the user presses cancel while scan requests for further pages are
  queued and not yet started
- **THEN** the queued requests SHALL be dropped
- **AND** the requester of each dropped request SHALL be notified that the
  request was cancelled

#### Scenario: Deliberate cancel is not an error
- **WHEN** the user presses cancel and the interrupted transfer reports a
  cancelled status
- **THEN** the application SHALL NOT present the interruption to the user as
  an error
- **AND** pages acquired before the cancel SHALL remain in the document

#### Scenario: Device reusable after cancel
- **WHEN** a scan is cancelled while it is running
- **AND** the user subsequently starts a new scan batch
- **THEN** the new batch SHALL acquire pages successfully

#### Scenario: Cancel between pages does not queue the next page
- **WHEN** the user cancels after a page transfer has completed but before
  the next page starts
- **THEN** the completed page SHALL remain in the document
- **AND** no further page from that batch SHALL be acquired or queued
- **AND** the batch SHALL end as cancelled, not as a completed scan

#### Scenario: Cancel during page setup skips the transfer
- **WHEN** the user cancels after the next page has begun setup on the device
  but before its transfer has started
- **THEN** no image from that page SHALL be acquired or imported
- **AND** the batch SHALL end as cancelled without reading the page

### Requirement: Cancel recovers a device that does not interrupt promptly
If a backend does not stop an in-flight transfer within a bounded time after
the user cancels, the application SHALL report the failure, keep the pages
already acquired, and remain responsive. It MUST NOT close or reopen the
device while the in-flight operation may still be using it. A subsequent scan
SHALL start only once the previous worker has safely released the device.

#### Scenario: Backend ignores cross-thread cancel
- **WHEN** the user cancels and the backend does not stop the in-flight
  transfer within the bounded time
- **THEN** the application SHALL report the failure instead of leaving the
  batch indefinitely running
- **AND** the application SHALL remain responsive and SHALL NOT crash
- **AND** the pages acquired before the cancel SHALL remain in the document

#### Scenario: Stalled device is not torn down concurrently
- **WHEN** the recovery timeout elapses while the backend is still inside the
  transfer
- **THEN** the application SHALL NOT close the device handle or open a new
  device session until the in-flight operation has returned

#### Scenario: Late return of a stuck transfer
- **WHEN** the stalled backend eventually returns after the recovery timeout
- **THEN** the abandoned page SHALL NOT be imported
- **AND** the previous worker SHALL close its session on its own thread and
  retire

#### Scenario: Subsequent scan after the worker retires
- **WHEN** the stalled worker has safely released the device after a timed-out
  cancel and the user starts a new scan
- **THEN** the new batch SHALL acquire pages successfully

#### Scenario: Permanently stuck backend leaves the document usable
- **WHEN** the backend never returns after a timed-out cancel
- **THEN** the application SHALL remain usable for the pages already scanned
- **AND** it SHALL report that the scanner did not respond rather than opening
  another session on the busy device
