"""The app window's start, watched (#877).

NiceGUI opens the window (pywebview, WebView2) in a process of its own and only ever asks one
thing of it: does it still live? A process that hangs went unnoticed (2026-12-22: 6.5 minutes
without a window while Windows was out of memory, not a line in the log), and one that died
while starting looked like "the user closed the window": the whole app ended, recording too.

`Window` stands in for that process towards NiceGUI. It starts the real one, logs every step,
and when no page has loaded after `TIMEOUT_S` (or the process died) it tries once more, then
says so in a plain Windows message that needs no WebView2. Recording goes on all the while: to
NiceGUI the window "lives" until a window that really opened is closed.
"""

import logging
import shutil
import sys
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass

from yaptracker import paths, priority

log = logging.getLogger(__name__)
TIMEOUT_S = 60.0  # a start takes 3 s, the slowest of 31 in the logs 16 s
POLL_S = 0.5
UP_S = 120.0  # a page asked for is taken as up after this, connected or not
TEND_S = 5.0  # how often a starting window's new WebView2 processes are looked after (#896)
TRIES = 2
LOW_COMMIT = 3 * 2**30  # 2026-12-22: 1-2 GB left of 93
_GB = 2**30
TITLE = "A word from YapTracker"
NO_WINDOW = "YapTracker is recording, but its window couldn't open."
LOW_MEMORY = " Your PC is low on memory. Close some apps, then open YapTracker again."
TRY_AGAIN = " Open YapTracker again to try once more."


@dataclass(frozen=True)
class Memory:
    """Free and total, in bytes. Commit is what Windows can still promise to programs (RAM plus
    page file): when that runs out, starting anything fails, however much RAM is free."""

    commit_free: int
    commit_total: int
    ram_free: int
    disk_free: int | None = None  # where the data is; a full disk keeps the page file small

    @property
    def low(self) -> bool:
        return self.commit_free < LOW_COMMIT

    def __str__(self) -> str:
        disk = "" if self.disk_free is None else f", disk {self.disk_free / _GB:.1f} GB"
        return (f"commit {self.commit_free / _GB:.1f} of {self.commit_total / _GB:.1f} GB, "
                f"RAM {self.ram_free / _GB:.1f} GB{disk}")  # fmt: skip


def memory() -> Memory | None:
    """What's free right now; None off Windows or when Windows doesn't say."""
    if sys.platform != "win32":
        return None
    import ctypes
    from ctypes import wintypes

    class Status(ctypes.Structure):
        _fields_ = [("length", wintypes.DWORD), ("load", wintypes.DWORD)] + [
            (name, ctypes.c_ulonglong)
            for name in ("ram_total", "ram_free", "commit_total", "commit_free",
                         "virtual_total", "virtual_free", "extended")
        ]  # fmt: skip

    status = Status()
    status.length = ctypes.sizeof(Status)
    try:
        if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
            return None
        try:
            disk = shutil.disk_usage(paths.data_dir().anchor).free
        except OSError:
            disk = None
        return Memory(status.commit_free, status.commit_total, status.ram_free, disk)
    except Exception:  # the numbers are for the log: never in the window's way
        log.warning("window: free memory unknown", exc_info=True)
        return None


def message(low: bool) -> str:
    return NO_WINDOW + (LOW_MEMORY if low else TRY_AGAIN)


def say(text: str) -> None:
    """A plain Windows message on its own thread: it waits for OK. Not on top and not pushed
    to the front: it may come up in the middle of a match."""
    if sys.platform != "win32":
        return

    def show() -> None:
        import ctypes

        # Not titled "YapTracker...": the app window is found by that (single_instance).
        ctypes.windll.user32.MessageBoxW(None, text, TITLE, 0x30)  # OK, warning sign

    threading.Thread(target=show, name="window message", daemon=True).start()


def own_log() -> str:
    """The end of what the window's process wrote itself (pywebview's and WebView2's errors)."""
    try:
        text = (paths.log_file().parent / "window.log").read_text("utf-8", errors="replace")
    except OSError:
        return ""
    return " | ".join(line.strip() for line in text[-1500:].splitlines() if line.strip())


class Window:
    """The window's process as NiceGUI sees it (`start`, `is_alive`), watched.

    `make(asked)` builds a new, unstarted process; `loads` counts how often the page was asked for
    (WebView2 works); `server_up` says when the window can ask at all; `on_screen` whether
    Windows has the window; `lowered(pid, yes, earlier, quiet)` sets the process's
    priority (#896): normal while it starts, the game first once its page is up, which is when
    `ready` (a count like `loads`: the page connected) has grown; without it, when it loaded.
    `wait` and `clock` are seconds, for tests."""

    def __init__(
        self,
        make: Callable[[], object],
        loads: Callable[[], int],
        *,
        server_up: Callable[[], bool] = lambda: True,
        on_screen: Callable[[], bool] = lambda: False,
        tell: Callable[[str], None] | None = say,
        to_front: Callable[[], object] | None = None,
        memory: Callable[[], Memory | None] = memory,
        lowered: Callable[..., None] = priority.window,
        ready: Callable[[], int] | None = None,
        own_log: Callable[[], str] = own_log,
        timeout_s: float = TIMEOUT_S,
        clock: Callable[[], float] = time.monotonic,
        wait: Callable[[float], object] | None = None,
    ) -> None:
        self._make, self._loads, self._on_screen = make, loads, on_screen
        self._server_up = server_up
        self._tell, self._memory, self._own_log = tell, memory, own_log
        self._to_front, self._lowered, self._ready = to_front, lowered, ready or loads
        self._pids: list[int] = []  # of every process started
        self._ready_before = 0
        self.asked = False  # the try under way was asked for by opening YapTracker again
        self._timeout_s, self._clock = timeout_s, clock
        self._stop = threading.Event()
        self._wait = wait or self._stop.wait
        self._closed = threading.Event()
        self._again = threading.Event()  # YapTracker was opened again (#878)
        self._process: object | None = None  # the last one that really started
        self._began = 0.0
        self._before = 0  # page loads before the try under way: an earlier try's don't count
        self._low = False  # memory was low at some point of the tries
        self.state = "new"  # new | opening | open | none | closed: for the log and the tests

    # --- what NiceGUI uses -----------------------------------------------------------------

    def start(self) -> None:
        threading.Thread(target=self.run, name="window start", daemon=True).start()

    def is_alive(self) -> bool:
        """False ends the app (NiceGUI: "the window was closed"). So only once a window has
        been closed, never because one didn't come."""
        return not self._closed.is_set()

    # --- the watching ----------------------------------------------------------------------

    def stop(self) -> None:
        self._stop.set()

    def again(self) -> None:
        """YapTracker was started again while this one runs (#878). Without a window that
        means: try to open one once more. With one, or one on its way, nothing."""
        if self.state == "none":
            self._again.set()
        else:
            log.info("window: YapTracker was opened again; its window is %s",
                     "open" if self.state == "open" else "on its way")  # fmt: skip

    def run(self) -> None:
        found = "stopped"
        try:
            self._began = self._clock()
            found = self._open()
            if found == "none":
                found = self._late()
            if found == "open":
                found = self._until_closed()
        except Exception:  # NiceGUI would wait forever for a window nobody watches
            log.exception("window: the watch over its start failed; it is left to itself")
            process = self._process
            while process is not None and process.is_alive() and not self._stop.is_set():
                self._wait(POLL_S)
            # Only a window that was closed ends the app: none started, or one that was ended
            # or crashed, and recording goes on.
            found = "closed" if process is not None and process.exitcode == 0 else "stopped"
        if found == "closed" and not self._stop.is_set():
            self.state = "closed"
            self._closed.set()

    def _free(self) -> object:
        found = self._memory()
        self._low = self._low or (found is not None and found.low)
        return found or "unknown"

    def _open(self, tries: int = TRIES) -> str:
        """Up to `tries` processes. "open", "closed" (closed again before we looked) or "none"."""
        self._low = False
        for n in range(1, tries + 1):
            self.state = "opening"
            log.info("window: starting its process (try %d of %d); free: %s", n, tries,
                     self._free())  # fmt: skip
            self._before, self._ready_before = self._loads(), self._ready()
            process = None
            try:
                process = self._make(self.asked)
                process.start()
            except Exception as error:  # Windows had no memory for it, of all things
                found = f"its process couldn't be started ({error!r})"
                process = None
            else:
                self._process = process
                log.info("window: process started (pid %s)", process.pid)
                self._pids.append(process.pid)
                self._priority(process, lowered=False)
                found = self._watch(process)
            if found in ("open", "closed", "stopped"):
                return found
            log.error("window: %s; its own log says: %s; free: %s", found,
                      self._own_log() or "nothing", self._free())  # fmt: skip
            if n < tries:
                self._end(process)
        self.state = "none"
        log.error("window: no window after %d %s, recording goes on without it%s", tries,
                  "tries" if tries > 1 else "more try",
                  " (low on memory)" if self._low else "")  # fmt: skip
        if self._tell is not None:
            try:
                self._tell(message(self._low))
            except Exception:  # low on memory, even a message box can fail
                log.exception("window: couldn't say so in a message")
        return "none"

    def _priority(self, process, lowered: bool, quiet: bool = False) -> None:
        """Normal while the window starts, the game first once its page is up (#896)."""
        try:
            if process is not None and process.pid is not None and process.is_alive():
                earlier = tuple(pid for pid in self._pids if pid != process.pid)
                self._lowered(process.pid, lowered, earlier, quiet)
        except Exception:  # never in the window's way
            log.exception("window: couldn't set its process's priority")

    @staticmethod
    def _end(process) -> None:
        if process is not None and process.is_alive():
            process.kill()  # only our own window process
            process.join(5)

    def _watch(self, process) -> str:
        """One process until its page loads: "open", "closed", "stopped", or what went wrong.
        The minute counts from when the server is up: the window waits for it, and a slow start
        of the app (a migration, a full disk) isn't the window's fault."""
        started = up = tended = self._clock()
        waited_for_server = seen = False
        while not self._stop.is_set():
            now = self._clock()
            took = now - started
            if now - tended >= TEND_S:  # its WebView2 processes come one by one (#896)
                tended = now
                self._priority(process, lowered=False, quiet=True)
            if not self._server_up():
                waited_for_server, up = True, now
            if self._loads() > self._before:
                self.state = "open"
                log.info("window: page loaded after %.1f s (pid %s)", took, process.pid)
                return "open"
            if not process.is_alive():
                if process.exitcode == 0:  # opened and closed faster than we look
                    log.info("window: closed (exit code 0) before its page was seen")
                    return "closed"
                return (
                    f"its process (pid {process.pid}) ended with exit code "
                    f"{process.exitcode} after {took:.1f} s, before the page loaded"
                )
            if not seen and self._on_screen():
                seen = True
                log.info("window: on screen after %.1f s, page not loaded yet", took)
            if now - up >= self._timeout_s:
                where = "on screen" if seen or self._on_screen() else "not on screen"
                server = f" ({now - up:.0f} s after the server was up)" if waited_for_server else ""
                return (f"no page after {took:.0f} s{server}, its process (pid {process.pid}) "
                        f"still runs, window {where}")  # fmt: skip
            self._wait(POLL_S)
        return "stopped"

    def _late(self) -> str:
        """No window, the last process left to itself: it may still come (it did after 6.5
        minutes on 2026-12-22). Closed by the user as an empty window: the app ends, as ever."""
        process = self._process
        while not self._stop.is_set():
            if self._loads() > self._before:
                self.state = "open"
                log.warning("window: opened after all, %.0f s after the start",
                            self._clock() - self._began)  # fmt: skip
                return "open"
            if process is not None and not process.is_alive():
                if process.exitcode == 0:
                    log.info("window: closed (exit code 0) without ever loading its page")
                    return "closed"
                log.error("window: its process (pid %s), left to itself, ended with exit code %s",
                          process.pid, process.exitcode)  # fmt: skip
                process = None
            if self._again.is_set():  # opened again (#878): one more try, the old one ends
                self._again.clear()
                log.info("window: YapTracker was opened again without a window: one more try")
                self._end(process)
                self.asked = True  # shown, even after a start with Windows (minimised)
                found = self._open(tries=1)
                if found == "open" and self._to_front is not None:
                    try:  # the second start looked for it before it was there (#505)
                        self._to_front()
                    except Exception:
                        log.exception("window: couldn't bring the new window to the front")
                if found != "none":
                    return found
                process = self._process
            self._wait(POLL_S)
        return "stopped"

    def _until_closed(self) -> str:
        process = self._process
        # The page was asked for; up, it is once it has connected (#896). One that never
        # does isn't waited for all evening.
        opened = tended = self._clock()
        lowered = False
        while process.is_alive() and not self._stop.is_set():
            now = self._clock()
            if not lowered and (self._ready() > self._ready_before or now - opened >= UP_S):
                lowered = True
                self._priority(process, lowered=True)
            elif not lowered and now - tended >= TEND_S:
                tended = now
                self._priority(process, lowered=False, quiet=True)
            self._wait(POLL_S)
        if self._stop.is_set():
            return "stopped"
        if process.exitcode == 0:
            log.info("window: closed (exit code 0)")
        else:  # not the user's doing; the app ends with its window all the same
            log.error("window: its process (pid %s) ended with exit code %s; its own log says: %s",
                      process.pid, process.exitcode, self._own_log() or "nothing")  # fmt: skip
        return "closed"


def _fresh_queues(real, args: tuple) -> tuple:
    """For the second try: new queues between app and window. The first process was ended
    while it read the old ones, and a queue whose reader died holding its lock stays shut."""
    from nicegui.native import native

    swap = {}
    for name in ("method_queue", "response_queue"):
        old = getattr(native, name)
        if old is not None:
            setattr(native, name, real.Queue())
            swap[id(old)] = getattr(native, name)
    return tuple(swap.get(id(arg), arg) for arg in args)


class _Context:
    """NiceGUI's process context, except that the one process it makes is a `Window`."""

    def __init__(self, real, window: Callable[[Callable[[], object]], Window]) -> None:
        self._real, self._window = real, window

    def Process(self, *args, **kwargs) -> Window:  # noqa: N802 - multiprocessing's name
        made = []

        def make(asked: bool = False) -> object:
            if made and "args" in kwargs:
                kwargs["args"] = _fresh_queues(self._real, kwargs["args"])
            if asked and "args" in kwargs:  # opened again (#878): not minimised this time
                kwargs["args"] = tuple(
                    {**arg, "minimized": False} if isinstance(arg, dict) and "minimized" in arg
                    else arg for arg in kwargs["args"])  # fmt: skip
            made.append(True)
            return self._real.Process(*args, **kwargs)

        return self._window(make)

    def __getattr__(self, name: str):
        return getattr(self._real, name)


_windows: list[Window] = []  # the one NiceGUI started


def again() -> None:
    """A second start of YapTracker asked for the window (#878)."""
    for window in _windows[-1:]:
        window.again()


def asked() -> bool:
    """Is the window (to be) there because YapTracker was opened again?"""
    return any(window.asked for window in _windows[-1:])


def install(loads: Callable[[], int], **options) -> None:
    """Before ui.run(native=True): the window process NiceGUI starts is watched."""
    from nicegui.native import native

    def window(make: Callable[[], object]) -> Window:
        _windows.append(Window(make, loads, **options))
        return _windows[-1]

    if not isinstance(native.SPAWN_CONTEXT, _Context):
        native.SPAWN_CONTEXT = _Context(native.SPAWN_CONTEXT, window)
