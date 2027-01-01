"""Picking chat lines for a yap snap (#64, #155): in a match transcript and in search results.

Click a line to add it or take it out again; shift-click takes every line shown between it
and the one clicked before, up to the 20 a snap can hold. For a video (#790) up to 80, or with one
click all the chat the transcript shows (#857): what doesn't fit one video becomes parts.
"""

from collections.abc import Callable, Sequence

from nicegui import ui

from yaptracker import config, runtime
from yaptracker.snaps import MAX_LINES
from yaptracker.ui.components import button, set_button_label

VIDEO_LINES = 4 * MAX_LINES  # a video's pick: enough for a whole loud match, in parts
ALL_GONE = "These lines were deleted meanwhile, so there is nothing to show."


def visible_lines(messages: list) -> list:
    """The rows Live and a transcript show: comms-wheel callouts only with the Callouts switch
    on (#289)."""
    callouts = config.show_callouts()
    return [m for m in messages if callouts or not m.hero]


def as_stored(messages: Sequence) -> list:
    """Each line as the store has it right now, in the order given; None for one deleted since
    (#1139). A picker, a selection and an open dialog hold lines as they were when the page
    was drawn, and a hand fix, the AI's correction, "Read again" or a name fix changes them
    after that. A line without an id, or with no store at all, stays as it is."""
    store = runtime.store
    if store is None:
        return list(messages)
    now = store.live(m.id for m in messages if isinstance(getattr(m, "id", None), int))
    return [now.get(m.id) if isinstance(getattr(m, "id", None), int) else m for m in messages]


def still_there(messages: Sequence) -> list | None:
    """The lines of a snap or a video, read again (`as_stored`) without the deleted ones.
    None, and said in words, when none is left: then nothing is opened."""
    left = [m for m in as_stored(messages) if m is not None]
    if messages and not left:
        ui.notify(ALL_GONE)
        return None
    return left


class LinePicker:
    def __init__(
        self, on_make: Callable[[list], None], visible: Callable[[list], list] | None = None
    ) -> None:
        """`visible`: of the messages listed, those not hidden right now (#863)."""
        self._on_make, self._visible = on_make, visible
        self._on_video: Callable[[list], None] | None = None
        self._shown: Callable[[list], list] | None = None  # what "All lines" takes of the rows
        self._video = False  # picking for a video (#789), not a snap
        self._video_start: ui.element | None = None
        self._video_ok = True
        self.on = False
        self.picked: dict[int, object] = {}  # message id -> message
        self._rows: dict[int, tuple[object, ui.element]] = {}  # in display order
        self._last: int | None = None

    def start_button(self) -> ui.element:
        """The "Make a yap snap" button, for the header."""
        self._start = button("Make a yap snap", lambda: self.pick(True), "quiet").mark("snap-start")
        return self._start

    def video_button(
        self, on_video: Callable[[list], None], shown: Callable[[list], list]
    ) -> ui.element:
        """ "Make a video" (#789): the same picking, and the lines go to the clip dialog.
        `shown`: of the messages listed, those "All lines" takes (#857)."""
        self._on_video, self._shown = on_video, shown
        self._video_start = button("Make a video", lambda: self.pick(True, video=True), "quiet")
        return self._video_start.mark("video-start")

    def allow_video(self, ok: bool) -> None:
        """Show "Make a video" or not (Sessions: on loved matches)."""
        self._video_ok = ok
        self._show_video()

    def _show_video(self) -> None:
        if self._video_start is not None:
            hidden = self.on or not self._video_ok
            self._video_start.classes(**{"add" if hidden else "remove": "yt-hidden"})

    def bar(self) -> ui.element:
        """The "N of 20 picked" bar with Cancel and Make the snap, hidden until picking."""
        with ui.element("div").classes("yt-snap-bar yt-hidden").mark("snap-bar") as self._bar:
            self._text = ui.label().classes("yt-grow")
            self._all = button("All lines", lambda: self.take_all(), "quiet").mark("snap-all")
            self._all.props(
                'title="Pick all the chat you see. More than fits one video becomes parts."'
            )
            button("Cancel", lambda: self.pick(False), "quiet").mark("snap-cancel")
            self._make = button("Make the snap", lambda: self.make(), "primary").mark("snap-make")
        return self._bar

    def clear_rows(self) -> None:
        """The list is drawn again (a new search): picked lines stay picked."""
        self._rows = {}

    def add(self, message, element: ui.element) -> None:
        self._rows[message.id] = (message, element)
        if message.id in self.picked:
            element.classes(add="yt-line--picked")

    def pick(self, on: bool, video: bool = False) -> None:
        self.on, self._last, self._video = on, None, video
        set_button_label(self._make, "Make the video" if video else "Make the snap")
        for _, element in self._rows.values():
            element.classes(remove="yt-line--picked")
        self.picked.clear()
        self._bar.classes(**{"remove" if on else "add": "yt-hidden"})
        self._all.classes(**{"remove" if video else "add": "yt-hidden"})
        self._start.classes(**{"add" if on else "remove": "yt-hidden"})
        self._show_video()
        self._show_count()

    def clicked(self, message, shift: bool = False) -> bool:
        """A click on a line; False if not picking (the caller shows the line's picture)."""
        if not self.on:
            return False
        ids = list(self._rows)
        if shift and self._last in self._rows and message.id in self._rows:
            a, b = sorted((ids.index(self._last), ids.index(message.id)))
            for mid in self._seen(ids[a : b + 1]):
                if len(self.picked) < self.limit:
                    self._take(mid)
        elif message.id in self.picked:
            del self.picked[message.id]
            self._rows[message.id][1].classes(remove="yt-line--picked")
        elif len(self.picked) < self.limit:
            self._take(message.id)
        self._last = message.id
        self._show_count()
        return True

    @property
    def limit(self) -> int:
        return VIDEO_LINES if self._video else MAX_LINES

    def take_all(self) -> None:
        """Every line shown, from the top, as many as a video takes. A hidden row (#857) is
        still listed here, so `shown` is asked now: the Callouts switch redraws nothing."""
        messages = [message for message, _ in self._rows.values()]
        if self._shown is not None:
            messages = self._shown(messages)
        for mid in [message.id for message in messages]:
            if len(self.picked) < self.limit:
                self._take(mid)
        self._show_count()

    def drop_hidden(self) -> None:
        """Rows were hidden (the Callouts switch): their picks go too (#863)."""
        for mid in set(self.picked) - set(self._seen(list(self.picked))):
            del self.picked[mid]
            if mid in self._rows:
                self._rows[mid][1].classes(remove="yt-line--picked")
        if self._last in self._rows and not self._seen([self._last]):
            self._last = None  # no stretch from a row that is out of sight
        self._show_count()

    def _seen(self, ids: list[int]) -> list[int]:
        """Of these listed or picked lines, the ones not hidden."""
        if self._visible is None:
            return ids
        messages = [self._rows[i][0] if i in self._rows else self.picked[i] for i in ids]
        return [message.id for message in self._visible(messages)]

    def make(self) -> None:
        chosen = sorted(self.picked.values(), key=lambda m: (m.ts, m.id))
        (self._on_video if self._video and self._on_video else self._on_make)(chosen)

    def _take(self, message_id: int) -> None:
        message, element = self._rows[message_id]
        self.picked[message_id] = message
        element.classes(add="yt-line--picked")

    def _show_count(self) -> None:
        n = len(self.picked)
        where = "in the video" if self._video else "on the snap"
        parts = f" Over {MAX_LINES} lines become parts." if self._video else ""
        self._text.set_text(
            f"{n} of {self.limit} picked. Click the lines you want {where}. "
            f"Shift-click picks a whole stretch.{parts}"
        )
        self._make.props(**{"add" if n == 0 else "remove": "disabled"})
