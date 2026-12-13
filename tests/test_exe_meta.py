"""YapTracker.exe's version resource and the check on the built exe (#738, packaging/exe_meta.py).

The version numbers are checked everywhere; writing a resource into a real exe and reading it
back needs PyInstaller and pefile, so on Windows only (ci.yml's Windows tests).
"""

import importlib.util
import shutil
from pathlib import Path

import pytest

from yaptracker._version import __version__

SCRIPT = Path(__file__).resolve().parent.parent / "packaging" / "exe_meta.py"
_spec = importlib.util.spec_from_file_location("exe_meta", SCRIPT)
exe_meta = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(exe_meta)

VERSION = "1.4.0-pre.900+pr12"


@pytest.mark.parametrize(
    ("version", "numbers"),
    [
        ("1.4.0-pre.900+pr12", (1, 4, 0, 900)),  # a PR build
        ("1.4.0-pre.900", (1, 4, 0, 900)),  # a test version
        ("1.4.0", (1, 4, 0, 0)),  # a stable release
        ("0.5.327", (0, 5, 327, 0)),  # before v1.0.0
        ("0.0.0.dev0", (0, 0, 0, 0)),  # a local build
    ],
)
def test_numbers_as_ci_gives_the_setup(version, numbers):
    assert exe_meta.numeric_version(version) == numbers


def test_the_version_comes_from_the_app():
    assert exe_meta.app_version() == __version__


def test_the_texts_say_who_and_which_version():
    texts = exe_meta.strings(VERSION)
    assert texts["FileVersion"] == "1.4.0.900"
    assert texts["ProductVersion"] == VERSION
    assert texts["OriginalFilename"] == "YapTracker.exe"
    assert texts["ProductName"] == "YapTracker"
    assert texts["CompanyName"] == "6uhrmittag"


def _bootloader(tmp_path: Path) -> Path:
    """A copy of PyInstaller's windowed bootloader: a real exe without our version resource.
    Only where PyInstaller has the Windows one, so on Windows."""
    pyinstaller = pytest.importorskip("PyInstaller")
    pytest.importorskip("pefile")
    runw = Path(pyinstaller.__file__).parent / "bootloader" / "Windows-64bit-intel" / "runw.exe"
    if not runw.is_file():
        pytest.skip("no Windows bootloader here")
    return Path(shutil.copy(runw, tmp_path / "YapTracker.exe"))


def test_an_exe_without_it_is_caught(tmp_path):
    exe = _bootloader(tmp_path)
    found = exe_meta.problems(exe, VERSION, "1.4.0.900")
    assert found
    assert not [p for p in found if "UPX" in p or "writable" in p]


def test_written_into_an_exe_it_reads_back(tmp_path):
    exe = _bootloader(tmp_path)
    from PyInstaller.utils.win32 import versioninfo

    versioninfo.write_version_info_to_executable(str(exe), exe_meta.version_info(VERSION))
    assert exe_meta.problems(exe, VERSION, "1.4.0.900") == []
    assert exe_meta.problems(exe, VERSION, "1.4.0.901") == [
        "file version is 1.4.0.900, not 1.4.0.901",
        "product version is 1.4.0.900, not 1.4.0.901",
        "FileVersion is '1.4.0.900', not '1.4.0.901'",
    ]
    assert exe_meta.main([str(exe), VERSION, "1.4.0.900"]) == 0
