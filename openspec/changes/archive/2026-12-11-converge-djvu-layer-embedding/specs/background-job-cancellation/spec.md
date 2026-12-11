# Spec Delta

## MODIFIED Requirements

### Requirement: Spawned subprocesses are terminated on cancel

When a job is cancelled, any subprocess spawned for that job — image
extraction, conversion, merging, embedding, or hook commands — SHALL be
terminated rather than being allowed to run to completion in the background.

#### Scenario: Cancel while a conversion subprocess runs

- **WHEN** the user cancels a long-running save while its conversion
  subprocess is still executing
- **THEN** the subprocess is terminated
- **AND** the job finishes without committing its output

#### Scenario: Cancel while a DjVu layer is embedded

- **WHEN** the user cancels a DjVu save while a text layer, an annotation
  layer or the document metadata is being embedded
- **THEN** the embedding subprocess is terminated
- **AND** the save reports cancelled rather than an error
- **AND** the output is not presented as a completed export
