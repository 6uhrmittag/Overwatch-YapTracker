"""The done screen of a clip (#792): a heading and exactly three big buttons."""

from nicegui import ui

from yaptracker import clip_kit
from yaptracker.clip_kit import Kit
from yaptracker.ui.components import button, set_button_label


def done_screen(kit: Kit) -> None:
    """Built inside the current container (the dialog around it closes with Esc)."""
    ui.label("Your clip is ready").classes("yt-h2")
    with ui.element("div").classes("yt-clip-done"):

        def copy() -> None:
            ui.clipboard.write(kit.caption)
            set_button_label(copy_button, "Copied")

        def show() -> None:
            if not clip_kit.show_file(kit.video):
                set_button_label(show_button, str(kit.folder))

        copy_button = button("Copy caption", copy, "primary").mark("clip-copy")
        button("Open TikTok", lambda: clip_kit.open_tiktok(), "secondary").mark("clip-tiktok")
        show_button = button("Show file", show, "secondary").mark("clip-show")
