# scan-profiles Specification

## Purpose

Named, reusable sets of scan options that a user can create from the current
settings and apply again in a later session, so a recurring document type does
not have to be reconfigured each time.

## Requirements

### Requirement: Current scan options can be saved as a named profile

The scan dialog SHALL let the user save the current scan options under a name
and SHALL add that name to the profile selector once the profile is stored.

#### Scenario: Save opens the naming dialog

- **WHEN** the user activates Save in the Scan profiles frame
- **THEN** a dialog asking for the profile name is shown
- **AND** no error is reported and the scan dialog stays open

#### Scenario: Saving a new profile

- **WHEN** the user enters a non-empty name that is not already in use and
  confirms
- **THEN** the current scan options are stored under that name
- **AND** the name appears in the profile selector

#### Scenario: The saved profile holds the current options

- **WHEN** the user saves a profile and later selects it
- **THEN** the scan options that were current when it was saved are applied

### Requirement: A profile name is required

The naming dialog SHALL NOT create a profile from an empty or whitespace-only
name.

#### Scenario: Confirming an empty name

- **WHEN** the user confirms the naming dialog with an empty or whitespace-only
  name
- **THEN** no profile is created
- **AND** the naming dialog remains open for another attempt

#### Scenario: Cancelling the naming dialog

- **WHEN** the user cancels the naming dialog
- **THEN** no profile is created and the scan options are unchanged

### Requirement: Overwriting an existing profile needs confirmation

When the supplied name already exists, the scan dialog SHALL ask for
confirmation before replacing the stored profile.

#### Scenario: Confirming an overwrite

- **WHEN** the user enters the name of an existing profile and confirms the
  overwrite
- **THEN** the stored profile is replaced with the current scan options
- **AND** the profile selector still contains one entry with that name

#### Scenario: Cancelling an overwrite

- **WHEN** the user enters the name of an existing profile and cancels the
  overwrite
- **THEN** the stored profile is unchanged

### Requirement: Saved profiles persist across sessions

A profile saved during a session SHALL be available after the application is
closed normally and started again.

#### Scenario: Profile survives a restart

- **WHEN** the user saves a profile and closes the application normally
- **THEN** the profile is listed in the profile selector on the next start

### Requirement: The profile selector reflects the active profile

The profile selector SHALL show the name of the active profile, or a visible
no-profile row when no profile is active. Selecting the no-profile row SHALL
leave no profile active. When the active profile is removed, the selector
SHALL show the no-profile row.

#### Scenario: An active profile is shown

- **WHEN** the user selects a saved profile
- **THEN** the selector shows that profile's name

#### Scenario: No active profile shows the no-profile row

- **WHEN** the scan dialog is built with saved profiles but none is active
- **THEN** the selector shows the no-profile row
- **AND** it does not show a saved profile as if that profile were active

#### Scenario: Selecting the no-profile row clears the active profile

- **WHEN** the user selects the no-profile row
- **THEN** no profile is active
- **AND** the selector keeps showing the no-profile row

#### Scenario: Removing the active profile shows the no-profile row

- **WHEN** the user deletes the profile that is currently active
- **THEN** no profile is active
- **AND** the selector shows the no-profile row

### Requirement: Changing a scan option clears the profile selection

Changing a scan option or reloading the scan options SHALL clear the active
profile and SHALL make the selector show the no-profile row. A reload that
clears the selection SHALL NOT change the saved default profile. Selecting a
profile after the clear SHALL apply it, including a profile that was shown
before the clear.

#### Scenario: A manual option change clears the selector

- **WHEN** a profile is active and the user changes any scan option
- **THEN** no profile is active
- **AND** the selector shows the no-profile row

#### Scenario: An option reload clears the selector

- **WHEN** the scan options are reloaded, for example after a device change
- **THEN** no profile is active
- **AND** the selector shows the no-profile row
- **AND** the saved default profile is unchanged

#### Scenario: The cleared profile can be selected again

- **WHEN** a profile was active, a scan option change cleared it, and the user
  selects that same profile again
- **THEN** that profile's saved options are applied
- **AND** the selector shows that profile's name
