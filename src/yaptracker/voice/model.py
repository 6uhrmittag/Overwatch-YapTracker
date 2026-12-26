"""The voice model (#982): one fixed file from GitHub, fetched only on the user's click.

Supertonic 3 (int8), packed by sherpa-onnx: 129 MB, checked against its SHA-256 before it is
unpacked. It lands in the data folder (never in `app`: an update replaces that) and can be
deleted again. The download is `update_download.Download` (parts, stall check, resume, cancel)
with its own rule for where it may go: this one URL, and GitHub's release CDN it redirects to.
Nothing is sent but the request; no chat text ever leaves the PC for the voice.
"""

import contextlib
import logging
import shutil
import tarfile
import threading
import urllib.parse
import uuid
from collections.abc import Callable
from pathlib import Path

from yaptracker import paths, priority
from yaptracker.update_download import CDN, Download, Progress

log = logging.getLogger(__name__)

NAME = "sherpa-onnx-supertonic-3-tts-int8-2026-05-11"
URL = f"https://github.com/k2-fsa/sherpa-onnx/releases/download/tts-models/{NAME}.tar.bz2"
SIZE = 128_774_318
SHA256 = "82fa96f91c4ef8abaae3a14a3f4153facf88bed821d1f7331cec2700f432c427"
SOURCE = "github.com/k2-fsa/sherpa-onnx"
LICENSE_URL = "https://huggingface.co/Supertone/supertonic-3"  # the model's page names it
# What the engine reads; anything else in the archive stays packed (but its LICENSE comes along).
FILES = ("duration_predictor.int8.onnx", "text_encoder.int8.onnx", "vector_estimator.int8.onnx",
         "vocoder.int8.onnx", "tts.json", "unicode_indexer.bin", "voice.bin")  # fmt: skip
EXTRA = ("LICENSE",)
UNPACKED_LIMIT = 600_000_000  # far above the real ~135 MB: an archive that isn't ours stops here


def allowed(url: str, redirect: bool = False) -> bool:
    """Only the voice's own URL, over https; a redirect also to GitHub's release CDN."""
    parts = urllib.parse.urlsplit(url)
    if parts.scheme != "https" or parts.port not in (None, 443):
        return False
    if redirect:
        return (parts.hostname or "").lower() in CDN
    return url == URL


def folder() -> Path:
    """data\\voice: the archive while it downloads, and the unpacked model."""
    return paths.data_dir() / "voice"


def model_dir() -> Path:
    return folder() / "supertonic-3"


def installed(directory: Path | None = None) -> bool:
    directory = directory or model_dir()
    return all((directory / name).is_file() for name in FILES)


def size_on_disk(directory: Path | None = None) -> int:
    directory = directory or model_dir()
    with contextlib.suppress(OSError):
        return sum(f.stat().st_size for f in directory.iterdir() if f.is_file())
    return 0


def unpack(archive: Path, target: Path) -> None:
    """The model's files out of the archive into `target`, all or nothing: into a folder beside
    it first, moved into place once every file is there. Only plain files with the names we
    know, each straight into the folder whatever path the archive gives it."""
    fresh = target.with_name(f"{target.name}.{uuid.uuid4().hex[:8]}.new")
    fresh.mkdir(parents=True)
    try:
        total = 0
        with tarfile.open(archive, "r:bz2") as tar:
            for member in tar:
                name = member.name.rsplit("/", 1)[-1]
                if not member.isfile() or name not in FILES + EXTRA:
                    continue
                total += member.size
                if total > UNPACKED_LIMIT or (fresh / name).exists():
                    raise tarfile.TarError("not the archive that was expected")
                member.name = name
                tar.extract(member, fresh, filter="data")
        if not installed(fresh):
            raise tarfile.TarError("a file of the voice is missing")
        if target.exists():
            shutil.rmtree(target)
        fresh.replace(target)
    finally:
        shutil.rmtree(fresh, ignore_errors=True)


def clean(directory: Path | None = None) -> None:
    """What an earlier run left half done: archives, their parts, half-unpacked folders."""
    directory = directory or folder()
    try:
        entries = list(directory.iterdir())
    except OSError:
        return
    for entry in entries:
        if entry.name.endswith(".new") and entry.is_dir():
            shutil.rmtree(entry, ignore_errors=True)
        elif entry.name.startswith(NAME) and entry.is_file():
            with contextlib.suppress(OSError):
                entry.unlink()


class VoiceModel:
    """Get it, watch it arrive, delete it.

    state: "missing" | "downloading" | "unpacking" | "ready"; `problem` says in plain words why
    the last try didn't end in "ready"."""

    def __init__(
        self,
        directory: Callable[[], Path] = folder,
        url: str = URL,
        expect: int | None = SIZE,
        sha256: str | None = SHA256,
        allow: Callable[[str, bool], bool] | None = None,
        on_change: Callable[[], None] = lambda: None,
    ) -> None:
        self._directory, self._url, self._expect, self._sha256 = directory, url, expect, sha256
        self._allow, self.on_change = allow, on_change
        self._lock = threading.Lock()
        self._download: Download | None = None
        self._thread: threading.Thread | None = None
        self._busy: str | None = None  # "downloading" | "unpacking"
        self.problem: str | None = None

    @property
    def path(self) -> Path:
        return self._directory() / "supertonic-3"

    @property
    def state(self) -> str:
        busy = self._busy
        if busy:
            return busy
        return "ready" if installed(self.path) else "missing"

    def progress(self) -> Progress | None:
        download = self._download
        return download.progress() if download is not None else None

    def begin(self) -> None:
        """The user's click: download, check, unpack. Returns at once."""
        with self._lock:
            if self.state != "missing":
                return
            self.problem, self._busy = None, "downloading"
            directory = self._directory()
            clean(directory)
            self._download = Download(
                self._url, directory / f"{NAME}.tar.bz2", expect=self._expect,
                sha256=self._sha256, allow=self._allow or allowed,
            )  # fmt: skip
            self._thread = threading.Thread(
                target=self._run, args=(self._download,), name="voice download", daemon=True
            )
            self._thread.start()

    def _run(self, download: Download) -> None:
        log.info("voice: downloading the voice (%s)", self._url)
        try:
            download.run()
            if download.state == "failed":
                self.problem = f"The download failed: {download.error}."
            elif download.state == "done":
                self._busy = "unpacking"
                try:
                    with priority.lowest_for_now():  # ~20 s of one core: the game first
                        unpack(download.target, self.path)
                    log.info("voice: the voice is unpacked in %s", self.path)
                except (OSError, tarfile.TarError, EOFError) as error:
                    log.warning("voice: unpacking failed (%s: %s)", type(error).__name__, error)
                    self.problem = "The voice couldn't be unpacked. Is the disk full?"
                finally:
                    with contextlib.suppress(OSError):
                        download.target.unlink()
        except Exception:  # never stuck in "downloading"
            log.exception("voice: getting the voice failed unexpectedly")
            self.problem = "The download failed."
        finally:
            self._busy = None  # before anyone is told: they ask for the state
            self.on_change()

    def cancel(self) -> None:
        download = self._download
        if download is not None:
            download.cancel()

    def wait(self, timeout: float | None = None) -> bool:
        thread = self._thread
        if thread is not None:
            thread.join(timeout)
        return thread is None or not thread.is_alive()

    def delete(self) -> bool:
        """The model off the disk. The caller ends the voice's process first (Windows doesn't
        delete open files). False: something still holds a file; try again."""
        if self._busy:
            return False
        try:
            # Out of the way in one step, then deleted: a file that is still held leaves the
            # voice whole (and the button there), never half a voice that only looks missing.
            going = self.path.with_name(f"{self.path.name}.{uuid.uuid4().hex[:8]}.new")
            self.path.rename(going)
            shutil.rmtree(going, ignore_errors=True)  # what stays is swept by the next clean()
        except FileNotFoundError:
            pass  # gone already
        except OSError as error:
            log.warning("voice: can't delete %s (%s: %s)", self.path, type(error).__name__, error)
            self.problem = "The voice couldn't be deleted. Try again in a moment."
            return False
        log.info("voice: the voice is deleted")
        self.problem = None
        self.on_change()
        return True
