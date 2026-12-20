# PyInstaller configuration for the background service of the desktop app (Electron):
# a folder dist/songbridge-backend/ with the program "songbridge-backend" (.exe on Windows) and its libraries.
#   pip install pyinstaller && pyinstaller packaging/backend.spec   ->  dist/songbridge-backend/
# (run from the project folder). electron-builder copies the folder into the app (extraResources "backend").
# "onedir" instead of a single file: starts faster (nothing to unpack on every start) and the app's own updater
# replaces the whole app, so the one-file self-update tricks are not needed.
from pathlib import Path

from PyInstaller.utils.hooks import collect_submodules, copy_metadata

ROOT = Path(SPECPATH).parent
PKG = ROOT / "songbridge"
PROTO = PKG / "propresenter" / "proto"

pb2 = [p.stem for p in PROTO.glob("*_pb2.py")]

a = Analysis(
    [str(Path(SPECPATH) / "main.py")],
    pathex=[str(ROOT), str(PROTO)],  # the *_pb2 modules import each other without a package prefix
    datas=[
        (str(PKG / "i18n" / "de.json"), "songbridge/i18n"),
        (str(PKG / "i18n" / "en.json"), "songbridge/i18n"),
        (str(PKG / "resources"), "songbridge/resources"),
        (str(PROTO / "LICENSE-ProPresenter7-Proto"), "songbridge/propresenter/proto"),
        *copy_metadata("keyring"),  # keyring finds its backends (system keychain) via the package metadata
    ],
    # songbridge/version.py is written by the build (missing when running from source)
    hiddenimports=pb2 + ["songbridge.version"] + collect_submodules("keyring.backends")
    # yt-dlp lädt seine ~1000 Extractor-Module dynamisch; collect_submodules ist robuster als sich auf den
    # mitgelieferten Hook (yt_dlp.__pyinstaller) zu verlassen.
    + collect_submodules("yt_dlp"),
    # pymupdf >= 2 imports an AI layout module (onnxruntime + model files) that SongBridge does not need
    # (it only renders PDF pages to images). When bundled, its data files were missing and the playlist
    # export crashed. Without the module, pymupdf catches the ImportError itself.
    excludes=["tkinter", "pymupdf.layout", "pymupdf4llm", "onnxruntime", "networkx", "numpy"],
)
# The module exclusion does not drop the data files the pymupdf hook collects (ONNX models of the layout module,
# ~50 MB, and the MuPDF developer headers) – filter them out, they are never used.
_SKIP = ("pymupdf/layout/", "pymupdf/mupdf-devel/", "pymupdf\\layout\\", "pymupdf\\mupdf-devel\\")
a.datas = [d for d in a.datas if not any(x in d[0] for x in _SKIP)]
a.binaries = [b for b in a.binaries if not any(x in b[0] for x in _SKIP)]
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="songbridge-backend",
    # A console program, but the app starts it hidden (windowsHide). It needs stdout for the "ready" line.
    console=True,
    upx=False,
)
coll = COLLECT(exe, a.binaries, a.datas, name="songbridge-backend", upx=False)
