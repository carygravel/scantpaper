# Spec Delta

## ADDED Requirements

### Requirement: RPM archives bundle the JBIG2 encoder

Every Fedora and openSUSE release archive SHALL contain a `jbig2enc` RPM
built for that target and providing the `jbig2` encoder, so lossless JBIG2
PDF compression is available without the user building the tool.

#### Scenario: Fedora archive carries the encoder

- **WHEN** a Fedora 43, Fedora 44 or Fedora 45 archive is extracted
- **THEN** it contains a `jbig2enc` RPM built for that Fedora release and
  providing the `jbig2` executable

#### Scenario: openSUSE archives carry their own encoder

- **WHEN** the Leap 16.0 and Tumbleweed archives are extracted
- **THEN** each contains a `jbig2enc` RPM built for that target and
  neither contains an encoder built for the other target

#### Scenario: Bundled encoder runs after installation

- **WHEN** an archive's RPM set is installed on its target system
- **THEN** `jbig2 --version` succeeds and reports the bundled encoder
