# Spec Delta

## ADDED Requirements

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
