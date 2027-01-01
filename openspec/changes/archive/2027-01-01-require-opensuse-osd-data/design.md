# Design

## Context

See `proposal.md` for the CI failure and motivation. The previous change
added `Recommends: tesseract-ocr-traineddata-osd`, which works for a package
installed from an openSUSE repository but not when the release archive's
local RPMs are passed directly to `zypper install`. A Leap 16 dry-run
confirmed that zypper installs repository `Recommends` by default yet skips
the same tag on a local RPM.

## Goals / Non-Goals

**Goals:**

- Ensure installing the openSUSE release archive pulls the OSD data from the
  distribution repositories.
- Keep the verification steps and packaging tests checking the installed OSD
  data and `osd_available()`.

**Non-Goals:**

- Changing Fedora's `Recommends: tesseract-osd`, because dnf honours weak
  dependencies of local RPMs from enabled repositories.
- Bundling an OSD RPM in the release archive.

## Decisions

**Use `Requires` on openSUSE.** The OSD data is needed for Auto-rotate and
must be present after a local RPM install. Since zypper does not resolve
local-package `Recommends`, a hard `Requires` is the only dependency form
that guarantees zypper pulls `tesseract-ocr-traineddata-osd` from the
repository without requiring users to add `--recommends` to the documented
install command.

## Risks / Trade-offs

**A hard requirement installs OSD data even for OCR-only users** -> The
package is small and available on both Leap 16.0 and Tumbleweed; the
alternative leaves Auto-rotate silently unavailable after the documented
archive install.
