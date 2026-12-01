# config-loading

## Purpose

Ensures users keep their configuration when the settings file is damaged or
partially invalid: valid settings are rescued instead of discarded, backups are
preserved, and the user is told what happened.

## Requirements

### Requirement: Rescue valid settings when the config file fails to parse

When `scantpaperrc` cannot be parsed as JSON, the system SHALL salvage as many
recognised settings as possible instead of resetting the entire configuration to
defaults. Settings that are present and correctly typed SHALL be preserved and
put into effect. The unreadable file SHALL be backed up to `scantpaperrc.old`
before the rescued settings are used.

#### Scenario: Config file contains a single bad line

- **WHEN** the user starts the application and the config file fails to parse
  as JSON, but otherwise contains recognisable keys such as
  `"rotate facing": 90` and `"rotate reverse": 270`
- **THEN** the application starts with those values in effect
- **AND** the unreadable file is preserved as `scantpaperrc.old`

#### Scenario: Notifying the user of a failed parse

- **WHEN** the config file fails to parse as JSON and settings are rescued or
  defaulted
- **THEN** the user is shown a message that the settings file could not be read
  in full, which settings were kept, and that a backup was made
- **AND** the notification is also written to the log

### Requirement: Do not silently overwrite an unrescued config file

The system SHALL NOT write a fully defaulted configuration over `scantpaperrc`
immediately after a failed parse, because that permanently destroys the user's
settings. When the config failed to load and was rescued or defaulted, the next
save SHALL wait until the user has been informed, and SHALL NOT replace the
backup file.

#### Scenario: Closing the app after a failed load

- **WHEN** the config failed to parse at startup, settings were rescued, and the
  user quits without making further changes
- **THEN** the original broken file remains available as `scantpaperrc.old`
- **AND** the write that happens on quit does not silently overwrite the
  original with defaults before the user has acknowledged the problem

### Requirement: Keep recognised settings with wrong value types

When a recognised key holds a value of the wrong type (e.g. a string where an
integer is expected), the system SHALL normalise it to a usable form when one
exists, otherwise preserve the raw setting for inspection rather than silently
replacing it with the default. A lossless conversion SHALL be logged and SHALL
NOT be shown to the user in the message dialog. Only a value that cannot be
made usable SHALL produce a user-visible warning; that warning SHALL also be
written to the log.

#### Scenario: String value where an integer is expected

- **WHEN** the config contains `"rotate facing": "270"` (a string instead of an
  integer)
- **THEN** the rotation setting is still applied as 270 degrees
- **AND** the conversion is written to the log
- **AND** no message dialog is shown for the conversion

#### Scenario: Unusable value kept raw and flagged

- **WHEN** the config contains a value that cannot be normalised to its
  expected type (e.g. `"thumb panel": "garbage"`)
- **THEN** the raw value is kept
- **AND** the user is shown a message that the value could not be used and was
  left unchanged
- **AND** the warning is also written to the log

### Requirement: Migrate legacy null settings to the default

When a recognised setting holds a legacy `null` whose default offers a usable
str value (e.g. a gscan2pdf 2.x config with `"image type": null`), the system
SHALL migrate it to the recognised default for that setting at load time
instead of warning that it cannot be used. The migration SHALL be written to
the log at INFO level, SHALL NOT be shown in the message dialog, and SHALL be
persisted on the next config write so the value is stored as the migrated
default rather than the raw `null`.

#### Scenario: A legacy null image type is migrated to the default

- **WHEN** the loaded config contains a recognised setting whose value is a
  legacy `null` and the setting's default offers a usable str value (e.g. a
  gscan2pdf 2.x config with `"image type": null`)
- **THEN** the value is migrated to the recognised default for that setting
  at load time
- **AND** the migration is written to the log at INFO level
- **AND** no user-visible warning is shown for that value
- **AND** the next config write stores the migrated value instead of the raw
  `null`

#### Scenario: A null image type left unchanged after migration

- **WHEN** the reporter starts cleanly after deleting the rc-file and
  accepting the migration of a legacy `null` image type
- **THEN** the migration does not re-fire on subsequent application starts
- **AND** the stored `image type` value is `"pdf"` and not `null`

### Requirement: Valid config files load and round-trip unchanged

Fully valid config files SHALL be parsed with no behaviour change from before
this capability. Rescuing SHALL only activate when parsing fails or a value is
wrongly typed; a valid file SHALL take exactly the same effect as it does today.

#### Scenario: Unmodified valid config at startup

- **WHEN** `scantpaperrc` is valid JSON with `"rotate facing": 90` and
  `"rotate reverse": 270`
- **THEN** the application starts with those values in the scan dialog
- **AND** no backup file is created and no user notification is shown

#### Scenario: Round-trip after a normal session

- **WHEN** the user changes rotation settings and quits cleanly
- **THEN** the settings are written back with the same values the application
  used during the session
- **AND** the file remains valid JSON readable on the next start

### Requirement: Normalise legacy profiles missing frontend options

When the config file contains a scan profile written by pre-v3 gscan2pdf that
lacks a `frontend` key (a backend-only profile), the system SHALL treat that
profile as having an empty frontend option set and SHALL NOT crash when opening
the scan dialog. Normalised profiles SHALL be stored with both `frontend` and
`backend` keys on the next config write, matching the structure written for
newly created profiles.

#### Scenario: Startup with a legacy backend-only profile

- **WHEN** the user starts the application after upgrading from gscan2pdf 2.x
  and the migrated config contains a profile stored as
  `{"backend": [{"resolution": 300}]}` with no `frontend` key
- **THEN** the application starts successfully
- **AND** the scan dialog lists the profile with its backend options intact

#### Scenario: Legacy profile survives the session

- **WHEN** the user quits cleanly after starting with a legacy backend-only
  profile
- **THEN** the written config contains the profile with both a `frontend` key
  and a `backend` key
- **AND** the profile's backend options are unchanged

#### Scenario: Well-formed profiles are unaffected

- **WHEN** the config contains a profile stored with both `frontend` and
  `backend` keys
- **THEN** the profile loads exactly as before with no change to its options

### Requirement: Normalise legacy default scan options missing a frontend key

When the config file contains default scan options written by pre-v3
gscan2pdf in the backend-only shape (`{"backend": [{"mode": "Binary"}, ...]}`
without a `frontend` key), the system SHALL treat the options as having an
empty frontend option set and SHALL apply the stored backend options to the
scan dialog on startup. Normalised default scan options SHALL be stored with
both `frontend` and `backend` keys on the next config write, with their
option values preserved.

#### Scenario: Startup applies a legacy default scan options block

- **WHEN** the user starts the application after upgrading from gscan2pdf 2.x
  and the config contains `default-scan-options` stored as
  `{"backend": [{"mode": "Binary"}, {"resolution": 600}]}` with no `frontend`
  key
- **THEN** the application starts successfully
- **AND** the scan dialog shows the stored backend option values
  (mode `Binary`, resolution `600`) rather than the device defaults

#### Scenario: Legacy default scan options survive the session

- **WHEN** the user quits cleanly after starting with backend-only legacy
  default scan options
- **THEN** the written config contains `default-scan-options` with both a
  `frontend` key and a `backend` key
- **AND** the backend option values that were applied during the session are
  written back unchanged

#### Scenario: Legacy scan options are not silently wiped on load

- **WHEN** the user starts the application and a legacy backend-only
  `default-scan-options` block is present
- **THEN** loading and applying it SHALL NOT replace the stored backend
  options with an empty list before the session has changed them

#### Scenario: Well-formed default scan options are unaffected

- **WHEN** the config contains `default-scan-options` stored with both
  `frontend` and `backend` keys (the shape written by the application itself)
- **THEN** the options load exactly as before with no change to their values

### Requirement: Normalise stringified legacy boolean settings

When a recognised boolean setting holds a string written by gscan2pdf 2.x,
the system SHALL convert it losslessly to the corresponding boolean at load
time. Accepted spellings are the empty string for false, and `"true"`,
`"false"`, `"1"` and `"0"`. The conversion SHALL be logged at INFO and SHALL
NOT be shown in the start-up message. The next config write SHALL store the
boolean so the conversion does not repeat. Any other string SHALL keep the
existing wrong-type behaviour.

#### Scenario: Legacy empty string means false

- **WHEN** the loaded config contains `"post_save_hook": ""` from a
  gscan2pdf 2.x config
- **THEN** the setting is `false` for the session and the post-save hook stays
  disabled
- **AND** the correction is written to the log at INFO level
- **AND** no start-up message is shown for that value
- **AND** the next config write stores `false`, not `""`

#### Scenario: Legacy stringified true from the same config

- **WHEN** the loaded config contains `"cache options": "1"` from a
  gscan2pdf 2.x config
- **THEN** the setting is `true` and no start-up message is shown
- **AND** the next config write stores `true`

#### Scenario: Other accepted spellings

- **WHEN** the loaded config stores `"TRUE"`, `"false"` or `"0"` in a boolean
  setting
- **THEN** the setting is converted to the matching boolean
- **AND** no start-up message is shown for that value

#### Scenario: Every boolean setting is covered

- **WHEN** the loaded config stores `""` in `close_dialog_on_save` or in any
  other setting whose default is a boolean
- **THEN** that setting is `false` and the correction is logged at INFO level
- **AND** no start-up message is shown for that value

#### Scenario: Unrecognised non-empty string still warns

- **WHEN** the loaded config contains `"post_save_hook": "evince %i"` or
  another non-empty string that is not a boolean spelling
- **THEN** the raw value is kept
- **AND** the start-up message reports that the value cannot be used as bool

### Requirement: Version-keyed migrations skip an unknown version

When the saved config carries a version string that contains no digits, the
system SHALL treat it as current for version-keyed migrations and SHALL NOT
re-run them. A missing version SHALL continue to mean a legacy config whose
migrations apply.

#### Scenario: Unknown version is not migrated

- **WHEN** the config contains `"version": "unknown"` and
  `"threshold tool": 20`
- **THEN** the threshold setting remains 20

#### Scenario: Missing version is treated as legacy

- **WHEN** the config contains `"threshold tool": 60` and no `version` key
- **THEN** the threshold setting is migrated to 40

#### Scenario: Old version is migrated

- **WHEN** the config contains `"version": "3.0.15"` and
  `"threshold tool": 80`
- **THEN** the threshold setting is migrated to 20

#### Scenario: Current version is not migrated

- **WHEN** the config contains `"version": "3.0.16"` and
  `"threshold tool": 20`
- **THEN** the threshold setting remains 20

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