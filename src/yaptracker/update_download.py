"""Update now's download (#773): the new setup.exe, fetched by YapTracker itself.

Fast and stubborn, because one single connection to GitHub's release CDN can crawl for minutes
(2026-12-20: 0.1 MB/s) while a fresh one is quick. When the server knows the size and answers a
`Range: bytes=0-0` probe with 206, the file comes in PARTS ranged parts at once; otherwise as
one stream. Every part watches itself: less than STALL_BYTES in STALL_S seconds and it drops that
connection and carries on from its bytes on disk with `Range: bytes=<done>-`, up to TRIES times.
Every request starts again from the release's own URL: its redirect target is signed and expires.
A 200 where a 206 was asked for starts that part over.

Only this repo's release downloads on github.com, and from there only GitHub's release CDN (CDN),
https only: the hosts update.ps1 talks to, nothing new. Nothing is sent but the requests. The file
is run afterwards, so its size and, when the release list names one, its SHA-256 are checked.

Its own threads, never the UI's or the reader's. Cancel and every failure delete the temp file.
"""

import contextlib
import errno
import fnmatch
import hashlib
import http.client
import json
import logging
import os
import re
import subprocess
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from collections import deque
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from pathlib import Path

from yaptracker import updates
from yaptracker.updates import REPO, UpdateCheck, install_root, version

log = logging.getLogger(__name__)

PARTS = 4
TRIES = 5  # connections per part, the first one included
STALL_S = 15.0
STALL_BYTES = 1024 * 1024  # less than this in STALL_S: a slow line, reconnect
PAUSE_S = 1.0  # before the next try, doubled each time (at most 8 s): a short drop gets over
SPEED_S = 3.0  # the speed shown is that of the last seconds, so a crawl shows right away
CHUNK = 256 * 1024  # asked for per read; what one read of the socket brings is less
SMALLEST_PART = 64 * 1024  # a file under PARTS of these comes as one stream
RELEASES = f"/{REPO}/releases/download/"  # on github.com: where every request starts
CDN = ("objects.githubusercontent.com", "release-assets.githubusercontent.com")  # it sends on here
OURS = "YapTracker-*-setup.exe*"  # what clean() may delete: setups and their unfinished parts
AGENT = "YapTracker"
CONTENT_RANGE = re.compile(r"bytes (\d+)-(\d+)/(\d+|\*)")


class DownloadError(Exception):
    """Why the download failed, in plain words for the app: "Download failed: <this>."."""


class _Cancelled(Exception):
    pass


class _Slow(Exception):
    """The watchdog: this connection crawls."""


def folder() -> Path:
    """%TEMP%\\YapTracker-update: where the setup lands (never the app or the data folder)."""
    return Path(tempfile.gettempdir()) / "YapTracker-update"


def allowed(url: str, redirect: bool = False) -> bool:
    """Only a release download of this repo on github.com, over https; a redirect also to
    GitHub's release CDN. Nothing else (CLAUDE.md: local-only), and nowhere anyone can upload."""
    parts = urllib.parse.urlsplit(url)
    host = (parts.hostname or "").lower()
    if parts.scheme != "https" or parts.port not in (None, 443):
        return False
    if redirect and host in CDN:
        return True
    return host == "github.com" and parts.path.startswith(RELEASES) and ".." not in parts.path


def clean(directory: Path, keep: Path | None = None) -> None:
    """Old downloads go: a setup that was used, or the rest of one that never finished. Only
    files named like ours, whatever else is in the folder."""
    try:
        files = list(directory.iterdir())
    except OSError:
        return
    for file in files:
        if file != keep and fnmatch.fnmatch(file.name, OURS) and file.is_file():
            with contextlib.suppress(OSError):
                file.unlink()


@dataclass
class Progress:
    done: int
    total: int | None  # None: the server didn't say
    speed: float  # bytes a second, over the last SPEED_S
    reconnects: int  # connections dropped for being slow or broken, so far
    parts: int


@dataclass
class _Part:
    start: int
    end: int | None  # the last byte, inclusive; None: to the end of a file of unknown size
    done: int = 0

    @property
    def length(self) -> int | None:
        return None if self.end is None else self.end - self.start + 1


def _split(total: int | None, count: int) -> list[_Part]:
    """The file in `count` parts of about the same size; one part when it's small or its size
    isn't known."""
    if not total or count < 2 or total < count * SMALLEST_PART:
        return [_Part(0, total - 1 if total else None)]
    edges = [i * (total // count) for i in range(count)] + [total]
    return [_Part(edges[i], edges[i + 1] - 1) for i in range(count)]


@contextlib.contextmanager
def _writing(file: Path) -> Iterator[None]:
    """The disk's errors aren't the line's: said as what they are, and never tried again."""
    try:
        yield
    except OSError as error:
        log.warning("update: can't write %s (%s: %s)", file, type(error).__name__, error)
        full = error.errno == errno.ENOSPC
        raise DownloadError("the disk is full" if full else "the file can't be saved") from error


def _reason(error: BaseException) -> str:
    if isinstance(error, DownloadError):
        return str(error)
    if isinstance(error, urllib.error.HTTPError):
        return f"GitHub answered {error.code}"
    if isinstance(error, _Slow | TimeoutError):
        return "the connection is too slow"
    if isinstance(error, urllib.error.URLError) and isinstance(error.reason, TimeoutError):
        return "the connection is too slow"
    if isinstance(error, urllib.error.URLError):
        return "no connection"
    return "the connection broke"


class Download:
    """One download of `url` into `target`. start() returns at once; watch state and progress().

    state: "running" -> "done" (the file is at `target`, complete) | "failed" (`error` says why)
    | "cancelled". Anything but "done" leaves nothing of this download behind. Pass `expect`
    (and `sha256`) from the release list: without a size from anywhere, a stream that ends
    early can't be told from a whole file."""

    def __init__(
        self,
        url: str,
        target: Path,
        *,
        expect: int | None = None,
        sha256: str | None = None,
        parts: int = PARTS,
        tries: int = TRIES,
        stall_s: float = STALL_S,
        stall_bytes: int = STALL_BYTES,
        pause_s: float = PAUSE_S,
        allow: Callable[[str, bool], bool] = allowed,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.url, self.target = url, target
        # Its own name: a cancelled download still winding down never touches the next one's file.
        self.partial = target.with_name(f"{target.name}.{uuid.uuid4().hex[:8]}.part")
        self._expect = expect  # the size the release list names, when it does
        self._sha256 = sha256.lower() if sha256 else None
        self._pause_s = pause_s
        self._want, self._tries = max(1, parts), max(1, tries)
        self._stall_s, self._stall_bytes = stall_s, stall_bytes
        self._allow, self._clock = allow, clock
        self._lock = threading.Lock()
        self._stop = threading.Event()  # cancelled, or one part failed: the others stop too
        self._cancelled = False
        self._thread: threading.Thread | None = None
        self._parts: list[_Part] = []
        self._total: int | None = None
        self._samples: deque[tuple[float, int]] = deque()
        self._reconnects = 0
        self._failure: BaseException | None = None
        self.state = "running"
        self.error: str | None = None

        allow_url = allow

        class Redirects(urllib.request.HTTPRedirectHandler):
            def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: ANN001
                if not allow_url(newurl, True):
                    raise DownloadError("the download was sent somewhere unexpected")
                return super().redirect_request(req, fp, code, msg, headers, newurl)

        self._opener = urllib.request.build_opener(Redirects)

    # From outside --------------------------------------------------------------------------

    def start(self) -> None:
        self._thread = threading.Thread(target=self.run, name="update download", daemon=True)
        self._thread.start()

    def cancel(self) -> None:
        """Returns at once; the connections end within STALL_S and the temp files go then."""
        self._cancelled = True
        self._stop.set()

    @property
    def cancelled(self) -> bool:
        """Cancel was asked for (state follows once the connections have ended)."""
        return self._cancelled

    def wait(self, timeout: float | None = None) -> bool:
        if self._thread is not None:
            self._thread.join(timeout)
        return self.state != "running"

    def progress(self) -> Progress:
        with self._lock:
            done = sum(p.done for p in self._parts)
            now = self._clock()
            self._forget(now)
            speed = 0.0
            if self._samples:
                at, then = self._samples[0]
                speed = max(0.0, (done - then) / max(now - at, 0.001))
            return Progress(done, self._total, speed, self._reconnects, len(self._parts) or 1)

    # The work ------------------------------------------------------------------------------

    def run(self) -> None:
        """The whole download, in the calling thread (start() gives it its own)."""
        try:
            self._download()
        except _Cancelled:
            self._end("cancelled", None)
        except Exception as error:
            if not isinstance(error, DownloadError | OSError | http.client.HTTPException):
                log.exception("update: download failed unexpectedly")
            self._end("failed", _reason(error))
        else:
            self._end("done", None)

    def _end(self, state: str, error: str | None) -> None:
        if self._cancelled and state != "done":
            state, error = "cancelled", None
        if state != "done":  # only what this download made: `target` exists only when done
            with contextlib.suppress(OSError):
                self.partial.unlink()
        self.error = error
        self.state = state  # last: whoever sees it finds everything else in place
        log.info("update: download %s%s", state, f" ({error})" if error else "")

    def _download(self) -> None:
        if not self._allow(self.url, False):
            raise DownloadError("the download isn't on GitHub")
        ranged, total = self._probe()
        if self._expect and total is not None and total != self._expect:
            raise DownloadError("the file on GitHub has an unexpected size")
        parts = _split(total, self._want if ranged else 1)
        count = len(parts)
        with self._lock:
            self._total, self._parts = total, parts
            self._samples.append((self._clock(), 0))
        with _writing(self.partial):
            self.target.parent.mkdir(parents=True, exist_ok=True)
            with open(self.partial, "wb") as file:
                if total:
                    file.truncate(total)  # every part writes at its own place
        log.info("update: downloading %s, %s bytes in %d part(s)", self.target.name,
                 total if total is not None else "?", count)  # fmt: skip
        workers = []
        for i, part in enumerate(self._parts):
            name = f"update download {i + 1}"
            workers.append(
                threading.Thread(target=self._work, args=(part, ranged), daemon=True, name=name)
            )
        for worker in workers:
            worker.start()
        for worker in workers:
            worker.join()
        if self._cancelled:
            raise _Cancelled
        if self._failure is not None:
            raise self._failure
        done = sum(p.done for p in self._parts)
        size = self.partial.stat().st_size
        wanted = self._total if self._total is not None else self._expect
        if size != done or (wanted is not None and size != wanted):
            raise DownloadError("the file arrived incomplete")
        if self._expect and size != self._expect:
            raise DownloadError("the file on GitHub has an unexpected size")
        if self._sha256:
            digest = hashlib.sha256()
            with open(self.partial, "rb") as file:
                while block := file.read(1024 * 1024):
                    digest.update(block)
            if digest.hexdigest() != self._sha256:
                raise DownloadError("the file isn't the one GitHub lists")
        with _writing(self.target):
            os.replace(self.partial, self.target)
        clean(self.target.parent, keep=self.target)

    def _pause(self, failed: int) -> bool:
        """Wait before the next try; True when the download was stopped meanwhile."""
        return self._stop.wait(min(8 * self._pause_s, self._pause_s * 2 ** max(0, failed - 1)))

    def _probe(self) -> tuple[bool, int | None]:
        """(ranges work, the file's size or None). One byte asked for: 206 with the whole size
        in Content-Range means parts are possible; a 200 means one stream."""
        error: BaseException | None = None
        for attempt in range(self._tries):
            if self._stop.is_set() or (attempt and self._pause(attempt)):
                raise _Cancelled
            try:
                with self._open("bytes=0-0") as response:
                    if response.status == 206:
                        match = CONTENT_RANGE.fullmatch(response.headers.get("Content-Range", ""))
                        if match and match[3] != "*":
                            return True, int(match[3])
                        return False, None
                    length = response.headers.get("Content-Length")
                    return False, int(length) if length and length.isdigit() else None
            except urllib.error.HTTPError as http_error:
                if http_error.code < 500:
                    raise
                error = http_error
            except (OSError, http.client.HTTPException) as broken:
                error = broken
        assert error is not None
        raise error

    def _open(self, byte_range: str | None) -> http.client.HTTPResponse:
        headers = {"User-Agent": AGENT}
        if byte_range:
            headers["Range"] = byte_range
        request = urllib.request.Request(self.url, headers=headers)
        return self._opener.open(request, timeout=self._stall_s)

    def _work(self, part: _Part, ranged: bool) -> None:
        """One part, start to end, over as many connections as it takes. TRIES in a row that
        get the part less than STALL_BYTES further each and it gives up; one that got somewhere
        renews them, so a long download may hit a slow connection more often than that. Further
        than it ever was: a server that makes it start over each time doesn't count."""
        try:
            failed = best = 0
            while True:
                problem: BaseException
                try:
                    self._stream(part, ranged, failed + 1 >= self._tries)
                    return
                except urllib.error.HTTPError as error:
                    if error.code < 500:
                        raise
                    problem = error
                except (_Slow, OSError, http.client.HTTPException) as error:
                    problem = error
                if self._stop.is_set():
                    return
                failed = 0 if part.done - best >= self._stall_bytes else failed + 1
                best = max(best, part.done)
                if failed >= self._tries:
                    raise problem
                with self._lock:
                    self._reconnects += 1
                log.info("update: slow or broken connection (%s) at %d of part %d-%s, "
                         "reconnecting (%d/%d)", type(problem).__name__, part.done, part.start,
                         part.end, failed + 1, self._tries)  # fmt: skip
                if failed and self._pause(failed):
                    return
        except BaseException as error:
            with self._lock:
                if self._failure is None:
                    self._failure = error
            self._stop.set()

    def _stream(self, part: _Part, ranged: bool, last: bool) -> None:
        """One connection: from the part's bytes on disk to its end. Raises when it breaks,
        stalls or crawls; returns when the part is complete."""
        if self._stop.is_set() or part.done == part.length:
            return
        asked = None
        if ranged or part.done:
            at = part.start + part.done
            asked = f"bytes={at}-{'' if part.end is None else part.end}"
        with contextlib.ExitStack() as stack:
            response = stack.enter_context(self._open(asked))
            with _writing(self.partial):  # unbuffered: a full disk shows at the write itself
                file = stack.enter_context(open(self.partial, "r+b", buffering=0))
            skip = 0
            if response.status == 206:
                match = CONTENT_RANGE.fullmatch(response.headers.get("Content-Range", ""))
                if not asked or not match or int(match[1]) != part.start + part.done:
                    raise http.client.HTTPException("not the range that was asked for")
            elif response.status == 200:
                # The whole file from its first byte: this part starts over, and takes its own
                # bytes out of it.
                length = response.headers.get("Content-Length")
                with self._lock:
                    part.done = 0
                    if part.end is None and length and length.isdigit() and int(length):
                        # No size until now: this answer's own, so an early end is noticed.
                        part.end = int(length) - 1
                        self._total = int(length)
                skip = part.start
            else:
                raise http.client.HTTPException(f"HTTP {response.status}")
            with _writing(self.partial):
                file.seek(part.start + part.done)
            since, lately = self._clock(), 0
            while part.length is None or part.done < part.length:
                if self._stop.is_set():
                    return
                data = response.read1(CHUNK)
                if not data:
                    break
                lately += len(data)
                if skip:
                    cut = min(skip, len(data))
                    skip -= cut
                    data = data[cut:]
                if part.length is not None:
                    data = data[: part.length - part.done]
                if data:
                    with _writing(self.partial):
                        file.write(data)
                    self._add(part, len(data))
                now = self._clock()
                if now - since >= self._stall_s:
                    # The last connection may crawl on as long as anything arrives: a slow
                    # line still gets its update. Nothing at all ends in the socket's timeout.
                    if lately < self._stall_bytes and not last:
                        raise _Slow
                    since, lately = now, 0
            if part.length is not None and part.done < part.length:
                raise http.client.IncompleteRead(b"", part.length - part.done)

    def _add(self, part: _Part, count: int) -> None:
        with self._lock:
            part.done += count
            now = self._clock()
            self._samples.append((now, sum(p.done for p in self._parts)))
            self._forget(now)

    def _forget(self, now: float) -> None:
        """Keep the samples of the last SPEED_S, and one from just before."""
        while len(self._samples) > 1 and now - self._samples[1][0] >= SPEED_S:
            self._samples.popleft()


# Update now: download, then the setup ------------------------------------------------------

SETUP_FLAGS = ("/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/RELAUNCH", "/UPDATE")
# What packaging/yaptracker.iss says when it doesn't go through: the reason in its log.
SETUP_SAID = ("Kept YapTracker", "Couldn't move the old YapTracker", "Could not start the new",
              "installs only into", "couldn't be put back")  # fmt: skip
INNO_TIME = re.compile(r"^\d{4}-\d\d-\d\d \d\d:\d\d:\d\d\.\d+\s+")


def setup_command(setup: Path, root: Path) -> list[str]:
    """The setup, silent: no window, no questions, and /RELAUNCH so it starts YapTracker again
    (packaging/yaptracker.iss), the old one if it doesn't go through. /UPDATE: this app already
    found the version newer (#515's order, which the setup can't see). /DIR: where this
    YapTracker is installed. Its log lands next to the download."""
    return [str(setup), *SETUP_FLAGS, f"/DIR={root / 'app'}", f"/LOG={setup.parent / 'setup.log'}"]


def run_setup(setup: Path, root: Path) -> None:
    """Start the setup on its own (no console, not a child that dies with the app); the caller
    quits YapTracker next. Raises when it can't start: then YapTracker just keeps running."""
    # The frozen app's own variables (PyInstaller's _PYI_*) stay here: the setup hands its
    # environment on to the YapTracker it starts, which must come up as a fresh one.
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith(("_PYI_", "_MEIPASS"))}
    flags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(
        subprocess, "CREATE_NEW_PROCESS_GROUP", 0
    )
    subprocess.Popen(
        setup_command(setup, root),
        cwd=str(setup.parent),
        env=env,
        creationflags=flags,
        close_fds=True,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    log.info("update: Update now, %s started for %s, quitting", setup.name, root)


def _setup_reason(setup_log: Path) -> str | None:
    """What the setup said when it didn't go through, from its log; None when it didn't say."""
    try:
        lines = setup_log.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return None
    for line in reversed(lines):
        for said in SETUP_SAID:
            if said in line:
                return INNO_TIME.sub("", line[line.index(said) :]).strip()[:200]
    return None


def after_setup(installed: str, tried: Path, setup_log: Path) -> str | None:
    """The first start after Update now ran a setup: None when it went through (or none ran),
    else what to say. Read once: the record goes either way."""
    try:
        record = json.loads(tried.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    with contextlib.suppress(OSError):
        tried.unlink()
    to = record.get("to") if isinstance(record, dict) else None
    if not isinstance(to, str) or version(to) is None or version(to) == version(installed):
        return None
    log.info("update: the setup for %s didn't go through, still v%s", to, installed)
    text = f"The update to {to} didn't go through: you still have v{installed.lstrip('v')}."
    reason = _setup_reason(setup_log)
    return f"{text} The setup said: {reason}" if reason else text


def _cant_start(error: BaseException) -> str:
    if isinstance(error, FileNotFoundError):
        return "the setup.exe is gone (a virus scanner?)"
    if isinstance(error, PermissionError):
        return "Windows didn't let it start (a virus scanner?)"
    return str(error) if isinstance(error, RuntimeError) else "Windows didn't start it"


class Updater:
    """Update now (#773), one for the whole app (runtime.updater): every Update now button shows
    and drives the same download.

    state: "idle" | "downloading" | "ready" (the setup is here) | "failed" (`problem` says why)
    | "installing" (the setup runs, YapTracker is about to quit). `before`: the last Update now
    didn't go through (after_setup), said until the next click."""

    def __init__(
        self,
        check: UpdateCheck,
        root: Callable[[], Path | None] = install_root,
        directory: Callable[[], Path] = folder,
        start: Callable[[Path, Path], None] = run_setup,
        make: Callable[..., Download] = Download,
        tried: Path | None = None,
        cannot: Callable[[], str | None] | None = None,  # None: updates.cannot_update_now
    ) -> None:
        self._check, self._root, self._directory = check, root, directory
        self._start, self._make, self._cannot = start, make, cannot
        self._tried = tried  # what the setup was run for, read at the next start (after_setup)
        self.before: str | None = None
        self._lock = threading.Lock()
        self._auto = False  # the download just ended: may it restart by itself?
        self.download: Download | None = None
        self.tag: str | None = None  # the version being fetched
        self.error: str | None = None
        self.installing = False

    @property
    def state(self) -> str:
        if self.installing:
            return "installing"
        download = self.download
        if download is None or download.cancelled:
            return "failed" if self.error else "idle"
        if download.state == "running":
            return "downloading"
        if download.state == "failed":
            return "failed"
        if download.state == "done" and self._still_wanted():
            return "ready"
        return "idle"  # a check found something else to get meanwhile

    def _still_wanted(self) -> bool:
        """The setup that's here stays ready unless a check that worked found another version
        to get (or none, e.g. test versions switched off); a failed check (offline) is no news."""
        found = self._check.found
        return found is None or found.error is not None or found.newest == self.tag

    @property
    def problem(self) -> str | None:
        """Why it failed, as a sentence for the app; None when it didn't."""
        if self.state != "failed":
            return None
        if self.error:
            return self.error
        why = self.download.error if self.download is not None else None
        return f"Download failed: {why or 'no idea why'}."

    def progress(self) -> Progress | None:
        return self.download.progress() if self.download is not None else None

    def begin(self) -> None:
        """Update now, or Try again: start the download unless one runs or is ready."""
        with self._lock:
            if self.state in ("downloading", "ready", "installing"):
                return
            found = self._check.found
            setup = found.setup if found is not None else None
            self.download, self.error, self._auto, self.before = None, None, False, None
            if found is None or not found.newest:
                self.error = "Download failed: no newer version."
            elif setup is None:
                self.error = f"Download failed: {found.newest} has no setup.exe."
            else:
                self.tag = found.newest
                self.download = self._make(
                    setup.url, self._directory() / setup.name, expect=setup.size,
                    sha256=setup.sha256)  # fmt: skip
                self._auto = True
                self.download.start()

    def cancel(self) -> None:
        with self._lock:
            if self.state == "downloading" and self.download is not None:
                self.download.cancel()

    def restart_by_itself(self, in_match: bool) -> bool:
        """Asked once the setup is ready: True one single time, and only outside a match. In a
        match the restart waits for a click ("Restart to update"): it costs a moment of chat."""
        with self._lock:
            if self.state != "ready" or not self._auto:
                return False
            self._auto = False
            return not in_match

    def install(self) -> None:
        """Run the setup; the caller quits YapTracker next. Raises when it can't start: then the
        state is "failed" (Try again downloads it anew), or stays as it was when not ready."""
        with self._lock:
            download = self.download
            if self.state != "ready" or download is None:
                raise RuntimeError("the setup isn't here yet")
            try:
                root = self._root()
                why = self._cannot() if self._cannot else updates.cannot_update_now()
                if root is None or why:
                    raise RuntimeError(why or "this isn't an installed YapTracker")
                self._start(download.target, root)
            except Exception as error:
                log.warning("update: the setup didn't start (%s: %s)", type(error).__name__, error)
                self.download, self._auto = None, False
                self.error = f"The setup couldn't start: {_cant_start(error)}."
                raise
            self.installing = True
            self._remember()

    def _remember(self) -> None:
        """For the next start: was it the new version? (after_setup)"""
        if self._tried is None:
            return
        record = {"from": self._check.installed, "to": self.tag, "at": time.time()}
        try:
            self._tried.parent.mkdir(parents=True, exist_ok=True)
            self._tried.write_text(json.dumps(record), encoding="utf-8")
        except OSError as error:
            log.warning("update: couldn't note the update (%s)", error)

    def stop(self) -> None:
        """The app closes: a running download ends and takes its temp file along."""
        if self.download is not None and self.download.state == "running":
            self.download.cancel()
