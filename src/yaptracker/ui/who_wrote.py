"""Who wrote (#752): everybody who wrote in a match, each once, ready for a sticker.

The "80 yaps · 11 yappers" in Live's chat card and in a transcript is a quiet button. It opens a
strip of everybody else who wrote, in the order they first wrote, with their number of yaps and
the sticker you gave them. A click on a name opens the same menu as a name in the chat (#220).
Not you, your crew or system lines, and only matched players: the rule of `clickable_name`.

The app marks and orders nobody by its own opinion: first-wrote order only, your own sticker and
nothing else, the same for every match. Closed by default, so the layout stays as it is.
"""

from nicegui import ui

from yaptracker import runtime
from yaptracker.ui import quick_verdict
from yaptracker.ui.components import count
from yaptracker.ui.name_marks import set_kind

CHEVRON = (
    '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" '
    'stroke-width="3" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'
    '<path d="M6 9l6 6 6-6"/></svg>'
)
TOGGLE_HINT = "Everybody who wrote in this match. Give stickers here."
LEAD = "In the order they first wrote, not you or your crew. Click a name for a sticker or a note."
EMPTY = "Nobody else wrote yet. Everybody who writes in chat shows up here."  # Live
EMPTY_AFTER = "Nobody else wrote in this match."  # a transcript: the match is over


def yap_words(messages) -> str:
    """'80 yaps · 11 yappers': callouts aren't yaps (#182), you and your crew count."""
    typed = [m for m in messages if not m.hero]
    yappers = {m.speaker_raw for m in typed if m.channel != "system" and m.speaker_raw}
    return f"{count(len(typed), 'yap', 'yaps')} \u00b7 {count(len(yappers), 'yapper', 'yappers')}"


def writers(messages) -> dict[int, int]:
    """Player id -> their yaps, for everybody else who wrote, first writer first (`messages` is
    in time order). A comms-wheel line makes a writer too, but isn't a yap (#182)."""
    found: dict[int, int] = {}
    for m in messages:
        if m.player_id is None or m.role in ("me", "crew") or m.channel == "system":
            continue
        found[m.player_id] = found.get(m.player_id, 0) + (0 if m.hero else 1)
    return found


class WhoWrote:
    """The yap count as a button (made here), and the strip it opens (made by `strip()`)."""

    def __init__(self, empty: str = EMPTY) -> None:
        with ui.element("button").classes("yt-wrote-toggle").mark("who-wrote-toggle") as toggle:
            self.count = ui.label("0 yaps").classes("yt-meta").mark("yap-count")
            ui.html(CHEVRON, sanitize=False).classes("yt-wrote-chevron")
        toggle.props(f'type="button" aria-expanded="false" title="{TOGGLE_HINT}"')
        toggle.on("click", self._flip)
        self.toggle = toggle
        self._open = False
        self._match: int | None = None
        self._entries: dict[int, dict] = {}  # player id -> its entry, in first-wrote order
        self._seen, self._empty = quick_verdict.changes(), empty

    def strip(self) -> None:
        """The strip, here; hidden until the button opens it."""
        with ui.element("div").classes("yt-wrote yt-hidden").mark("who-wrote") as self._strip:
            self._lead = ui.label(self._empty).classes("yt-hint").mark("who-wrote-lead")
            self._row = ui.element("div").classes("yt-wrote-row")
            ui.timer(1.0, self._stickers)  # a sticker given meanwhile, here or in the chat

    def show(self, match_id: int | None, messages: list) -> None:
        """Runs on every refresh: the DOM only changes when somebody new wrote or a number did,
        so an open menu stays open."""
        self.count.set_text(yap_words(messages) if match_id is not None else "0 yaps")
        found = writers(messages)
        old = list(self._entries)
        if match_id != self._match or list(found)[: len(old)] != old:  # a late or deleted line
            self._match, self._entries = match_id, {}
            self._row.clear()
        new = runtime.store is not None and any(pid not in self._entries for pid in found)
        verdicts = runtime.store.verdicts() if new else {}  # players only: never the chat (#562)
        for pid, yaps in found.items():
            entry = self._entries.get(pid) or self._add(pid, verdicts.get(pid))
            if entry["yaps"] != yaps:
                entry["yaps"] = yaps
                entry["n"].set_text(str(yaps) if yaps else "")
                said = count(yaps, "yap", "yaps") if yaps else "Only comms wheel lines"
                entry["el"].props(f'title="{said}. Click for a sticker or a note."')
        self._lead.set_text(LEAD if found else self._empty)

    def _add(self, pid: int, verdict: str | None) -> dict:
        name = runtime.store.player_name(pid) if runtime.store else None
        with self._row:
            el = ui.element("button").classes("yt-wrote-entry").props('type="button"')
            el.mark(f"who-wrote-entry who-wrote-{pid}")
            with el:
                mark = {"el": ui.element("span"), "kind": ""}  # "": not shown yet
                ui.label(name or "?").classes("yt-wrote-name")
                n = ui.label().classes("yt-wrote-n")
        set_kind(mark, verdict)  # their sticker, nothing else
        el.on("click", lambda: quick_verdict.who_menu(el, pid))  # the menu of a name in the chat
        self._entries[pid] = entry = {"el": el, "mark": mark, "n": n, "yaps": -1}
        return entry

    def _stickers(self) -> None:
        if self._seen == quick_verdict.changes() or runtime.store is None:
            return
        self._seen = quick_verdict.changes()
        verdicts = runtime.store.verdicts()
        for pid, entry in self._entries.items():
            set_kind(entry["mark"], verdicts.get(pid))

    def _flip(self) -> None:
        self._open = not self._open
        self._strip.classes(**{"remove" if self._open else "add": "yt-hidden"})
        self.toggle.classes(**{"add" if self._open else "remove": "is-open"})
        self.toggle.props(f'aria-expanded="{str(self._open).lower()}"')
