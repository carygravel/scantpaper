# Spec Delta

## ADDED Requirements

### Requirement: The scan dialog restores the auto-rotate setting

When the scan dialog is opened, its Auto-rotate pages control SHALL reflect the
saved setting. When the OSD language data is unavailable, the control SHALL be
insensitive and inactive regardless of the saved setting.

#### Scenario: Auto-rotate saved as enabled

- **WHEN** the saved settings enable auto-rotate and the user opens the scan
  dialog
- **THEN** the dialog opens
- **AND** the Auto-rotate pages control is active

#### Scenario: Auto-rotate saved as disabled

- **WHEN** the saved settings disable auto-rotate and the user opens the scan
  dialog
- **THEN** the Auto-rotate pages control is inactive

#### Scenario: OSD language data is unavailable

- **WHEN** the OSD language data is unavailable and the user opens the scan
  dialog
- **THEN** the dialog opens
- **AND** the Auto-rotate pages control is insensitive and inactive
