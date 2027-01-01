Name:           scantpaper
Version:        @VERSION@
Release:        @RELEASE@%{?dist}
Summary:        GUI to produce PDFs or DjVus from scanned documents

License:        GPL-3.0-only
URL:            https://github.com/carygravel/scantpaper
Source0:        scantpaper-%{version}.tar.gz

BuildArch:      noarch

BuildRequires:  python-rpm-macros
BuildRequires:  python3-base

%if 0%{?suse_version} >= 1699
# Tumbleweed builds the Python modules for the default python3 flavor.
BuildRequires:  python3-devel
BuildRequires:  python3-pip
BuildRequires:  python3-setuptools
BuildRequires:  python3-wheel
BuildRequires:  python3-build
%else
BuildRequires:  python313-devel
BuildRequires:  python313-pip
BuildRequires:  python313-setuptools
BuildRequires:  python313-wheel
BuildRequires:  python313-build
%endif

# Native/system dependencies needed at runtime.
BuildRequires:  gtk4-devel
BuildRequires:  typelib-1_0-Gtk-4_0
BuildRequires:  gobject-introspection-devel
BuildRequires:  pkgconf-pkg-config
BuildRequires:  tesseract-ocr-devel
BuildRequires:  leptonica-devel

%if 0%{?suse_version} >= 1699
# Tumbleweed provides the Python modules under the default python3 flavor.
BuildRequires:  python3-gobject
BuildRequires:  python3-pycairo
BuildRequires:  python3-tesserocr
BuildRequires:  python3-ocrmypdf
BuildRequires:  python3-img2pdf
BuildRequires:  python3-sane
BuildRequires:  python3-python-iso639
BuildRequires:  python3-Pillow
BuildRequires:  python3-pikepdf
BuildRequires:  python3-dateparser
# Imported by the GTK4 code; help2man imports the application at build time.
BuildRequires:  python3-typing_extensions
%else
# The Python dependencies are the locally built packages.
BuildRequires:  python313-gobject
BuildRequires:  python313-pycairo
BuildRequires:  python313-tesserocr
BuildRequires:  python313-ocrmypdf
BuildRequires:  python313-img2pdf
BuildRequires:  python313-sane
BuildRequires:  python313-python-iso639
BuildRequires:  python313-Pillow
BuildRequires:  python313-pikepdf
BuildRequires:  python313-dateparser
BuildRequires:  python313-typing_extensions
%endif

# Tools used to generate the additional files installed by the package.
BuildRequires:  AppStream-devel
BuildRequires:  gettext-tools
BuildRequires:  help2man
%if 0%{?suse_version} >= 1699
BuildRequires:  python3-polib
%else
BuildRequires:  python313-polib
%endif
# HTML documentation is intentionally not generated on openSUSE (Fedora
# does), so no pandoc build dependency is declared.

# Runtime dependencies which are also needed while generating documentation
# and testing the resulting installation.
BuildRequires:  ImageMagick
BuildRequires:  tiff
BuildRequires:  poppler-tools
BuildRequires:  rsvg-convert
BuildRequires:  ghostscript

# Python runtime dependencies, declared explicitly here to match the
# pyproject.toml dependencies. These are concrete package names, never
# python3dist(...) virtual provides: on Leap the pythondist generator does
# not fire for these pip-built wheels, and neither the distro nor the
# third-party OBS Python repositories provide every python3dist() name.
%if 0%{?suse_version} >= 1699
Requires:  python3-img2pdf
Requires:  python3-ocrmypdf
Requires:  python3-python-iso639
Requires:  python3-sane
Requires:  python3-tesserocr
Requires:  python3-pikepdf
Requires:  python3-Pillow
Requires:  python3-pycairo
Requires:  python3-gobject
Requires:  python3-typing_extensions
Requires:  python3-dateparser
%else
Requires:  python313-img2pdf
Requires:  python313-ocrmypdf
Requires:  python313-python-iso639
Requires:  python313-sane
Requires:  python313-tesserocr
Requires:  python313-pikepdf
Requires:  python313-Pillow
Requires:  python313-pycairo
Requires:  python313-gobject
Requires:  python313-typing_extensions
Requires:  python313-dateparser
%endif

# The tools invoked via subprocess (convert, tiffcp, pdfunite, rsvg-convert,
# gs, and the Recommends below) are not Python packages, so they are declared
# explicitly:
Requires:  ImageMagick
Requires:  tiff
Requires:  poppler-tools
Requires:  rsvg-convert
Requires:  ghostscript

# Auto-rotate requires the Tesseract OSD language data. zypper does not
# resolve Recommends on local RPMs, so the release archive needs a hard
# dependency to pull the data from the distribution repositories.
Requires:  tesseract-ocr-traineddata-osd

# TIFF-to-PostScript conversion (tiff2ps) is not packaged on openSUSE
# (libtiff 4.7 dropped tiff2ps); the "save as PS" path degrades with an
# error dialog rather than being offered.
Recommends: djvulibre
Recommends: jbig2enc
Recommends: qpdf
Recommends: tesseract-ocr
Recommends: unpaper
Recommends: xdg-utils

# GTK runtime pieces that the Python introspection bindings need.
Requires:  libgtk-4-1
Requires:  typelib-1_0-Gtk-4_0

%description
ScantPaper is a GUI application for scanning documents and producing
PDF, DjVu, TIFF, PS, TXT, hOCR, SDB and image files.

It uses SANE for scanner access and provides tools for editing scanned
pages, OCR, metadata handling and PDF/DjVu generation.

%prep
%autosetup -n scantpaper-%{version}

%build
# Generate the wheel with setuptools (see the dependency specs for why pip
# rather than unavailable PEP 517 macros).
python3 -m pip wheel \
    --no-deps \
    --no-build-isolation \
    --wheel-dir dist/build \
    .

# Generate the template and gettext message catalogs.
PYTHONPATH=src python3 dev/generate_pot.py
python3 dev/compile_mo.py \
    --src po \
    --out locale \
    --domain scantpaper \
    --approvals po/approvals \
    --pot po/scantpaper/scantpaper.pot \
    --report translation-report.json

# Join the approved catalogs into the installed metadata.
python3 dev/join_metadata.py \
    --mo locale \
    --out-dir generated

%install
python3 -m pip install \
    --root %{buildroot} \
    --prefix %{_prefix} \
    --no-deps \
    --no-index \
    --no-warn-script-location \
    dist/build/*.whl

# Install compiled translations.
mkdir -p %{buildroot}%{_datadir}/locale
cp -a locale/. %{buildroot}%{_datadir}/locale/

# Desktop entry.
install -Dpm 0644 \
    generated/org.scantpaper.desktop \
    %{buildroot}%{_datadir}/applications/org.scantpaper.desktop

# AppStream metadata.
install -Dpm 0644 \
    generated/org.scantpaper.desktop.metainfo.xml \
    %{buildroot}%{_datadir}/metainfo/org.scantpaper.desktop.metainfo.xml

# Icons.
mkdir -p %{buildroot}%{_datadir}/icons
cp -a src/scantpaper/icons/* %{buildroot}%{_datadir}/icons/

# Documentation.
install -Dpm 0644 \
    README.md \
    %{buildroot}%{_docdir}/%{name}/README.md

# Generate the man page in the same way as the Debian package.
mkdir -p %{buildroot}%{_mandir}/man1

help2man \
    --no-info \
    --name='a GUI to produce PDFs or DjVus from scanned documents' \
    --version-string=%{version} \
    --output=%{buildroot}%{_mandir}/man1/scantpaper.1 \
    'PYTHONPATH=src python3 -m scantpaper.app'

sed -i \
    -e 's/APP.PY/SCANTPAPER/' \
    -e 's/app.py/scantpaper/' \
    %{buildroot}%{_mandir}/man1/scantpaper.1

# Write the file list last, so it covers every file installed above (the
# pip wheel plus the translations, desktop entry, AppStream metadata,
# icons, README and man page). The man page is excluded: rpm compresses it
# to .gz during packaging, so it is declared explicitly with a wildcard.
# The list is the single source for %files, and further explicit %files
# entries would only duplicate paths. It also owns the package's
# directories under site-packages, including the version-named *.dist-info
# directory, so an upgrade removes the previous metadata directory; shared
# system directories stay unowned.
find %{buildroot} \( -type f -o -type l \) \
    -not -name 'scantpaper.1' \
    -printf '/%%P\n' \
    > %{_builddir}/%{name}-files.list

find %{buildroot} -type d \
    \( -path '%{buildroot}%{python3_sitelib}/*' \
       -o -path '%{buildroot}%{python3_sitearch}/*' \) \
    -printf '/%%P\n' \
    >> %{_builddir}/%{name}-files.list

%check
# The upstream test suite needs a graphical environment, so don't run it
# here yet. The GitHub Actions workflow should run the tests separately
# under Xvfb.

# Everything installed in %install (the Python wheel plus the translations,
# desktop entry, AppStream metadata, icons, README) is captured by the
# find-generated file list written at the end of %install; only the man page
# is declared here, with a wildcard to cover the .gz compression rpmlint's
# brp-compress applies during packaging.
%files -f %{_builddir}/%{name}-files.list

%{_mandir}/man1/scantpaper.1*

%changelog
@CHANGELOG@
* Sun Sep 20 2026 Jeffrey Ratcliffe <jffry@posteo.net> - 3.0.19-1
- Initial openSUSE RPM package (pandoc HTML documentation dropped;
  pandoc is not packaged on Leap 16)