"""Quick fixes on a chat line (#227): Edit and Delete on hover, Undo for 5 s.
Soft delete: the line stays in the database (deleted_at), every view reads around it. An edit
keeps the OCR reading (original_text) and becomes a hand-checked debug sample. With Translate
chat on, Translate shows a line's meaning under it (#468)."""

import html
import logging
import time
from collections.abc import Callable

from nicegui import run, ui

from yaptracker import ai_correct, config, paths, runtime
from yaptracker.auto_translate import context_for, outgoing, unchanged
from yaptracker.glyphs import GLYPH, shown
from yaptracker.translate import FAILED, PLAIN_NAMES, Translation, language
from yaptracker.ui.quick_verdict import OWN_CLICK

log = logging.getLogger(__name__)
_STAY = "(e) => e.stopPropagation()"  # typing in the field doesn't open the line's picture


def edited_mark(message) -> ui.element:
    """The small "edited" (or "AI-corrected", #637) after a fixed line; its tooltip has what
    OCR read."""
    mark = ui.label("edited").classes("yt-line-edited").mark("edited-mark")
    show_line_mark(mark, message)
    return mark


def show_line_mark(mark: ui.element, message) -> None:
    """By hand wins; else the AI's reading, with OCR's name when the AI changed it."""
    if message.edited_at is not None:
        show_mark(mark, True, message.original_text)
    elif getattr(message, "ai_corrected_at", None) is not None:
        ocr = message.original_text
        if message.speaker_ocr:
            ocr = f"{message.speaker_ocr}: {ocr}"
        show_mark(mark, True, ocr, "AI-corrected")
    else:
        show_mark(mark, False, None)


def show_mark(mark: ui.element, on: bool, ocr: str | None, label: str = "edited") -> None:
    if on:
        mark.set_text(label)
        mark.classes(remove="yt-hidden").props(f'title="{html.escape(f"Read as: {ocr}")}"')
    else:
        mark.classes(add="yt-hidden")


def _show_text(text: ui.element, value: str) -> None:
    if hasattr(text, "set_content"):  # ui.html: escaped, the ◇ as a chip (#128)
        chip = f'<span class="yt-glyph">{GLYPH}</span>'
        text.set_content(html.escape(shown(value), quote=False).replace(GLYPH, chip))
    else:
        text.set_text(shown(value))


# Pressing an Edit button doesn't take the focus from an open field: no blur-save before the
# click decides what to do (#241).
_KEEP_FOCUS = "(e) => e.preventDefault()"


def edit_button(line: ui.element, message_id: int, text: ui.element, mark: ui.element) -> None:
    """A small Edit at the line's right end: the text becomes a field, Enter saves, Esc cancels.
    While it's open the button says Cancel and closes it again (#241)."""
    with line:
        b = ui.element("button").classes("yt-line-act").mark("edit-line")
        b.props('type="button" title="Fix what I read"')
        with b:
            label = ui.label("Edit")
    b.on("mousedown", lambda: None, js_handler=_KEEP_FOCUS)
    b.on("click", lambda: toggle_edit(message_id, text, mark, label), js_handler=OWN_CLICK)


class _Editor:
    """The one open edit field of a window (#241)."""

    def __init__(self, message_id: int, text: ui.element, mark: ui.element, label: ui.element,
                 before) -> None:  # fmt: skip
        self.message_id, self.text, self.mark, self.label = message_id, text, mark, label
        self.before, self.open = before, True
        self.bar = getattr(ui.context.client, "yt_undo", None)  # kept: the field goes first
        parent = text.parent_slot.parent
        self.field = ui.input(value=before.text).props("dense borderless autofocus")
        self.field.classes("yt-line-edit").mark("edit-field")
        self.field.move(parent, target_index=parent.default_slot.children.index(text) + 1)
        text.classes(add="yt-hidden")
        label.set_text("Cancel")
        self.field.on("keydown.enter", lambda: self.finish(save=True))
        self.field.on("keydown.escape", lambda: self.finish(save=False))
        self.field.on("blur", lambda: self.finish(save=True))  # clicked away: kept, Undo covers it
        self.field.on("click", lambda: None, js_handler=_STAY)

    def finish(self, save: bool) -> None:
        if not self.open:  # Enter, then the blur of the removed field: once is enough
            return
        self.open = False
        value = " ".join((self.field.value or "").split())
        for element, change in ((self.field, "delete"), (self.text, "show"), (self.label, "edit")):
            if element.is_deleted:  # a new match cleared Live meanwhile
                continue
            if change == "delete":
                element.delete()
            elif change == "show":
                element.classes(remove="yt-hidden")
            else:
                element.set_text("Edit")
        if save and value and value != self.before.text and not self.text.is_deleted:
            _save_fix(self.before, value, self.text, self.mark, self.bar)


def toggle_edit(message_id: int, text: ui.element, mark: ui.element, label: ui.element) -> None:
    """One field at a time in a window: Edit on the open line closes it without saving, Edit on
    another line saves the open one (if changed) and opens the new one."""
    client = ui.context.client
    current = getattr(client, "yt_editing", None)
    client.yt_editing = None
    if current is not None and current.open:
        same = current.message_id == message_id and current.text is text
        current.finish(save=not same)
        if same:
            return
    store = runtime.store
    before = store.message(message_id) if store else None
    if before is not None:
        client.yt_editing = _Editor(message_id, text, mark, label, before)


def _save_fix(before, value: str, text: ui.element, mark: ui.element, bar) -> None:
    store = runtime.store
    store.edit_message(before.id, value, time.time())
    _show_text(text, value)
    show_mark(mark, True, before.original_text or before.text)
    if runtime.debug is not None:  # hand-checked OCR ground truth (#227)
        picture = runtime.pictures.path(before.id, before.ts) if runtime.pictures else None
        runtime.debug.correction(before, value, picture)
    ai_correct.save_label(paths.data_dir() / "labels", {  # for training our OCR (#608, #637)
        "id": before.id, "ts": before.ts, "speaker": before.speaker_raw, "text": value,
        "ocr_speaker": before.speaker_ocr or before.speaker_raw,
        "ocr_text": before.original_text or before.text, "source": "hand"})  # fmt: skip

    def undo() -> None:
        store.unedit_message(before.id, before.text, before.edited_at)
        _show_text(text, before.text)
        show_line_mark(mark, before)
        ai_correct.save_label(paths.data_dir() / "labels",  # training skips it (#637)
                              {"id": before.id, "ts": before.ts, "undone": True})  # fmt: skip

    if bar is not None:
        bar.show("Line fixed", undo)


def translate_button(line: ui.element, message, under: ui.element) -> Callable[..., None] | None:
    """A small Translate in `line`, only while Translate chat is on (#468). The
    translation, or what went wrong, appears dimmed in `under`: ↳ "gg, nice heals" (from
    Polish). Only the line's text goes to DeepL, off the UI thread; a failed one can be
    clicked again (in the same place), nothing retries by itself. A stored translation (#470)
    shows also with Translate chat off. Returns a check, `check(fresh_message)`, for one that
    came by itself or went with a hand edit (#469): Live calls it on every refresh."""
    if message.hero or message.channel == "system":  # the game's own words: nothing to translate
        return None
    target = config.translate_to()  # once per line built, not per refresh
    if not config.translate_chat() or runtime.translator is None:
        _kept_only(message, target, under)
        return None
    with line:
        b = ui.element("button").classes("yt-line-act").mark("translate-line")
        who = "the AI" if config.translate_engine() == "ai" else "DeepL"  # (#568)
        b.props(f'type="button" title="What does it mean? Asks {who} with your key"')
        with b:
            ui.label("Translate")
    shown: dict = {"out": None, "busy": False, "done": None}  # its one label

    def label() -> ui.element:
        if shown["out"] is None:
            with under:
                shown["out"] = ui.label().classes("yt-line-translation").mark("translation")
                _original(shown["out"], message)
        shown["out"].classes(remove="yt-hidden")
        return shown["out"]

    def show(done) -> None:
        out = label()
        shown["done"] = done
        if done.error:  # the same label, so a click again tries again in place
            out.set_text(f"\u21b3 {done.error}")
            out.classes(add="yt-line-translation--error")
        else:
            out.set_text(said_as(done))
            _original(out, message, done)  # a plain version: its word note on hover (#665)
            out.classes(remove="yt-line-translation--error")
            b.classes(add="yt-hidden")  # translated: nothing more to ask

    def forget() -> None:
        """Fixed by hand (#227): the old translation went with the old text."""
        shown["done"] = None
        if shown["out"] is not None:
            shown["out"].classes(add="yt-hidden")
        b.classes(remove="yt-hidden")

    async def translate() -> None:
        if shown["busy"] or (shown["out"] is not None and shown["out"].is_deleted):
            return  # a click while asking, or a new match cleared Live meanwhile
        out = label()
        out.set_text("\u21b3 Translating\u2026")
        out.classes(remove="yt-line-translation--error")
        store = runtime.store
        now = (store.message(message.id) if store is not None else None) or message  # (#227)
        kept = stored(now, target) or looked_at(now, target)
        if kept is not None:  # translated or looked at before: never sent again (#470, #567)
            show(kept)
            return
        text = outgoing(now.text)  # no icons, no glued system row with a name (#568)
        shown["busy"] = True
        try:
            done = await run.io_bound(_translate, store, now, text)
        except Exception:  # never stuck on "Translating..."
            log.exception("translate: a line failed")
            done = Translation(error=FAILED)
        finally:
            shown["busy"] = False
        await _keep(message.id, done, target, text)
        if not out.is_deleted:
            show(done)

    def check(fresh=None) -> None:
        """A translation from before (#470) or from the background (#469); `fresh`: the line
        as Live just read it again."""
        now = fresh or message
        if shown["busy"] or b.is_deleted:
            return
        done = stored(now, target)
        auto = runtime.auto_translate
        if done is None and now.edited_at is None and auto is not None:
            done = auto.known(message.id)  # of the line as read; an edit makes it old
        had = shown["done"]
        if done is None:
            if had is not None and not had.error and now.edited_at is not None:
                forget()
            return
        if done == had or (had is not None and not had.error):
            return  # translated already (clicked): an old error from the background stays out
        show(done)

    b.on("click", translate, js_handler=OWN_CLICK)
    check()
    return check


def _translate(store, message, text: str) -> Translation:
    """The line with the text of the lines before it as context (#538, #568)."""
    if not text:  # all of it was a glued system row (outgoing)
        return Translation(error="Nothing to translate in this line.")
    return runtime.translator.translate(text, context_for(store, message))


def _original(label: ui.element, message, done: Translation | None = None) -> None:
    """Hover or tap the translation: the line as it was read, to check a weird one (#538); a
    plain version's word note instead, "mandem = the guys · styll = for real" (#665)."""
    said = done.note if done is not None and done.note else f"Said: {message.text}"
    tip = getattr(label, "yt_tip", None)
    if tip is None:
        with label:
            label.yt_tip = ui.tooltip(said)
    else:
        tip.set_text(said)


async def _keep(message_id: int, done: Translation, target: str, text: str) -> None:
    """Kept with the line (#470), off the UI thread; not when DeepL says it's a language you
    read anyway, or gives the line back as it was: the language you translate into is
    remembered as nothing to translate (#567). A failure only means it's asked again after a
    restart."""
    store = runtime.store
    if done.error or store is None:
        return
    try:
        if done.note is not None:  # a plain version of slang (#665): from == to
            await run.io_bound(store.set_translation, message_id, done.text, target, target,
                               done.note)  # fmt: skip
        elif done.code == target:
            await run.io_bound(store.set_not_foreign, message_id, done.code, target)
        elif done.code not in config.read_languages() and not unchanged(text, done.text):
            await run.io_bound(store.set_translation, message_id, done.text, done.code, target)
            log.info("translate: clicked: 1 translated")  # the evening line counts these
    except Exception:
        log.exception("translate: keeping a translation failed")


def _kept_only(message, target: str, under: ui.element) -> None:
    """Translate chat off: a stored translation is data, shown all the same (#470)."""
    kept = stored(message, target)
    if kept is not None:
        with under:
            _original(ui.label(said_as(kept)).classes("yt-line-translation").mark("translation"),
                      message, kept)  # fmt: skip


def said_as(done: Translation) -> str:
    """↳ “gg, nice heals” (from Spanish); a plain version: ↳ Plain English: “gg guys, for real”"""
    if done.note is not None:
        return f"\u21b3 {PLAIN_NAMES.get(done.code or '', 'Plain')}: \u201c{done.text}\u201d"
    source = f" (from {done.source})" if done.source else ""
    return f"\u21b3 \u201c{done.text}\u201d{source}"


def looked_at(message, target: str) -> Translation | None:
    """DeepL looked at this line before and found nothing to translate (#567): said in words,
    not asked again; None: ask it. Only when it's in the language you translate into: another
    language you read (English, into German) is your call, and a line DeepL gave back as it
    was may have been read better since."""
    code = getattr(message, "translation_from", None)
    if message.translation or code != target or message.translation_to != target:
        return None
    return Translation(error=f"Read as {language(code)} before: nothing to translate.")


def stored(message, target: str | None = None) -> Translation | None:
    """The line's stored translation (#470): into `target` ("EN"/"DE"), or into any."""
    if not getattr(message, "translation", None):
        return None
    if target is not None and message.translation_to != target:
        return None
    code = message.translation_from
    plain = None  # a plain version of slang (#665): from == to, its word note or ""
    if code is not None and code == message.translation_to:
        plain = getattr(message, "translation_note", None) or ""
    return Translation(message.translation, language(code), code=code, note=plain)


def delete_button(line: ui.element, ids: Callable[[], list[int]]) -> None:
    """A small Delete at the line's right end, shown on hover. `ids`: the messages it stands
    for (a callout shown once with ×4 is four)."""
    with line:
        b = ui.element("button").classes("yt-line-act yt-line-act--delete").mark("delete-line")
        b.props('type="button" title="Delete this line (you can undo it)"')
        with b:
            ui.label("Delete")
    b.on("click", lambda: delete(line, ids()), js_handler=OWN_CLICK)


def delete(line: ui.element, ids: list[int]) -> None:
    store, bar = runtime.store, getattr(ui.context.client, "yt_undo", None)
    if store is None:
        return
    now = time.time()
    for message_id in ids:
        store.delete_message(message_id, now)
    line.classes(add="yt-hidden")

    def undo() -> None:
        for message_id in ids:
            store.restore_message(message_id)
        line.classes(remove="yt-hidden")

    if bar is not None:
        bar.show("Line deleted" if len(ids) == 1 else f"{len(ids)} lines deleted", undo)
