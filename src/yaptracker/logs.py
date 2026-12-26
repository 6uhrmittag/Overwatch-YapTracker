"""The app log (#98): data\\logs\\yaptracker.log, at most 5 files of 1 MB each.

The windowed exe has no console, so whatever goes to stdout/stderr (prints, uncaught
tracebacks, warnings) is routed into the same log. Only the main process writes it: the native
window's child process gets its own small window.log, new at every start, because Windows
can't rotate a file that another process holds open.
"""

import io
import logging
import multiprocessing.spawn
import os
import sys
from datetime import datetime
from logging.handlers import RotatingFileHandler
from pathlib import Path

from yaptracker import paths

MAX_BYTES = 1_000_000
BACKUPS = 4  # yaptracker.log + .1 ... .4 = 5 files
FORMAT = "%(asctime)s %(levelname)s %(name)s: %(message)s"


class ToLog(io.TextIOBase):
    """Stands in for the missing console: every complete line goes to a logger."""

    encoding = "utf-8"

    def __init__(self, logger: logging.Logger, level: int) -> None:
        super().__init__()
        self._logger, self._level = logger, level
        self._partial = ""
        self._busy = False

    def write(self, text: str) -> int:
        if self._busy:  # the log itself failed and reports that on stderr: don't loop
            return len(text)
        self._busy = True
        try:
            *lines, self._partial = (self._partial + text).split("\n")
            for line in lines:
                if line.strip():
                    self._logger.log(self._level, line.rstrip())
        finally:
            self._busy = False
        return len(text)

    def writable(self) -> bool:
        return True


def setup(argv: list[str] | None = None) -> None:
    folder = paths.log_file().parent
    folder.mkdir(parents=True, exist_ok=True)
    if multiprocessing.spawn.is_forking(sys.argv if argv is None else argv):
        if sys.stdout is None or sys.stderr is None:  # the native window's process, see above
            # the OCR child (#563) is started the same way: its own file, not the window's
            name = "ocr-child.log" if os.environ.get("YAPTRACKER_OCR_CHILD") else "window.log"
            if os.environ.get("YAPTRACKER_VOICE_CHILD"):  # the voice's process (#982)
                name = "voice-child.log"
            stream = open(folder / name, "w", encoding="utf-8", buffering=1)  # noqa: SIM115 - lives as long as the process
            sys.stdout = sys.stdout or stream
            sys.stderr = sys.stderr or stream
            if name == "window.log":  # when Python was up in it: a slow start shows (#877)
                print(f"{datetime.now():%Y-%m-%d %H:%M:%S} window process runs "
                      f"(pid {os.getpid()})", file=stream)  # fmt: skip
        return
    handler = RotatingFileHandler(
        paths.log_file(), maxBytes=MAX_BYTES, backupCount=BACKUPS, encoding="utf-8"
    )
    handler.setFormatter(logging.Formatter(FORMAT))
    root = logging.getLogger()
    root.addHandler(handler)
    root.setLevel(logging.INFO)
    if sys.stderr is not None:  # a console (--dev, python -m): warnings show there too
        console = logging.StreamHandler(sys.stderr)
        console.setLevel(logging.WARNING)
        console.setFormatter(logging.Formatter(FORMAT))
        root.addHandler(console)
    if sys.stdout is None:
        sys.stdout = ToLog(logging.getLogger("stdout"), logging.INFO)
    if sys.stderr is None:
        sys.stderr = ToLog(logging.getLogger("stderr"), logging.WARNING)


def folder_opens() -> bool:
    """Open logs / Open folder need Explorer, so Windows only."""
    return sys.platform == "win32"


def open_folder(folder: Path | None = None) -> None:
    """The log folder, or another one (debug samples), in Explorer."""
    folder = folder or paths.log_file().parent
    folder.mkdir(parents=True, exist_ok=True)
    os.startfile(folder)  # type: ignore[attr-defined]  # Windows only
