# release-announcement Specification

## Purpose

Composes the release announcement from the newest section of `changelog.md`
and opens it as a prefilled draft in the desktop mail composer, so the
maintainer reviews and sends the message instead of assembling and reflowing
it by hand.

## Requirements

### Requirement: Release section selection

The tool SHALL read `changelog.md` and use the newest dated `## X.Y.Z (date)`
section by default, or the section named by `--version` when given. It SHALL
treat the next dated heading as the previous release. It SHALL report a
diagnostic and exit without opening the composer when the requested section is
absent, when the file has no dated heading, or when the selected section has
no following section to serve as the previous release.

#### Scenario: Newest section is used

- **WHEN** the changelog's newest heading is `## 4.1.1 (2026-12-13)` and the
  tool runs without `--version`
- **THEN** the announcement describes 4.1.1
- **AND** it names 4.1.0, the next heading, as the previous release

#### Scenario: An older section is selected

- **WHEN** the tool is given `--version 4.1.0` and the changelog lists 4.1.1,
  4.1.0 and 4.0.5 in order
- **THEN** the announcement describes 4.1.0 and names 4.0.5 as the previous
  release

#### Scenario: Unknown version

- **WHEN** the tool is given a `--version` that matches no dated heading
- **THEN** it reports the missing version and exits non-zero
- **AND** it does not open the composer

#### Scenario: No previous release

- **WHEN** the selected section is the last dated heading in the changelog
- **THEN** it reports that no previous release could be determined and exits
  non-zero

### Requirement: Bullet text is preserved

The tool SHALL include every top-level bullet of the selected section, in the
order they appear, with each bullet's wrapped continuation lines joined into
one logical line. Inline Markdown, including backticks and `**` emphasis,
SHALL be preserved exactly as written in the changelog.

#### Scenario: Continuation lines are joined

- **WHEN** a changelog bullet spans four hard-wrapped lines
- **THEN** the announcement contains the same words as one logical bullet
- **AND** it does not keep the changelog's line breaks or two-space indent

#### Scenario: Inline formatting is kept

- **WHEN** a bullet contains `` `--config-file <path>` `` and `**Automatic**`
- **THEN** those exact sequences appear in the draft body

#### Scenario: Every bullet is included

- **WHEN** the selected section has ten bullets
- **THEN** the draft body has ten bullets, in changelog order

### Requirement: Established announcement format

The subject SHALL be `scantpaper vX.Y.Z released`, using the selected version.
The body SHALL begin with `Changes compared to vPREVIOUS:`, a blank line and
the bullets. It SHALL then contain `Available on Github:`, a blank line and
`https://github.com/carygravel/scantpaper/releases/tag/vX.Y.Z`, followed by
`Or via the PPA:`, a blank line and
`https://launchpad.net/~jeffreyratcliffe/+archive/ubuntu/ppa`. The body SHALL
end after the PPA URL with no trailing blank line.

#### Scenario: Message structure

- **WHEN** the selected version is 4.1.1 and the previous release is 4.1.0
- **THEN** the subject is `scantpaper v4.1.1 released`
- **AND** the body is the established heading, the bullets and the two footer
  sections in that order

#### Scenario: Release URL names the selected version

- **WHEN** the tool is given `--version 4.1.0`
- **THEN** the Github URL ends in `/releases/tag/v4.1.0`

### Requirement: Plain-text bullet wrapping

Each bullet SHALL start with `* `, and its continuation lines SHALL be
indented by two spaces. Lines SHALL fill to at most 72 columns unless
`--width` changes the limit. A hyphenated word MAY break at its hyphen; a
token with no break opportunity, such as a long path or URL inside a bullet,
SHALL remain unbroken even when it exceeds the width.

#### Scenario: Long bullet is wrapped

- **WHEN** a logical bullet is longer than 72 columns
- **THEN** every output line is at most 72 columns
- **AND** continuation lines start with exactly two spaces

#### Scenario: Hyphenated word may break

- **WHEN** the next word is `indexed-palette` and only `indexed-` fits
- **THEN** the line may end after the hyphen and continue with `palette`

#### Scenario: Unbreakable token stays whole

- **WHEN** a bullet contains a token longer than the wrap width that has no
  hyphen or space
- **THEN** the token appears intact on one line that exceeds the width

#### Scenario: Width override

- **WHEN** the tool is given `--width 60`
- **THEN** bullets are wrapped to at most 60 columns

### Requirement: Prefilled draft in the desktop composer

The tool SHALL address the draft to
`gscan2pdf-announce@lists.sourceforge.net`,
`gscan2pdf-help@lists.sourceforge.net` and
`sane-devel@lists.alioth.debian.org`, and SHALL pass the recipients, subject
and body to `xdg-email` so the desktop mail composer opens prefilled. The
tool SHALL NOT wait for the composer to exit.

#### Scenario: Draft is addressed and prefilled

- **WHEN** the tool opens the announcement for 4.1.1
- **THEN** the composer is addressed to all three lists
- **AND** the subject and body are the composed announcement
- **AND** the tool returns without waiting for the composer to close

### Requirement: Delivery preserves the body

Every character of the body SHALL reach the composer unchanged, including
backslashes, quotes, ampersands and non-ASCII text.

#### Scenario: Body survives the handoff

- **WHEN** the body contains a backslash, a single quote, an ampersand and
  non-ASCII text
- **THEN** the composer receives those characters unchanged

### Requirement: Dry run and launch failure fallback

With `--dry-run` the tool SHALL print the recipients, subject and body and
SHALL NOT invoke `xdg-email`. If `xdg-email` cannot be started, it SHALL print
the recipients, subject and body with a diagnostic and exit non-zero, so the
draft is not lost.

#### Scenario: Dry run prints instead of launching

- **WHEN** the tool is given `--dry-run`
- **THEN** it prints the recipients, subject and body to standard output
- **AND** it does not invoke `xdg-email`

#### Scenario: xdg-email is unavailable

- **WHEN** `xdg-email` cannot be started
- **THEN** it prints a diagnostic and the complete message to standard output
- **AND** it exits non-zero
