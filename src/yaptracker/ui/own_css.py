"""My own CSS on the page (#981): its stylesheet after the theme's, the question "Keep this
look?", and the check that the menu, the status and the chat can still be seen. The file and the
switch's state: yaptracker/own_css.py. That nothing loads from the internet: page_policy.py."""

import asyncio
import json
import logging
import time
from collections.abc import Callable

from nicegui import Client, app, background_tasks, core, ui
from starlette.responses import Response

from yaptracker import config, logs, own_css, runtime
from yaptracker.ui.components import button, set_switch, switch

log = logging.getLogger(__name__)

URL = "/own.css"
CHECK_S = 10.0  # the page has this long to answer the check
# So many in a row without an answer, from a page that is shown and not in a match: something is
# wrong with it. One alone says nothing: the app can wait long for a core (#562).
MISSES = 4
WAITS_S = (5.0, 15.0, 60.0)  # before the next look, when not all could be seen yet; then the last
HINT = "Loads custom.css after your theme. Experimental, only for your own PC."
HINT_2 = "Class names can change with any update. Nothing from the internet loads."
HINT_3 = "Can't use the window? Empty custom.css, or start YapTracker with --no-css."
PARTS = {  # what has to stay visible: any one element of every selector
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
# Tells Python when the page is hidden or shown again: a hidden one may never answer.
_WATCH = """(() => { const tell = () => emitEvent('yt-shown', !document.hidden);
  if (!window.ytShown) document.addEventListener('visibilitychange', tell);
  window.ytShown = true; tell(); })()"""
# What can't be seen now is looked at again without the CSS, in one go, so it never flashes. Only
# what it hides itself counts, not an open dialog, a tiny window or a chat you scrolled away. The
# CSS going off starts transitions and the cards' pop-in: they are put at their end, or a hidden
# chat would look hidden without the CSS, too. Hidden counts only twice in a row, as something
# may just be coming in. "seen": every place of the part is there and can be seen.
_LOOK = """(async () => {
  const nothing = {seen: [], hidden: []}, wait = ms => new Promise(done => setTimeout(done, ms));
  const small = () => document.hidden || innerWidth < 300 || innerHeight < 200;
  const mine = () => { const all = document.querySelectorAll('.yt-own-css');
    return all.length === 1 && all[0].href.includes(VERSION) && all[0].sheet; };
  const faint = e => { let opacity = 1;
    for (let up = e; up; up = up.parentElement) opacity *= getComputedStyle(up).opacity;
    return opacity; };
  const alpha = colour => { const n = colour.match(/[\\d.]+/g) || [];
    return colour === 'transparent' ? 0 : n.length > 3 ? +n[3] : 1; };
  const solid = (style, layer) => style.display !== 'none' && style.visibility === 'visible' &&
    (!layer || (style.content !== 'none' && /absolute|fixed/.test(style.position))) &&
    +style.opacity > 0.5 && (alpha(style.backgroundColor) > 0.5 ||
      style.backgroundImage.includes('url(') || (style.backgroundImage.includes('gradient') &&
        !/rgba\\(|transparent/.test(style.backgroundImage)));
  const seen = e => {
    const r = e.getBoundingClientRect(), x = r.x + r.width / 2, y = r.y + r.height / 2;
    if (r.width < 8 || r.height < 8 || getComputedStyle(e).visibility !== 'visible') return false;
    if (faint(e) <= 0.1) return false;
    // what lies over it only hides it if it is solid: a see-through layer or
    // `pointer-events: none` is no reason to switch anything off
    const was = [e.style.getPropertyValue('pointer-events'),
                 e.style.getPropertyPriority('pointer-events')];
    e.style.setProperty('pointer-events', 'auto', 'important');
    try {
      const top = document.elementFromPoint(x, y);
      if (!top) return false;
      if (e.contains(top)) return true;
      if (top.contains(e)) return !['::before', '::after'].some(
        part => solid(getComputedStyle(top, part), true));
      for (const over of document.elementsFromPoint(x, y)) {
        if (e.contains(over)) return true;
        if (!over.contains(e) && faint(over) > 0.5 &&
            (/^(IMG|VIDEO|CANVAS)$/.test(over.tagName) || solid(getComputedStyle(over)))) break;
      }
      return false;
    } finally { e.style.setProperty('pointer-events', ...was); }
  };
  const parts = Object.entries(PARTS);
  // an open dialog has to be seen, too: What's new opens right after an update
  if (document.querySelector('.q-dialog .q-card')) parts.push(['dialog', ['.q-dialog .q-card']]);
  const look = () => parts.map(([, places]) =>
    places.map(place => [...document.querySelectorAll(place)].reverse().some(seen)));
  const names = which => parts.filter((_, i) => which(i)).map(([name]) => name);
  const without = sheet => {
    const before = new Set(document.getAnimations());
    const end = off => { for (const each of document.getAnimations()) if (!before.has(each)) {
      try { each.finish(); } catch { if (off) each.cancel(); } } };  // no end: it runs for ever
    sheet.disabled = true;
    try { end(true); return look(); } finally { sheet.disabled = false; end(false); }
  };
  const once = () => {
    const sheet = mine();
    if (!sheet || small()) return nothing;
    const now = look(), all = i => now[i].every(Boolean);
    if (parts.every((_, i) => all(i))) return {seen: names(all), hidden: []};
    const plain = without(sheet);
    return {seen: names(all), hidden: names(i => now[i].some((ok, k) => !ok && plain[i][k]))};
  };
  try {
    if (small()) return nothing;
    for (let n = 0; n < 20 && !mine(); n++) await wait(100);
    await wait(700);
    const first = once();
    if (!first.hidden.length) return first;
    await wait(1500);
    const second = once();
    return {seen: second.seen, hidden: second.hidden.filter(name => first.hidden.includes(name))};
  } catch (error) { console.warn('own css check: ' + error); return nothing; }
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
        self._looked_on: str | None = None  # the view the waits below are for
        self._looks = self._misses = 0
        self._next = 0.0
        self._watched, self._shown = False, True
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
            button("Keep", lambda: _keep(self._href), "primary").mark("own-css-keep")
            button("Switch it off", switch_off).mark("own-css-off")
        ui.on("yt-shown", lambda e: self._now_shown(e.args is not False))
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
        if not version or self._busy or not self._client.has_socket_connection:
            return
        if not self._watched:
            self._watched = True
            self._client.run_javascript(_WATCH)
        if version != self._version:
            self._version, self._left = version, set(PARTS)
            self._again()
        view = self._view()
        if view != self._looked_on:
            self._looked_on = view
            self._again()
        # The status and the chat are on Live, but not while the first setup is in its place.
        on_live = view == "live" and config.setup_state() is not None
        now = self._left if on_live else self._left & {"menu"}
        # Never next to a match: it lays the page out twice more. After the match is soon enough.
        if now and self._shown and not _in_match() and time.monotonic() >= self._next:
            self._busy = True
            places = {part: PARTS[part] for part in PARTS if part in now}
            background_tasks.create(self._look(version, places), name="own css check")

    def _again(self) -> None:
        """Something is new: look at once, and the waits start over."""
        self._looks, self._next = 0, 0.0

    def _now_shown(self, shown: bool) -> None:
        if shown and not self._shown:
            self._again()
        self._shown, self._misses = shown, 0

    async def _look(self, version: str, places: dict) -> None:
        try:
            answer = await self._client.run_javascript(
                _LOOK.replace("VERSION", json.dumps(version)).replace("PARTS", json.dumps(places)),
                timeout=CHECK_S,
            )
            self._misses = 0
        except TimeoutError:
            answer = None
            blame = self._shown and self._client.has_socket_connection and not _in_match()
            self._misses = self._misses + 1 if blame else 0
        finally:
            self._busy = False
            self._next = time.monotonic() + WAITS_S[min(self._looks, len(WAITS_S) - 1)]
            self._looks += 1
        if own_css.unchecked() != version:  # another file by now: that one gets its own look
            return
        if self._misses >= MISSES:
            switch_off("I couldn't check your own CSS, so I switched it off.")
        elif isinstance(answer, dict) and answer["hidden"]:
            what = " and ".join(f"the {part}" for part in answer["hidden"])
            switch_off(f"Your own CSS hid {what}, so I switched it off.")
        elif isinstance(answer, dict):
            self._left -= set(answer["seen"])
            if not self._left:
                own_css.fine(version)


def _in_match() -> bool:
    return runtime.matches is not None and runtime.matches.running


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


def _keep(href: str) -> None:
    """`href`: what the page with the question shows, so what you said Keep to."""
    own_css.keep(href.partition("?v=")[2])
    _everywhere()


def switch_off(why: str = "") -> None:
    if own_css.is_on():
        own_css.off(why)
        _everywhere()


def started_with_no_css() -> None:
    """A second start with --no-css, told to this one that runs. Comes on its own thread."""
    if core.loop is not None and core.loop.is_running():
        core.loop.call_soon_threadsafe(switch_off, own_css.NO_CSS)
    elif own_css.is_on():
        own_css.off(own_css.NO_CSS)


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
