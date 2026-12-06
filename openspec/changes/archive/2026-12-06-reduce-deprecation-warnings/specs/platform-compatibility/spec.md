# Spec Delta

## ADDED Requirements

### Requirement: Deprecation warnings are bounded by a documented allowlist

A full test run SHALL report no deprecation warning emitted by shipped
code, except a warning listed in one documented allowlist. A deprecation
warning that is not on the allowlist SHALL fail the run.

#### Scenario: An unlisted deprecation fails the run

- **WHEN** shipped code calls an API that the installed toolkit reports
  as deprecated and the warning is not on the allowlist
- **THEN** the test run SHALL fail and name the warning and its call site

#### Scenario: An allowlisted deprecation does not fail the run

- **WHEN** the suite exercises a call that is on the allowlist
- **THEN** the warning SHALL be reported against the allowlist
- **AND** the run SHALL NOT fail because of that warning

### Requirement: Each allowlist entry names its resolution

Each allowlist entry SHALL name the deprecated API and exactly one of:
the replacement and the version that provides it, when that version is
newer than the supported floor; or the follow-up change that removes the
deprecation. A deferred entry SHALL be removed by the change it names
once that change lands.

#### Scenario: A floor-pinned entry names its replacement version

- **WHEN** an entry's replacement is newer than the supported floor
- **THEN** the entry SHALL name the replacement and its version

#### Scenario: A deferred entry names its follow-up change

- **WHEN** a migration is scheduled for a follow-up change
- **THEN** the entry SHALL name that change
- **AND** the run SHALL fail if a deprecation without an entry appears

#### Scenario: A follow-up change prunes the allowlist

- **WHEN** the change named by a deferred entry lands
- **THEN** the entry SHALL be removed from the allowlist
- **AND** the call SHALL be migrated to the replacement
- **AND** the run SHALL fail if that deprecation reappears

#### Scenario: A floor rise prunes the allowlist

- **WHEN** the toolkit or dependency floor rises to the version that
  provides an allowlisted replacement
- **THEN** the corresponding entry SHALL be removed from the allowlist
- **AND** the call SHALL be migrated to the replacement

### Requirement: Newer third-party APIs are used behind a fallback

When a third-party runtime dependency deprecates an API and its
replacement is newer than the version supported at the platform floor,
the application SHALL select the replacement only when it is available
at runtime, and SHALL otherwise use the supported API. The selection
SHALL NOT itself emit a deprecation warning on a dependency that still
provides the old API.

#### Scenario: A dependency that provides the replacement

- **WHEN** the installed dependency provides the replacement accessor for
  a page's images
- **THEN** the application SHALL use that accessor
- **AND** it SHALL NOT access the deprecated property

#### Scenario: A dependency that lacks the replacement

- **WHEN** the installed dependency does not provide the replacement
  accessor
- **THEN** the application SHALL use the supported property
- **AND** PDF saving SHALL continue to work

#### Scenario: The fallback preserves the reported images

- **WHEN** the helper runs against a page whose images are all referenced
  directly by the page
- **THEN** it SHALL report the same images as the deprecated property
- **AND** the saved PDF's image encoding SHALL be unchanged
