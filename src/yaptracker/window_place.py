"""YapTracker opens where you left it (#253): same screen, place, size, maximised or snapped.

The window belongs to pywebview's child process, so it's found by title and exe like Ctrl+Alt+F
does (single_instance) and placed with Win32 calls on a thread in real pixels. The place lives
in config.json, so updates keep it. It's only restored while its title bar is still on a
connected screen; otherwise Windows' default place, so it never opens off-screen.
"""

import logging
import math
import threading
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass

log = logging.getLogger(__name__)
TITLE_BAR = 32  # px of the window's top that must stay reachable to drag it
SETTLE_S = 1.0  # saved once it stopped moving this long
POLL_S = 2.0
BORDER = 10  # px a window may stick out of the work area at 100 %: Windows' invisible border
ARRIVE_S = 1.0  # after a move to a screen with other scaling, the window resizes itself (#299)
LATE_S = 3.0  # read back once more: a late WM_DPICHANGED would show by then (#365)
NEAR = 2  # px: born this close to its place is at its place (rounding, #420)

Rect = tuple[int, int, int, int]  # x, y, width, height in screen pixels


@dataclass(frozen=True)
class Place:
    rect: Rect  # where it is: a snapped window's half too
    normal: Rect  # where it goes when un-maximised
    maximized: bool = False

    @classmethod
    def from_dict(cls, data: dict) -> "Place | None":
        try:
            return cls(tuple(data["rect"]), tuple(data["normal"]), bool(data["maximized"]))
        except (KeyError, TypeError, ValueError):
            return None


def visible(place: Place, screens: list[Rect], share: float = 0.25) -> bool:
    """At least `share` of the title bar is on a connected screen (rects are whole monitors):
    a quarter of it is plenty to grab and drag."""
    x, y, width, _ = place.normal if place.maximized else place.rect
    if width <= 0:
        return False
    covered = 0
    for sx, sy, sw, sh in screens:
        left, right = max(x, sx), min(x + width, sx + sw)
        top, bottom = max(y, sy), min(y + TITLE_BAR, sy + sh)
        if right > left and bottom > top:
            covered += (right - left) * (bottom - top)
    return covered >= share * width * TITLE_BAR


def home(rect: Rect, areas: list[Rect]) -> int:
    """Index of the area the rect is mostly on, else the nearest one. `areas` must not be empty."""
    x, y, w, h = rect

    def overlap(area: Rect) -> int:
        ax, ay, aw, ah = area
        return max(0, min(x + w, ax + aw) - max(x, ax)) * max(0, min(y + h, ay + ah) - max(y, ay))

    def distance(area: Rect) -> float:
        ax, ay, aw, ah = area
        return abs(x + w / 2 - (ax + aw / 2)) + abs(y + h / 2 - (ay + ah / 2))

    return max(range(len(areas)), key=lambda i: (overlap(areas[i]), -distance(areas[i])))


def border(dpi: int) -> int:
    """Windows' invisible resize border grows with the screen's scaling: 7 px at 100 %, 11 at
    150 %, a maximised window's 8 and 12 (#365). BORDER is 100 %'s with room to spare."""
    return math.ceil(BORDER * max(dpi, 96) / 96)


def clamp(rect: Rect, works: list[Rect], dpis: list[int] | None = None) -> Rect:
    """The rect fitted into the work area it's mostly on (#299): never wider or taller than it,
    the title bar always inside. Windows' invisible border may stick out left, right and below,
    so a snapped half stays as it is; there's none at the top, where the title bar is (#414).
    `works`: every monitor's work area; `dpis`: their scaling (96 if unknown)."""
    if not works:
        return rect
    x, y, w, h = rect
    i = home(rect, works)
    edge = border(dpis[i] if dpis else 96)
    wx, wy, ww, wh = works[i]
    wx, ww, wh = wx - edge, ww + 2 * edge, wh + edge
    w, h = min(w, ww), min(h, wh)
    return min(max(x, wx), wx + ww - w), min(max(y, wy), wy + wh - h), w, h


def fit(place: Place, works: list[Rect], dpis: list[int] | None = None) -> Place:
    """The whole place clamped (#299): where it is and where it goes when un-maximised."""
    return Place(clamp(place.rect, works, dpis), clamp(place.normal, works, dpis),
                 place.maximized)  # fmt: skip


def layout(found: list["Monitor"]) -> list[list[int]]:
    """The screen layout (#505): every monitor's rect, sorted. Saved with the place."""
    return sorted(list(m.rect) for m in found)


def saved_place(data: dict | None, found: list["Monitor"], say: bool = False) -> Place | None:
    """The saved place, unless the screens changed since it was saved (#505): a screen that
    moved or went away left Marv's window on a screen he couldn't see. Then None: the main
    screen at the default size. A place saved before #505 has no layout and is used as before."""
    data = data or {}
    screens_then = data.get("screens")
    if screens_then is not None and found and sorted(map(list, screens_then)) != layout(found):
        if say:
            log.info("window: the screens changed since its place was saved (then %s): opens on "
                     "the main screen", screens_then)  # fmt: skip
        return None
    return Place.from_dict(data)


def to_screen(rect: Rect, work: Rect) -> tuple[int, int]:
    """Top-left for the window in the middle of a screen's work area (#505); one too big for it
    starts at its top-left, so the title bar is reachable."""
    _, _, w, h = rect
    wx, wy, ww, wh = work
    return wx + max(0, (ww - w) // 2), wy + max(0, (wh - h) // 2)


def corrected(asked: tuple[int, int], got: tuple[int, int], target: tuple[int, int]) -> tuple:
    """A move from outside can land scaled in the window's units (#420: asked 1065, got 710).
    The next ask, scaled back by what the first one did, per axis."""
    return tuple(t if a == 0 or g == 0 else round(t * a / g)
                 for a, g, t in zip(asked, got, target, strict=True))  # fmt: skip


def birth(saved: Place | None, found: list["Monitor"]) -> dict:
    """pywebview's x, y, width and height for the saved place (#365): the window is born on its
    own screen, so it never has to cross to a screen with other scaling, which left it too tall.
    They're in the units of the screen it lands on (#410): pywebview multiplies them by the
    main screen's scaling, and Windows maps that back by the target screen's against the main
    one's, because pywebview's process is system DPI aware. Marv's window, given (-644, 721)
    for the 100 % screen, was found at (-644, 721)."""
    if saved is None or not found or not visible(saved, [m.rect for m in found]):
        return {}
    wanted = fit(saved, [m.work for m in found], [m.dpi for m in found])
    x, y, w, h = wanted.normal if wanted.maximized else wanted.rect
    scale = found[home((x, y, w, h), [m.rect for m in found])].dpi / 96
    args = {"x": round(x / scale), "y": round(y / scale),
            "width": max(1, round(w / scale)), "height": max(1, round(h / scale))}  # fmt: skip
    if wanted.maximized:  # maximised by pywebview itself: no move from outside (#420)
        args["maximized"] = True
    return args


def near(a: Rect, b: Rect, px: int = NEAR) -> bool:
    """Two rects the same but for rounding: the birth lands 1 px off now and then (#420)."""
    return all(abs(p - q) <= px for p, q in zip(a, b, strict=True))


def born_only(window_dpi: int | None, screen_dpi: int | None) -> bool:
    """The window can only be placed at its birth (#420): pywebview's window is system DPI
    aware, and on a screen with other scaling than its own every move from outside lands half
    in its units (Marv's: asked top 1065, got 710 = x 2/3, both with SetWindowPlacement and
    SetWindowPos). The birth (`birth`) puts it right; then it's left alone."""
    return bool(window_dpi and screen_dpi and window_dpi != screen_dpi)


def in_window_units(rect: Rect, window_dpi: int, screen_dpi: int) -> Rect:
    """A rect in real pixels as SetWindowPlacement reads it for a window of another DPI (#410):
    in the window's own units, which Windows maps by screen DPI / window DPI. Marv's top 1082
    came out at 721 (x 2/3) on his 100 % screen for a window at 144 dpi."""
    if not window_dpi or not screen_dpi or window_dpi == screen_dpi:
        return rect
    f = window_dpi / screen_dpi
    x, y, w, h = rect
    return round(x * f), round(y * f), round(w * f), round(h * f)


class Keeper:
    """Reads the place every few seconds and saves it once it settled (debounced). Never saves
    more than fits the screen it's on (`fit`, #299): a wrong size can't grow from start to start."""

    def __init__(
        self,
        read: Callable[[], Place | None],
        save: Callable[[Place], None],
        saved: Place | None,
        clock: Callable[[], float] = time.monotonic,
        fit: Callable[[Place], Place] = lambda place: place,
    ) -> None:
        self._read, self._save, self._saved, self._clock = read, save, saved, clock
        self._fit = fit
        self._seen: Place | None = None
        self._since = 0.0

    def check(self) -> None:
        place = self._read()  # None while minimised: that's not a place to come back to
        place = self._fit(place) if place is not None else None
        if place is None or place == self._saved:
            self._seen = None
            return
        now = self._clock()
        if place != self._seen:
            self._seen, self._since = place, now
        elif now - self._since >= SETTLE_S:
            self._save(place)
            self._saved, self._seen = place, None

    def forget(self) -> None:
        self._saved = self._seen = None


# Windows -----------------------------------------------------------------------------------

_SW_SHOWNORMAL, _SW_SHOWMINIMIZED, _SW_SHOWMAXIMIZED, _SW_SHOWMINNOACTIVE = 1, 2, 3, 7
_SW_SHOWNOACTIVATE, _SW_RESTORE = 4, 9
_PER_MONITOR_AWARE_V2 = -4


def _win32():
    import ctypes
    from ctypes import wintypes

    class Placement(ctypes.Structure):
        _fields_ = [("length", wintypes.UINT), ("flags", wintypes.UINT),
                    ("showCmd", wintypes.UINT), ("ptMinPosition", wintypes.POINT),
                    ("ptMaxPosition", wintypes.POINT),
                    ("rcNormalPosition", wintypes.RECT)]  # fmt: skip

    user32 = ctypes.windll.user32
    user32.SetThreadDpiAwarenessContext.restype = ctypes.c_void_p
    user32.SetThreadDpiAwarenessContext.argtypes = [ctypes.c_void_p]
    user32.SetThreadDpiAwarenessContext(_PER_MONITOR_AWARE_V2)  # real pixels on every screen
    return ctypes, wintypes, user32, Placement


def _rect(r) -> Rect:
    return r.left, r.top, r.right - r.left, r.bottom - r.top


def read(hwnd: int) -> Place | None:
    """The window's place now; None while minimised or gone."""
    ctypes, wintypes, user32, Placement = _win32()
    placement = Placement(length=ctypes.sizeof(Placement))
    rect = wintypes.RECT()
    if not user32.GetWindowPlacement(hwnd, ctypes.byref(placement)):
        return None
    if placement.showCmd == _SW_SHOWMINIMIZED or user32.IsIconic(hwnd):
        return None
    user32.GetWindowRect(hwnd, ctypes.byref(rect))
    user32.GetDpiForWindow.argtypes = [wintypes.HWND]
    normal = _rect(placement.rcNormalPosition)  # in the window's own units, like apply's (#410)
    window_dpi, screen_dpi = user32.GetDpiForWindow(hwnd), _screen_dpi(hwnd)
    if window_dpi and screen_dpi and window_dpi != screen_dpi:
        normal = in_window_units(normal, screen_dpi, window_dpi)  # back into real pixels
    return Place(_rect(rect), normal, placement.showCmd == _SW_SHOWMAXIMIZED)


def apply(hwnd: int, place: Place, minimized: bool = False) -> None:
    """Back where it was. Maximised comes back maximised; a snapped half at its rectangle.
    A normal window only gets SetWindowPos, in real pixels: SetWindowPlacement reads its rect in
    the window's own units, and the two together left Marv's window 1399 px tall (#410)."""
    ctypes, wintypes, user32, Placement = _win32()
    if not (minimized or place.maximized):
        if user32.IsZoomed(hwnd) or user32.IsIconic(hwnd):
            user32.ShowWindow(hwnd, _SW_SHOWNOACTIVATE)  # back to normal, the game keeps focus
        x, y, w, h = place.rect
        user32.SetWindowPos(hwnd, None, x, y, w, h, 0x0004 | 0x0010)  # NOZORDER | NOACTIVATE
        return
    placement = Placement(length=ctypes.sizeof(Placement))
    user32.GetWindowPlacement(hwnd, ctypes.byref(placement))
    user32.GetDpiForWindow.argtypes = [wintypes.HWND]
    rect = place.normal if place.maximized else place.rect
    x, y, w, h = in_window_units(rect, user32.GetDpiForWindow(hwnd), _dpi_at(rect) or 96)
    placement.rcNormalPosition = wintypes.RECT(x, y, x + w, y + h)
    placement.showCmd = _SW_SHOWMINNOACTIVE if minimized else _SW_SHOWMAXIMIZED
    user32.SetWindowPlacement(hwnd, ctypes.byref(placement))


def move(hwnd: int, x: int, y: int) -> None:
    """Only the window's top-left: it keeps its size (SWP_NOSIZE)."""
    _, _, user32, _ = _win32()
    user32.SetWindowPos(hwnd, None, x, y, 0, 0, 0x0001 | 0x0004 | 0x0010)


_AWARENESS = {0: "DPI unaware", 1: "system DPI aware", 2: "per-monitor DPI aware"}


def _window_dpi(hwnd: int) -> int | None:
    """The window's own DPI (pywebview's: the main screen's); None if Windows won't say."""
    try:
        _, wintypes, user32, _ = _win32()
        user32.GetDpiForWindow.argtypes = [wintypes.HWND]
        return int(user32.GetDpiForWindow(hwnd)) or None
    except Exception:
        return None


def _screen_dpi(hwnd: int) -> int | None:
    """The scaling of the screen the window is on, as a DPI; None if Windows won't say."""
    try:
        ctypes, wintypes, user32, _ = _win32()
        user32.MonitorFromWindow.restype = wintypes.HMONITOR
        user32.MonitorFromWindow.argtypes = [wintypes.HWND, wintypes.DWORD]
        shcore = ctypes.windll.shcore
        shcore.GetDpiForMonitor.argtypes = [wintypes.HMONITOR, ctypes.c_int,
                                            ctypes.POINTER(wintypes.UINT),
                                            ctypes.POINTER(wintypes.UINT)]  # fmt: skip
        dpi_x, dpi_y = wintypes.UINT(0), wintypes.UINT(0)
        shcore.GetDpiForMonitor(user32.MonitorFromWindow(hwnd, 2), 0, ctypes.byref(dpi_x),
                                ctypes.byref(dpi_y))  # fmt: skip  # 2: the nearest screen
        return int(dpi_x.value) or None
    except Exception:
        return None


def _dpi_at(rect: Rect) -> int | None:
    """The scaling of the screen a rect is mostly on (real pixels); None if Windows won't say."""
    try:
        found = monitors()
        return found[home(rect, [m.rect for m in found])].dpi if found else None
    except Exception:
        return None


def describe(hwnd: int) -> str:
    """Where the window is and how it scales (#365): its own DPI, its screen's DPI and how
    DPI aware its process is. A window that doesn't follow its screen's DPI is resized by
    Windows when it crosses screens."""
    try:
        ctypes, wintypes, user32, _ = _win32()
        user32.GetDpiForWindow.argtypes = [wintypes.HWND]
        user32.GetWindowDpiAwarenessContext.restype = ctypes.c_void_p
        user32.GetWindowDpiAwarenessContext.argtypes = [wintypes.HWND]
        user32.GetAwarenessFromDpiAwarenessContext.argtypes = [ctypes.c_void_p]
        user32.AreDpiAwarenessContextsEqual.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
        context = user32.GetWindowDpiAwarenessContext(hwnd)
        awareness = _AWARENESS.get(user32.GetAwarenessFromDpiAwarenessContext(context), "?")
        if user32.AreDpiAwarenessContextsEqual(context, _PER_MONITOR_AWARE_V2):
            awareness = "per-monitor DPI aware v2"
        place = read(hwnd)
        return (
            f"at {place.rect if place else None}, window {user32.GetDpiForWindow(hwnd)} dpi,"
            f" its screen {_screen_dpi(hwnd)} dpi, {awareness}"
        )
    except Exception as error:  # a diagnosis never stops the restore
        return f"no DPI details ({error})"


@dataclass(frozen=True)
class Monitor:
    rect: Rect
    work: Rect  # without the taskbar
    dpi: int  # 96 = 100 % scaling


def monitors() -> list[Monitor]:
    """Every connected monitor with its work area and scaling, in screen pixels."""
    ctypes, wintypes, user32, _ = _win32()

    class Info(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT),
                    ("rcWork", wintypes.RECT), ("dwFlags", wintypes.DWORD)]  # fmt: skip

    found: list[Monitor] = []
    # Declared, or a 64-bit monitor handle overflows ctypes' default int and the callback
    # fails silently, which ends the enumeration with no monitors at all (#299, CI).
    user32.GetMonitorInfoW.argtypes = [wintypes.HMONITOR, ctypes.POINTER(Info)]
    shcore = getattr(ctypes.windll, "shcore", None)
    if shcore is not None:
        shcore.GetDpiForMonitor.argtypes = [wintypes.HMONITOR, ctypes.c_int,
                                            ctypes.POINTER(wintypes.UINT),
                                            ctypes.POINTER(wintypes.UINT)]  # fmt: skip

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HMONITOR, wintypes.HDC,
                        ctypes.POINTER(wintypes.RECT), wintypes.LPARAM)  # fmt: skip
    def visit(monitor, _dc, rect, _data):
        whole = _rect(rect.contents)
        try:
            info = Info(cbSize=ctypes.sizeof(Info))
            work = _rect(info.rcWork) if user32.GetMonitorInfoW(monitor, ctypes.byref(info)) \
                else whole  # fmt: skip
            dpi_x, dpi_y = wintypes.UINT(96), wintypes.UINT(96)
            if shcore is not None:
                shcore.GetDpiForMonitor(monitor, 0, ctypes.byref(dpi_x), ctypes.byref(dpi_y))
            found.append(Monitor(whole, work, int(dpi_x.value) or 96))
        except Exception:  # never lose the monitor itself over its details
            log.warning("window: no details for screen %s", whole, exc_info=True)
            found.append(Monitor(whole, whole, 96))
        return True

    user32.EnumDisplayMonitors(None, None, visit, 0)
    return found


def screens() -> list[Rect]:
    """Every connected monitor, in screen pixels."""
    return [m.rect for m in monitors()]


def birth_args() -> dict:
    """`birth` on this PC, for pywebview's window before it opens; {} on any hiccup. On its own
    thread, so the caller's DPI awareness stays as it was."""
    from yaptracker import config

    args: dict = {}

    def work() -> None:
        try:
            found = monitors()
            args.update(birth(saved_place(config.window_place(), found), found))
        except Exception:
            log.warning("window: no saved place to open at", exc_info=True)

    thread = threading.Thread(target=work, name="window birth", daemon=True)
    thread.start()
    thread.join(5)
    if args:
        log.info("window: opens at %s (main screen's units)", args)
    return dict(args)


def keep(find: Callable[[], int | None], minimized: Callable[[], bool] | bool,
         stop: threading.Event) -> None:  # fmt: skip
    """The app's window thread: restore the saved place once the window exists, then save
    changes. Stops with `stop`; any Windows hiccup only costs the place, never the app. A
    window that is gone while the app runs on (its start was tried again, #877) is looked for
    anew."""
    while not stop.is_set() and _keep(find, minimized, stop):
        log.info("window: the one whose place was kept is gone, looking for the new one")
        _kept.clear()


def _keep(find: Callable[[], int | None], minimized: Callable[[], bool] | bool,
          stop: threading.Event) -> bool:  # fmt: skip
    """`keep` for one window. True when that window is gone and the app isn't stopping."""
    from yaptracker import config

    try:
        hwnd = None
        tries = 0
        while not stop.is_set():  # the window shows up a few seconds after the server
            hwnd = find()
            tries += 1
            if tries == 120:  # a second try or a late window still gets its place (#877)
                log.warning("window: none after 60 s, still looking for it")
            if hwnd or stop.wait(0.5 if tries < 120 else 5.0):
                break
        if not hwnd:
            return False
        if callable(minimized):  # asked now: a window opened on request is shown (#878)
            minimized = minimized()
        found = monitors()
        log.info("window: screens %s", "; ".join(  # so the next report explains itself (#299)
            f"{m.rect} work {m.work} at {round(100 * m.dpi / 96)} %" for m in found))  # fmt: skip
        works, dpis = [m.work for m in found], [m.dpi for m in found]
        saved = saved_place(config.window_place(), found, say=True)  # (#505)
        if saved is not None and visible(saved, [m.rect for m in found]):
            wanted = fit(saved, works, dpis)
            if wanted != saved:
                log.info("window: saved place %s (normal %s) doesn't fit its screen, now %s"
                         " (normal %s)", saved.rect, saved.normal, wanted.rect,
                         wanted.normal)  # fmt: skip
            restore(hwnd, wanted, minimized, stop, found)
            saved = wanted
        elif saved is not None:
            log.info("window: saved place %s is off every screen, default place", saved.rect)

        def save(place: Place) -> None:  # with the screens it's on now (#505)
            config.save_window_place({**asdict(place), "screens": layout(monitors())})

        if saved is not None and "screens" not in (config.window_place() or {}):
            save(saved)  # a place from before #505: its screens from now on
        keeper = Keeper(lambda: read(hwnd), save, saved, fit=lambda p: fit(p, works, dpis))
        _kept.update(hwnd=hwnd, keeper=keeper)
        while not stop.wait(POLL_S):
            if not _win32()[2].IsWindow(hwnd):
                return not stop.wait(2.0)  # closed by the user: the app stops in a moment
            keeper.check()
    except Exception:
        log.exception("window: couldn't keep its place")
    return False


_kept: dict = {}  # the window and its keeper, once found


def restore(hwnd: int, wanted: Place, minimized: bool, stop: threading.Event,
            found: list[Monitor] | None = None) -> None:  # fmt: skip
    """Back at the saved place, checked (#299). The window is born on its screen (`birth`,
    #365); if it isn't there anyway, it's moved there first and only sized once it took on that
    screen's scaling: sized while crossing to other scaling, it came back too tall."""
    log.info("window: found %s", describe(hwnd))
    born = read(hwnd)
    target = found[home(wanted.rect, [m.rect for m in found])] if found else None
    if target is not None and born_only(_window_dpi(hwnd), target.dpi):
        log.info("window: left where it was born, %s for %s: on a screen with other scaling a "
                 "move from outside lands half in the window's units (#420)",
                 born.rect if born else "minimised", wanted.rect)  # fmt: skip
        return
    if not (minimized or wanted.maximized) and born is not None and near(born.rect, wanted.rect):
        log.info("window: born at its place %s", wanted.rect)  # nothing to fix (#410)
        return
    if minimized or wanted.maximized:
        apply(hwnd, wanted, minimized)
        log.info("window: back at %s%s", wanted.rect, " (maximised)" if wanted.maximized else "")
        return
    if target is not None and _screen_dpi(hwnd) != target.dpi:
        move(hwnd, *wanted.rect[:2])
        for _ in range(10):  # its scaling follows within a moment
            if _screen_dpi(hwnd) == target.dpi or stop.wait(ARRIVE_S / 10):
                break
        log.info("window: moved to its screen first, now %s", describe(hwnd))
    apply(hwnd, wanted)
    stop.wait(ARRIVE_S)
    got = read(hwnd)
    if got is not None and got.rect != wanted.rect:
        apply(hwnd, wanted)
    stop.wait(LATE_S - ARRIVE_S)
    late = read(hwnd)
    if got is None or late is None or got.rect == late.rect == wanted.rect:
        log.info("window: back at %s", wanted.rect)
        return
    log.info("window: asked %s, got %s after %g s, %s after %g s; %s", wanted.rect, got.rect,
             ARRIVE_S, late.rect, LATE_S, describe(hwnd))  # fmt: skip
    if target is not None and late.rect[3] > target.work[3] + 2 * border(target.dpi):
        log.warning("window: still taller than its screen (%d of %d px): something in the window"
                    " keeps it that tall", late.rect[3], target.work[3])  # fmt: skip


def bring_to_mouse(hwnd: int) -> None:
    """A second start (#505): the running window comes to the screen under the mouse."""
    ctypes, wintypes, user32, _ = _win32()
    point = wintypes.POINT()
    user32.GetCursorPos(ctypes.byref(point))
    show, minimised = user32.ShowWindow, lambda h: bool(user32.IsIconic(h))
    come_to(hwnd, (point.x, point.y), monitors(), read, move, show, minimised)


def come_to(
    hwnd: int,
    mouse: tuple[int, int],
    found: list[Monitor],
    read: Callable[[int], Place | None],
    move: Callable[[int, int, int], None],
    show: Callable[[int, int], object],
    minimised: Callable[[int], bool],
) -> bool:
    """In the middle of the mouse's screen at its size, restored if minimised, maximised again
    if it was. Checked: a move from outside can land scaled (#420), so a wrong landing is asked
    once more, corrected. True if it's on the mouse's screen."""
    if not found:
        return False
    rects = [m.rect for m in found]
    there = home((*mouse, 1, 1), rects)
    if minimised(hwnd):
        show(hwnd, _SW_RESTORE)
    place = read(hwnd)
    if place is None:
        return False
    screen = [rects[there]]

    def on_it(rect: Rect) -> bool:  # its title bar on the mouse's screen
        return visible(Place(rect, rect), screen)

    if on_it(place.rect):
        return True  # already there: only to the front
    maximized = place.maximized
    if maximized:
        show(hwnd, _SW_RESTORE)
        place = read(hwnd) or place
    target = to_screen(place.rect, found[there].work)
    move(hwnd, *target)
    got = read(hwnd)
    if got is not None and not on_it(got.rect):
        move(hwnd, *corrected(target, got.rect[:2], target))
        got = read(hwnd)
    if maximized:
        show(hwnd, _SW_SHOWMAXIMIZED)
    arrived = got is not None and on_it(got.rect)
    log.info("window: brought to the screen under the mouse (second start)%s",
             "" if arrived else f", but it landed at {got.rect if got else None}")  # fmt: skip
    return arrived


def reset() -> bool:
    """Settings' Reset window position: forget the saved place and put the window in the
    middle of the main screen at its size - rescues one stuck off-screen. True if moved."""
    from yaptracker import config

    config.save_window_place(None)
    hwnd, keeper = _kept.get("hwnd"), _kept.get("keeper")
    if keeper is not None:
        keeper.forget()
    place = read(hwnd) if hwnd else None
    main = next((s for s in screens() if s[:2] == (0, 0)), None) if hwnd else None
    if place is not None and main is not None:
        w, h = min(place.normal[2], main[2]), min(place.normal[3], main[3])
        x, y = main[0] + (main[2] - w) // 2, main[1] + (main[3] - h) // 2
        apply(hwnd, Place((x, y, w, h), (x, y, w, h)))
        log.info("window: reset to the middle of the main screen")
        return True
    return False
