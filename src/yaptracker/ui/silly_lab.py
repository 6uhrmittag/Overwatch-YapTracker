"""The Silly Lab in the UI (#901): the lab area in Live's right column and the card "Experimental"
in Settings. The features are in yaptracker/silly/, one module each."""

import logging
import random
import time
from collections.abc import Callable

from nicegui import ui

from yaptracker import config, days
from yaptracker.silly import Feature, Tick, _ai, _lab, features
from yaptracker.ui import own_css
from yaptracker.ui.components import button, switch

log = logging.getLogger(__name__)

CALM_S = 8.0  # a tile with nothing more to say stays this long before it lies down
EVENING = "The evening's first match swaps in 3 random ones and keeps what you chose."
NO_KEY = "No OpenRouter key yet, so it shows its house version."


class Tile:
    """One feature's tile. Asleep (`lab.sleep`) it is one thin row below the awake ones: only
    classes change, the feature's own elements stay as they are."""

    def __init__(self, feature: Feature, moment: _lab.Moment) -> None:
        self.feature, self.lab = feature, _lab.Lab(feature, moment)
        self.tick: Tick | None = None
        self.asleep = self.alone = False
        self._awake_at: float | None = None  # None: just built, the first state counts at once
        self.box = ui.element("div").classes("yt-lab-tile").mark(f"silly-{feature.id}")
        if not feature.wide:
            self.box.classes(add="yt-lab-tile--half")
        self.box.props(f'title="{feature.title}"')
        with self.box:
            if feature.css:  # in the tile, so it goes with it
                ui.html(f"<style>{feature.css}</style>", sanitize=False).classes("yt-lab-css")
            self.tick = feature.build(self.lab)
            with ui.element("div").classes("yt-lab-nap") as self._nap:
                ui.label(feature.title).classes("yt-lab-nap-title")
                self._words = ui.label().classes("yt-lab-nap-words")
            self._nap.set_visibility(False)

    def settle(self) -> None:
        """After the tick: up at once, down only after CALM_S, so nothing jumps while you read."""
        now, first = time.monotonic(), self._awake_at is None
        if not self.lab.asleep:
            self._awake_at = now
        elif first:
            self._awake_at = now - CALM_S
        asleep = self.lab.asleep and now - self._awake_at >= CALM_S
        self._words.set_text(self.lab.nap_words if asleep else "")
        if asleep == self.asleep:
            return
        self.asleep = asleep
        self._nap.set_visibility(asleep)
        self.box.classes(**{"add" if asleep else "remove": "yt-lab-tile--asleep"})
        self.box.classes(**{"remove" if asleep else "add": "yt-lab-tile--up"})

    def stretch(self, alone: bool) -> None:
        """A half tile with no other half beside it takes the whole width: no hole."""
        if alone != self.alone:
            self.alone = alone
            self.box.classes(**{"add" if alone else "remove": "yt-lab-tile--alone"})


class LabArea:
    """One box for every feature that is on. No feature on: hidden, and refresh() is one look at
    the switches. It has its own scrollbar, so nothing around it moves or shrinks."""

    def __init__(self) -> None:
        with ui.element("section").classes("yt-lab yt-hidden").mark("silly-lab") as self.box:
            pass
        self.box.props('aria-label="Experimental"')
        self._moment = _lab.Moment()
        self._tiles: list[Tile] = []
        self._built: int | None = None
        self._last_pick: str | None = None  # None: no "Surprise me every evening"

    def refresh(self) -> None:
        """Once a second from Live's own timer; never raises."""
        if self._built != _lab.version():
            self._build()
        if not self._tiles and self._last_pick is None:
            return
        self._moment.next()
        if self._last_pick is not None and self._surprise():
            self._build()
        for tile in self._tiles:
            try:
                if tile.tick is not None:
                    tile.tick()
            except Exception:
                _lab.crashed(tile.feature)  # the next refresh builds the area without it
            tile.settle()
        halves = [t for t in self._tiles if not t.feature.wide and not t.asleep]
        for n, tile in enumerate(halves):
            tile.stretch(n == len(halves) - 1 and n % 2 == 0)

    def _surprise(self) -> bool:
        """A match runs and it is the first of its evening: 3 new features (#936)."""
        try:
            status = self._moment.status
            if self._moment.match_id is None or status is None or status.ended:
                return False
            evening = days.day_of(self._moment.now)
            if evening == self._last_pick:
                return False
            if days.day_of(status.started_at or self._moment.now) != evening:
                return False  # an older evening's match whose end nobody saw
            self._last_pick = evening  # also when it fails: not again every second
            _lab.evening_surprise(evening)
        except Exception:
            log.exception("silly: no surprise this evening")
        return self._built != _lab.version()

    def _build(self) -> None:
        self._built, self._tiles = _lab.version(), []
        on, last = config.silly_evening()
        self._last_pick = last if on else None
        self.box.clear()
        self._moment.next()
        for feature in _lab.active():
            slot = self.box.default_slot
            before = len(slot.children)
            try:
                with self.box:
                    self._tiles.append(Tile(feature, self._moment))
            except Exception:
                for half_built in slot.children[before:]:
                    half_built.delete()
                _lab.crashed(feature)
        self.box.classes(**{"remove" if self._tiles else "add": "yt-hidden"})


def pages() -> list[Feature]:
    """The features that are on and have a tab of their own (#970), in the menu's order."""
    return [f for f in _lab.active() if f.page is not None]


def page_key(feature: Feature) -> str:
    return f"lab-{feature.id}"


def page(feature: Feature) -> None:
    """Draw a feature's tab. A crash switches the feature off as in Live; its tab then leaves the
    menu and Live opens."""
    try:
        with ui.element("div").classes("yt-view").mark(f"silly-page-{feature.id}"):
            if feature.css:
                ui.html(f"<style>{feature.css}</style>", sanitize=False).classes("yt-lab-css")
            feature.page.render(_lab.Lab(feature, _lab.Moment()))
    except Exception:
        _lab.crashed(feature)


def experimental_card() -> None:
    """Settings → Experimental: one switch per feature, each with its own hint, and "My own CSS"
    (#981), which is no feature of the lab."""
    with ui.element("section").classes("yt-card").mark("experimental"):
        with ui.element("div").classes("yt-card-head"):
            ui.label("Experimental").classes("yt-h2")
            ui.element("div").classes("yt-grow")
            if features():
                button("All off", lambda: change(all_off), "quiet").mark("silly-all-off")
                button("Surprise me", lambda: change(surprise)).mark("silly-surprise")
        with ui.element("div").classes("yt-card-body"):
            if features():
                ui.label(
                    "Small silly things for the right side of Live. They are all off at first. "
                    "Surprise me switches on 3 of them."
                ).classes("yt-hint")
            evening = ui.element("div")
            rows = ui.element("div").classes("yt-lab-switches")
            own_css.own_css_row()

    def all_off() -> None:
        _lab.all_off()
        own_css.switch_off()  # it's one of the switches here

    def draw() -> None:
        if not features():  # none in this build
            return
        evening.clear()
        with evening:
            switch("Surprise me every evening", config.silly_evening()[0], _lab.switch_evening,
                   hint=EVENING).mark("silly-evening")  # fmt: skip
        rows.clear()
        on, broken = config.silly_on(), config.silly_crashed()
        with rows:
            for feature in features():
                _row(feature, feature.id in on, feature.id in broken, draw)

    def change(action: Callable[[], None]) -> None:
        action()
        draw()

    draw()


def _row(feature: Feature, on: bool, broken: bool, draw: Callable[[], None]) -> None:
    def flip(now_on: bool) -> None:
        _lab.switch(feature.id, now_on)
        if broken:
            draw()  # its note goes

    switch(feature.title, on, flip, hint=feature.hint).mark(f"silly-switch-{feature.id}")
    if feature.ai and not _ai.has_key():
        ui.label(NO_KEY).classes("yt-hint").mark(f"silly-no-key-{feature.id}")
    if broken:
        ui.label(_lab.CRASHED).classes("yt-hint yt-lab-crashed").mark(f"silly-crashed-{feature.id}")


def surprise() -> None:
    """3 more that need no key, among those that are off (fewer when fewer are left)."""
    on = config.silly_on()
    off = [f.id for f in features() if not f.ai and f.id not in on]
    for feature_id in random.sample(off, min(_lab.SURPRISE, len(off))):
        _lab.switch(feature_id, True)
