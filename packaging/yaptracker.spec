# PyInstaller spec: one-folder Windows app in dist/YapTracker/.
# Build (Windows, from the repo root): pyinstaller --noconfirm packaging/yaptracker.spec
import shutil
import sys
from importlib.metadata import distributions
from pathlib import Path

import nicegui
from PyInstaller.utils.hooks import collect_data_files, collect_submodules

sys.path.insert(0, SPECPATH)  # SPECPATH (this folder) is injected by PyInstaller
from exe_meta import app_version, version_info  # noqa: E402

ROOT = Path(SPECPATH).parent
SRC = ROOT / "src"

# Dead weight (#773: the download is as big as the app). Each one measured in the build's "App
# size" summary, and the smoke test reads a screenshot with OCR in the built app afterwards.
# - OpenCV's ffmpeg plugin (29 MB): only cv2.VideoCapture/VideoWriter load it; the app and
#   RapidOCR work on pictures. (opencv-python-headless would save nothing on Windows: its wheel
#   is the same size, there is no Qt in either.)
# - Pillow's AVIF codec (7.5 MB): line pictures are WebP and PNG.
# - NiceGUI's big JavaScript libraries for elements the app doesn't use (16 MB); a page loads
#   only the libraries of its own elements. tests/test_packaging.py fails when one gets used.
UNUSED_BINARIES = ("opencv_videoio_ffmpeg", "_avif.")
UNUSED_NICEGUI = ("plotly", "mermaid", "codemirror", "echart", "json_editor", "aggrid", "scene",
                  "leaflet", "xterm")

a = Analysis(
    [str(SRC / "yaptracker" / "__main__.py")],
    pathex=[str(SRC)],
    datas=[
        # NiceGUI serves its own JS/CSS from the package folder.
        (str(Path(nicegui.__file__).parent), "nicegui"),
        (str(SRC / "yaptracker" / "ui" / "static"), "yaptracker/ui/static"),
        (str(SRC / "yaptracker" / "data"), "yaptracker/data"),  # game lists (#276)
        (str(SRC / "yaptracker" / "ocr" / "models"), "yaptracker/ocr/models"),  # umlauts, #118
        # OCR models (.onnx) and config.yaml
        *collect_data_files("rapidocr_onnxruntime"),
    ],
    # All pick their modules at runtime via importlib; the Silly Lab's features find themselves
    # (#902), checked in the built app by the smoke test.
    hiddenimports=collect_submodules("uvicorn") + collect_submodules("engineio.async_drivers")
    + ["yaptracker.silly", *(f"yaptracker.silly.{f.stem}"
                             for f in sorted((SRC / "yaptracker" / "silly").glob("*.py"))
                             if f.stem != "__init__")]
    + ["yaptracker.tiktok_lab",  # the TikTok Lab's ideas find themselves too (#1064)
       *(f"yaptracker.tiktok_lab.{f.stem}"
         for f in sorted((SRC / "yaptracker" / "tiktok_lab").glob("*.py"))
         if f.stem != "__init__")],
    excludes=["PIL._avif"],  # Pillow's AVIF plugin copes without it (ImportError -> not supported)
)
a.binaries = [b for b in a.binaries if not Path(b[0]).name.lower().startswith(UNUSED_BINARIES)]
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="YapTracker",
    console=False,
    icon=str(SRC / "yaptracker" / "ui" / "static" / "yaptracker.ico"),
    # Who made it and which version (#738): an exe without one looks like packed malware.
    version=version_info(app_version()),
    upx=False,  # UPX-packed exes are flagged far more often (#738): keep it off
)
coll = COLLECT(exe, a.binaries, a.datas, upx=False, name="YapTracker")

# Licenses next to the exe: ours, the notices, and every bundled package's own license files.
APP = Path(DISTPATH) / "YapTracker"  # DISTPATH is injected by PyInstaller
for name in UNUSED_NICEGUI:  # the libraries only: the element's own small files stay
    library = APP / "_internal" / "nicegui" / "elements" / name / "dist"
    if not library.is_dir():
        raise SystemExit(f"{library} isn't there: NiceGUI moved it, look at UNUSED_NICEGUI again")
    shutil.rmtree(library)
for name in ("LICENSE", "THIRD_PARTY_NOTICES.md"):
    shutil.copy(ROOT / name, APP / name)
for dist in distributions():
    files = [f for f in dist.files or [] if f.name.upper().startswith(("LICENSE", "LICENCE", "COPYING", "NOTICE"))]
    for f in files:
        target = APP / "licenses" / dist.metadata["Name"] / f.name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(f.locate(), target)
