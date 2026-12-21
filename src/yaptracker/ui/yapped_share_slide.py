"""YAPPED (#705), the last slide: the share picture. Exactly the PNG that gets saved, with
Save, Copy and Hide names (on, like Yap snaps). And "Make a video" (#791): the show as a clip."""

from nicegui import ui

from yaptracker import logs, paths, yapped_cards, yapped_share
from yaptracker.ui.components import button, switch
from yaptracker.ui.yapped_people import Extras
from yaptracker.ui.yapped_show import Slide
from yaptracker.yapped import Yapped

# Copy: the preview's own PNG to the clipboard, in the browser (as the snap dialog does, #155).
_COPY = (
    "(e) => { const img = document.querySelector('.yp-share-preview img');"
    " if (!img || !navigator.clipboard || !window.ClipboardItem) { emit('no'); return; }"
    " fetch(img.src).then(r => r.blob())"
    ".then(b => navigator.clipboard.write([new ClipboardItem({'image/png': b})]))"
    ".then(() => emit('ok'), () => emit('no')); }"
)


def _share_card(y: Yapped, x: Extras) -> Slide:
    crew = x.crew if y.crew_typed else None  # no crew this year: no name to show or hide
    state: dict = {"hide": True, "image": None}

    def panel() -> None:
        # its own clicks: nothing in here turns the slide
        with ui.element("div").classes("yp-share").props("data-yp-own-click"):
            preview = ui.image().classes("yp-share-preview").mark("yapped-share-preview")
            preview.props("no-spinner no-transition fit=contain")
            with ui.element("div").classes("yp-share-side"):
                if crew:
                    switch("Hide names", True, lambda on: hide(on),
                           hint="Off: your crew's name is on the picture. Other players "
                           "never are.").mark("yapped-share-hide")  # fmt: skip
                button("Save picture", lambda: keep(), "primary").mark("yapped-share-save")
                button("Make a video", lambda: video(), "secondary").mark("yapped-share-video")
                copy = ui.element("button").classes("yt-btn yt-btn--secondary")
                copy.props('type="button"').mark("yapped-share-copy")
                with copy:
                    ui.label("Copy").classes("yt-btn-label")
                copy.on("click", lambda e: copied(e.args), js_handler=_COPY)
                said = ui.label().classes("yp-share-said").mark("yapped-share-said")

        def draw() -> None:
            state["image"] = yapped_share.render(
                y, None if state["hide"] else crew, x.finale.encore.tagline if x.finale else None
            )
            preview.set_source(state["image"])
            said.set_text("")

        def hide(on: bool) -> None:
            state["hide"] = on
            draw()

        def copied(result) -> None:
            said.set_text("Copied: paste it into Discord or WhatsApp." if result == "ok"
                          else "Couldn't copy here, but Save picture works.")  # fmt: skip

        def keep() -> None:
            try:
                path = yapped_share.save(state["image"], paths.pictures_dir(), y.year)
            except OSError as error:  # folder gone, disk full: say it
                said.set_text(f"Couldn't save the picture: {error}")
                return
            said.set_text(f"Saved to {path}")
            if logs.folder_opens():
                logs.open_folder(path.parent)

        def video() -> None:
            from yaptracker.ui import yapped_video  # it builds the slides: no circle up here

            yapped_video.video_dialog(y, x)

        if x.finale is not None:
            x.finale.changed.append(draw)  # a new encore: its line is on the picture
        draw()

    return Slide(
        "share_card", "Show the world.",
        f"Or just {crew}. \U0001f4f8" if crew else "Or keep it. It's your card. \U0001f4f8",
        mood=yapped_cards.of(y).mood, extra=panel,
    )  # fmt: skip


BUILDERS = {"share_card": _share_card}
