# Spec Delta

## Purpose

Defines which user-defined tool runs after a successful save, how the save
dialog maps its displayed selection to the stored command, and when the
post-save hook is skipped.

## ADDED Requirements

### Requirement: The save dialog uses the displayed post-save command

When the post-save hook is enabled, the save dialog SHALL activate an eligible
user-defined tool and store that tool as the post-save command, so the command
shown in the dialog is the command that runs. Eligible tools are user-defined
tools whose command does not contain `%o`.

#### Scenario: No stored command yet

- **WHEN** the post-save hook is enabled and no post-save command has been
  stored, and at least one user-defined tool is eligible
- **THEN** the first eligible tool is both displayed and active
- **AND** saving with the hook enabled stores that tool as the command

#### Scenario: Stored command matches an eligible tool

- **WHEN** the stored post-save command matches an eligible tool
- **THEN** that tool is displayed, active and stored on save

#### Scenario: Stored command is no longer eligible

- **WHEN** the stored post-save command names a tool that is missing or now
  contains `%o`, and another tool is eligible
- **THEN** the first eligible tool is displayed, active and stored on save

#### Scenario: No eligible tool remains

- **WHEN** every user-defined tool contains `%o`
- **THEN** the dropdown shows no active command
- **AND** any previously stored post-save command is cleared

### Requirement: The save dialog lists only eligible post-save tools

The post-save command selector SHALL list only user-defined tools whose command
does not contain `%o`, because `%o` names an output file the hook does not
supply. The selector SHALL refresh when the user-defined tools are edited.

#### Scenario: Tool with %o is hidden

- **WHEN** the user-defined tools include a command containing `%o`
- **THEN** that tool is not offered as a post-save command

#### Scenario: Editing tools refreshes the selector

- **WHEN** the user edits the user-defined tools and returns to the save
  dialog
- **THEN** the post-save selector reflects the current eligible tools

### Requirement: Post-save hook runs the chosen command on the saved file

When the post-save hook is enabled with a usable command, the selected command
SHALL run after a successful save for every supported output format, with each
`%i` replaced by the path of the saved file.

#### Scenario: `%i` is substituted with the saved path

- **WHEN** the hook command is `echo %i` and the file is saved to `/tmp/file`
- **THEN** the command runs with `/tmp/file` in place of `%i`

#### Scenario: TIFF save with the hook enabled

- **WHEN** the user saves as TIFF with the post-save hook enabled and a
  command is stored
- **THEN** the TIFF file is written and the hook runs on it

### Requirement: Post-save hook is skipped when no usable command exists

The save path SHALL skip the post-save hook, without error, whenever the save
options carry no usable command string: the key is absent, its value is null,
empty, or not a string. Disabling the post-save hook SHALL never run a command.
This applies to every supported output format.

#### Scenario: Enabled hook with a null command

- **WHEN** a save request carries the post-save hook key with a null value
- **THEN** the save completes and no external command is run

#### Scenario: Enabled hook with an empty or non-string command

- **WHEN** a save request carries an empty string or a boolean in place of the
  post-save hook command
- **THEN** the save completes and no external command is run

#### Scenario: Hook disabled

- **WHEN** the post-save hook is disabled and the save dialog still contains a
  command
- **THEN** no post-save command is passed to the save and none runs

#### Scenario: No eligible tool after tools were edited

- **WHEN** the hook is enabled and the previously stored command belongs to a
  tool that is no longer eligible
- **THEN** no post-save command runs
