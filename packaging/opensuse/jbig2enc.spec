Name:           jbig2enc
Version:        0.32
Release:        1%{?dist}
Summary:        JBIG2 encoder

License:        Apache-2.0
URL:            https://github.com/agl/jbig2enc
Source0:        https://github.com/agl/jbig2enc/archive/refs/tags/%{version}.tar.gz

BuildRequires:  autoconf
BuildRequires:  automake
BuildRequires:  gcc-c++
BuildRequires:  leptonica-devel
BuildRequires:  libtool
BuildRequires:  make
BuildRequires:  pkgconf-pkg-config

%description
jbig2enc is an encoder for JBIG2, a compression format for bi-level
images. It provides the jbig2 command-line encoder used by ScantPaper
for lossless JBIG2 PDF compression. openSUSE does not package jbig2enc,
so this locally built RPM is bundled with the ScantPaper release archive.

%prep
%autosetup -n jbig2enc-%{version}
autoreconf -fi

%build
%configure --disable-shared
%make_build

%install
%make_install
# Package only the encoder executable; the development headers, static
# helper library, helper script and upstream docs are not needed in the
# bundled runtime.
rm -rf %{buildroot}%{_includedir} \
    %{buildroot}%{_libdir}/libjbig2enc* \
    %{buildroot}%{_bindir}/jbig2topdf.py \
    %{buildroot}%{_datadir}/doc/jbig2enc*

%check
%{buildroot}%{_bindir}/jbig2 --version 2>&1 | grep -q '^jbig2enc 0\.32'

%files
%license COPYING
%{_bindir}/jbig2

%changelog
* Sat Dec 19 2026 ScantPaper maintainers <scantpaper@example.invalid> - 0.32-1
- Initial openSUSE package
