"""Only one YapTracker (#45): a second start brings the running one to the front. Windows only."""

import ctypes
import logging
import os
import sys
import threading
from ctypes import wintypes

log = logging.getLogger(__name__)
MUTEX = "Local\\YapTracker"
SHOW = "Local\\YapTracker.show"  # a second start sets it: "show your window" (#878)
NO_CSS = "Local\\YapTracker.no-css"  # ...and this one with --no-css: "My own CSS off" (#981)
_EVENT_MODIFY_STATE = 0x0002
_ERROR_ALREADY_EXISTS = 183
_SW_RESTORE = 9
_PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
_held: list[int] = []  # the mutex lives as long as this process


def acquire(name: str = MUTEX) -> bool:
    """True if this is the only instance; the mutex is released when the process ends."""
    kernel32 = ctypes.windll.kernel32
    kernel32.CreateMutexW.restype = wintypes.HANDLE
    handle = kernel32.CreateMutexW(None, False, name)
    already = kernel32.GetLastError() == _ERROR_ALREADY_EXISTS
    _held.append(handle)
    return not already


def ask_for_window(name: str = SHOW) -> bool:
    """A second start tells the running YapTracker, which may have no window to bring to the
    front (#878), or something else by its `name`. False if nobody listens (an older version
    runs)."""
    kernel32 = ctypes.windll.kernel32
    kernel32.OpenEventW.restype = wintypes.HANDLE
    handle = kernel32.OpenEventW(_EVENT_MODIFY_STATE, False, name)
    if not handle:
        return False
    try:
        return bool(kernel32.SetEvent(wintypes.HANDLE(handle)))
    finally:
        kernel32.CloseHandle(wintypes.HANDLE(handle))


def when_asked(asked, stop: threading.Event, name: str = SHOW) -> threading.Thread | None:
    """The running YapTracker listens: `asked()` on its own thread each time a second start
    asks for the window, until `stop`. None if Windows gives no event."""
    kernel32 = ctypes.windll.kernel32
    kernel32.CreateEventW.restype = wintypes.HANDLE
    handle = kernel32.CreateEventW(None, False, False, name)  # resets itself, not set
    if not handle:
        log.warning("window: can't listen for a second start (error %d)", kernel32.GetLastError())
        return None

    def listen() -> None:
        try:
            while not stop.is_set():
                if kernel32.WaitForSingleObject(wintypes.HANDLE(handle), 500) == 0:
                    try:
                        asked()
                    except Exception:
                        log.exception("window: a second start asked for it, and that failed")
        finally:
            kernel32.CloseHandle(wintypes.HANDLE(handle))

    thread = threading.Thread(target=listen, name="second start", daemon=True)
    thread.start()
    return thread


def _exe_of(pid: int) -> str | None:
    """Image name of one of *our* processes (never used on the game)."""
    kernel32 = ctypes.windll.kernel32
    handle = kernel32.OpenProcess(_PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not handle:
        return None
    try:
        buf, size = ctypes.create_unicode_buffer(1024), wintypes.DWORD(1024)
        ok = kernel32.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(size))
        return os.path.basename(buf.value).lower() if ok else None
    finally:
        kernel32.CloseHandle(handle)


def bring_running_to_front() -> bool:
    """Restore and focus the other YapTracker's window: title "YapTracker…" and our exe name.
    It comes to the screen under the mouse first (#505): on a screen you can't see, starting
    YapTracker again is the way back.

    Checking the exe keeps an Explorer window of the folder "YapTracker" from matching.
    """
    found = _find(skip_pid=os.getpid())
    if found:
        try:
            from yaptracker import window_place

            window_place.bring_to_mouse(found[0])
        except Exception:  # still to the front, wherever it is
            log.exception("window: couldn't bring it to the screen under the mouse")
    return _to_front(skip_pid=os.getpid())


def focus_own_window() -> bool:
    """Ctrl+Alt+F (#27): our own window to the front. It belongs to pywebview's child process,
    so it's found the same way, by title and exe; only ever our own processes are opened."""
    return _to_front(skip_pid=None)


def own_window() -> int | None:
    """Our app window's handle (pywebview's child process), for its place (#253)."""
    found = _find(skip_pid=None)
    return found[0] if found else None


def _to_front(skip_pid: int | None) -> bool:
    user32 = ctypes.windll.user32
    found = _find(skip_pid)
    if found:
        if user32.IsIconic(found[0]):  # restored only if minimised: a maximised one stays so
            user32.ShowWindow(found[0], _SW_RESTORE)
        user32.SetForegroundWindow(found[0])
    return bool(found)


def _find(skip_pid: int | None) -> list[int]:
    user32 = ctypes.windll.user32
    me, exe = skip_pid, os.path.basename(sys.executable).lower()
    found: list[int] = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def visit(hwnd, _):
        length = user32.GetWindowTextLengthW(hwnd)
        if length:
            title = ctypes.create_unicode_buffer(length + 1)
            user32.GetWindowTextW(hwnd, title, length + 1)
            pid = wintypes.DWORD()
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            if (
                title.value.startswith("YapTracker")
                and pid.value != me
                and _exe_of(pid.value) == exe
            ):
                found.append(hwnd)
                return False
        return True

    user32.EnumWindows(visit, 0)
    return found
