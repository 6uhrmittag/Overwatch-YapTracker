"""The theory line (#751): one quiet line under a transcript's header, only when there's a theory.

theories.py picks the pair; this draws it. It runs with every redraw (the match's chat may still
be read, #501) and only changes when the theory does, so an open name menu stays open. Names open
the same menu as a name in the chat (#220), with no sticker on them: it reads the same for all.
"""

from nicegui import ui

from yaptracker import runtime, theories
from yaptracker.ui import quick_verdict

KICKER = "Theory"
HINT = (
    f"One wrote right after the other, within {theories.ANSWER_S:.0f} seconds. "
    "The chat shows who wrote, never why: a theory, not a fact."
)


class TheoryLine:
    def __init__(self) -> None:
        self._shown: theories.Theory | None = None
        self._line = ui.element("div").classes("yt-theory yt-hidden").mark("theory")
        self._line.props(f'title="{HINT}"')

    def show(self, messages: list) -> None:
        found = theories.find(messages)
        if found == self._shown:
            return
        self._shown = found
        self._line.clear()
        self._line.classes(**{"add" if found is None else "remove": "yt-hidden"})
        if found is None:
            return
        store = runtime.store
        names = {pid: store.player_name(pid) for pid in found.players} if store else {}
        with self._line:
            ui.label(KICKER).classes("yt-theory-kicker")
            for text, pid in theories.pieces(found, names):
                piece = ui.label(text)
                if pid is not None:
                    piece.classes("yt-theory-name yt-line-name--who").mark(f"theory-{pid}")
                    piece.props('title="Verdict, note, profile"')
                    piece.on("click", lambda el=piece, p=pid: quick_verdict.who_menu(el, p),
                             js_handler=quick_verdict.CLICK_NOT_DRAG)  # fmt: skip
