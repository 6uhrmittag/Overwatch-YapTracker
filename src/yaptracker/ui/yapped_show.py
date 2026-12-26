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
    big: str  # the headline; "{n}" is where the number counts up (or in the line)
    line: str = ""  # the silly line under it
    kicker: str = ""  # a few words above
    small: str = ""  # small print
    count: int | None = None
    mood: str = "orange"  # the slide's colours, one of MOODS
    confetti: bool = False
    shake: bool = False  # the stage shakes once the number has landed
    delay_ms: int = 0  # confetti and the shake wait this long (a reveal that takes its time)
    extra: Callable[[], None] | None = None  # the slide's own picture, between headline and line


def number(n: int) -> str:
    """3499 -> "3,499": digits, grouped like the app's other numbers."""
    return f"{n:,}"


def _counted(text: str, count: int | None, classes: str) -> None:
    """A text of the slide; "{n}" in it is the number that counts up. The number stands there
    as text: without the script (or with "reduce motion") it is simply shown."""
    with ui.element("div").classes(classes):
        if count is None or COUNT not in text:
            ui.label(text)
            return
        before, after = text.split(COUNT, 1)
        if before:
            ui.label(before)
        ui.label(number(count)).classes("yp-count").mark("yapped-count").props(f'data-to="{count}"')
        if after:
            ui.label(after)


def _slide(slide: Slide) -> None:
    props = f'data-mood="{slide.mood if slide.mood in MOODS else MOODS[0]}"'
    props += ' data-confetti="1"' if slide.confetti else ""
    props += ' data-shake="1"' if slide.shake else ""
    props += f' data-delay="{slide.delay_ms}"' if slide.delay_ms else ""
    with ui.element("section").classes("yp-slide").props(props).mark(f"yapped-{slide.key}"):
        if slide.kicker:
            ui.label(slide.kicker).classes("yp-kicker")
        _counted(slide.big, slide.count, "yp-big")
        if slide.extra is not None:
            with ui.element("div").classes("yp-extra"):
                slide.extra()
        if slide.line:  # the number counts in the headline, else in the line
            _counted(slide.line, None if COUNT in slide.big else slide.count, "yp-line")
        if slide.small:
            ui.label(slide.small).classes("yp-small")


# Starts the show. The script is added here, as an element: a <script> tag put into a page that
# is already open (the banner's "Watch it") never runs. It and the stage may still be on their
# way to the page, so this waits for both.
_START = (
    "(() => { if (typeof ytYapped !== 'function' && !window.ytYappedLoading) { "
    "window.ytYappedLoading = true; const t = document.createElement('script'); "
    "t.src = 'SRC'; document.head.appendChild(t); } "
    "(function go(tries) { const s = getHtmlElement(ID); "
    "if (s && typeof ytYapped === 'function') ytYapped(s); "
    "else if (tries > 0) setTimeout(() => go(tries - 1), 50); })(200); })()"
)


def show(slides: Sequence[Slide], title: str, on_close: Callable[[], None] | None = None):
    """Open the show over the whole window. Close (the button or Esc) removes it again."""
    client = ui.context.client
    if not getattr(client, "yt_yapped_loaded", False):  # once per page, however often it opens
        client.yt_yapped_loaded = True
        ui.add_head_html(f'<link rel="stylesheet" href="{STATIC_URL}/yapped.css">')

    def close() -> None:
        stage.delete()
        if on_close is not None:
            on_close()

    # at the page's top, not inside whatever was clicked: a banner that hides after "Watch it"
    # would take the show with it
    with client.layout:
        stage = (
            ui.element("div")
            .classes("yp-stage yt-pinned")  # no theme gets in here (#981)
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
    ui.run_javascript(_START.replace("SRC", f"{STATIC_URL}/yapped.js").replace("ID", str(stage.id)))
    return stage
