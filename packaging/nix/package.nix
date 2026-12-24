{
  lib,
  python3,

  # GTK4 runtime and introspection
  wrapGAppsHook4,
  gobject-introspection,
  gtk4,

  # runtime tools exposed through the wrapper
  imagemagick,
  libtiff,
  djvulibre,
  unpaper,
  tesseract,
  qpdf,
  jbig2enc,
  poppler-utils,
  ghostscript_headless,
  xdg-utils,

  # build-time metadata tools
  gettext,
  help2man,

  # test environment
  appstream,
  adwaita-icon-theme,
  glibcLocales,
  writableTmpDirAsHomeHook,
  xvfb,
  imagemagickBig,

  # supplied by the flake (the nixpkgs package can pass a release tarball)
  src,
  version,
}:

let
  pythonPkgs = python3.pkgs;

  saneVersion = "2.9.2";
  sanePatched = pythonPkgs.sane.overridePythonAttrs (old: {
    version = saneVersion;
    src = pythonPkgs.fetchPypi {
      pname = "python_sane";
      version = saneVersion;
      hash = "sha256-UKuOCwM87OytJscjGnJU+ArY/p7GtcJa3SST1+Kge74=";
    };
    patches = (old.patches or [ ]) ++ [
      ../fedora/python3-sane-snap-params-cache.patch
    ];
  });

  pythonBuild = python3.withPackages (ps: [ ps.polib ]);

  runtimeExecDeps = [
    imagemagick
    libtiff
    djvulibre
    unpaper
    tesseract
    qpdf
    jbig2enc
    poppler-utils
    ghostscript_headless
    xdg-utils
  ];

  testLocales = glibcLocales.override {
    allLocales = false;
    locales = [ "de_DE.UTF-8/UTF-8" ];
  };
in
pythonPkgs.buildPythonApplication (finalAttrs: {
  pname = "scantpaper";
  inherit version src;
  pyproject = true;

  dontWrapGApps = true;
  preFixup = ''
    makeWrapperArgs+=("''${gappsWrapperArgs[@]}")
  '';

  build-system = with pythonPkgs; [ setuptools ];

  buildInputs = [ gtk4 ];

  nativeBuildInputs = [
    wrapGAppsHook4
    gobject-introspection
    gettext
    help2man
    appstream
    pythonBuild
    writableTmpDirAsHomeHook
  ];

  dependencies =
    (with pythonPkgs; [
      dateparser
      img2pdf
      ocrmypdf
      pikepdf
      pillow
      pycairo
      pygobject3
      python-iso639
      tesserocr
      typing-extensions
    ])
    ++ [ sanePatched ];

  disabledTestPaths = [
    "dev/tests"
    "src/scantpaper/tests/test_openspec_specs.py"
  ];

  nativeCheckInputs =
    (with pythonPkgs; [
      polib
      pytestCheckHook
      pytest-cov-stub
      pytest-mock
      pytest-xvfb
      pytest-timeout
      tomli
    ])
    ++ [
      xvfb
      imagemagickBig
      appstream
    ]
    ++ runtimeExecDeps;

  pytestFlags = [ "--fail-on-skip" ];

  preInstallCheck = ''
    export XDG_DATA_DIRS=$GSETTINGS_SCHEMAS_PATH:$XDG_DATA_DIRS
    export XDG_DATA_DIRS=${adwaita-icon-theme}/share:$XDG_DATA_DIRS
    export LOCALE_ARCHIVE=${testLocales}/lib/locale/locale-archive
  '';

  makeWrapperArgs = [
    "--prefix"
    "PATH"
    ":"
    (lib.makeBinPath runtimeExecDeps)
  ];

  postInstall = ''
    ${pythonBuild}/bin/python dev/generate_pot.py
    ${pythonBuild}/bin/python dev/compile_mo.py \
      --src po \
      --out locale \
      --domain scantpaper \
      --approvals po/approvals \
      --pot po/scantpaper/scantpaper.pot \
      --report translation-report.json
    GETTEXTDATADIR=${appstream}/share/gettext \
      ${pythonBuild}/bin/python dev/join_metadata.py \
        --mo locale \
        --out-dir generated \
        --its-dir ${appstream}/share/gettext/its

    install -d "$out/${python3.sitePackages}/scantpaper/locale"
    cp -a locale/. "$out/${python3.sitePackages}/scantpaper/locale/"

    install -Dm644 generated/org.scantpaper.desktop \
      "$out/share/applications/org.scantpaper.desktop"
    install -Dm644 generated/org.scantpaper.desktop.metainfo.xml \
      "$out/share/metainfo/org.scantpaper.desktop.metainfo.xml"

    mkdir -p "$out/share/icons"
    cp -a src/scantpaper/icons/hicolor "$out/share/icons/"

    install -Dm644 README.md "$out/share/doc/scantpaper/README.md"
  '';

  postFixup = ''
    mkdir -p "$out/share/man/man1"
    help2man \
      --no-info \
      --name='a GUI to produce PDFs or DjVus from scanned documents' \
      --version-string='${version}' \
      --output="$out/share/man/man1/scantpaper.1" \
      "$out/bin/scantpaper"
    sed -i \
      -e 's/APP.PY/SCANTPAPER/' \
      -e 's/app.py/scantpaper/' \
      "$out/share/man/man1/scantpaper.1"
  '';

  meta = {
    description = "GUI to produce PDFs or DjVus from scanned documents";
    homepage = "https://github.com/carygravel/scantpaper";
    license = lib.licenses.gpl3Only;
    platforms = lib.platforms.linux;
    mainProgram = "scantpaper";
  };
})
