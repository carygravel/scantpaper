## MODIFIED Requirements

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
