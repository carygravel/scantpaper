# Spec Delta

## MODIFIED Requirements

### Requirement: One archive per RPM target

A tagged release SHALL publish exactly one archive per supported RPM
target - Fedora 43, Fedora 44, Fedora 45, openSUSE Leap 16.0 and openSUSE
Tumbleweed - and SHALL NOT publish those targets' individual RPMs as
separate release assets. The Debian package and the wheel SHALL remain
individual assets.

#### Scenario: Fedora release has one archive per version

- **WHEN** a tag builds Fedora 43, Fedora 44 and Fedora 45
- **THEN** the release has one Fedora 43 archive, one Fedora 44 archive
  and one Fedora 45 archive, and no individual Fedora RPMs

#### Scenario: openSUSE targets are distinct

- **WHEN** both openSUSE targets are built for one tag
- **THEN** the release has one Leap 16.0 archive and one Tumbleweed
  archive with distinct names

#### Scenario: Debian and wheel stay individual

- **WHEN** the Debian package and wheel are built for a tag
- **THEN** each is attached as its own asset
