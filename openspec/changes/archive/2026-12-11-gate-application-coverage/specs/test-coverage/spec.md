# Spec Delta

## ADDED Requirements

### Requirement: Shipped application code is audited for unexecuted statements

In the canonical test environment, every shipped module of the `scantpaper`
package SHALL be executed and SHALL contain no unexecuted statements. The
audit SHALL fail when a shipped module is absent from the run data or has a
missing statement. An environment that legitimately lacks optional tools
SHALL NOT run the audit.

#### Scenario: An unexecuted statement fails the audit

- **WHEN** a statement in a shipped module is never executed by the suite
- **THEN** the audit fails and names the module and statement

#### Scenario: An unmeasured shipped module fails the audit

- **WHEN** a shipped module is not imported by the run
- **THEN** the audit fails and names the module

#### Scenario: A skip in the canonical environment fails the audit

- **WHEN** a test skips in the environment that installs all optional
  dependencies
- **THEN** the statements it would have executed make the audit fail

#### Scenario: An incomplete environment is not audited

- **WHEN** an environment lacks optional tooling
- **THEN** it runs the coverage gate but does not run the application audit

### Requirement: Shipped application partial branches are ratcheted

The application audit SHALL report partial branches in shipped modules and
SHALL fail when their number exceeds the recorded application baseline. The
application baseline SHALL be recorded separately from the test-code
baseline, so a change in one scope cannot be hidden by slack in the other.

#### Scenario: The recorded application baseline passes

- **WHEN** the partial-branch count in shipped modules equals the recorded
  application baseline
- **THEN** the audit passes

#### Scenario: A new partial branch fails

- **WHEN** a change adds a partial branch in shipped code
- **THEN** the audit fails until the branch is exercised or the application
  baseline is deliberately updated

#### Scenario: The baselines are independent

- **WHEN** the test-code partial branches rise while the application count
  falls
- **THEN** the test-code audit fails and the application audit passes
