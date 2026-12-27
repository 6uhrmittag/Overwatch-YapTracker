"""App frame: logo, icon rail on the left, one content area."""

import contextlib
import functools
import logging
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from nicegui import Client, app, ui

from yaptracker import demo, runtime
from yaptracker.silly import _lab
from yaptracker.ui import (
    icons,
    look,
    own_css,
    page_policy,
    search,
    sessions,
    silly_lab,
    timing,
    views,
    yapped_demo,
    yapped_show,
    yapped_slides,
    yappers,
)
from yaptracker.ui.quick_verdict import UndoBar
from yaptracker.ui.updates import watch_after_update

STATIC_DIR = Path(__file__).parent / "static"
STATIC_URL = "/static"


@dataclass(frozen=True)
class View:
    key: str
    label: str
    icon: str
    render: Callable[[], None]
    bottom: bool = False  # pinned to the bottom of the rail


VIEWS = [
    View("live", "Live", icons.LIVE, views.live),
    View("yappers", "Yappers", icons.YAPPERS, yappers.yappers),
    View("sessions", "Sessions", icons.SESSIONS, sessions.sessions),
    View("search", "Search", icons.SEARCH, search.search),
    View("settings", "Settings", icons.SETTINGS, views.settings, bottom=True),
]


def register_static_files() -> None:
    app.add_static_files(STATIC_URL, STATIC_DIR)
    look.serve_pictures()  # a theme's (#981)
    own_css.serve()
    page_policy.install()  # nothing from the internet (#981)


def _rail_button(view: View, on_click: Callable[[str], None]) -> ui.element:
    button = (
        ui.element("button")
        .classes("yt-rail-item")
        .props(f'type="button" aria-label="{view.label}" title="{view.label}"')
        .mark(f"nav-{view.key}")
        .on("click", lambda: on_click(view.key))
    )
    with button:
        ui.html(view.icon, sanitize=False)
    return button


def _view(key: str) -> View:
    """The main view of this name; Live for one that isn't there (a lab tab that went)."""
    return next((v for v in VIEWS if v.key == key), VIEWS[0])


class _LabTabs:
    """The Silly Lab's own tabs in the rail (#970): there while their feature is on, and they
    follow its switches at once."""

    def __init__(self, buttons: dict[str, ui.element], on_click: Callable[[str], None]) -> None:
        self.views: dict[str, View] = {}
        self._buttons, self._on_click, self._seen = buttons, on_click, None
        self._slot = ui.element("div").classes("yt-rail-lab")
        self.follow(None)

    def follow(self, open_view: str | None, leave: Callable[[], None] | None = None) -> None:
        """`leave` when the view that is open was one of these and is gone now (switched off or
        crashed)."""
        if self._seen == _lab.version():
            return
        self._seen = _lab.version()
        now = {silly_lab.page_key(f): f for f in silly_lab.pages()}
        if list(now) == list(self.views):
            return
        was_mine = open_view in self.views
        for gone in self.views:
            del self._buttons[gone]
        self.views.clear()
        self._slot.clear()
        with self._slot:
            for key, feature in now.items():
                draw = functools.partial(silly_lab.page, feature)
                self.views[key] = View(key, feature.page.label, feature.page.icon, draw)
                self._buttons[key] = _rail_button(self.views[key], self._on_click)
        if open_view in self.views:
            self._buttons[open_view].classes(add="is-active").props('aria-current="page"')
        elif was_mine and leave is not None:
            leave()


def _too_new(why: str) -> None:
    """An older YapTracker on a newer database (#352): one screen in words, nothing else runs."""
    with ui.element("main").classes("yt-main"), ui.element("div").classes("yt-view"):
        with ui.element("section").classes("yt-card").mark("data-too-new"):
            with ui.element("div").classes("yt-card-body"):
                ui.label("Your data is from a newer YapTracker").classes("yt-h2")
                ui.label(
                    "This version can't read it, so it leaves it alone. Nothing is recorded and "
                    "nothing is lost. Run the newest setup.exe to get the newest version back."
                ).classes("yt-hint")
                ui.label(why).classes("yt-meta")


log = logging.getLogger(__name__)
_loads = {"n": 0}
_connects = {"n": 0}


def _connected(page: Client) -> None:
    """A page (re)connected. Pages that lost their window go now: kept for app.RECONNECT_S so a
    stall doesn't cost the page (#562), a page the window has replaced would otherwise run its
    timers (Live's refresh, What's new) for minutes with nobody looking."""
    page.yt_connected = True
    _connects["n"] += 1
    for other in list(Client.instances.values()):
        stale = getattr(other, "yt_connected", False) and not other.has_socket_connection
        if other is page or not stale:
            continue
        waiting = getattr(other, "_delete_tasks", {})  # NiceGUI's own, later delete: not twice
        for task in list(waiting.values()):
            task.cancel()
        waiting.clear()
        with contextlib.suppress(KeyError):  # gone already
            other.delete()


def connects() -> int:
    """How often a page was up (built, loaded and connected) since the start (#896)."""
    return _connects["n"]


def loads() -> int:
    """How often the window asked for its page since the start (#877)."""
    return _loads["n"]


def root() -> None:
    """Build the whole window for one client."""
    # Once per start in the app's window; more often, it lost its page and loaded it again
    # (#562). (--dev: every browser tab counts.)
    _loads["n"] += 1
    log.info("ui: page loaded (%d since the start)", _loads["n"])
    page = ui.context.client
    page.on_connect(lambda: _connected(page))
    ui.add_head_html(f'<link rel="stylesheet" href="{STATIC_URL}/theme.css">')
    look.on_page()  # your theme (#981) and chat colours (#401)
    ui.add_head_html(f'<script defer src="{STATIC_URL}/follow.js"></script>')  # Live follows (#166)
    ui.add_head_html(f'<script defer src="{STATIC_URL}/copy.js"></script>')  # clean copies (#221)
    if runtime.data_too_new:
        _too_new(runtime.data_too_new)
        return

    buttons: dict[str, ui.element] = {}
    client = ui.context.client  # not from the caller: a closed dialog has no context left

    current = {"view": None}
    own = own_css.PageCss(lambda: current["view"])  # after the theme (#981)

    def show(key: str, **kwargs) -> None:
        view = lab_tabs.views.get(key) or _view(key)
        key = view.key
        current["view"] = key
        look.drop_draft(client)  # a theme you were changing in Settings (#981)
        client.yt_back = None  # the view says when it opens a sub-page (#404)
        content.classes(remove="yt-calm")
        for view_key, button in buttons.items():
            if view_key == key:
                button.classes(add="is-active").props('aria-current="page"')
            else:
                button.classes(remove="is-active").props(remove="aria-current")
        content.clear()
        with content, timing.view(key):  # slow views say so in the log (#387)
            view.render(**kwargs)

    def rail(key: str) -> None:
        """Another tab opens as always. The tab you're on (#404): from a sub-page back to its main
        view, without the pop-in; on its main view nothing happens, so nothing is lost."""
        if key != current["view"]:
            show(key)
            return
        back = getattr(client, "yt_back", None)
        if back is not None:
            client.yt_back = None
            content.classes(add="yt-calm")
            back()

    # Other views can switch views: a familiar-face card opens the profile (#26).
    ui.context.client.yt_show = show

    with ui.element("div").classes("yt-app"):
        with ui.element("nav").classes("yt-rail").props('aria-label="Main"'):
            with ui.element("div").classes("yt-logo").props('aria-label="YapTracker"'):
                ui.html(icons.LOGO, sanitize=False)
            for view in VIEWS:
                if not view.bottom:
                    buttons[view.key] = _rail_button(view, rail)
            lab_tabs = _LabTabs(buttons, rail)
            ui.element("div").classes("yt-rail-spacer")
            for view in VIEWS:
                if view.bottom:
                    buttons[view.key] = _rail_button(view, rail)
        content = ui.element("main").classes("yt-main")
    ui.context.client.yt_undo = UndoBar()  # Saved + Undo after quick verdicts and notes (#220)
    own.question()

    show(VIEWS[0].key)
    if demo.ENABLED and "yapped" in page.request.query_params:  # --dev: localhost:8080/?yapped
        year = yapped_demo.year()
        yapped_show.show(yapped_slides.build(year, yapped_demo.extras()), yapped_slides.title(year))
    watch_after_update()  # What's new once after an update (#412)

    # Paused must be visible from any view and from the taskbar (#20).
    title = {"paused": None}

    def update_title() -> None:
        paused = runtime.pause.paused
        if paused != title["paused"]:
            title["paused"] = paused
            ui.page_title("YapTracker - paused" if paused else "YapTracker")

    def every_second() -> None:
        update_title()
        lab_tabs.follow(current["view"], lambda: show(VIEWS[0].key))
        own.tick()

    ui.timer(1.0, every_second)

    # Ctrl+Alt+F (#27): the hotkey brings the window forward; here Live opens with
    # "Who's that?" focused, from whichever view was open.
    lookup = {"handled": runtime.lookup_requested}

    def check_lookup() -> None:
        if runtime.lookup_requested == lookup["handled"]:
            return
        lookup["handled"] = runtime.lookup_requested
        if current["view"] != "live":
            show("live")
        focus = getattr(ui.context.client, "yt_focus_lookup", None)
        if focus is not None:
            focus()

    ui.timer(0.25, check_lookup)
