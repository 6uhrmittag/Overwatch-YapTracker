"""The Antidote (#747) in the Saved bar: after a Nope, one quiet button, "Anyway…". Only a click
on it shows a remembered line, from somebody you gave a Fun or Bestie (antidote.py picks it). The
app never speaks first: nothing opens by itself (whether it may is open, #753 question 4).

Rule 1 of #747 is absolute: the card has no words of its own beyond WORDS. Nothing that sums up,
rates or comments on the evening, the lobby, a player or you; no advice. Only the line and its
small facts. tests/test_antidote.py keeps it that way.
"""

import time
from collections.abc import Callable

from nicegui import ui

from yaptracker import antidote, days, runtime
from yaptracker.ui.components import button, place_name, sticker, when

ANYWAY = "Anyway\u2026"
LEAD = "Anyway. This also happened:"
ANOTHER = "Another"
CLOSE = "Close"
WORDS = (ANYWAY, LEAD, ANOTHER, CLOSE)
_turn = [0]  # lines shown since the app started: the next Nope's card starts at the next one


def offered() -> bool:
    """Is there a line to show? Asked after every Nope, cheaply (antidote.any_line)."""
    store = runtime.store
    return store is not None and antidote.any_line(store)


class Anyway:
    """The button and its card, at the end of the Saved bar (quick_verdict.UndoBar). An open
    card stays until Close, Undo or the next Saved message: it never goes away under the mouse."""

    def __init__(self, bar: ui.element, on_close: Callable[[], None]) -> None:
        self._bar = bar
        self._button = button(ANYWAY, self._open, "quiet").classes("yt-hidden").mark("anyway")
        with ui.element("div").classes("yt-anyway yt-hidden").mark("anyway-card") as self._card:
            ui.label(LEAD).classes("yt-anyway-lead")
            self._quote = ui.label().classes("yt-anyway-quote").mark("anyway-line")
            with ui.element("div").classes("yt-anyway-foot"):
                self._facts = ui.element("div").classes("yt-anyway-facts")
                self._another = button(ANOTHER, self._show, "quiet").mark("anyway-another")
                button(CLOSE, on_close, "quiet").mark("anyway-close")
        self._lines: list[antidote.Good] = []

    @property
    def is_open(self) -> bool:
        return "yt-hidden" not in self._card.classes

    def reset(self, offer: bool) -> None:
        """A new Saved message: the card closes, the button shows only when offered."""
        self._card.classes(add="yt-hidden")
        self._bar.classes(remove="is-open")
        self._button.classes(**{"remove" if offer else "add": "yt-hidden"})

    def _open(self) -> None:
        store = runtime.store
        self._lines = antidote.lines(store, days.day_of(time.time())) if store else []
        self._button.classes(add="yt-hidden")
        if not self._lines:  # gone since the Nope: the bar stays as it was
            return
        self._another.classes(**{"add" if len(self._lines) == 1 else "remove": "yt-hidden"})
        self._card.classes(remove="yt-hidden")
        self._bar.classes(add="is-open")
        self._show()

    def _show(self) -> None:
        line, store = antidote.pick(self._lines, _turn[0]), runtime.store
        if line is None or store is None:
            return
        _turn[0] += 1
        self._quote.set_text(f"\u201c{line.text}\u201d")
        hero = antidote.hero(store.player_messages(line.player_id, callouts=True), line)
        place = place_name(line.map) if line.map else None
        facts = (line.name, hero, place, when(*days.ago(days.day_of(line.ts))))
        self._facts.clear()
        with self._facts:
            ui.label(" \u00b7 ".join(f for f in facts if f)).classes("yt-anyway-meta")
            sticker(line.verdict).classes("yt-sticker--mini")
