"""Update now starts the setup on its own (#773), with a stand-in. Windows only; CI runs it."""

import sys
import time
from pathlib import Path

import pytest

from yaptracker.update_download import run_setup

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="starts a Windows process")


def wait_for(path: Path, seconds: float = 60) -> str:
    deadline = time.monotonic() + seconds  # generous: CI runners are loaded
    while time.monotonic() < deadline:
        if path.exists() and path.read_text(encoding="ascii", errors="replace").strip():
            return path.read_text(encoding="ascii", errors="replace")
        time.sleep(0.2)
    raise AssertionError(f"{path} never appeared: the setup didn't start")


def test_the_setup_starts_detached_with_its_switches_and_a_clean_environment(tmp_path, monkeypatch):
    folder = tmp_path / "Yap Tracker-update"  # a space in the path, as in many user names
    folder.mkdir()
    setup = folder / "YapTracker-1.4.0-setup.cmd"
    said = folder / "said.txt"
    # What it was started with, and whether the frozen app's own variable came along.
    setup.write_text(
        f'@echo off\r\n> "{said}" echo %*^|pyi=%_PYI_APPLICATION_HOME_DIR%^|\r\n', encoding="ascii"
    )
    monkeypatch.setenv("_PYI_APPLICATION_HOME_DIR", "C:\\old\\app\\_internal")
    root = tmp_path / "Yap Tracker"

    run_setup(setup, root)  # returns at once: the app quits next

    told = wait_for(said)
    for switch in ("/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/RELAUNCH", "/UPDATE"):
        assert switch in told
    assert f"/DIR={root / 'app'}" in told  # where this YapTracker is installed
    assert f"/LOG={folder / 'setup.log'}" in told
    assert "|pyi=|" in told  # the YapTracker the setup starts comes up as a fresh one
