# flatbed-scan-delay Specification

## Purpose

Lets users pace automatic flatbed batch scanning so they have time to replace
the page between scans without restarting the batch.

## Requirements

### Requirement: Flatbed scan delay preference

Preferences SHALL provide a **Delay between flatbed scans** control for an
integer number of seconds from 0 to 60 inclusive, in steps of one second. A
value of 0 SHALL mean no delay. The control SHALL default to 0 and SHALL be
stored in the user configuration.

#### Scenario: Default delay is off

- **WHEN** the user opens Preferences with no previously saved delay value
- **THEN** the delay control shows 0 seconds
- **AND** flatbed batches scan with no added pause

#### Scenario: User selects a delay

- **WHEN** the user sets the delay to 5 seconds and applies Preferences
- **THEN** the value is saved in the configuration
- **AND** it is still 5 seconds after the application is restarted

#### Scenario: Delay range is bounded

- **WHEN** the user enters a value below 0 or above 60
- **THEN** the control shows a value within the range 0 to 60

### Requirement: Delay control follows flatbed batch support

The delay control SHALL be insensitive while **Allow batch scanning from
flatbed** is disabled and SHALL become sensitive when that preference is
enabled. Applying Preferences SHALL update an already-open scan dialog without
restarting the application.

#### Scenario: Flatbed batching disabled

- **WHEN** **Allow batch scanning from flatbed** is disabled in Preferences
- **THEN** the delay control is insensitive
- **AND** its saved value is retained

#### Scenario: Flatbed batching enabled

- **WHEN** the user enables **Allow batch scanning from flatbed** in Preferences
- **THEN** the delay control becomes sensitive

#### Scenario: Applying a new delay updates an open scan dialog

- **WHEN** the scan dialog is already open and the user applies a different
  delay in Preferences
- **THEN** the open scan dialog uses the new delay for its next scan batch

### Requirement: Delay between automatic flatbed pages

When the configured delay is greater than 0 and an automatic flatbed batch has
more than one page, the application SHALL wait that many seconds after the
previous page transfer completes before starting the next scan. The first page
SHALL start immediately. The delay SHALL apply to both an unbounded `All`
batch and a finite page count greater than one.

#### Scenario: Unbounded flatbed batch waits between pages

- **WHEN** the delay is 5 seconds and the user starts an `All` batch from a
  flatbed and the first page completes
- **THEN** the second scan starts about 5 seconds after the first page
  completes

#### Scenario: Finite flatbed batch waits between pages

- **WHEN** the delay is 5 seconds and the user starts a 3-page batch from a
  flatbed
- **THEN** the first page starts immediately
- **AND** the second and third scans each start about 5 seconds after the
  preceding page completes

#### Scenario: Zero delay keeps immediate scanning

- **WHEN** the delay is 0 and a multi-page flatbed batch runs
- **THEN** the next scan starts as soon as the previous page completes, as
  before

### Requirement: Delay is limited to automatic flatbed continuations

The delay SHALL NOT apply to the first page, to a batch whose page count is
one, to document-feeder scanning, or after the last page of a batch. The delay
SHALL NOT change whether the device session is terminated between flatbed
pages; **Force new scan job between pages** SHALL continue to control that
behaviour.

#### Scenario: Document-feeder scan is not delayed

- **WHEN** the delay is 5 seconds and the user scans multiple pages from a
  document feeder
- **THEN** the next page starts without an added delay

#### Scenario: Single-page flatbed scan is not delayed

- **WHEN** the delay is 5 seconds and the user scans one page from a flatbed
- **THEN** the scan starts immediately
- **AND** no waiting period follows it

#### Scenario: Final page does not wait

- **WHEN** the delay is 5 seconds and the last page of a 2-page flatbed batch
  completes
- **THEN** the batch finishes without waiting 5 seconds

#### Scenario: Session handling follows the existing preference

- **WHEN** the delay is 5 seconds and **Force new scan job between pages** is
  enabled
- **THEN** the device session is still terminated between flatbed pages as
  before
- **AND** the next scan starts after the delay

### Requirement: Delay is captured at batch start

Changing the delay preference while a batch is running SHALL NOT alter that
batch. A batch SHALL use the delay configured when it starts, and a later batch
SHALL use the new value.

#### Scenario: Preference change mid-batch

- **WHEN** a flatbed batch starts with a 5-second delay and the user changes
  the preference to 2 seconds before the next page
- **THEN** the current batch continues to use the 5-second delay
- **AND** the next batch started afterwards uses the 2-second delay

### Requirement: Waiting state is visible before the next scan

While the delay is running between pages, the scan progress area SHALL indicate
that scanning is waiting before the next page. When the next scan starts, the
normal scanning progress SHALL replace the waiting indication.

#### Scenario: Waiting message replaces scan progress

- **WHEN** a page completes and the delay before the next page begins
- **THEN** the scan progress area shows that it is waiting before the next
  scan

#### Scenario: Next scan restores scanning progress

- **WHEN** the delay ends and the next page starts
- **THEN** the progress area shows the normal scanning progress for that page

### Requirement: Cancel interrupts the delay promptly

Pressing Cancel during the delay SHALL end the batch promptly without waiting
for the delay to elapse, SHALL NOT start another scan, SHALL keep the pages
already acquired, and SHALL NOT report the cancellation as an error. The
scanner SHALL remain usable for a later batch.

#### Scenario: Cancel during the delay stops the batch

- **WHEN** a flatbed batch with a 30-second delay has acquired one page and the
  user presses Cancel during the delay
- **THEN** the batch ends promptly without waiting 30 seconds
- **AND** no second page is acquired
- **AND** the first page remains in the document
- **AND** no error dialog is shown

#### Scenario: Scanning works after cancel during the delay

- **WHEN** the user cancels during the delay and then starts a new scan batch
- **THEN** the new batch acquires pages normally
