# Spec Delta

## ADDED Requirements

### Requirement: Select the configuration file on the command line

The application SHALL accept a `--config-file PATH` command-line option that
selects the configuration file read at startup and written on exit. A leading
`~` SHALL be expanded and a relative path SHALL be resolved against the
current working directory. When the option is absent, the existing default
location SHALL be used unchanged.

#### Scenario: A custom configuration file is read and written

- **WHEN** the user starts the application with
  `--config-file /tmp/source/scantpaperrc`
- **THEN** settings are read from `/tmp/source/scantpaperrc` at startup
- **AND** settings are written to that file on exit
- **AND** the default `scantpaperrc` is neither read nor written

#### Scenario: The default location is unchanged without the option

- **WHEN** the user starts the application without `--config-file`
- **THEN** the configuration is read from and written to the existing default
  location, with no behaviour change

#### Scenario: A tilde path is expanded

- **WHEN** the user starts the application with
  `--config-file ~/test-config/scantpaperrc`
- **THEN** the file in the user's home directory is used
- **AND** the literal directory name `~` is not created in the working
  directory

#### Scenario: A relative path is resolved against the working directory

- **WHEN** the user starts the application from `/tmp/source` with
  `--config-file test/scantpaperrc`
- **THEN** `/tmp/source/test/scantpaperrc` is read and written

### Requirement: Create a missing custom configuration file

When `--config-file` names a file that does not exist and its parent directory
does, the application SHALL create the file empty and continue with the
default settings, matching the behaviour of the default configuration path.
No backup file SHALL be created for a file that was merely absent.

#### Scenario: A fresh custom configuration starts from defaults

- **WHEN** the user starts the application with
  `--config-file /tmp/fresh/scantpaperrc` and that file does not exist
- **THEN** the application starts from the default settings
- **AND** an empty `/tmp/fresh/scantpaperrc` is created
- **AND** settings are written to it on exit
- **AND** no `/tmp/fresh/scantpaperrc.old` is created

### Requirement: Reject an unusable custom configuration path

When the path given to `--config-file` cannot be used, the application SHALL
report an error naming the path and exit non-zero before any window opens. A
missing parent directory SHALL NOT be created implicitly, and an existing
directory SHALL NOT be used as the configuration file.

#### Scenario: A missing parent directory is an error

- **WHEN** the user starts the application with
  `--config-file /tmp/does-not-exist/scantpaperrc`
- **THEN** the application exits non-zero with a message naming the path
- **AND** no directory or file is created

#### Scenario: A directory path is an error

- **WHEN** the user starts the application with `--config-file /tmp` and
  `/tmp` is a directory
- **THEN** the application exits non-zero with a message naming the path

### Requirement: Skip the legacy import for a custom configuration file

When `--config-file` selects a path in a directory that contains no
`scantpaperrc` but does contain a legacy `gscan2pdfrc`, the application SHALL
NOT copy the legacy file to the selected path. The one-time import SHALL
continue to apply only to the default configuration location.

#### Scenario: A custom path is not seeded from gscan2pdfrc

- **WHEN** the user starts the application with
  `--config-file /tmp/fresh/scantpaperrc`
- **AND** `/tmp/fresh/gscan2pdfrc` exists
- **THEN** `/tmp/fresh/scantpaperrc` is created empty
- **AND** `/tmp/fresh/gscan2pdfrc` is not copied or modified

### Requirement: Back up an unreadable custom configuration file beside it

When the file selected with `--config-file` cannot be parsed as JSON, the
unreadable file SHALL be backed up next to it as `PATH.old`, using the same
name as the selected file with `.old` appended. The start-up message SHALL
name the actual backup path.

#### Scenario: A broken custom configuration is backed up beside itself

- **WHEN** the user starts the application with
  `--config-file /tmp/source/scantpaperrc`
- **AND** that file is not valid JSON
- **THEN** the unreadable file is preserved as
  `/tmp/source/scantpaperrc.old`
- **AND** the start-up message names `/tmp/source/scantpaperrc.old`
- **AND** no backup is created at the default location
