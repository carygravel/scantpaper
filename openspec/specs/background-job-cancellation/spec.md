# background-job-cancellation

## Purpose

Lets users cancel running or queued background work — importing files, saving exports, and document post-processing — so the application stops promptly, leaves the document in a consistent state, and remains usable for further operations.

## Requirements

### Requirement: Cancel stops running and queued jobs

When the user activates Cancel on a progress bar that is reporting background
work, the application SHALL cancel that work: jobs that are queued but have
not started SHALL be dropped, and the currently running job SHALL be stopped
as soon as practical. The progress bar SHALL be hidden. This includes
follow-up work that a completed job would otherwise register after the
cancel, such as the next page of a scan batch.

#### Scenario: Cancel during a bulk import

- **WHEN** the user imports multiple files and activates Cancel before the
  import completes
- **THEN** no further files are imported
- **AND** the progress bar is hidden
- **AND** the pages imported before the cancel remain in the document

#### Scenario: Cancel during a save

- **WHEN** the user activates Cancel while a PDF, DjVu, TIFF, image, text, or
  hOCR save is running
- **THEN** the save is stopped
- **AND** no partially-written output is presented as a completed export
- **AND** the progress bar is hidden

#### Scenario: Cancel between scan pages

- **WHEN** the user cancels a scan batch after one page has completed but
  before the next page starts
- **THEN** no further page from that batch is acquired or imported
- **AND** the progress bar is hidden
- **AND** the completed page remains in the document

### Requirement: Spawned subprocesses are terminated on cancel

When a job is cancelled, any subprocess spawned for that job — image
extraction, conversion, merging, embedding, or hook commands — SHALL be
terminated rather than being allowed to run to completion in the background.

#### Scenario: Cancel while a conversion subprocess runs

- **WHEN** the user cancels a long-running save while its conversion
  subprocess is still executing
- **THEN** the subprocess is terminated
- **AND** the job finishes without committing its output

#### Scenario: Cancel while a DjVu layer is embedded

- **WHEN** the user cancels a DjVu save while a text layer, an annotation
  layer or the document metadata is being embedded
- **THEN** the embedding subprocess is terminated
- **AND** the save reports cancelled rather than an error
- **AND** the output is not presented as a completed export

### Requirement: Application remains usable after cancel
After a job is cancelled, the affected background thread SHALL accept and
process new work once any underlying work has stopped or been safely released,
and the document SHALL reflect only the pages that actually exist before the
cancel was requested. For an unresponsive scanner backend, the application
SHALL remain responsive and usable for the existing document without opening
another device session until the stalled worker releases it.

#### Scenario: Save after cancel
- **WHEN** the user cancels a PDF save and then saves a single page as an image
- **THEN** the image save completes successfully and produces a valid file

#### Scenario: Page count unchanged by cancelled work
- **WHEN** the user cancels an import mid-way
- **THEN** the document contains exactly the pages imported before the cancel
  and no partial pages from the cancelled job

#### Scenario: Scan after cancelling a flatbed batch
- **WHEN** the user cancels a flatbed scan batch cleanly and then starts a new
  scan
- **THEN** the new batch acquires pages successfully
- **AND** the document contains only the pages acquired before the cancel

#### Scenario: Document usable while a scanner backend is stuck
- **WHEN** the user cancels a scan and the scanner backend does not return
  within the recovery timeout
- **THEN** the application remains responsive and the pages already acquired
  remain in the document
- **AND** the application reports the failure without crashing

#### Scenario: Scan starts after a stalled worker releases the device
- **WHEN** a scanner backend returns after a timed-out cancel and its worker
  has safely released the device
- **THEN** starting a new scan acquires pages successfully

### Requirement: Cancelled job requests notify their requester

When a background job request is dropped or interrupted by a cancel, the
requester SHALL be notified that the request was cancelled rather than
receiving no response, and a cancelled request SHALL NOT also complete as
finished or error.

#### Scenario: Queued job reports cancelled

- **WHEN** a job request is queued but has not yet started
- **AND** the user cancels the work that owns the request
- **THEN** the request's cancelled callback SHALL be invoked
- **AND** the request's finished callback SHALL NOT be invoked

#### Scenario: Interrupted job reports cancelled

- **WHEN** a running job's underlying work is interrupted by a cancel
- **THEN** the request's cancelled callback SHALL be invoked
- **AND** the request's finished callback SHALL NOT be invoked
- **AND** the request's error callback SHALL NOT be invoked
- **AND** the partial output of the interrupted job SHALL NOT be presented as
  completed

### Requirement: Cancelled requests are cleaned from the registry
After a request is cancelled, the background thread SHALL remove the request
from its callback registry so the cancelled request leaves no lingering
state behind for later processing.

#### Scenario: No stray callbacks after cancel
- **WHEN** a request is cancelled
- **THEN** the request SHALL NOT produce further queued, started, running,
  finished, error, or data callbacks
- **AND** the request shall no longer appear in the thread's registry of
  active requests

### Requirement: Cancel stops a PDF save in any phase

A running PDF save SHALL be stopped at whichever phase the cancel lands,
including after its pages have been assembled while the text layer is being
embedded or the PDF finalized, and the save SHALL NOT report a completed
export afterwards.

#### Scenario: Cancel lands after page assembly

- **WHEN** the user activates Cancel while a PDF save has finished assembling
  its pages and is embedding the text layer
- **THEN** the save SHALL be stopped
- **AND** the save SHALL NOT report the export as completed
- **AND** the progress bar SHALL be hidden
