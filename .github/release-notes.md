## Downloads

RPM packages are grouped into one archive per distribution target.
Download the archive for your system, extract it, and install all of its
RPMs in one transaction.

Fedora 43, 44 or 45 uses the matching `fedora-43`, `fedora-44` or
`fedora-45` archive (set `FEDORA` to your release):

```sh
FEDORA=43
tar -xf scantpaper-*-fedora-$FEDORA.tar.gz
sudo dnf install scantpaper-*-fedora-$FEDORA/*.rpm
```

openSUSE Leap 16.0 uses the `opensuse-leap-16.0` archive:

```sh
tar -xf scantpaper-*-opensuse-leap-16.0.tar.gz
sudo zypper install --allow-unsigned-rpm \
  scantpaper-*-opensuse-leap-16.0/*.rpm
```

openSUSE Tumbleweed uses the `opensuse-tumbleweed` archive:

```sh
tar -xf scantpaper-*-opensuse-tumbleweed.tar.gz
sudo zypper install --allow-unsigned-rpm \
  scantpaper-*-opensuse-tumbleweed/*.rpm
```

Arch Linux, Manjaro and EndeavourOS use the `arch-x86_64` archive:

```sh
tar -xf scantpaper-*-arch-x86_64.tar.gz
sudo pacman -U scantpaper-*-arch-x86_64/*.pkg.tar.zst
```

The Arch archive includes the patched `python-sane-snap` companion and
`jbig2enc`, the JBIG2 encoder, so Epson `epsonscan2` scanners and lossless
JBIG2 PDF compression work without a separate build.

Each archive contains the complete runtime set, a `SHA256SUMS` file and
an `INSTALL.txt`. The Fedora, openSUSE and Arch archives also include
`jbig2enc`, the JBIG2 encoder, so lossless JBIG2 PDF compression works
without building the encoder separately. The `.deb` and `.whl` are single
files; Debian sid and Ubuntu users should prefer apt and the PPA. See the
[installation guide](https://github.com/carygravel/scantpaper#download-installation--removal).
