# Spec Delta

## MODIFIED Requirements

### Requirement: Every packaging path installs the generated metadata

Each supported packaging path (Debian/PPA, Fedora, openSUSE and the Nix flake)
SHALL install the joined metainfo and desktop entry, not the English-only
sources. A path that regenerates the catalogs SHALL run the join after
compiling them, and a recipe that omits the join SHALL fail the packaging
test.

#### Scenario: Each recipe runs the join after compiling
- **WHEN** a packaging recipe regenerates the catalogs
- **THEN** it invokes the join after the catalog compilation step

#### Scenario: A package carries translated metadata
- **WHEN** a package is built
- **THEN** its installed metainfo and desktop entry contain the approved
  translations from the catalogs

#### Scenario: A recipe without the join is rejected
- **WHEN** a packaging recipe omits the join
- **THEN** the packaging test fails and names the recipe

#### Scenario: The Nix package installs joined metadata
- **WHEN** the Nix flake package is built
- **THEN** its installed desktop entry and AppStream metainfo come from the
  metadata join rather than the English-only source files
