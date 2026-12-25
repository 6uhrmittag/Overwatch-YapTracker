"""The Silly Lab in the UI (#901): the lab area in Live's right column and the card "Experimental"
in Settings. The features are in yaptracker/silly/, one module each."""

import random
from collections.abc import Callable

from nicegui import ui

from yaptracker import config
from yaptracker.silly import Feature, Tick, _ai, _lab, features
from yaptracker.ui.components import button, switch

SURPRISE = 3
NO_KEY = "No OpenRouter key yet, so it shows its house version."


class LabArea:
    """One box for every feature that is on. No feature on: hidden, and refresh() is one look at
    the switches. It has its own scrollbar, so nothing around it moves or shrinks."""

    def __init__(self) -> None:
        with ui.element("section").classes("yt-lab yt-hidden").mark("silly-lab") as self.box:
            pass
        self.box.props('aria-label="Experimental"')
        self._moment = _lab.Moment()
        self._ticks: list[tuple[Feature, Tick]] = []
        self._built: int | None = None

    def refresh(self) -> None:
        """Once a second from Live's own timer; never raises."""
        if self._built != _lab.version():
            self._build()
        if not self._ticks:
            return
        self._moment.next()
        for feature, tick in self._ticks:
            try:
                tick()
            except Exception:
                _lab.crashed(feature)  # the next refresh builds the area without it

    def _build(self) -> None:
        self._built, self._ticks = _lab.version(), []
        self.box.clear()
        self._moment.next()
        for feature in _lab.active():
            with self.box:
                tile = ui.element("div").classes("yt-lab-tile").mark(f"silly-{feature.id}")
            if not feature.wide:
                tile.classes(add="yt-lab-tile--half")
            tile.props(f'title="{feature.title}"')
            try:
                with tile:
                    if feature.css:  # in the tile, so it goes with it
                        ui.html(f"<style>{feature.css}</style>", sanitize=False).classes(
                            "yt-lab-css"
                        )
                    tick = feature.build(_lab.Lab(feature, self._moment))
            except Exception:
                tile.delete()
                _lab.crashed(feature)
                continue
            if tick is not None:
                self._ticks.append((feature, tick))
        shown = any(True for _ in self.box.default_slot.children)
        self.box.classes(**{"remove" if shown else "add": "yt-hidden"})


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
