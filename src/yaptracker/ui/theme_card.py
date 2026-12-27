"""Settings -> Theme (#981): pick a look, bring one in, share yours. A click applies it at once.
Themes come from strangers: their names only ever go into labels, and themes.py checks the rest."""

import logging
from collections.abc import Callable
from dataclasses import replace

from nicegui import events, run, ui

from yaptracker import logs, paths, themes
from yaptracker.ui import look
from yaptracker.ui.components import button, saved_chip, set_button_label
from yaptracker.ui.exports import failed_because
from yaptracker.ui.theme_editor import ThemeEditor

log = logging.getLogger(__name__)

HINT = "Pick a look. It changes at once. Yap snaps, clips and YAPPED keep their own."
IMPORT_HINT = "Pick a .yaptheme file, a color.ini from Spicetify, or text from The Void's settings."
FILES = ".yaptheme,.json,.txt,.ini"
# the variables the small picture of a theme is painted with (theme.css -> .yt-theme-look)
_PAINT = ("night", "ground", "panel", "line", "line-strong", "text", "muted", "accent",
          "on-accent")  # fmt: skip


def theme_card(on_change: Callable[[], None]) -> None:  # noqa: C901 - a page builder
    """`on_change`: the theme is another one now (the chat colours below follow it)."""
    with ui.element("section").classes("yt-card").mark("theme") as card:
        with ui.element("div").classes("yt-card-head"):
            ui.label("Theme").classes("yt-h2")
            status = ui.element("div")
            ui.element("div").classes("yt-grow")
            remove = button("Remove", lambda: remove_it(), "quiet").mark("theme-remove")
            share = button("Export", lambda: export(), "quiet").mark("theme-export")
            edit = button("Edit", lambda: edit_it(), "quiet").mark("theme-edit")
            new = button("New theme", lambda: new_one(), "quiet").mark("theme-new")
            bring = button("Import", lambda: open_import(not importing.visible))
            bring.mark("theme-import")
        with ui.element("div").classes("yt-card-body"):
            ui.label(HINT).classes("yt-hint")
            grid = ui.element("div").classes("yt-themes")
            hard = ui.label().classes("yt-hint yt-hint--warn").mark("theme-hard")
            said = ui.element("div").classes("yt-theme-said").mark("theme-said")
            editor = ThemeEditor(lambda saved: edited(saved))
            importing = ui.element("div").classes("yt-theme-import").mark("theme-import-panel")
            with importing:
                ui.label(IMPORT_HINT).classes("yt-hint")
                pasted = (
                    ui.element("textarea")
                    .classes("yt-input yt-theme-paste")
                    .props('rows="3" aria-label="Theme text" placeholder="Paste the text here"')
                    .mark("theme-paste")
                )
                upload = (
                    ui.upload(auto_upload=True, on_upload=lambda e: from_file(e),
                              max_file_size=themes.MAX_FILE, on_rejected=lambda: too_big())
                    .props(f'accept="{FILES}"')
                    .classes("yt-hidden")
                    .mark("theme-upload")
                )  # fmt: skip
                with ui.element("div").classes("yt-row yt-row--wrap"):
                    button("Pick a file", lambda: upload.run_method("pickFiles")).mark("theme-file")
                    button("Use this text", lambda: from_text(), "quiet").mark("theme-text")
                choice = ui.element("div").classes("yt-theme-choice").mark("theme-choice")
    state = {"text": "", "remove": ""}  # what was pasted, the theme "Remove" was clicked for
    # only what fits a theme and a little more, so a huge paste says "too big" and isn't sent
    pasted.on(
        "input",
        lambda e: state.update(text=str(e.args or "")),
        js_handler=f"(e) => emit(e.target.value.slice(0, {themes.MAX_TEXT + 1}))",
    )

    def open_import(on: bool) -> None:
        importing.set_visibility(on)
        choice.clear()

    async def open_editor(theme: themes.Theme, hint: str = "") -> None:
        open_import(False)
        say()
        for b in (remove, share, edit, new, bring):  # they are about the saved theme
            b.set_visibility(False)
        hard.set_visibility(False)
        await editor.open(theme, hint)

    async def edit_it() -> None:
        now = themes.active()
        if now.built_in:
            await open_editor(
                replace(now, id="", author="", name=f"My {now.name}"[: themes.MAX_NAME]),
                f"{now.name} is built in and stays as it is. This is your own copy.",
            )
        else:
            await open_editor(now)

    async def new_one() -> None:
        await open_editor(replace(themes.active(), id="", author="", name="My theme"),
                          "It starts with the look you have now.")  # fmt: skip

    def edited(saved: bool) -> None:
        if saved:
            changed()
        else:
            draw()

    def say(*lines: str, bad: bool = False) -> None:
        said.clear()
        with said:
            for line in lines:
                ui.label(line).classes("yt-hint" + (" yt-hint--warn" if bad else ""))

    def draw() -> None:
        now = themes.active()
        grid.clear()
        with grid:
            for theme in themes.all_themes():
                _preview(theme, theme.id == now.id, lambda t=theme: pick(t), f"theme-{theme.id}")
        for b in (share, edit, new, bring):
            b.set_visibility(True)
        remove.set_visibility(not now.built_in)
        set_button_label(remove, "Remove")
        state["remove"] = ""
        found = " ".join(themes.warnings(now))
        hard.set_text(found)
        hard.set_visibility(bool(found))

    def pick(theme: themes.Theme) -> None:
        if editor.busy:
            return
        if editor.is_open:
            editor.close()
        themes.use(theme.id)
        changed()
        say()

    def changed() -> None:
        with card:  # the button that was clicked can be gone with its panel
            look.refresh()
        status.clear()
        with status:
            saved_chip()
        draw()
        on_change()

    async def from_file(e: events.UploadEventArguments) -> None:
        upload.reset()
        if e.file.size() > themes.MAX_FILE:
            too_big()
        else:
            await bring_in(await e.file.read())

    def too_big() -> None:
        # Quasar's own "no" is this too: too big, or not one of FILES
        say("This file is too big, or it isn't a theme.", "Nothing changed.", bad=True)

    async def from_text() -> None:
        await bring_in(state["text"].encode("utf-8", "replace"))

    async def bring_in(data: bytes) -> None:
        choice.clear()
        try:
            found = await run.io_bound(themes.read_import, data)  # it can have a picture
        except themes.ThemeError as error:
            say(str(error), "Nothing changed.", bad=True)
            return
        except Exception:  # never a silent end: the file is from somebody else (#981)
            log.exception("themes: an import failed")
            say("This file is broken.", "Nothing changed.", bad=True)
            return
        if len(found) == 1:
            await keep(found[0])
            return
        say()
        with choice:
            ui.label("There are several looks in it. Which one?").classes("yt-hint")
            with ui.element("div").classes("yt-themes"):
                for n, one in enumerate(found, start=1):
                    _preview(one.theme, False, lambda one=one: keep(one), f"scheme-{n}")

    async def keep(new: themes.Import) -> None:
        try:
            theme = await run.io_bound(themes.add, new.theme, new.picture)
        except OSError as error:
            log.exception("themes: can't save an import")
            say(f"Can't save it: {failed_because(error)}.", "Nothing changed.", bad=True)
            return
        if editor.busy or editor.is_open or grid.is_deleted:  # it's there to pick
            return
        open_import(False)
        themes.use(theme.id)
        changed()
        say(*new.notes)

    def export() -> None:
        try:
            path = themes.export(themes.active(), paths.export_dir())
        except OSError as error:
            log.exception("themes: can't export")
            say(f"Export failed: {failed_because(error)}.", bad=True)
            return
        say(f"Saved to {path}")
        if logs.folder_opens():
            logs.open_folder(path.parent)

    def remove_it() -> None:
        theme = themes.active()
        if state["remove"] != theme.id:  # the file is gone after this: one more click
            state["remove"] = theme.id
            set_button_label(remove, "Really remove it?")
            return
        try:
            themes.remove(theme.id)
        except OSError as error:
            say(f"Can't remove it: {failed_because(error)}.", bad=True)
            return
        changed()
        say("Removed. This is the default look again.")

    open_import(False)
    draw()


def _preview(theme: themes.Theme, on: bool, pick: Callable[[], None], marker: str) -> None:
    """A tiny window in the theme's colours (checked or worked out by themes.py), its name and
    who made it."""
    colours = themes.derive(theme)
    paint = ";".join(f"--yt-{name}: {colours[name]}" for name in _PAINT)
    with (
        ui.element("button")
        .classes("yt-theme" + (" is-on" if on else ""))
        .props(f'type="button" aria-pressed="{str(on).lower()}"')
        .mark(marker)
        .on("click", pick)
    ):
        soft = " yt-theme-look--soft" if theme.corners == "soft" else ""
        with ui.element("span").classes(f"yt-theme-look{soft}").style(paint):
            with ui.element("span").classes("yt-theme-rail"):
                ui.element("span").classes("yt-theme-dot")
            with ui.element("span").classes("yt-theme-panel"):
                ui.label("Aa").classes("yt-theme-aa")
                ui.element("span").classes("yt-theme-line")
                ui.element("span").classes("yt-theme-button")
        ui.label(theme.name).classes("yt-theme-name")
        if on or theme.author:
            by = f"by {theme.author}" if theme.author else ""
            ui.label(", ".join(filter(None, ("In use" if on else "", by)))).classes("yt-theme-by")
