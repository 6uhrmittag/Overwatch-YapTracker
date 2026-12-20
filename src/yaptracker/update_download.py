"""Update now's download (#773): the new setup.exe, fetched by YapTracker itself.

Fast and stubborn, because one single connection to GitHub's release CDN can crawl for minutes
(2026-12-20: 0.1 MB/s) while a fresh one is quick. When the server knows the size and answers a
`Range: bytes=0-0` probe with 206, the file comes in PARTS ranged parts at once; otherwise as
one stream. Every part watches itself: less than STALL_BYTES in STALL_S seconds and it drops that
connection and carries on from its bytes on disk with `Range: bytes=<done>-`, up to TRIES times.
Every request starts again from the release's own URL: its redirect target is signed and expires.
A 200 where a 206 was asked for starts that part over.

Only github.com and its release CDN (HOSTS), https only, redirects included: the hosts update.ps1
talks to, nothing new. Nothing is sent but the requests.

Its own threads, never the UI's or the reader's. Cancel and every failure delete the temp files.
"""

import contextlib
import http.client
import logging
import os
import re
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

log = logging.getLogger(__name__)

PARTS = 4
TRIES = 5  # connections per part, the first one included
STALL_S = 15.0
STALL_BYTES = 1024 * 1024  # less than this in STALL_S: a slow line, reconnect
SPEED_S = 3.0  # the speed shown is that of the last seconds, so a crawl shows right away
CHUNK = 256 * 1024  # asked for per read; what one read of the socket brings is less
SMALLEST_PART = 64 * 1024  # a file under PARTS of these comes as one stream
HOSTS = ("github.com", "githubusercontent.com")  # release downloads redirect to the second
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


def allowed(url: str) -> bool:
    """github.com and its release CDN over https, nothing else (CLAUDE.md: local-only)."""
    parts = urllib.parse.urlsplit(url)
    host = (parts.hostname or "").lower()
    return parts.scheme == "https" and any(host == h or host.endswith("." + h) for h in HOSTS)


def clean(directory: Path, keep: Path | None = None) -> None:
    """Old downloads go: a setup that was used, or the rest of one that never finished."""
    try:
        files = list(directory.iterdir())
    except OSError:
        return
    for file in files:
        if file != keep and file.is_file():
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
    | "cancelled". Anything but "done" leaves no file behind."""

    def __init__(
        self,
        url: str,
        target: Path,
        *,
        expect: int | None = None,
        parts: int = PARTS,
        tries: int = TRIES,
        stall_s: float = STALL_S,
        stall_bytes: int = STALL_BYTES,
        allow: Callable[[str], bool] = allowed,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.url, self.target = url, target
        self.partial = target.with_name(target.name + ".part")
        self._expect = expect  # the size the release list names, when it does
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
                if not allow_url(newurl):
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
        if state != "done":
            for file in (self.partial, self.target):
                with contextlib.suppress(OSError):
                    file.unlink()
        self.error = error
        self.state = state  # last: whoever sees it finds everything else in place
        log.info("update: download %s%s", state, f" ({error})" if error else "")

    def _download(self) -> None:
        if not self._allow(self.url):
            raise DownloadError("the download isn't on GitHub")
        self.target.parent.mkdir(parents=True, exist_ok=True)
        clean(self.target.parent)
        ranged, total = self._probe()
        if self._expect and total is not None and total != self._expect:
            raise DownloadError("the file on GitHub has an unexpected size")
        parts = _split(total, self._want if ranged else 1)
        count = len(parts)
        with self._lock:
            self._total, self._parts = total, parts
            self._samples.append((self._clock(), 0))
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
        wanted = total if total is not None else self._expect
        if size != done or (wanted is not None and size != wanted):
            raise DownloadError("the file arrived incomplete")
        os.replace(self.partial, self.target)

    def _probe(self) -> tuple[bool, int | None]:
        """(ranges work, the file's size or None). One byte asked for: 206 with the whole size
        in Content-Range means parts are possible; a 200 means one stream."""
        error: BaseException | None = None
        for _ in range(self._tries):
            if self._stop.is_set():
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
        """One part, start to end, over as many connections as it takes (at most TRIES)."""
        try:
            for attempt in range(1, self._tries + 1):
                last = attempt == self._tries
                try:
                    self._stream(part, ranged, last)
                    return
                except urllib.error.HTTPError as error:
                    if error.code < 500 or last:
                        raise
                    why = f"HTTP {error.code}"
                except (_Slow, OSError, http.client.HTTPException) as error:
                    if last:
                        raise
                    why = type(error).__name__
                if self._stop.is_set():
                    return
                with self._lock:
                    self._reconnects += 1
                log.info("update: slow or broken connection (%s) at %d of part %d-%s, "
                         "reconnecting (%d/%d)", why, part.done, part.start, part.end,
                         attempt + 1, self._tries)  # fmt: skip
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
        with self._open(asked) as response, open(self.partial, "r+b") as file:
            skip = 0
            if response.status == 206:
                match = CONTENT_RANGE.fullmatch(response.headers.get("Content-Range", ""))
                if not asked or not match or int(match[1]) != part.start + part.done:
                    raise http.client.HTTPException("not the range that was asked for")
            elif response.status == 200:
                # The whole file from its first byte: this part starts over, and takes its own
                # bytes out of it.
                with self._lock:
                    part.done = 0
                skip = part.start
            else:
                raise http.client.HTTPException(f"HTTP {response.status}")
            file.seek(part.start + part.done)
            since, got = self._clock(), 0
            while part.length is None or part.done < part.length:
                if self._stop.is_set():
                    return
                data = response.read1(CHUNK)
                if not data:
                    break
                got += len(data)
                if skip:
                    cut = min(skip, len(data))
                    skip -= cut
                    data = data[cut:]
                if part.length is not None:
                    data = data[: part.length - part.done]
                if data:
                    file.write(data)
                    self._add(part, len(data))
                now = self._clock()
                if now - since >= self._stall_s:
                    # The last connection may crawl on as long as anything arrives: a slow
                    # line still gets its update. Nothing at all ends in the socket's timeout.
                    if got < self._stall_bytes and not last:
                        raise _Slow
                    since, got = now, 0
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
