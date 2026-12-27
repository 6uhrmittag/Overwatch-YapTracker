"""My own CSS on the page (#981): its stylesheet after the theme's, the question "Keep this
look?", and the check that the menu, the status and the chat can still be seen. The file and the
switch's state: yaptracker/own_css.py. That nothing loads from the internet: page_policy.py."""

import asyncio
import json
import logging
from collections.abc import Callable

from nicegui import Client, app, background_tasks, ui
from starlette.responses import Response

from yaptracker import logs, own_css
from yaptracker.ui.components import button, set_switch, switch

log = logging.getLogger(__name__)

URL = "/own.css"
CHECK_S = 10.0  # no answer from the open page for this long: something is wrong with it
HINT = "Loads custom.css after your theme. Experimental, only for your own PC."
HINT_2 = "Class names can change with any update. Nothing from the internet loads."
HINT_3 = "Can't use the window? Empty custom.css, or start YapTracker with --no-css."
PARTS = {  # what has to stay visible: any one element of each selector
    "menu": ('.yt-rail [aria-label="Live"]', '.yt-rail [aria-label="Settings"]'),
    "status": (".yt-header .yt-pill", ".yt-header .yt-pill > :last-child"),
    "chat": (".yt-card--chat .yt-feed", ".yt-card--chat .yt-lines", ".yt-card--chat .yt-line"),
}

# A <link>, so nothing in the file can get out of it. The old one goes when the new one is there.
_SWAP = """(() => {
  const old = [...document.querySelectorAll('.yt-own-css')], href = HREF;
  const clear = () => old.forEach(e => e.remove());
  if (!href) return clear();
  const link = document.createElement('link');
  link.rel = 'stylesheet'; link.className = 'yt-own-css'; link.href = href;
  link.onload = link.onerror = clear;
  (old.at(-1) || document.getElementById('yt-theme')).after(link);
})()"""
# What can't be seen now is looked at again without the CSS, in one go, so it never flashes. Only
# what it hides itself counts, not an open dialog, a tiny window or a chat you scrolled away.
_LOOK = """(async () => {
  const later = {later: true}, wait = ms => new Promise(done => setTimeout(done, ms));
  const mine = () => { const all = document.querySelectorAll('.yt-own-css');
    return all.length === 1 && all[0].href.includes(VERSION) && all[0].sheet; };
  for (let n = 0; n < 20 && !mine(); n++) await wait(100);
  await wait(700);
  const sheet = mine();
  if (!sheet || document.hidden || innerWidth < 300 || innerHeight < 200) return later;
  const seen = e => {
    const r = e.getBoundingClientRect(), x = r.x + r.width / 2, y = r.y + r.height / 2;
    if (r.width < 8 || r.height < 8 || getComputedStyle(e).visibility !== 'visible') return false;
    let opacity = 1;
    for (let up = e; up; up = up.parentElement) opacity *= getComputedStyle(up).opacity;
    return opacity > 0.1 && e.contains(document.elementFromPoint(x, y));
  };
  const found = Object.entries(PARTS).map(([name, places]) =>
    [name, places.map(place => [...document.querySelectorAll(place)].reverse())])
    .filter(([, places]) => places[0].length);
  const look = () => found.map(([, places]) => places.map(all => all.some(seen)));
  const now = look();
  if (now.flat().every(Boolean)) return {seen: found.map(([name]) => name), hidden: []};
  let without;
  sheet.disabled = true;
  try { without = look(); } finally { sheet.disabled = false; }
  const hidden = found.filter((_, i) => now[i].some((ok, k) => !ok && without[i][k]));
  if (!hidden.length && !without[0].every(Boolean)) return later;
  return {seen: found.map(([name]) => name), hidden: hidden.map(([name]) => name)};
})()"""


def serve() -> None:
    @app.get(URL)
    def own() -> Response:
        if not own_css.is_on():
            return Response(status_code=404)
        return Response(own_css.css().data, media_type="text/css",
                        headers={"Cache-Control": "no-store",
                                 "X-Content-Type-Options": "nosniff"})  # fmt: skip


def _href() -> str:
    version = own_css.css().version if own_css.is_on() else ""
    return f"{URL}?v={version}" if version else ""


class PageCss:
    """One open page: which file it shows and what was seen of it."""

    def __init__(self, view: Callable[[], str | None]) -> None:
        """For a page that is being built, after the theme."""
        self._client, self._view = ui.context.client, view
        self._href = _href()
        if self._href:
            ui.add_head_html(f'<link rel="stylesheet" class="yt-own-css" href="{self._href}">')
        self._bar: ui.element | None = None
        self._draw: Callable[[], bool] | None = None  # Settings' row, while it is open
        self._version, self._left, self._busy = "", set(PARTS), False
        self._client.yt_own_css = self

    def question(self) -> None:
        """Over every view, so you can look around before you answer. The clock that switches it
        off isn't in here: it runs whether this can be seen or not (`_switched_on`)."""
        with ui.element("div").classes("yt-keep yt-hidden").mark("own-css-ask") as self._bar:
            with ui.element("div"):
                ui.label("Keep this look?").classes("yt-h2")
                ui.label(f"No answer in {own_css.KEEP_S:g} seconds switches it off.").classes(
                    "yt-hint"
                )
            button("Keep", _keep, "primary").mark("own-css-keep")
            button("Switch it off", switch_off).mark("own-css-off")
        self.sync()

    def on_change(self, draw: Callable[[], bool]) -> None:
        self._draw = draw

    def sync(self) -> None:
        """The page shows what is so now."""
        href = _href()
        if href != self._href:
            self._href = href
            self._client.run_javascript(_SWAP.replace("HREF", json.dumps(href)))
        if self._bar is not None:
            self._bar.classes(**{"remove" if own_css.asking() else "add": "yt-hidden"})
        if self._draw is not None and not self._draw():
            self._draw = None

    def tick(self) -> None:
        """Once a second. Off costs nothing: the file isn't looked at."""
        if not own_css.is_on():
            return
        self.sync()
        version = own_css.unchecked()
        if not version:
            return
        if version != self._version:
            self._version, self._left = version, set(PARTS)
        # the status and the chat are on Live: looked at once it opens
        if not self._busy and ("menu" in self._left or self._view() == "live"):
            self._busy = True
            background_tasks.create(self._look(version), name="own css check")

    async def _look(self, version: str) -> None:
        try:
            answer = await self._client.run_javascript(
                _LOOK.replace("VERSION", json.dumps(version)).replace("PARTS", json.dumps(PARTS)),
                timeout=CHECK_S,
            )
        except TimeoutError:
            answer = {"hidden": None} if self._client.has_socket_connection else None
        finally:
            self._busy = False
        # None: the page is gone. Another version by now: that one gets its own look.
        if not isinstance(answer, dict) or answer.get("later") or own_css.unchecked() != version:
            return
        if answer["hidden"] is None:
            switch_off("I couldn't check your own CSS, so I switched it off.")
        elif answer["hidden"]:
            what = " and ".join(f"the {part}" for part in answer["hidden"])
            switch_off(f"Your own CSS hid {what}, so I switched it off.")
        else:
            self._left -= set(answer["seen"])
            if not self._left:
                own_css.fine()


def _everywhere() -> None:
    for client in list(Client.instances.values()):
        page = getattr(client, "yt_own_css", None)
        if page is None:
            continue
        try:
            with client:
                page.sync()
        except Exception:  # one page that is going away must not keep the others from it
            log.exception("own css: a page can't be changed")


def _switched_on() -> None:
    trial = own_css.try_it()

    async def time_is_up() -> None:
        await asyncio.sleep(own_css.KEEP_S)
        if own_css.end_trial(trial):
            _everywhere()

    background_tasks.create(time_is_up(), name="own css trial")
    _everywhere()


def _keep() -> None:
    own_css.keep()
    _everywhere()


def switch_off(why: str = "") -> None:
    if own_css.is_on():
        own_css.off(why)
        _everywhere()


def own_css_row() -> None:
    """The switch in Settings -> Experimental, and what happened to it in words."""
    row = switch("My own CSS", own_css.is_on(), lambda on: _switched_on() if on else switch_off(),
                 hint=HINT).mark("own-css-switch")  # fmt: skip
    with row.parent_slot.parent:
        ui.label(HINT_2).classes("yt-hint")
        ui.label(HINT_3).classes("yt-hint")
    more = ui.element("div").classes("yt-own-css-more")
    shown: dict = {"state": None}

    def draw() -> bool:
        if more.is_deleted:
            return False
        on = own_css.is_on()
        state = (on, own_css.css().problem if on else own_css.why_off())
        if state == shown["state"]:
            return True
        shown["state"] = state
        set_switch(row, on)
        more.clear()
        with more:
            if state[1]:
                ui.label(state[1]).classes("yt-hint yt-hint--warn").mark("own-css-said")
            if on:
                ui.label(str(own_css.file())).classes("yt-meta yt-mono")
                folder = button("Open its folder", lambda: logs.open_folder(own_css.file().parent),
                                "quiet").mark("own-css-folder")  # fmt: skip
                if not logs.folder_opens():
                    folder.props('disabled title="Opens Explorer, so only on Windows"')
        return True

    page = getattr(ui.context.client, "yt_own_css", None)
    if page is not None:
        page.on_change(draw)
    draw()
