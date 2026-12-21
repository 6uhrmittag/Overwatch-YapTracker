"""YAPPED as a video (#791): the dialog behind "Make a video" on the share slide.

The preview plays at once and loops, one button makes the video, then the same done screen as
a yap clip. One choice at most: Hide names, and only with a crew. It starts ON every time; off,
your crew's name is in the video. Other players never are (`yapped_clip.best_of`).
"""

import base64
import logging
from collections.abc import Callable

from nicegui import run, ui

from yaptracker import clip_kit, priority, tiktok, yapped_ai
from yaptracker.clip_video import VideoUnavailable
from yaptracker.ui import yapped_slides
from yaptracker.ui.clip_done import done_screen
from yaptracker.ui.components import button, set_button_label, set_switch, switch
from yaptracker.ui.yapped_people import Extras
from yaptracker.yapped import Yapped
from yaptracker.yapped_clip import YappedClip, best_of

BUSY = "yapping at 30 fps\u2026"
DRAWING = "Drawing your year\u2026"
log = logging.getLogger(__name__)


def clip(y: Yapped, x: Extras, hide: bool = True) -> YappedClip:
    """The year's video. The encore is the kept one: nothing is asked of an AI here."""
    crew = x.crew if y.crew_typed and not hide else None
    encore = x.finale.encore if x.finale else yapped_ai.template(y)
    # the slides again, in the video's words: no chat lines, the crew's name only if it may show
    slides = yapped_slides.build(y, Extras(crew=crew) if crew else Extras())
    return YappedClip(best_of(slides, y, encore, crew), y.year)


def video_dialog(y: Yapped, x: Extras, export: Callable | None = None) -> None:
    state = {"hide": True, "busy": False, "failed": False, "done": 0, "frames": 1, "drawn": 0}
    # At the page's top: made inside the slide, it would go when the show is closed or redrawn.
    with ui.context.client.layout:
        dialog = ui.dialog()
    with dialog, ui.element("section").classes("yt-card yt-snap yt-clip"):
        body = ui.element("div").classes("yt-card-body").mark("yapped-video-body")
    with body:
        ui.label(f"YAPPED {y.year}, the video").classes("yt-h2")
        with ui.element("div").classes("yt-snap-scroll"), ui.element("div").classes("yt-clip-cols"):
            preview = ui.image().classes("yt-clip-preview").mark("yapped-video-preview")
            with ui.element("div").classes("yt-clip-choices"):
                ui.label("Your year in a minute, for TikTok, Reels and Shorts. No other "
                         "player's name is in it.").classes("yt-hint")  # fmt: skip
                hide_row = None
                if y.crew_typed:
                    with ui.element("div").classes("yt-switches"):
                        hide_row = switch(
                            "Hide names", True, lambda on: hide(on),
                            hint="Off: your crew's name is in the video.",
                        ).mark("yapped-video-hide")  # fmt: skip
        with ui.element("div").classes("yt-row yt-snap-actions"):
            make = button("Make the video", lambda: start(), "primary").mark("yapped-video-make")
            said = ui.label(DRAWING).classes("yt-hint").mark("yapped-video-said")
            ui.element("div").classes("yt-grow")
            button("Close", dialog.close, "quiet")

    def hide(on: bool) -> None:
        if state["busy"]:  # the video is being made from the choice as it was
            if hide_row is not None:
                set_switch(hide_row, state["hide"])
            return
        state.update(hide=on, failed=False)
        with body:
            ui.timer(0, draw, once=True)

    async def draw() -> None:
        state["drawn"] += 1
        mine, hidden = state["drawn"], state["hide"]

        def work() -> tuple[bytes | None, float]:
            with priority.lowest_for_now():  # the game goes first
                wanted = clip(y, x, hidden)
                return wanted.preview(stale=lambda: mine != state["drawn"]), wanted.seconds

        try:
            data, seconds = await run.io_bound(work)
        except Exception as error:  # say it: "Drawing..." must not stand there forever
            log.exception("YAPPED's preview failed")
            if mine == state["drawn"] and not state["busy"] and not said.is_deleted:
                said.set_text(f"No preview: {error}. Make the video still works.")
            return
        if data is None or mine != state["drawn"] or preview.is_deleted:  # a newer choice
            return
        preview.set_source("data:image/webp;base64," + base64.b64encode(data).decode())
        if not state["busy"] and not state["failed"]:
            said.set_text(f"{seconds:.0f} seconds.")

    def tell() -> None:
        if state["busy"] and not said.is_deleted:
            said.set_text(f"{BUSY} {100 * state['done'] // state['frames']} %")

    async def start() -> None:
        if state["busy"]:
            return
        hidden = state["hide"]
        state.update(busy=True, failed=False, done=0, frames=1)
        make.props("disabled")
        said.set_text(BUSY)

        def work():
            with priority.lowest_for_now():
                wanted = clip(y, x, hidden)
                state["frames"] = wanted.frames
                make_it = export or clip_kit.export
                return make_it(wanted, tiktok.YAPPED, progress=lambda n: state.update(done=n))

        try:
            kit = await run.io_bound(work)
        except Exception as error:  # whatever went wrong: say it, and the button works again
            if not isinstance(error, VideoUnavailable):
                log.exception("YAPPED's video failed")
            state.update(busy=False, failed=True)
            if not said.is_deleted:
                make.props(remove="disabled")
                set_button_label(make, "Try again")
                said.set_text(str(error) if isinstance(error, VideoUnavailable)
                              else f"That didn't work: {error}")  # fmt: skip
            return
        state["busy"] = False
        if body.is_deleted:
            return
        body.clear()
        with body:
            done_screen(kit)

    with body:
        ui.timer(0.2, tell)
        ui.timer(0, draw, once=True)
    dialog.on_value_change(lambda e: None if e.value else dialog.delete())  # gone once closed
    dialog.open()
