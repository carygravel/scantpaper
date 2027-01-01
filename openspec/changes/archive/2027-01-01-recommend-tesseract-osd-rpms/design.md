# Design

## Context

`osd_available()` checks for Tesseract's `osd.traineddata` in the resolved
tessdata directory. Auto-rotate is disabled and startup warns when the data
is absent. Fedora and openSUSE split that file into separate packages that
neither the engine package nor `ocrmypdf` pulls in. Their Scantpaper specs
already recommend optional runtime tools such as `tesseract`, `qpdf` and
`unpaper`, so the missing recommendation is the immediate cause.

## Goals / Non-Goals

**Goals:**

- Make a default RPM install on every supported Fedora and openSUSE target
  provide the OSD data.
- Guard the recommendation with a fast packaging-template test and runtime
  checks in the RPM workflows.
- Keep the behaviour consistent with the existing optional-dependency model.

**Non-Goals:**

- Bundle an OSD RPM in the release archives; the distribution package is
  available from the target's repositories.
- Change Debian, Arch or Nix packaging, which already pull OSD data
  transitively.
- Change the application's missing-OSD warning or Auto-rotate behaviour.

## Decisions

**Use `Recommends` rather than `Requires`.** OSD data is optional: without it
the application starts normally and only Auto-rotate is disabled, matching
how `tesseract` itself, `qpdf` and `unpaper` are declared. Both dnf and
zypper install weak dependencies by default; a user who disables them keeps
the existing warning and can install the package explicitly. A hard
requirement would force OCR-only installs to carry data for a feature they
may not use.

**Name the distribution package in each spec.** Fedora provides
`tesseract-osd`; both openSUSE Leap 16.0 and Tumbleweed provide
`tesseract-ocr-traineddata-osd`. A shared virtual capability is not available
across both packaging systems, so the concrete names are declared where they
belong.

**Test the template and verify the installed system.** The fast unit test
asserts the `Recommends:` lines in `packaging/*/scantpaper.spec` so every
commit checks the contract. The openSUSE workflows install the package on
every run and can assert both `rpm -q` and `osd_available()`. The Fedora
workflow installs the built package only for tag builds, so its runtime check
runs there while the template test still guards ordinary branches and pull
requests.

**Document the weak dependency.** The README already explains that weak
dependencies are installed by default and can be skipped. Extend that text so
users know the OSD package is one of them and how to add it when weak
dependencies are disabled.

## Risks / Trade-offs

**Weak dependencies disabled leaves Auto-rotate unavailable** -> Keep the
startup warning and document the explicit package command; this is the
existing contract for optional tools.

**Distribution package names can change** -> Keep the assertions in
`test_packaging_versions.py` beside the existing spec dependency tests so a
build or test failure names the missing recommendation.

**Local RPM transactions still need repository access for weak
dependencies** -> This is already required for `tesseract`, `qpdf` and
`unpaper`; the release README documents the default weak-dependency
behaviour.
