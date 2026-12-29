# Spec Delta

## MODIFIED Requirements

### Requirement: The scheduled report is advisory

A scheduled or manually dispatched workflow SHALL run the recorded targets,
upload a machine-readable report and an HTML report, and record a run
summary. It SHALL file or update at most one issue for findings. It SHALL
NOT gate pull requests. A run that completes with survivors SHALL exit
successfully; a run that cannot complete SHALL exit non-zero.

#### Scenario: Survivors do not fail the job

- **WHEN** a run completes and reports survivors
- **THEN** the job exits successfully
- **AND** the summary and issue name the survivor count

#### Scenario: A run failure fails the job

- **WHEN** the tool cannot start, the baseline suite fails, or a report
  cannot be read
- **THEN** the job exits non-zero
- **AND** no issue is filed that reads like a completed result

#### Scenario: Findings are reported in one issue

- **WHEN** a run produces findings and an open mutation-testing issue exists
- **THEN** the existing issue is updated instead of a second issue being
  opened

#### Scenario: The runner's exit status survives the log pipeline

- **WHEN** the mutation runner exits non-zero while its output is piped into a
  log file
- **THEN** the mutation check step exits non-zero with the runner's status
- **AND** the job fails at the mutation check step
- **AND** the step that creates or updates the findings issue is skipped
- **AND** the run log is still uploaded as an artifact

#### Scenario: A failed run leaves the issue untouched

- **WHEN** the mutation check step has failed
- **THEN** no mutation-testing issue is created, edited, closed or commented on
- **AND** the job summary records that the run did not produce a summary

## ADDED Requirements

### Requirement: A failed run names its cause

The runner SHALL name the cause of a run that produces no usable report,
using the mutation tool's own diagnostic when one is available. It SHALL NOT
leave the failure to be discovered by a later consumer of the report.

#### Scenario: The tool skips a red baseline

- **WHEN** the mutation tool reports that it skipped mutation testing because
  the baseline suite was not green
- **THEN** the runner exits non-zero and names the skipped baseline as the cause
- **AND** it writes no summary that could be read as a completed result

#### Scenario: No tool diagnostic is available

- **WHEN** the tool run exits successfully but its report cannot be read
- **THEN** the runner exits non-zero and names the unreadable report as the
  cause
