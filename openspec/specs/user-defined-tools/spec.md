# user-defined-tools

## Purpose

Lets users apply an external command (a "user-defined tool") to the pages of a
document, either one page at a time or to all selected pages in a single
invocation so long-lived GUI tools can open every image at once.

## Requirements

### Requirement: Apply a user-defined tool to pages
The system SHALL run a user-defined command on selected pages. By default the
command runs once per page, with `%i` substituted by the path of a temporary
input file holding the page image, `%o` substituted by the path of a temporary
output file the tool must write, and `%r` substituted by the resolution of the
page being processed. When the command contains no `%o`, the tool may edit its
input in place and the modified file SHALL become the new page contents.

#### Scenario: Tool with %i and %o output
- **WHEN** the user applies a tool command containing both `%i` and `%o` to a
  page
- **THEN** the page image is written to a temporary `%i` file, the tool is run
  to write the `%o` file
- **AND** the page is replaced by the contents of the `%o` file on completion

#### Scenario: Tool using the page resolution
- **WHEN** the user applies a per-page tool command containing `%r`
- **THEN** `%r` is replaced by the resolution of the page being processed

#### Scenario: Tool without %o edits in place
- **WHEN** the user applies a tool command containing `%i` but no `%o`
- **THEN** the page is copied to a temporary working file that is passed as
  `%i`
- **AND** if the tool modified that working file, the page is replaced by its
  contents

#### Scenario: Page properties survive the tool run
- **WHEN** a page is replaced after a user-defined tool run
- **THEN** the page's resolution, OCR text layer, and page position are
  preserved
- **AND** the document is marked as no longer saved

### Requirement: Batch mode passes all selected pages to one invocation
The system SHALL support a batch mode that passes all selected pages to a
single tool invocation. In batch mode `%i` SHALL be substituted by the
path of each page's temporary working file, space-separated, so a tool such as
`gimp %i` opens every selected image at once. A command with a variable that
cannot resolve to one value for the whole batch SHALL be rejected: `%o` because
one output file cannot collect many input pages, and `%r` because the selected
pages may have different resolutions.

#### Scenario: All selected images open together
- **WHEN** the user enables batch mode and applies a tool with `%i` to 5
  selected pages
- **THEN** a single invocation of the tool is started with all 5 working file
  paths substituted for `%i`
- **AND** the application waits only for that single invocation to finish

#### Scenario: Batch mode runs only one process per selection
- **WHEN** batch mode is enabled
- **THEN** the number of tool processes started equals the number of batches
  (one), not the number of selected pages

#### Scenario: Batch mode with %o is rejected
- **WHEN** the user enables batch mode for a tool command that contains `%o`
- **THEN** the application reports an error and does not start the tool

#### Scenario: Batch mode with %r is rejected
- **WHEN** the user enables batch mode for a tool command that contains `%r`
- **THEN** the application reports an error and does not start the tool

### Requirement: Batch copy-back replaces only modified pages
After a batch run completes, the system SHALL read back each page's working
file. A working file that was modified SHALL replace its corresponding page;
an unmodified working file SHALL leave its page untouched. Page order SHALL be
preserved.

#### Scenario: Modified and unmodified inputs in one batch
- **WHEN** a batch tool run finishes having modified pages 2 and 4 of 5 but
  left pages 1, 3, and 5 untouched
- **THEN** pages 2 and 4 are replaced by the modified working files
- **AND** pages 1, 3, and 5 are unchanged
- **AND** the pages remain in their original order

### Requirement: Batch replacement forms a single undo step
A batch that replaces more than one page SHALL be recorded as a single
undoable step, consistent with other multi-page operations. One undo SHALL
revert every page replaced by the batch, and one redo SHALL re-apply them all.

#### Scenario: Undo reverts the whole batch
- **WHEN** a batch run replaces several pages and the user triggers undo once
- **THEN** every page replaced by the batch is restored to its pre-batch state
- **AND** the batch consumes exactly one undo step, not one per replaced page

### Requirement: Batch errors are reported once per batch
If a batch tool invocation fails, the system SHALL report a single error naming
the batch rather than one error per page.

#### Scenario: Tool exits with failure
- **WHEN** the batch tool exits with a nonzero status
- **THEN** the application shows one error for the batch
- **AND** no page is replaced from the failed run

#### Scenario: Batch produces no modified files
- **WHEN** the batch tool exits successfully but has written no modified files
- **THEN** the application reports that no pages were modified
- **AND** all pages remain unchanged

### Requirement: Batch progress and cancellation
The batch SHALL be reported as a single job in the progress reporting UI and
SHALL be cancellable.

#### Scenario: Progress reflects one batch job
- **WHEN** a batch run is in progress
- **THEN** the progress reporting treats the whole batch as one queued,
  started, running, and finished job

#### Scenario: Cancelling a batch
- **WHEN** the user cancels an in-progress batch run
- **THEN** the tool process is terminated
- **AND** no page is replaced from the cancelled run

### Requirement: The displayed user-defined tool is the active selection

Each user-defined-tool selector, including the scan dialog, the
Tools → User-defined dialog, and selectors refreshed after Preferences
changes, SHALL make the tool it displays the active selection. When configured
tools exist, the stored selection SHALL be active if it matches a configured
tool; otherwise the first configured tool SHALL be displayed and active. When
no configured tools remain, no tool SHALL be active and the stored selection
SHALL be cleared.

#### Scenario: No stored selection yet

- **WHEN** user-defined tools are configured, the stored selection is absent
  or null, and a user-defined-tool selector is shown
- **THEN** the first configured tool is displayed and active
- **AND** confirming the dialog or starting a scan uses that first tool

#### Scenario: Stored selection matches a configured tool

- **WHEN** the stored selection matches one of the configured tools
- **THEN** that tool is displayed and active

#### Scenario: Stored selection is stale after tools change

- **WHEN** the stored selection no longer matches any configured tool and
  other tools remain
- **THEN** the first configured tool is displayed, active and stored when the
  user confirms or scans

#### Scenario: No configured tools remain

- **WHEN** the last user-defined tool is removed and the selectors are
  refreshed
- **THEN** the selector has no active tool
- **AND** the stored selection is cleared

### Requirement: Scan postprocessing runs the selected user-defined tool

When the scan user-defined-tool option is enabled with a usable command, the
system SHALL apply that command to each scanned page before later
postprocessing steps such as OCR.

#### Scenario: Enabled tool runs during scan

- **WHEN** the scan user-defined-tool option is enabled and a configured tool
  is displayed and active
- **THEN** scanning runs that command on the scanned page
- **AND** OCR runs after the tool finishes

### Requirement: Unusable user-defined tool commands are skipped on scan

When the scan user-defined-tool option is enabled but the command is missing,
null, empty or not a string, the system SHALL skip the user-defined-tool step
without error and continue with any remaining postprocessing. When the option
is disabled, no user-defined-tool command SHALL run.

#### Scenario: Enabled option with no usable command

- **WHEN** the scan user-defined-tool option is enabled and the command is
  absent, null, empty or not a string
- **THEN** no user-defined-tool command runs
- **AND** remaining scan postprocessing, including OCR, still runs

#### Scenario: Disabled option with a command selected

- **WHEN** the scan user-defined-tool option is disabled while a selector
  still holds a command
- **THEN** no user-defined-tool command runs
- **AND** remaining scan postprocessing still runs

### Requirement: User-defined tool step does not complete the scan

Finishing the user-defined-tool step SHALL NOT report the scan complete. The
system SHALL report completion only after every configured postprocessing
step, including OCR when enabled, has finished.

#### Scenario: Tool followed by OCR

- **WHEN** a scan has both a user-defined tool and OCR enabled and the tool
  finishes
- **THEN** the scan is not reported complete at that point
- **AND** scan completion is reported only after OCR finishes
- **AND** scan completion is reported once

#### Scenario: Tool is the final postprocessing step

- **WHEN** the user-defined tool is the last configured postprocessing step
- **THEN** the scan is reported complete once after the updated page has
  passed through the postprocessing chain
