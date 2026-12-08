"""YAPPED (#705), slide 15: the personality card. All ten names spin by like a slot machine,
then yours flips in with confetti. With "reduce motion" the card simply stands there."""

from nicegui import ui

from yaptracker import yapped_cards
from yaptracker.ui.yapped_people import Extras
from yaptracker.ui.yapped_show import Slide
from yaptracker.yapped import Yapped

SPIN_MS = 2600  # the reel's time; confetti and the shake wait for it (yapped.css: yp-reel)
SPINS = 3  # how often the ten names run through


def _personality(y: Yapped, x: Extras) -> Slide:
    mine = yapped_cards.of(y)
    names = [card.name for card in yapped_cards.CARDS.values()]

    def card() -> None:
        with (
            ui.element("div")
            .classes("yp-card")
            .mark("yapped-card")
            .style(f"--yp-card: {mine.colour}")
        ):
            with ui.element("div").classes("yp-reel").props('aria-hidden="true"'):
                with ui.element("div").classes("yp-reel-roll"):
                    for name in [*names * SPINS, mine.name]:  # it stops on yours
                        ui.label(name)
            with ui.element("div").classes("yp-card-face"):
                ui.label(mine.emoji).classes("yp-card-emoji")
                ui.label(mine.name).classes("yp-card-name").mark("yapped-card-name")
                ui.label(mine.says(y)).classes("yp-card-roast")

    return Slide("personality", "You are…", kicker="Your yapper card", mood=mine.mood,
                 confetti=True, shake=True, delay_ms=SPIN_MS, extra=card)  # fmt: skip


BUILDERS = {"personality": _personality}
