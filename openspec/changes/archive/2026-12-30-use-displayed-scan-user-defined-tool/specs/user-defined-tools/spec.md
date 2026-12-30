# Spec Delta

## ADDED Requirements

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
