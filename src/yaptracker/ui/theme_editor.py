"""Settings -> Theme -> the editor (#981): change a theme and see it in the whole window at once.
What you see is a draft (look.try_on): only this page has it, and only Save keeps it. Cancel or
another view drops it.

A picture's filters are worked in off the UI thread: small ones while a slider moves, one at a time
and the newest settings win; the real one with Save."""

import asyncio
import logging
from collections.abc import Callable
from dataclasses import replace

from nicegui import events, run, ui

from yaptracker import chat_colours, theme_pictures, themes
from yaptracker.ui import look
from yaptracker.ui.components import button
from yaptracker.ui.exports import failed_because

log = logging.getLogger(__name__)

PICTURE_HINT = "A PNG, a JPEG or a WebP. YapTracker keeps its own copy on this PC."
NOT_A_PICTURE = "Pick a PNG, a JPEG or a WebP. 15 MB is the most."
ONLY_GREYS = "There are only greys in this picture. The accent stays."
MORE_SOLID = (
    "Panels are more solid than you chose, so text stays readable. It is {} % instead of {} %."
)
TONED_DOWN = "The picture is toned down, so text stays readable."
CHOICES = {  # choice: what the editor calls it and its values
    "mode": ("Dark or light", {"dark": "Dark", "light": "Light"}),
    "corners": ("Corners", {"arcade": "Arcade", "soft": "Soft"}),
    "buttons": ("Buttons", {"arcade": "Arcade", "soft": "Soft"}),
    "headings": ("Headings", {"arcade": "Arcade", "plain": "Plain"}),
}
SLIDERS = {"blur": "Blur: {}", "brightness": "Brightness: {} %", "contrast": "Contrast: {} %",
           "saturation": "Saturation: {} %"}  # fmt: skip
PANELS = "Panels: {} % solid"
FIRST_PANELS = 60  # with a theme's first picture: solid panels would hide it
PAUSE_S = 0.12  # a slider that moves: this long before the picture is drawn again
_ACCENTS = ("accent", "accent-text", "accent-light", "accent-shadow", "on-accent",
            "new-yaps-ink", "banner", "banner-line", "banner-text", "hit")  # fmt: skip


class ThemeEditor:
    def __init__(self, closed: Callable[[bool], None]) -> None:
        """`closed(saved)`: after Save (the theme is on) or Cancel."""
        self._closed = closed
        self._page = ui.context.client
        self._box = ui.element("div").classes("yt-theme-edit").mark("theme-editor")
        self._box.set_visibility(False)
        self.busy = False  # saving
        self.is_open = False
        self._turn = 0  # another picture or another opening: what still runs is too late
        self._drawing = self._again = False
        self._reset()

    def _reset(self) -> None:
        self._draft: themes.Theme | None = None
        self._copy: bytes | None = None  # our copy of the picture, saved or not
        self._small = None  # the same, small, for the previews
        self._turn += 1

    # ---------- Open and close ----------

    async def open(self, theme: themes.Theme, hint: str) -> None:
        self._reset()
        turn, self._draft, self.is_open = self._turn, theme, True
        self._box.clear()
        self._box.set_visibility(True)
        with self._box:
            self._build(hint)
        self._show()
        if not theme.image:
            return
        try:
            copy, small = await run.io_bound(_load, theme.image)
        except OSError as error:
            log.warning("themes: can't load a picture: %s", error)
            copy = None
        if turn != self._turn or self._box.is_deleted:
            return
        if copy is None:
            self._change(image="", shown=None)
            self._say("The picture of this theme is gone. Pick it again.", bad=True)
            return
        self._copy, self._small = copy, small
        self._show_picture_part()
        if self._draft.shown is None:  # only the finished one was gone
            await self._draw_picture()

    def close(self) -> None:
        """Without saving: the old look is back."""
        self.is_open = False
        self._reset()
        look.drop_draft(self._page)
        self._box.clear()
        self._box.set_visibility(False)

    def _cancel(self) -> None:
        if not self.busy:
            self.close()
            self._closed(False)

    async def _save(self) -> None:
        if self.busy:
            return
        self.busy = True
        page = self._page
        theme, copy = self._draft, self._copy
        theme = replace(theme, name=themes.plain(theme.name) or "My theme")
        self._save_button.props("disabled")
        self._say("Saving ..." if copy else "")
        try:
            saved = await run.io_bound(_keep, theme, copy)
        except Exception as error:
            log.exception("themes: can't save")
            self.busy = False
            if not self._box.is_deleted:
                self._save_button.props(remove="disabled")
                why = failed_because(error) if isinstance(error, OSError) else str(error)
                self._say(f"Can't save it: {why.rstrip('.')}.", bad=True)
            return
        self.busy = False
        themes.use(saved.id)
        if self._box.is_deleted:  # Settings was left meanwhile; Save was clicked all the same
            if page.id in type(page).instances:
                with page:
                    look.refresh()
            return
        self.close()
        self._closed(True)

    # ---------- The fields ----------

    def _build(self, hint: str) -> None:
        theme = self._draft
        if hint:
            ui.label(hint).classes("yt-hint")
        with ui.element("div").classes("yt-row yt-row--wrap yt-theme-fields"):
            ui.input("Name", value=theme.name,
                     on_change=lambda e: self._name(e.value)).props(
                         f'dense maxlength="{themes.MAX_NAME}"').mark("edit-name")  # fmt: skip
            self._base = self._colour("Base colour", "base")
            self._accent = self._colour("Accent", "accent")
        with ui.element("div").classes("yt-row yt-row--wrap yt-theme-fields"):
            self._segs = {}
            for key, (label, _) in CHOICES.items():
                with ui.element("div").classes("yt-theme-pick"):
                    ui.label(label).classes("yt-setting-name")
                    self._segs[key] = ui.element("div").classes("yt-seg")
                self._draw_choice(key)
        ui.label("Picture").classes("yt-setting-name")
        ui.label(PICTURE_HINT).classes("yt-hint")
        upload = (
            ui.upload(auto_upload=True, on_upload=self._picked, on_rejected=self._rejected,
                      max_file_size=theme_pictures.MAX_BYTES)
            .props('accept=".png,.jpg,.jpeg,.webp"').classes("yt-hidden").mark("edit-upload")
        )  # fmt: skip
        self._upload = upload
        with ui.element("div").classes("yt-row yt-row--wrap"):
            button("Pick a picture", lambda: upload.run_method("pickFiles")).mark("edit-pick")
            self._take = button("Take the accent from the picture", self._take_accent, "quiet")
            self._take.mark("edit-accent-take")
            self._gone = button("Remove the picture", self._remove_picture, "quiet")
            self._gone.mark("edit-remove-picture")
        self._sliders = ui.element("div").classes("yt-theme-sliders")
        with self._sliders:
            for key, label in SLIDERS.items():
                least, most, _ = themes.PICTURE[key]
                self._slider(key, label, least, most, theme.picture[key],
                             lambda v, key=key: self._filter(key, v))  # fmt: skip
            self._panels = self._slider("panels", PANELS, 0, 100, theme.panel_opacity,
                                        lambda v: self._change(panel_opacity=v))  # fmt: skip
        self._solid = ui.label().classes("yt-hint yt-theme-solid").mark("edit-solid")
        self._hard = ui.label().classes("yt-hint yt-hint--warn").mark("edit-hard")
        self._said = ui.label().mark("edit-said")
        with ui.element("div").classes("yt-row yt-row--wrap"):
            self._save_button = button("Save", self._save, "primary").mark("edit-save")
            button("Cancel", self._cancel, "quiet").mark("edit-cancel")
        self._say("")
        self._show_picture_part()

    def _colour(self, label: str, key: str) -> ui.color_input:
        def picked(e: events.ValueChangeEventArguments) -> None:
            if chat_colours.valid(e.value) and e.value.lower() != getattr(self._draft, key):
                self._set_colour(key, e.value.lower())

        return (
            ui.color_input(label, value=getattr(self._draft, key), on_change=picked)
            .props("dense").classes("yt-colour-pick").mark(f"edit-{key}")
        )  # fmt: skip

    def _slider(self, key: str, label: str, least: int, most: int, value: int,
                changed: Callable[[int], object]) -> ui.slider:  # fmt: skip
        with ui.element("div").classes("yt-row yt-cap"):
            says = ui.label(label.format(value)).classes("yt-switch-label")

            def moved(e: events.ValueChangeEventArguments):
                says.set_text(label.format(round(e.value)))
                return changed(round(e.value))

            slider = ui.slider(min=least, max=most, step=1, value=value, on_change=moved)
            slider.classes("yt-grow").props(f'aria-label="{label.split(":")[0]}"')
            return slider.mark(f"edit-{key}")

    def _draw_choice(self, key: str) -> None:
        seg, now = self._segs[key], getattr(self._draft, key)
        seg.clear()
        with seg:
            for value, name in CHOICES[key][1].items():
                on = value == now
                item = ui.element("button").classes("yt-seg-item" + (" is-active" if on else ""))
                item.props(f'type="button" aria-pressed="{str(on).lower()}"')
                item.mark(f"edit-{key}-{value}")
                with item:
                    ui.label(name)
                item.on("click", lambda key=key, value=value: self._choose(key, value))

    # ---------- Changes ----------

    def _name(self, name: str | None) -> None:
        if self._draft is not None:
            self._draft = replace(self._draft, name=name or "")

    def _set_colour(self, key: str, colour: str) -> None:
        """The theme's own single colours were picked for the old one, and nobody could find them
        here: worked out again."""
        own = self._draft.colours
        own = {} if key == "base" else {k: v for k, v in own.items() if k not in _ACCENTS}
        self._change(**{key: colour}, colours=own)

    def _choose(self, key: str, value: str) -> None:
        if value == getattr(self._draft, key):
            return
        if key == "mode":
            base, light = self._draft.base, value == "light"
            if themes.is_light(base) != light:  # the same colour, as a page of the other kind
                base = themes.mix(base, themes.WHITE if light else themes.BLACK, 0.88)
            self._change(mode=value, base=base, colours={}, chat={})
            self._base.value = base
        else:
            self._change(**{key: value})
        self._draw_choice(key)

    def _change(self, **new) -> None:
        self._draft = replace(self._draft, **new)
        self._show()

    def _show(self) -> None:
        """The draft on the page, and what it does to the text, in words."""
        look.try_on(self._draft)
        self._solid.set_text(solid_words(self._draft))
        self._solid.set_visibility(bool(self._solid.text))
        self._hard.set_text(" ".join(themes.warnings(self._draft)))
        self._hard.set_visibility(bool(self._hard.text))

    def _say(self, text: str, bad: bool = False) -> None:
        self._said.set_text(text)
        self._said.classes(replace="yt-hint" + (" yt-hint--warn" if bad else ""))
        self._said.set_visibility(bool(text))

    # ---------- The picture ----------

    def _show_picture_part(self) -> None:
        for part in (self._take, self._gone, self._sliders):
            part.set_visibility(self._small is not None)

    def _rejected(self) -> None:
        self._say(NOT_A_PICTURE, bad=True)

    async def _picked(self, e: events.UploadEventArguments) -> None:
        self._upload.reset()
        if e.file.size() > theme_pictures.MAX_BYTES:
            self._say(theme_pictures.TOO_BIG, bad=True)
            return
        self._turn += 1
        turn = self._turn
        self._say("Looking at the picture ...")
        self._save_button.props("disabled")  # not without the picture
        why = ""
        try:
            copy, small = await run.io_bound(_take, await e.file.read())
        except themes.ThemeError as error:
            why = str(error)
        if turn != self._turn or self._box.is_deleted:
            return
        self._save_button.props(remove="disabled")
        self._say(why, bad=True)
        if why:
            return
        first = self._small is None
        self._copy, self._small = copy, small
        self._show_picture_part()
        if first and self._draft.panel_opacity == 100:
            self._draft = replace(self._draft, panel_opacity=FIRST_PANELS)
            self._panels.value = FIRST_PANELS
        await self._draw_picture()

    def _remove_picture(self) -> None:
        self._turn += 1
        self._save_button.props(remove="disabled")
        self._copy = self._small = None
        self._show_picture_part()
        self._change(image="", shown=None)

    async def _filter(self, key: str, value: int) -> None:
        self._draft = replace(self._draft, picture={**self._draft.picture, key: value})
        await self._draw_picture()

    async def _draw_picture(self) -> None:
        """One at a time: whoever comes while it draws only says that there is something newer."""
        self._again = True
        if self._drawing:
            return
        self._drawing = True
        try:
            while self._again and self._small is not None:
                await asyncio.sleep(PAUSE_S)
                if self._small is None or self._box.is_deleted:
                    return
                self._again, turn = False, self._turn
                shown = await run.io_bound(theme_pictures.preview, self._small,
                                           dict(self._draft.picture))  # fmt: skip
                if self._box.is_deleted or not self.is_open:
                    return
                if turn == self._turn:
                    self._change(shown=themes.Shown(*shown))
        finally:
            self._drawing = False

    async def _take_accent(self) -> None:
        turn = self._turn
        found = await run.io_bound(themes.accent_from, self._small, self._draft)
        if turn != self._turn or self._box.is_deleted:
            return
        self._say("" if found else ONLY_GREYS)
        if found:
            self._accent.value = found


def _load(image: str) -> tuple[bytes, object]:
    copy = (theme_pictures.folder() / image).read_bytes()
    return copy, theme_pictures.small(copy)


def _keep(theme: themes.Theme, copy: bytes | None) -> themes.Theme:
    if copy is None and theme.image:  # Save was faster than the editor's own loading
        copy = (theme_pictures.folder() / theme.image).read_bytes()
    return themes.save(theme, copy)


def _take(data: bytes) -> tuple[bytes, object]:
    copy = themes.picture_from(data)
    return copy, theme_pictures.small(copy)


def solid_words(theme: themes.Theme) -> str:
    """What was done for readable text (themes.py works it out), "" for nothing."""
    page, used = themes.covered(theme)
    if theme.shown is None or not page:
        return ""
    chosen = theme.panel_opacity
    what = MORE_SOLID.format(used, chosen) if used > chosen else TONED_DOWN
    more = "Less" if theme.dark else "More"
    return f"{what} {more} brightness lets more of the picture through."
