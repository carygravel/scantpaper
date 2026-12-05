# log-file Specification

## Purpose

Defines the lifecycle of the optional `--log` file: writing records during a
run, compressing the file on exit into an artifact that bug trackers accept,
and keeping the only copy when compression fails.

## Requirements

### Requirement: Compress the requested log to gzip on exit

When `--log=<path>` is given, the application SHALL write log records to
`<path>` and, on a normal exit, replace that file with a gzip archive at
`<path>.gz`. A successful compression SHALL leave the archive containing
every record written during the run and SHALL remove the plain `<path>` file.

#### Scenario: A normal exit leaves only the gzip archive

- **WHEN** the application exits normally after being started with
  `--log=log`
- **THEN** `log.gz` exists and decompresses to the log text
- **AND** the plain `log` file no longer exists

#### Scenario: The last record before exit is in the archive

- **WHEN** a log record is written immediately before the application exits
- **THEN** that record is present in `log.gz`

### Requirement: Preserve the plain log when compression fails

If the gzip archive cannot be written or the plain log cannot be read, the
application SHALL keep the plain log, delete any partially written archive,
and report the failure. The failure SHALL NOT prevent the application from
exiting, and the only copy of the log SHALL NOT be deleted.

#### Scenario: An unwritable archive destination keeps the log

- **WHEN** the application exits with `--log=log` but `log.gz` cannot be
  created
- **THEN** the plain `log` file remains
- **AND** no partial `log.gz` is left behind
- **AND** the failure is reported

#### Scenario: An unreadable log is not deleted

- **WHEN** the plain log cannot be read during exit
- **THEN** the plain log remains in place
- **AND** the failure is reported
