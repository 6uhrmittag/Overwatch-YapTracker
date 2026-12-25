"""Stay out of the game's way (#187): YapTracker runs below normal priority, and its heavy part,
the chat reader's OCR, in Windows' efficiency mode (EcoQoS) at the lowest thread priority. So
when the game needs a core, Windows gives it to the game. Windows only; elsewhere these do
nothing.

Since #563 the OCR has a process of its own, and only that one (and the window's) is in
efficiency mode: the main process (capture, watchdog, match signals, the UI's server) needs
milliseconds, but on time. In efficiency mode it waited seconds for a core in a match, and so
did everything behind it. It stays below normal: the game still goes first.

Since #896 the window's process is the exception while it starts: normal priority, no
efficiency mode, set by the main process (`window`), and lowered once its page has loaded."""

import contextlib
import ctypes
import logging
import os
import sys
from collections.abc import Iterator
from ctypes import wintypes

log = logging.getLogger(__name__)

BELOW_NORMAL_PRIORITY_CLASS = 0x4000
NORMAL_PRIORITY_CLASS = 0x20
THREAD_PRIORITY_LOWEST = -2
THREAD_PRIORITY_NORMAL = 0
_PROCESS_POWER_THROTTLING = 4  # SetProcessInformation class
_THROTTLE_EXECUTION_SPEED = 0x1
_PROCESS_SET_INFORMATION = 0x0200
_PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
_SNAPSHOT_PROCESSES = 0x2
WEBVIEW = "msedgewebview2.exe"
CLASSES = {0x40: "idle", 0x4000: "below normal", 0x20: "normal", 0x8000: "above normal",
           0x80: "high", 0x100: "realtime"}  # fmt: skip


class _PowerThrottling(ctypes.Structure):
    _fields_ = [("version", ctypes.c_ulong), ("control_mask", ctypes.c_ulong),
                ("state_mask", ctypes.c_ulong)]  # fmt: skip


class _ProcessEntry(ctypes.Structure):  # PROCESSENTRY32W
    _fields_ = [("size", wintypes.DWORD), ("usage", wintypes.DWORD), ("pid", wintypes.DWORD),
                ("heap", ctypes.c_size_t), ("module", wintypes.DWORD),
                ("threads", wintypes.DWORD), ("parent", wintypes.DWORD),
                ("base_priority", wintypes.LONG), ("flags", wintypes.DWORD),
                ("exe", wintypes.WCHAR * 260)]  # fmt: skip


def _kernel32():
    """kernel32 with the signatures declared: without them ctypes cuts the 64-bit pseudo-handle
    of GetCurrentProcess() to 32 bits, and every call fails quietly."""
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    for name in ("GetCurrentProcess", "GetCurrentThread"):
        getattr(kernel32, name).restype = wintypes.HANDLE
    kernel32.SetPriorityClass.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    kernel32.GetPriorityClass.argtypes = [wintypes.HANDLE]
    kernel32.GetPriorityClass.restype = wintypes.DWORD
    kernel32.SetProcessInformation.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p,
                                               wintypes.DWORD]  # fmt: skip
    kernel32.SetThreadPriority.argtypes = [wintypes.HANDLE, ctypes.c_int]
    kernel32.GetThreadPriority.argtypes = [wintypes.HANDLE]
    kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel32.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
    kernel32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    for name in ("Process32FirstW", "Process32NextW"):
        getattr(kernel32, name).argtypes = [wintypes.HANDLE, ctypes.POINTER(_ProcessEntry)]
    times = ctypes.POINTER(wintypes.FILETIME)
    kernel32.GetProcessTimes.argtypes = [wintypes.HANDLE, times, times, times, times]
    kernel32.GetSystemTimes.argtypes = [times, times, times]
    return kernel32


def lower_process(efficiency: bool = True) -> None:
    """Below-normal priority for this process; efficiency mode on, or switched off by name (not
    left to Windows, which puts processes without a visible window into it on its own)."""
    if sys.platform != "win32":
        return
    kernel32 = _kernel32()
    me = kernel32.GetCurrentProcess()
    lowered = bool(kernel32.SetPriorityClass(me, BELOW_NORMAL_PRIORITY_CLASS))
    if not lowered:
        log.warning("couldn't lower the process priority")
    state = _PowerThrottling(1, _THROTTLE_EXECUTION_SPEED,
                             _THROTTLE_EXECUTION_SPEED if efficiency else 0)  # fmt: skip
    if not kernel32.SetProcessInformation(me, _PROCESS_POWER_THROTTLING, ctypes.byref(state),
                                          ctypes.sizeof(state)):  # fmt: skip
        log.info("efficiency mode not available on this Windows")  # Windows 10 before 1709
    else:
        log.info("priority: %s, efficiency mode %s", "below normal" if lowered else "unchanged",
                 "on" if efficiency else "off")  # fmt: skip


def efficiency_mode() -> bool | None:
    """Whether this process is in efficiency mode by its own setting; None: Windows won't say."""
    if sys.platform != "win32":
        return None
    kernel32 = _kernel32()
    state = _PowerThrottling(1, 0, 0)
    kernel32.GetProcessInformation.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p,
                                               wintypes.DWORD]  # fmt: skip
    if not kernel32.GetProcessInformation(kernel32.GetCurrentProcess(), _PROCESS_POWER_THROTTLING,
                                          ctypes.byref(state), ctypes.sizeof(state)):  # fmt: skip
        return None
    if not state.control_mask & _THROTTLE_EXECUTION_SPEED:
        return None  # nobody set it: Windows decides
    return bool(state.state_mask & _THROTTLE_EXECUTION_SPEED)


@contextlib.contextmanager
def lowest_for_now() -> Iterator[None]:
    """The calling thread at the lowest priority for one piece of heavy work, then back: OCR the
    main process has to do itself when the reader's own process can't (#563)."""
    if sys.platform != "win32":
        yield
        return
    kernel32 = _kernel32()
    thread = kernel32.GetCurrentThread()
    before = kernel32.GetThreadPriority(thread)
    kernel32.SetThreadPriority(thread, THREAD_PRIORITY_LOWEST)
    try:
        yield
    finally:
        if before != 0x7FFFFFFF:  # THREAD_PRIORITY_ERROR_RETURN: unknown, leave it
            kernel32.SetThreadPriority(thread, before)


def lower_this_thread() -> None:
    """The calling thread at the lowest priority: for the chat reader's OCR."""
    if sys.platform != "win32":
        return
    kernel32 = _kernel32()
    if not kernel32.SetThreadPriority(kernel32.GetCurrentThread(), THREAD_PRIORITY_LOWEST):
        log.warning("couldn't lower the chat reader's priority")


def brakes(on: bool) -> None:
    """The OCR child's brakes (#652). On: below normal, efficiency mode, its reading thread at
    the lowest priority (#187). Off, for "as fast as it can" (complete chat beats FPS): normal
    priority, efficiency mode off by name, the thread at normal priority."""
    if on:
        lower_process()
        lower_this_thread()
        return
    if sys.platform != "win32":
        return
    kernel32 = _kernel32()
    me = kernel32.GetCurrentProcess()
    normal = bool(kernel32.SetPriorityClass(me, NORMAL_PRIORITY_CLASS))
    state = _PowerThrottling(1, _THROTTLE_EXECUTION_SPEED, 0)
    eco_off = bool(
        kernel32.SetProcessInformation(
            me, _PROCESS_POWER_THROTTLING, ctypes.byref(state), ctypes.sizeof(state)
        )
    )
    thread = bool(kernel32.SetThreadPriority(kernel32.GetCurrentThread(), THREAD_PRIORITY_NORMAL))
    log.info("priority: no brakes (as fast as it can): %s priority, efficiency mode %s",
             "normal" if normal and thread else "couldn't set normal",
             "off" if eco_off else "unchanged (Windows refused)")  # fmt: skip


_main_braked: bool | None = None  # the main process's class as last set by main_brakes


def main_brakes(on: bool) -> None:
    """The main process's class (#652). On: below normal, the game first (#187). Off, for "as
    fast as it can": normal. Tonight's log (2026-11-26) had 23 capture gaps in matches (222 s
    of 45 min) where the capture thread got no core while the watchdog ticked on time. Its
    efficiency mode stays as __main__ set it. Said in the log when it changes."""
    global _main_braked
    if sys.platform != "win32" or on == _main_braked:
        return
    kernel32 = _kernel32()
    set_ = kernel32.SetPriorityClass(
        kernel32.GetCurrentProcess(), BELOW_NORMAL_PRIORITY_CLASS if on else NORMAL_PRIORITY_CLASS
    )
    if not set_:
        log.warning("couldn't set the app's priority to %s", "below normal" if on else "normal")
        return
    _main_braked = on
    log.info("priority: app %s", "below normal (brakes on)" if on else
             "at normal priority (no brakes: as fast as it can)")  # fmt: skip


# --- another process of ours, from outside: the window's (#896) --------------------------------


def class_of(pid: int) -> str | None:
    """The priority class of a process in words; None off Windows or when Windows won't say."""
    if sys.platform != "win32":
        return None
    kernel32 = _kernel32()
    handle = kernel32.OpenProcess(_PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not handle:
        return None
    try:
        found = kernel32.GetPriorityClass(handle)
    finally:
        kernel32.CloseHandle(handle)
    return CLASSES.get(found, f"class {found:#x}") if found else None


def own_state() -> str:
    """This process's priority class and efficiency mode in words, for its log."""
    eco = {True: "on", False: "off", None: "left to Windows"}[efficiency_mode()]
    return f"priority {class_of(os.getpid()) or 'unknown'}, efficiency mode {eco}"


def webviews(pid: int, deep: bool = False) -> list[int]:
    """The WebView2 processes started by process `pid` (its browser process); `deep`: and all
    that those started (GPU, renderer, utility)."""
    if sys.platform != "win32":
        return []
    kernel32 = _kernel32()
    snapshot = kernel32.CreateToolhelp32Snapshot(_SNAPSHOT_PROCESSES, 0)
    if not snapshot or snapshot == wintypes.HANDLE(-1).value:
        return []
    children: dict[int, list[int]] = {}
    try:
        entry = _ProcessEntry()
        entry.size = ctypes.sizeof(_ProcessEntry)
        more = kernel32.Process32FirstW(snapshot, ctypes.byref(entry))
        while more:
            if entry.exe.lower() == WEBVIEW:
                children.setdefault(entry.parent, []).append(entry.pid)
            more = kernel32.Process32NextW(snapshot, ctypes.byref(entry))
    finally:
        kernel32.CloseHandle(snapshot)
    found = list(children.get(pid, []))
    for child in found if deep else ():  # grows as it goes: the whole tree
        found += [other for other in children.get(child, []) if other not in found]
    return found


def _seconds(*times: wintypes.FILETIME) -> float:
    return sum((time.dwHighDateTime << 32) | time.dwLowDateTime for time in times) / 1e7


def cpu_s(pids: list[int]) -> float | None:
    """CPU time these processes have used so far, together, in seconds; None off Windows or
    when Windows says it for none of them."""
    if sys.platform != "win32":
        return None
    kernel32 = _kernel32()
    total = None
    for pid in pids:
        handle = kernel32.OpenProcess(_PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
        if not handle:
            continue
        try:
            made, ended, kernel, user = (wintypes.FILETIME() for _ in range(4))
            if kernel32.GetProcessTimes(handle, ctypes.byref(made), ctypes.byref(ended),
                                        ctypes.byref(kernel), ctypes.byref(user)):  # fmt: skip
                total = (total or 0.0) + _seconds(kernel, user)
        finally:
            kernel32.CloseHandle(handle)
    return total


def pc_times() -> tuple[float, float] | None:
    """(busy, all) CPU seconds of the whole PC since it started, over all cores: two looks
    give its load in between. None off Windows."""
    if sys.platform != "win32":
        return None
    idle, kernel, user = (wintypes.FILETIME() for _ in range(3))
    if not _kernel32().GetSystemTimes(ctypes.byref(idle), ctypes.byref(kernel),
                                      ctypes.byref(user)):  # fmt: skip
        return None
    everything = _seconds(kernel, user)  # Windows counts idle time into kernel time
    return everything - _seconds(idle), everything


class _UnicodeString(ctypes.Structure):
    _fields_ = [("length", wintypes.USHORT), ("room", wintypes.USHORT),
                ("text", ctypes.c_void_p)]  # fmt: skip


_COMMAND_LINE = 60  # NtQueryInformationProcess: ProcessCommandLineInformation


def command_line(pid: int) -> str | None:
    """What a process was started with, as Windows keeps it (asked of Windows, nothing is
    read from the process); None when it won't say. Only ever asked of WebView2 processes."""
    if sys.platform != "win32":
        return None
    kernel32 = _kernel32()
    ntdll = ctypes.WinDLL("ntdll")
    ntdll.NtQueryInformationProcess.argtypes = [
        wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.ULONG,
        ctypes.POINTER(wintypes.ULONG)]  # fmt: skip
    ntdll.NtQueryInformationProcess.restype = wintypes.LONG
    handle = kernel32.OpenProcess(_PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not handle:
        return None
    try:
        size = wintypes.ULONG(0)
        ntdll.NtQueryInformationProcess(handle, _COMMAND_LINE, None, 0, ctypes.byref(size))
        if not size.value:
            return None
        room = ctypes.create_string_buffer(size.value)
        if ntdll.NtQueryInformationProcess(handle, _COMMAND_LINE, room, size, ctypes.byref(size)):
            return None
        found = _UnicodeString.from_buffer(room)  # its text lies behind it, in `room`
        return ctypes.wstring_at(found.text, found.length // 2) if found.text else ""
    finally:
        kernel32.CloseHandle(handle)


def _set_other(kernel32, pid: int, lowered: bool | None, efficiency: bool | None) -> bool:
    """Class (None: as it is) and efficiency mode (None: as it is) of another process."""
    handle = kernel32.OpenProcess(_PROCESS_SET_INFORMATION, False, pid)
    if not handle:
        return False
    try:
        done = lowered is None or bool(kernel32.SetPriorityClass(
            handle, BELOW_NORMAL_PRIORITY_CLASS if lowered else NORMAL_PRIORITY_CLASS))  # fmt: skip
        if efficiency is not None:  # by name, also "off": Windows mustn't decide (see above)
            state = _PowerThrottling(1, _THROTTLE_EXECUTION_SPEED,
                                     _THROTTLE_EXECUTION_SPEED if efficiency else 0)  # fmt: skip
            kernel32.SetProcessInformation(handle, _PROCESS_POWER_THROTTLING,
                                           ctypes.byref(state), ctypes.sizeof(state))  # fmt: skip
        return done
    finally:
        kernel32.CloseHandle(handle)


_CHROMIUMS_OWN = ("--type=gpu-process", "--type=renderer")  # Chromium sets their class itself


def window(pid: int, lowered: bool, earlier: tuple[int, ...] = (), quiet: bool = False) -> None:
    """The window's process, set from the main one (#896).

    Not lowered, while it starts: normal priority and no efficiency mode, whatever the main
    process runs at. A child of a below-normal process is born below normal, before a line of
    ours runs in it, and on a PC at 100 % CPU such a start got 0.3 s of CPU in three minutes
    (2026-12-25). Its WebView2 processes are born with its class; efficiency mode is switched
    off for them by name (Windows gives it to processes without a window on its own). They
    come one by one, so this is called again while the start goes on (`quiet`: not logged).

    Lowered, once the page is up: as ever in a match (#187). The process below normal and in
    efficiency mode; its WebView2 processes below normal, as they were born before #896,
    except the renderer and the GPU process, whose class Chromium sets itself. `earlier`:
    window processes of tries before this one; a WebView2 browser one of them started can
    live on and serve this one."""
    if sys.platform != "win32":
        return
    kernel32 = _kernel32()
    if not _set_other(kernel32, pid, lowered, efficiency=lowered):
        log.warning("priority: couldn't set the window's process (pid %s) to %s", pid,
                    "below normal" if lowered else "normal")  # fmt: skip
        return
    if not lowered:
        for child in webviews(pid, deep=True):
            _set_other(kernel32, child, None, efficiency=False)
        if not quiet:
            log.info("priority: window's process (pid %s) at normal priority, efficiency mode "
                     "off (its WebView2 processes too), until its page is up", pid)  # fmt: skip
        return
    done = []
    for root in (pid, *earlier):
        for child in webviews(root, deep=True):
            started_with = command_line(child)
            if started_with is None or any(own in started_with for own in _CHROMIUMS_OWN):
                continue
            if _set_other(kernel32, child, True, None):
                done.append(child)
    log.info("priority: window's process (pid %s) below normal, efficiency mode on, now that "
             "its page is up; WebView2 (pid %s) below normal", pid,
             ", ".join(map(str, done)) or "not found")  # fmt: skip
