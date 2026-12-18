"""The Yap Receipt's preview (#750): exactly the PNG that gets saved, with Save PNG and Copy like
a yap snap (snap_dialog), into the same folder."""

from collections.abc import Sequence

from nicegui import ui

from yaptracker import paths, receipt, runtime
from yaptracker.ui.components import button
from yaptracker.ui.snap_dialog import copy_button, tell_saved

HINT = "The whole day as one shop receipt. No names on it, so you can share it."


def receipt_dialog(key: str, matches: Sequence) -> None:
    """The day's matches as Sessions lists them; their lines are read now, so it's up to date."""
    counted = receipt.tally(matches, receipt.lines(runtime.store, matches))
    image = receipt.render(receipt.rows(key, matches, counted))
    with ui.dialog() as dialog, ui.element("section").classes("yt-card yt-snap yt-receipt"):
        with ui.element("div").classes("yt-card-body"):
            ui.label("Your yap receipt").classes("yt-h2")
            ui.label(HINT).classes("yt-hint")
            with ui.element("div").classes("yt-snap-scroll"):
                preview = ui.image(image).classes("yt-snap-preview").mark("receipt-preview")
                preview.on("click", lambda: preview.classes(toggle="yt-snap-preview--full"))
            with ui.element("div").classes("yt-row yt-snap-actions"):
                button("Save PNG", lambda: tell_saved(saved, receipt.save(
                    image, paths.pictures_dir(), key)), "primary").mark("receipt-save")  # fmt: skip
                copy_button(lambda said: saved.set_text(said), "receipt-copy")
                saved = ui.label().classes("yt-hint yt-mono").mark("receipt-saved")
                ui.element("div").classes("yt-grow")
                button("Close", dialog.close, "quiet")
    dialog.on_value_change(lambda e: None if e.value else dialog.delete())  # gone once closed
    dialog.open()
