"""YAPPED as a video (#791): the dialog behind "Make a video" on the share slide.

The preview plays at once and loops, one button makes the video, then the same done screen as
a yap clip. Two choices at most: best-of or one part per chapter (#816), and Hide names, the
latter only with a crew. It starts ON every time; off,
your crew's name is in the video. Other players never are (`yapped_clip.best_of`).
It starts with a hook (#826, #876): what this is in one line, the year's number of chat
lines counting up, and one big bubble: the kept encore's play of the year, or your own most
loved line (`hook_lines.for_year`). Nobody else's line or name.
With a logo in the video-art folder there is a "Logo" switch too (#852), remembered with the
clip dialog's.
"""

import base64
import logging
from collections.abc import Callable
from dataclasses import replace

from nicegui import run, ui
from PIL import Image

from yaptracker import (
    chat_colours,
    clip_kit,
    config,
    hook_lines,
    priority,
    runtime,
    tiktok,
    video_art,
    yapped_ai,
    yapped_clip,
)
from yaptracker.clip import LOGO_HIGH, LOGO_WIDE, Frames
from yaptracker.clip_video import VideoUnavailable
from yaptracker.hook import YAPPED_NIGHT, Hooked
from yaptracker.ui import yapped_slides
from yaptracker.ui.clip_done import done_screen
from yaptracker.ui.components import button, set_button_label, set_switch, switch
from yaptracker.ui.yapped_people import Extras
from yaptracker.yapped import Yapped
from yaptracker.yapped_clip import YappedClip, best_of, chapters

BUSY = "yapping at 30 fps\u2026"
DRAWING = "Drawing your year\u2026"
IN_MATCH = "After this match: I draw nothing this big while you play."
log = logging.getLogger(__name__)


def in_match() -> bool:
    """A minute of pictures is drawn in the app itself: never next to a running match (#822)."""
    return runtime.matches is not None and runtime.matches.running


def own_logos(on: bool) -> tuple[Image.Image | None, Image.Image | None]:
    """The user's logo, for dark and light grounds (#852), when the switch is on. Reads files:
    from the worker only."""
    files = (video_art.logo(), video_art.logo_dark()) if on else (None, None)
    logo, dark = (video_art.boxed(p, LOGO_HIGH, LOGO_WIDE) if p else None for p in files)
    return logo, dark


def clips(y: Yapped, x: Extras, hide: bool = True, parts: bool = False,
          logo: Image.Image | None = None,
          logo_dark: Image.Image | None = None) -> list[YappedClip]:  # fmt: skip
    """The year's video: the 60 s best-of, or one part per chapter (#816). The encore is the
    kept one: nothing is asked of an AI here."""
    crew = x.crew if y.crew_typed and not hide else None
    encore = x.finale.encore if x.finale else yapped_ai.template(y)
    # the slides again, in the video's words: no chat lines, the crew's name only if it may show
    slides = yapped_slides.build(y, Extras(crew=crew) if crew else Extras())
    own = {"logo": logo, "logo_dark": logo_dark}
    if not parts:
        return [YappedClip(best_of(slides, y, encore, crew), y.year, **own)]
    made = chapters(slides, y, encore, crew)
    if len(made) == 1:
        return [YappedClip(made[0], y.year, **own)]
    return [YappedClip(scenes, y.year, (n, len(made)), **own)
            for n, scenes in enumerate(made, 1)]  # fmt: skip


def hooked(made: list[YappedClip], y: Yapped, x: Extras, crew_shown: bool,
           pick: int) -> list[Frames]:  # fmt: skip
    """The hook in front of the video, or of part 1 (#876): the text, the year's number of
    chat lines and one big bubble. Blocks: it reads the database."""
    encore = x.finale.encore if x.finale else yapped_ai.template(y)
    try:
        count, lines = hook_lines.for_year(y, encore, crew_shown)
    except Exception:  # no database here, a busy file: the text and my own number still say it
        log.exception("YAPPED's video: no line for the hook")
        count, lines = y.my_typed, []
    text = tiktok.hook(tiktok.YAPPED, pick, y.year)
    colours = chat_colours.current()  # the bubble of an own line: in your chat colours
    style = replace(YAPPED_NIGHT, **{c: colours[c] for c in ("team", "match", "group")})
    first = Hooked(made[0], text, lines, style, logo=made[0].logo, logo_dark=made[0].logo_dark,
                   number=(count, hook_lines.NUMBER) if count else None, big=True)  # fmt: skip
    return [first, *made[1:]]


def clip(y: Yapped, x: Extras, hide: bool = True) -> YappedClip:
    """The best-of."""
    return clips(y, x, hide)[0]


def video_dialog(y: Yapped, x: Extras, export: Callable | None = None) -> None:  # noqa: C901 - a page builder: its handlers need the page's elements (#311)
    state = {"hide": True, "parts": False, "busy": False, "failed": False, "done": 0,
             "frames": 1, "drawn": 0, "pick": 0,
             "hook": config.clip_choices().get("hook") is not False,
             "logo": config.clip_choices().get("logo") is not False}  # fmt: skip
    in_parts = len(clips(y, x, parts=True))  # a thin year has one chapter: nothing to choose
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
                kinds = ui.element("div")
                logos = ui.element("div")
                hooks = ui.element("div")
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

    def kind_row() -> None:
        kinds.clear()
        if in_parts < 2:
            return
        with kinds:
            ui.label("Video").classes("yt-meta")
        with kinds, ui.element("div").classes("yt-seg yt-seg--wrap").mark("yapped-video-kinds"):
            for parts, label in ((False, "Best of, 60 s"), (True, f"Chapters, {in_parts} parts")):
                item = ui.element("button").classes("yt-seg-item").props('type="button"')
                item.mark(f"yapped-video-{'parts' if parts else 'best'}")
                if parts == state["parts"]:
                    item.classes(add="is-active").props('aria-pressed="true"')
                with item:
                    ui.label(label)
                item.on("click", lambda parts=parts: choose("parts", parts))

    def logo_row() -> None:
        logos.clear()
        if not (video_art.logo() or video_art.logo_dark()):
            return
        with logos, ui.element("div").classes("yt-switches"):
            switch(
                "Logo", state["logo"], lambda on: choose("logo", on),
                hint="Your own logo in the hook, on every slide and at the end.",
            ).mark("yapped-video-logo")  # fmt: skip

    def hook_row() -> None:
        hooks.clear()
        with hooks, ui.element("div").classes("yt-switches"):
            switch(
                "Start with a hook", state["hook"], lambda on: choose("hook", on),
                hint="The first 2.5 seconds say what this is. TikTok decides that fast.",
            ).mark("yapped-video-hook")  # fmt: skip
        if state["hook"]:
            with hooks:
                said_hook = tiktok.hook(tiktok.YAPPED, state["pick"], y.year)
                ui.label(f"Hook: {said_hook}").classes("yt-hint").mark("yapped-video-hook-text")
                button("Another hook", lambda: choose("pick", state["pick"] + 1),
                       "quiet").mark("yapped-video-hook-another")  # fmt: skip

    def all_of(made: list[YappedClip], chosen: dict) -> list[Frames]:
        if not chosen["hook"]:
            return list(made)
        shown = bool(y.crew_typed) and not chosen["hide"]
        return hooked(made, y, x, shown, chosen["pick"])

    def choose(key: str, value: bool | int) -> None:
        if state["busy"]:  # the video is being made from the choices as they were
            if hide_row is not None:
                set_switch(hide_row, state["hide"])
            hook_row()  # its switch flipped on the screen: back to what is being made
            logo_row()
            return
        state.update({key: value, "failed": False})
        if key in ("hook", "logo"):
            saved = config.clip_choices()
            config.save_clip_choices({**saved, key: bool(value)})
        kind_row()
        logo_row()
        hook_row()
        with body:
            ui.timer(0, draw, once=True)

    def hide(on: bool) -> None:
        choose("hide", on)

    async def draw() -> None:
        if in_match():  # tell() draws it once the match is over
            state["waiting"] = True
            if not state["busy"]:
                said.set_text(IN_MATCH)
            return
        state["waiting"] = False
        state["drawn"] += 1
        mine, hidden, parts, chosen = state["drawn"], state["hide"], state["parts"], dict(state)

        def work() -> tuple[bytes | None, str]:
            with priority.lowest_for_now():  # the game goes first
                made = all_of(clips(y, x, hidden, parts, *own_logos(chosen["logo"])), chosen)
                length = f"{made[0].seconds:.0f} seconds."
                if len(made) > 1:
                    longest = max(part.seconds for part in made)
                    length = f"{len(made)} parts, up to {longest:.0f} seconds each. This is part 1."
                return made[0].preview(stale=lambda: mine != state["drawn"]), length

        try:
            data, length = await run.io_bound(work)
        except Exception as error:  # say it: "Drawing..." must not stand there forever
            log.exception("YAPPED's preview failed")
            if mine == state["drawn"] and not state["busy"] and not said.is_deleted:
                said.set_text(f"No preview: {error}. Make the video still works.")
            return
        if preview.is_deleted and not state["busy"]:  # closed while it drew
            yapped_clip.forget()
        if data is None or mine != state["drawn"] or preview.is_deleted:  # a newer choice
            return
        preview.set_source("data:image/webp;base64," + base64.b64encode(data).decode())
        if not state["busy"] and not state["failed"]:
            said.set_text(length)

    async def tell() -> None:
        if state["busy"] and not said.is_deleted:
            said.set_text(f"{BUSY} {100 * state['done'] // state['frames']} %")
        elif state.get("waiting") and not in_match():
            await draw()

    async def start() -> None:
        if state["busy"]:
            return
        if in_match():
            said.set_text(IN_MATCH)
            state["waiting"] = True  # tell() draws again after the match: the length is back
            return
        hidden, parts, chosen = state["hide"], state["parts"], dict(state)
        state.update(busy=True, failed=False, done=0, frames=1)
        make.props("disabled")
        said.set_text(BUSY)

        def work():
            with priority.lowest_for_now():
                wanted = all_of(clips(y, x, hidden, parts, *own_logos(chosen["logo"])), chosen)
                state["frames"] = sum(part.frames for part in wanted)
                heard = {"progress": lambda n: state.update(done=n)}
                if len(wanted) > 1:
                    return clip_kit.export_parts(wanted, tiktok.YAPPED, **heard)
                return (export or clip_kit.export)(wanted[0], tiktok.YAPPED, **heard)

        try:
            kit = await run.io_bound(work)
        except Exception as error:  # whatever went wrong: say it, and the button works again
            yapped_clip.forget()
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
        yapped_clip.forget()
        if body.is_deleted:
            return
        body.clear()
        with body:
            done_screen(kit)

    def art_changed() -> None:
        """A logo put into the folder while the dialog is open: the switch and the preview
        show it, as in the clip dialog."""
        now = video_art.listing()
        if now != state["art"] and not state["busy"]:
            state["art"] = now
            logo_row()
            with body:
                ui.timer(0, draw, once=True)

    state["art"] = video_art.listing()
    with body:
        ui.timer(0.2, tell)
        ui.timer(2.0, art_changed)
        ui.timer(0, draw, once=True)
    kind_row()
    logo_row()
    hook_row()

    def closed() -> None:
        dialog.delete()  # gone once closed
        state["drawn"] += 1  # a preview still being drawn stops, and lets go itself
        if not state["busy"]:  # a video still being made lets go when it is done
            yapped_clip.forget()

    dialog.on_value_change(lambda e: None if e.value else closed())
    dialog.open()
