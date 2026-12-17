# Spec Delta

## ADDED Requirements

### Requirement: Arch PKGBUILD version is set

The tool SHALL set `pkgver` in `packaging/arch/scantpaper/PKGBUILD` to the
resolved release version and reset `pkgrel` to `1`, leaving the rest of the
file byte-for-byte.

#### Scenario: PKGBUILD bumped

- **WHEN** the PKGBUILD has `pkgver=4.1.1` and `pkgrel=3` and the release
  version is `4.1.2`
- **THEN** the file contains `pkgver=4.1.2` and `pkgrel=1` and every other
  line is unchanged

#### Scenario: Missing pkgver fails without writing

- **WHEN** the PKGBUILD has no `pkgver=` assignment
- **THEN** the tool reports an error and no version file is written

## MODIFIED Requirements

### Requirement: All-or-nothing write

The tool SHALL validate every transformation before writing any file, so that a
parse or validation failure leaves all four files untouched.

#### Scenario: One file fails validation

- **WHEN** the metainfo file cannot be parsed while the changelog, pyproject
  and PKGBUILD transformations are valid
- **THEN** no file is written and the tool reports an error

### Requirement: Dry run

The tool SHALL provide a `--dry-run` mode that performs all resolution and
validation and reports what would change without writing any file.

#### Scenario: Dry run writes nothing

- **WHEN** the tool runs with `--dry-run`
- **THEN** it prints the intended changes and all four files retain their
  original contents
