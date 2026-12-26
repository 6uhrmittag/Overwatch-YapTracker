"""The app window's start, watched (#877).

NiceGUI opens the window (pywebview, WebView2) in a process of its own and only ever asks one
thing of it: does it still live? A process that hangs went unnoticed (2026-12-22: 6.5 minutes
without a window while Windows was out of memory, not a line in the log), and one that died
while starting looked like "the user closed the window": the whole app ended, recording too.

`Window` stands in for that process towards NiceGUI. It starts the real one, logs every step,
and when the process died or is stuck it tries once more, then says so in a plain Windows
message that needs no WebView2. Recording goes on all the while: to NiceGUI the window "lives"
until a window that really opened is closed.

A start that is slow but gets somewhere is left alone, however long it takes (#897). On
2026-12-25 the PC was at 100 % CPU: each try was ended after a minute and started from zero,
and the window came after six. Stuck means: for `STUCK_S` the process and its WebView2
processes used no CPU time and no step of the start was seen (`STUCK_BUSY_S` while the PC's
CPU is fully used, or when Windows doesn't say: a start that gets no CPU isn't stuck).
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
SLOW_S = 60.0  # said in the log, every minute; a start takes 3 s, the slowest of 31 was 16 s
STUCK_S = 120.0  # without CPU time or a step
STUCK_BUSY_S = 300.0  # the same on a PC whose CPU is fully used
BUSY = 90.0  # percent of all cores
# This much more CPU time is getting somewhere. More than a window that only waits uses in two
# minutes (NiceGUI's window process looks for work every 16 ms: about 0.15 s), and well below
# what the starved start of 2026-12-25 got in the busy patience (0.1 s a minute: 0.5 s).
STEP_CPU_S = 0.2
# On a busy PC a window that only waits passes that too. So: no step of the start (Python up,
# on screen, the page) for this long, and next to no CPU time in it, is stuck all the same. A
# process that uses real CPU time is never ended, however long it takes.
NO_STEP_S = 600.0
TICKING_S = 3.0  # CPU time in NO_STEP_S that is only waiting (0.75 s) with room to spare
MIN_SPAN_S = 0.1  # CPU seconds of all cores together between two looks at the PC's load
LOOK_S = 5.0  # how often CPU time is looked at (a walk through the process list)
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
BUSY_PC = ("YapTracker is recording. Its window is slow to open because your PC is very busy. "
           "It should appear on its own.")  # fmt: skip
_WM_CLOSE = 0x10
_DIALOG = "#32770"  # the window class of a Windows message box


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


@dataclass(frozen=True)
class Vitals:
    """How a window process is doing; what Windows doesn't say is None."""

    cpu_s: float | None = None  # used so far by the process and its WebView2 processes
    priority: str | None = None  # the process's own class, in words
    load: float | None = None  # the whole PC's CPU since the look before, in percent

    @property
    def busy(self) -> bool:
        return self.load is not None and self.load >= BUSY

    def __str__(self) -> str:
        cpu = "unknown" if self.cpu_s is None else f"{self.cpu_s:.1f} s"
        return f"CPU time {cpu}, priority {self.priority or 'unknown'}; {self.pc}"

    @property
    def pc(self) -> str:
        return "PC's CPU " + ("unknown" if self.load is None else f"{self.load:.0f} %")


class Looks:
    """Vitals of a process (or, without one, only the PC's load) each time it is called."""

    def __init__(self) -> None:
        self._before = priority.pc_times()
        self._load: float | None = None  # as last worked out

    def __call__(self, pid: int | None = None, earlier: tuple[int, ...] = ()) -> Vitals:
        """`earlier`: window processes of tries before; a WebView2 browser one of them started
        can live on and do this one's work (see priority.window)."""
        try:
            now, before = priority.pc_times(), self._before
            # Asked again within a moment (Windows counts in ticks of 16 ms): no time has
            # passed to measure, the load of the look before still holds.
            if now is not None and before is not None and now[1] - before[1] >= MIN_SPAN_S:
                busy = 100 * (now[0] - before[0]) / (now[1] - before[1])
                self._load = min(100.0, max(0.0, busy))
                self._before = now
            elif before is None:
                self._before = now
            load = self._load
            if pid is None:
                return Vitals(load=load)
            tree = [pid]
            for root in (pid, *earlier):
                tree += priority.webviews(root, deep=True)
            return Vitals(priority.cpu_s(tree), priority.class_of(pid), load)
        except Exception:  # numbers for the log and the patience: never in the window's way
            log.warning("window: its process's CPU time unknown", exc_info=True)
            return Vitals()


class _Progress:
    """Does a window process that is alive get anywhere? CPU time and the steps of its start."""

    def __init__(
        self,
        look: Callable[..., Vitals],
        pid: int | None,
        now: float,
        earlier: tuple[int, ...] = (),
        patience: tuple[float, float] = (STUCK_S, STUCK_BUSY_S),
    ) -> None:
        self._look, self._pid, self._earlier, self._patience = look, pid, earlier, patience
        self.since = now  # the last time it got somewhere: a step, or CPU time
        self._stepped = now  # the last step
        self._cpu: float | None = None
        self._cpu_at_step: float | None = None
        self._looked = float("-inf")
        self._patient = False  # the PC was busy (or didn't say) at some look since `since`
        self.vitals = Vitals()

    def step(self, now: float) -> None:
        """A step of the start was seen (or the clock isn't running yet)."""
        self._worked(now)
        self._stepped, self._cpu_at_step = now, self.vitals.cpu_s

    def _worked(self, now: float) -> None:
        self.since, self._patient = now, False

    def look(self, now: float) -> None:
        if now - self._looked < LOOK_S:
            return
        self._looked = now
        self.vitals = found = self._look(self._pid, self._earlier)
        # One busy look is enough for the long patience: a dip below full load at the end of
        # a busy stretch mustn't end a start that got no CPU all the while.
        if found.cpu_s is None or found.load is None or found.busy:
            self._patient = True
        if found.cpu_s is None:
            return
        if self._cpu_at_step is None or found.cpu_s < self._cpu_at_step:
            self._cpu_at_step = found.cpu_s
        if self._cpu is None or found.cpu_s < self._cpu:
            self._cpu = found.cpu_s  # less than before: a WebView2 process ended, count from here
        elif found.cpu_s - self._cpu >= STEP_CPU_S:
            self._cpu = found.cpu_s
            self._worked(now)

    def stuck(self, now: float) -> float:
        """For how many seconds it got nowhere, once that is too long; else 0."""
        calm, busy = self._patience
        patience = busy if self._patient or self._looked < self.since else calm
        if now - self.since >= patience:
            return now - self.since
        cpu, at_step = self.vitals.cpu_s, self._cpu_at_step
        only_waits = cpu is not None and at_step is not None and cpu - at_step < TICKING_S
        return now - self._stepped if only_waits and now - self._stepped >= NO_STEP_S else 0.0


def message(low: bool) -> str:
    return NO_WINDOW + (LOW_MEMORY if low else TRY_AGAIN)


def say(text: str) -> Callable[[], None]:
    """A plain Windows message on its own thread: it waits for OK. Not on top and not pushed
    to the front: it may come up in the middle of a match. Returns what closes it again (the
    window opened after all, #898); closing one that is gone, or not there yet, is fine."""
    if sys.platform != "win32":
        return lambda: None
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    callback = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    user32.EnumThreadWindows.argtypes = [wintypes.DWORD, callback, wintypes.LPARAM]
    user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM,
                                    wintypes.LPARAM]  # fmt: skip
    user32.MessageBoxW.argtypes = [wintypes.HWND, wintypes.LPCWSTR, wintypes.LPCWSTR,
                                   wintypes.UINT]  # fmt: skip
    shown: dict = {"thread": None}
    over = threading.Event()  # closed, or OK was clicked

    def show() -> None:
        shown["thread"] = threading.get_native_id()
        if not over.is_set():
            # Not titled "YapTracker...": the app window is found by that (single_instance).
            user32.MessageBoxW(None, text, TITLE, 0x30)  # OK, warning sign
        over.set()

    box = threading.Thread(target=show, name="window message", daemon=True)

    @callback
    def close_dialog(hwnd, _) -> bool:
        name = ctypes.create_unicode_buffer(32)
        user32.GetClassNameW(hwnd, name, 32)
        if name.value == _DIALOG:
            user32.PostMessageW(hwnd, _WM_CLOSE, 0, 0)  # an OK-only box closes on it
        return True

    def closing() -> None:
        # The box may not be on screen yet, and on a busy PC that can take: ask until its
        # thread is done, however long (a daemon thread, like the box's).
        while box.is_alive():
            if shown["thread"] is not None:
                user32.EnumThreadWindows(shown["thread"], close_dialog, 0)
            box.join(0.2)

    def close() -> None:
        if over.is_set():
            return
        over.set()  # one that hasn't come up yet doesn't
        threading.Thread(target=closing, name="window message close", daemon=True).start()

    box.start()
    return close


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
    `vitals(pid)` says how the process is doing (#897). `wait` and `clock` are seconds, for
    tests."""

    def __init__(
        self,
        make: Callable[[], object],
        loads: Callable[[], int],
        *,
        server_up: Callable[[], bool] = lambda: True,
        on_screen: Callable[[], bool] = lambda: False,
        tell: Callable[[str], Callable[[], None] | None] | None = say,
        to_front: Callable[[], object] | None = None,
        memory: Callable[[], Memory | None] = memory,
        lowered: Callable[..., None] = priority.window,
        ready: Callable[[], int] | None = None,
        vitals: Callable[..., Vitals] | None = None,
        patience: tuple[float, float] = (STUCK_S, STUCK_BUSY_S),
        own_log: Callable[[], str] = own_log,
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
        self._vitals, self._clock, self._patience = vitals or Looks(), clock, patience
        self._progress: _Progress | None = None  # of the last process that started
        self._stop = threading.Event()
        self._wait = wait or self._stop.wait
        self._closed = threading.Event()
        self._again = threading.Event()  # YapTracker was opened again (#878)
        self._process: object | None = None  # the last one that really started
        self._began = 0.0
        self._before = 0  # page loads before the try under way: an earlier try's don't count
        self._low = False  # memory was low at some point of the tries
        self._said: list[Callable[[], None]] = []  # what closes the messages still up
        self._said_busy = False
        self._quitting: str | None = None  # why the app ends on purpose ("for an update")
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

    def quitting(self, why: str) -> None:
        """The app is about to end on purpose (#898): the window's process ending now, however
        it ends (the setup ends it if it is slow to go), is no error and never tried again."""
        self._quitting = why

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

    def _free(self, vitals: Vitals | None = None) -> str:
        """Free memory, and next to it the PC's CPU load (and a process's vitals)."""
        found = self._memory()
        self._low = self._low or (found is not None and found.low)
        said = self._vitals() if vitals is None else vitals
        text = said.pc if vitals is None else f"its process: {said}"
        return f"{found or 'unknown'}; {text}"

    def _open(self, tries: int = TRIES) -> str:
        """Up to `tries` processes, the next one only when the one before ended or is stuck.
        "open", "closed" (closed again before we looked) or "none"."""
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
                      self._own_log() or "nothing",
                      self._free(None if process is None else self._progress.vitals))  # fmt: skip
            if n < tries:
                self._end(process)
        self.state = "none"
        log.error("window: no window after %d %s, recording goes on without it%s", tries,
                  "tries" if tries > 1 else "more try",
                  " (low on memory)" if self._low else "")  # fmt: skip
        self._unsay()  # "it should appear on its own" no longer holds
        self._say(message(self._low))
        return "none"

    def _say(self, text: str) -> None:
        if self._tell is None:
            return
        try:
            close = self._tell(text)
        except Exception:  # low on memory, even a message box can fail
            log.exception("window: couldn't say so in a message")
            return
        if close is not None:
            self._said.append(close)

    def _unsay(self) -> bool:
        """Close the messages still up; True if there were any."""
        said, self._said = self._said, []
        for close in said:
            try:
                close()
            except Exception:
                log.exception("window: couldn't close its message")
        return bool(said)

    def _opened(self) -> None:
        """The window is there: what was said about it not coming is taken back (#898)."""
        if self._unsay():
            log.info("window: it opened, so the message about it was closed")

    def _quit(self, process) -> bool:
        """Its process ended while the app quits on purpose: said calmly, True."""
        if self._quitting is None:
            return False
        log.info("window: its process (pid %s) ended with exit code %s as YapTracker quits %s",
                 process.pid, process.exitcode, self._quitting)  # fmt: skip
        return True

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
        """One process until its page loads: "open", "closed", "stopped", or what went wrong:
        it ended, or it is stuck. Alive and getting somewhere, it is left to open, however long
        that takes (#897). The clock runs from when the server is up: the window waits for it,
        and a slow start of the app (a migration, a full disk) isn't the window's fault."""
        started = up = tended = self._clock()
        earlier = tuple(pid for pid in self._pids if pid != process.pid)
        self._progress = progress = _Progress(self._vitals, process.pid, started, earlier,
                                              self._patience)  # fmt: skip
        waited_for_server = seen = python_up = False
        said = 0  # minutes it was said to be slow
        while not self._stop.is_set():
            now = self._clock()
            took = now - started
            if now - tended >= TEND_S:  # its WebView2 processes come one by one (#896)
                tended = now
                self._priority(process, lowered=False, quiet=True)
            if not self._server_up():
                waited_for_server, up = True, now
                progress.step(now)
            if self._loads() > self._before:
                self.state = "open"
                log.info("window: page loaded after %.1f s (pid %s)", took, process.pid)
                self._opened()
                return "open"
            if not process.is_alive():
                if process.exitcode == 0:  # opened and closed faster than we look
                    log.info("window: closed (exit code 0) before its page was seen")
                    return "closed"
                if self._quit(process):
                    return "closed"
                return (
                    f"its process (pid {process.pid}) ended with exit code "
                    f"{process.exitcode} after {took:.1f} s, before the page loaded"
                )
            if not seen and self._on_screen():
                seen = True
                progress.step(now)
                log.info("window: on screen after %.1f s, page not loaded yet", took)
            before = progress.vitals
            progress.look(now)
            if progress.vitals is not before and not python_up:  # with each look: a file read
                python_up = f"(pid {process.pid})" in self._own_log()
                if python_up:
                    progress.step(now)
            where = "on screen" if seen else "not on screen"
            server = f" ({now - up:.0f} s after the server was up)" if waited_for_server else ""
            if nowhere := progress.stuck(now):
                return (
                    f"no page after {took:.0f} s{server}, its process (pid {process.pid}) "
                    f"still runs but got nowhere for {nowhere:.0f} s, window {where}"
                )
            if now - up >= SLOW_S * (said + 1):
                said += 1
                log.warning("window: no page after %.0f s%s, window %s; its process (pid %s) "
                            "is slow but gets somewhere, left to open; free: %s", took, server,
                            where, process.pid, self._free(progress.vitals))  # fmt: skip
                if progress.vitals.busy and not self._said_busy:
                    self._said_busy = True  # once, however long it takes
                    self._say(BUSY_PC)
            self._wait(POLL_S)
        return "stopped"

    def _late(self) -> str:
        """No window, the last process left to itself: it may still come (it did after 6.5
        minutes on 2026-12-22). Closed by the user as an empty window: the app ends, as ever."""
        process, progress = self._process, self._progress
        given_up = progress.since if progress is not None else 0.0  # got nowhere since then
        while not self._stop.is_set():
            now = self._clock()
            if process is not None and progress is not None:
                progress.look(now)
            if self._loads() > self._before:
                self.state = "open"
                log.warning("window: opened after all, %.0f s after the start",
                            self._clock() - self._began)  # fmt: skip
                self._opened()
                if self.asked:
                    self._front()
                return "open"
            if process is not None and not process.is_alive():
                if process.exitcode == 0:
                    log.info("window: closed (exit code 0) without ever loading its page")
                    return "closed"
                if self._quit(process):
                    return "closed"
                log.error("window: its process (pid %s), left to itself, ended with exit code %s",
                          process.pid, process.exitcode)  # fmt: skip
                process = None
            if self._again.is_set():  # opened again (#878): one more try, the old one ends
                self._again.clear()
                if process is not None and progress is not None and progress.since > given_up:
                    # it got somewhere since: ending it would start from zero (#897)
                    self.asked = True  # shown and in front when it comes
                    log.info("window: YapTracker was opened again; its window is slow but on "
                             "its way (pid %s), left to open; free: %s", process.pid,
                             self._free(progress.vitals))  # fmt: skip
                    self._wait(POLL_S)
                    continue
                log.info("window: YapTracker was opened again without a window: one more try")
                self._end(process)
                self.asked = True  # shown, even after a start with Windows (minimised)
                found = self._open(tries=1)
                if found == "open":
                    self._front()
                if found != "none":
                    return found
                process, progress = self._process, self._progress
                given_up = progress.since if progress is not None else now
            self._wait(POLL_S)
        return "stopped"

    def _front(self) -> None:
        """The window that opening YapTracker again asked for: the second start looked for it
        before it was there (#505)."""
        if self._to_front is None:
            return
        try:
            self._to_front()
        except Exception:
            log.exception("window: couldn't bring the new window to the front")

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
        elif self._quit(process):
            pass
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


def quitting(why: str) -> None:
    """The app ends on purpose, e.g. "for an update" (#898)."""
    for window in _windows[-1:]:
        window.quitting(why)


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
