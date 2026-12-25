"""The Silly Lab in the UI (#901): the lab area in Live's right column and the card "Experimental"
in Settings. The features are in yaptracker/silly/, one module each."""

import random
import time
from collections.abc import Callable

from nicegui import ui

from yaptracker import config
from yaptracker.silly import Feature, Tick, _ai, _lab, features
from yaptracker.ui.components import button, switch

SURPRISE = 3
CALM_S = 8.0  # a tile with nothing more to say stays this long before it lies down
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
        self.box.classes(**{"remove" if asleep else "add": "yt-lab-tile--woke"})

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

    def refresh(self) -> None:
        """Once a second from Live's own timer; never raises."""
        if self._built != _lab.version():
            self._build()
        if not self._tiles:
            return
        self._moment.next()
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

    def _build(self) -> None:
        self._built, self._tiles = _lab.version(), []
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


def experimental_card() -> None:
    """Settings → Experimental: one switch per feature, each with its own hint. No features in
    this build: no card."""
    if not features():
        return
    with ui.element("section").classes("yt-card").mark("experimental"):
        with ui.element("div").classes("yt-card-head"):
            ui.label("Experimental").classes("yt-h2")
            ui.element("div").classes("yt-grow")
            button("All off", lambda: change(_lab.all_off), "quiet").mark("silly-all-off")
            button("Surprise me", lambda: change(surprise)).mark("silly-surprise")
        with ui.element("div").classes("yt-card-body"):
            ui.label(
                "Small silly things for the right side of Live. They are all off at first. "
                "Surprise me switches on 3 of them."
            ).classes("yt-hint")
            rows = ui.element("div").classes("yt-lab-switches")

    def draw() -> None:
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
    for feature_id in random.sample(off, min(SURPRISE, len(off))):
        _lab.switch(feature_id, True)
