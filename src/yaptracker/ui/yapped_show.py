"""YAPPED (#705): the stage. A full-window show of slides you click through like stories.

Every slide is one big thing and one silly line. The page gets all slides at once; turning them,
the progress bar, count-ups, confetti and the shake happen in static/yapped.js, so a click never
waits for the app. What the slides say is not decided here (the slide texts are their own module).
"""

from collections.abc import Callable, Sequence
from dataclasses import dataclass

from nicegui import ui

STATIC_URL = "/static"  # as shell.STATIC_URL (shell imports the views, not the other way round)
MOODS = ("orange", "pink", "purple", "cyan", "green", "yellow", "red", "indigo", "grey")
COUNT = "{n}"  # where a slide's counted number stands in its headline


@dataclass(frozen=True)
class Slide:
    key: str
    big: str  # the headline; "{n}" is where the number counts up
    line: str = ""  # the silly line under it
    kicker: str = ""  # a few words above
    small: str = ""  # small print
    count: int | None = None
    mood: str = "orange"  # the slide's colours, one of MOODS
    confetti: bool = False
    shake: bool = False  # the stage shakes once the number has landed
    extra: Callable[[], None] | None = None  # the slide's own picture, between headline and line


def number(n: int) -> str:
    """3499 -> "3,499": digits, grouped like the app's other numbers."""
    return f"{n:,}"


def _headline(slide: Slide) -> None:
    with ui.element("div").classes("yp-big"):
        if slide.count is None or COUNT not in slide.big:
            ui.label(slide.big)
            return
        before, after = slide.big.split(COUNT, 1)
        # The number stands there as text: without the script (or with "reduce motion") it is
        # simply shown; the script counts up to it.
        if before:
            ui.label(before)
        count = ui.label(number(slide.count)).classes("yp-count").mark("yapped-count")
        count.props(f'data-to="{slide.count}"')
        if after:
            ui.label(after)


def _slide(slide: Slide) -> None:
    props = f'data-mood="{slide.mood if slide.mood in MOODS else MOODS[0]}"'
    props += ' data-confetti="1"' if slide.confetti else ""
    props += ' data-shake="1"' if slide.shake else ""
    with ui.element("section").classes("yp-slide").props(props).mark(f"yapped-{slide.key}"):
        if slide.kicker:
            ui.label(slide.kicker).classes("yp-kicker")
        _headline(slide)
        if slide.extra is not None:
            with ui.element("div").classes("yp-extra"):
                slide.extra()
        if slide.line:
            ui.label(slide.line).classes("yp-line")
        if slide.small:
            ui.label(slide.small).classes("yp-small")


def show(slides: Sequence[Slide], title: str, on_close: Callable[[], None] | None = None):
    """Open the show over the whole window. Close (the button or Esc) removes it again."""
    client = ui.context.client
    if not getattr(client, "yt_yapped_loaded", False):  # once per page, however often it opens
        client.yt_yapped_loaded = True
        ui.add_head_html(f'<link rel="stylesheet" href="{STATIC_URL}/yapped.css">')
        ui.add_head_html(f'<script src="{STATIC_URL}/yapped.js"></script>')

    def close() -> None:
        stage.delete()
        if on_close is not None:
            on_close()

    stage = (
        ui.element("div")
        .classes("yp-stage")
        .props(f'tabindex="-1" role="dialog" aria-label="{title}"')
        .mark("yapped-stage")
    )
    with stage:
        with ui.element("div").classes("yp-bars"):
            for n, _ in enumerate(slides, start=1):
                bar = ui.element("button").classes("yp-bar")
                bar.props(f'type="button" aria-label="Slide {n} of {len(slides)}"')
                with bar:
                    ui.element("i")
        with ui.element("div").classes("yp-top"):
            ui.label(title).classes("yp-brand")
            auto = ui.element("button").classes("yp-ctl yp-auto").mark("yapped-auto")
            auto.props('type="button" aria-pressed="false" title="Turn the slides by itself (A)"')
            with auto:
                ui.label("Auto-play")
            shut = ui.element("button").classes("yp-ctl yp-close").mark("yapped-close")
            shut.props('type="button" aria-label="Close" title="Close (Esc)"').on("click", close)
            with shut:
                ui.label("\u2715")
        ui.element("canvas").classes("yp-confetti").props('aria-hidden="true"')
        for slide in slides:
            _slide(slide)
        ui.label("Click or press Space for the next one. Left side or ← goes back.").classes(
            "yp-hint"
        )
    # The script and the stage itself may still be on their way to the page: wait for both.
    ui.run_javascript(
        f"(function go(tries) {{ const s = getHtmlElement({stage.id}); "
        "if (s && typeof ytYapped === 'function') ytYapped(s); "
        "else if (tries > 0) setTimeout(() => go(tries - 1), 50); })(200)"
    )
    return stage


def demo_slides() -> list[Slide]:
    """A few made-up slides to look at the stage in --dev, until the real ones are built."""
    return [
        Slide("opener", "YAPPED 2026", "Your year in yaps. All 67 days of it. \U0001f389",
              small="YapTracker was born on Oct 1. Before that, your yaps were lost to science.",
              confetti=True),
        Slide("total", "You yapped {n} times.", "That's 10,287 words. A novel has 80,000. "
              "You wrote the blurb. \U0001f4d6", count=3499, mood="purple", shake=True),
        Slide("word", "UwU", "You wrote it 401 times. Nobody asked. \U0001f485",
              kicker="Your word of the year", mood="pink", confetti=True),
        Slide("clock", "Peak yap hour: {n}:00", "Latest one: 01:34. Go to bed.", count=21,
              mood="indigo"),
        Slide("win", "You win {n} % more when you shut up. \U0001f910",
              "Chatty: 47 %. Quiet: 58 %. Science has spoken.", count=12, mood="green",
              shake=True),
    ]  # fmt: skip
