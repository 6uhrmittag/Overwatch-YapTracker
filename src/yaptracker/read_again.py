"""Read again, best quality (#333): a match's lines, or one line, read again from their saved
pictures (#120) with the best engine, e.g. a match read light (#331) or older garbled lines.

A new reading replaces a line only when it's better: more confident, or more letters once
umlauts and punctuation are folded away. Lines fixed by hand (#227) are never touched. It runs
on a thread of its own, only while no match runs and Overwatch isn't the window in front (the
app says when); not at a lowered priority (#614): a thread put to sleep at the lowest priority
while it holds Python's lock stalls capture and the window with it. A line YapTracker never saw
has no picture, so it can't be found this way (the tidy-up of #336 keeps whole frames for that).
"""

import logging
import re
import threading
import unicodedata
from collections.abc import Callable
from dataclasses import dataclass, field, replace

import numpy as np

from yaptracker import glyphs, icons, images
from yaptracker.dedup import YAP_KINDS
from yaptracker.identity import Identity
from yaptracker.ocr.engine import OcrLine
from yaptracker.parser import ChatLine, parse

log = logging.getLogger(__name__)
_MARKED = re.compile(r"(?:\s*" + glyphs.GLYPH + r")+\s*$")  # "◇" at the end of a line (#402)
WAIT_S = 2.0  # waiting (see WAITS), or nothing to do: look again this often
# Why a queued job isn't read right now, in the app's words; {what}: "them" or "it" (#614).
WAITS = {
    "match": "A match is running: I read {what} again once it's over.",
    "front": "Overwatch is in front: I read {what} again when you look at another window.",
    "busy": "The game needs the PC right now: I read {what} again in a moment.",
}


def letters(*parts: str | None) -> int:
    """Letters and digits, umlauts and accents folded to their base letter."""
    plain = unicodedata.normalize("NFKD", " ".join(p for p in parts if p))
    return sum(ch.isalnum() for ch in plain if not unicodedata.combining(ch))


def better(message, line: ChatLine) -> bool:
    if (line.speaker, line.text, line.hero) == (message.speaker_raw, message.text, message.hero):
        return False
    return line.confidence > (message.ocr_confidence or 0.0) or letters(
        line.speaker, glyphs.unnamed(line.text)
    ) > letters(message.speaker_raw, glyphs.unnamed(message.text))  # a name's letters don't count


def check_marks_once(again: "ReadAgain", store, checked: Callable[[], bool],
                     save: Callable[[], object]) -> None:  # fmt: skip
    """At the first start with #402: the "◇" at the end of stored lines, checked once."""
    if checked():
        return
    marked = store.lines_with_a_trailing_mark()
    if marked:
        again.check_marks(marked, on_done=save)
    else:
        save()


def name_icons_once(again: "ReadAgain", store, named: Callable[[], int],
                    save: Callable[[int], object]) -> None:  # fmt: skip
    """Once per icon library (#121): the "◇" of stored lines, named from their pictures."""
    if named() >= icons.LIBRARY:
        return
    marked = store.lines_with_a_mark()
    if marked:
        again.name_icons(marked, on_done=lambda: save(icons.LIBRARY))
    else:
        save(icons.LIBRARY)


@dataclass
class Job:
    """One "read again": a match's lines or one line, and how far it got."""

    match_id: int | None
    ids: list[int]
    done: int = 0
    better: list[int] = field(default_factory=list)
    marks: bool = False  # only check the "◇" at the end (#402)
    names: bool = False  # only name the "◇" icons.py knows (#121): no reading
    on_done: Callable[[], object] | None = None

    @property
    def finished(self) -> bool:
        return self.done >= len(self.ids)


class ReadAgain:
    def __init__(
        self,
        store,
        pictures,
        read: Callable[[np.ndarray], list[OcrLine]],
        idle: Callable[[], bool],
        identity: Callable[[], Identity] = Identity,
        link: Callable[[str | None, float, float], int | None] = lambda name, ts, conf: None,
        waits: Callable[[], str | None] | None = None,
    ) -> None:
        # Why it waits, a key of WAITS, or None: go on. Without it, `idle` alone decides.
        self._waits = waits or (lambda: None if idle() else "match")
        self._store, self._pictures, self._read, self._idle = store, pictures, read, idle
        self._identity, self._link = identity, link
        self._lock = threading.Lock()
        self._jobs: list[Job] = []
        self._wake = threading.Event()
        self._stopping = False
        self._thread: threading.Thread | None = None

    def match(self, match_id: int) -> Job:
        """Every line of the match that has a picture and wasn't fixed by hand."""
        ids = [m.id for m in self._store.messages(match_id) if self._readable(m)]
        return self._add(Job(match_id, ids))

    def readable(self, match_id: int) -> int:
        """How many lines of the match have a picture and weren't fixed by hand (#357)."""
        return sum(1 for m in self._store.messages(match_id) if self._readable(m))

    def line(self, message_id: int) -> Job:
        message = self._store.message(message_id)
        ok = message is not None and self._readable(message)
        return self._add(Job(message.match_id if message else None, [message_id] if ok else []))

    def check_marks(self, ids: list[int], on_done: Callable[[], object]) -> Job:
        """Once (#402): lines stored with a "◇" at the end, checked against their picture with
        the stricter look; where nothing is there, the mark goes. Pictures stay as they are."""
        return self._add(Job(None, ids, marks=True, on_done=on_done))

    def name_icons(self, ids: list[int], on_done: Callable[[], object]) -> Job:
        """Lines stored with a "◇": named where their picture shows an icon icons.py knows."""
        return self._add(Job(None, ids, names=True, on_done=on_done))

    def job(self, match_id: int | None) -> Job | None:
        """The newest job of that match, finished or not (for its progress line)."""
        with self._lock:
            return next((j for j in reversed(self._jobs) if j.match_id == match_id), None)

    def run_once(self) -> bool:
        """Reads one line of the oldest unfinished job, unless it has to wait (WAITS). Naming
        icons reads nothing (milliseconds a line): it only waits for a match. (Tests call it.)"""
        with self._lock:
            job = next((j for j in self._jobs if not j.finished), None)
        why = self._waits() if job is not None else None
        if job is None or (why is not None and not (job.names and why != "match")):
            return False
        message_id = job.ids[job.done] if job.ids else None
        try:
            step = self._marks if job.marks else self._names if job.names else self._again
            improved = message_id is not None and step(message_id)
        except Exception:
            log.exception("reading line %d again failed", message_id)
            improved = False
        with self._lock:
            job.done += 1
            if improved:
                job.better.append(message_id)
        if job.finished and job.marks:
            log.info("checked the \u25c7 of %d line(s) once: %d had no icon after the text, "
                     "mark removed (#402)", len(job.ids), len(job.better))  # fmt: skip
        elif job.finished and job.names:
            log.info("named the icons of %d of %d stored line(s) with a \u25c7 (#121)",
                     len(job.better), len(job.ids))  # fmt: skip
        elif job.finished:
            log.info("read %d line(s) again (match %s): %d better", len(job.ids), job.match_id,
                     len(job.better))  # fmt: skip
        if job.finished and job.on_done is not None:
            job.on_done()
        return True

    def waiting(self, what: str = "them") -> str | None:
        """In words, why queued lines aren't read right now; None: they are."""
        why = self._waits()
        return None if why is None else WAITS[why].format(what=what)

    def start(self) -> None:
        self._thread = threading.Thread(target=self._run, name="read again", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stopping = True
        self._wake.set()
        if self._thread is not None:
            self._thread.join(timeout=10)

    def _run(self) -> None:
        while not self._stopping:
            if not self.run_once():
                self._wake.wait(WAIT_S)
                self._wake.clear()

    def _add(self, job: Job) -> Job:
        with self._lock:
            self._jobs = [j for j in self._jobs if not j.finished] + [job]
        self._wake.set()
        return job

    def _readable(self, message) -> bool:
        return (message.edited_at is None and message.ai_corrected_at is None  # the AI's (#637)
                and self._pictures.path(message.id, message.ts).exists())  # fmt: skip

    def _marks(self, message_id: int) -> bool:
        """The "◇" at the end of one line: still an icon there, read with today's rules?"""
        message = self._store.message(message_id)
        if message is None or message.edited_at is not None or not _MARKED.search(message.text):
            return False
        if message.ai_corrected_at is not None:  # the AI saw an icon there (#637): its call
            return False
        if message.channel != "system":  # system lines never end with an icon
            image = images.read(self._pictures.path(message.id, message.ts))
            if image is None:
                return False
            lines = [line for line in parse(glyphs.mark(image, self._read(image)))
                     if line.kind in YAP_KINDS]  # fmt: skip
            if len(lines) != 1 or _MARKED.search(lines[0].text):
                return False  # can't tell which line it is, or the icon is still there
        text = _MARKED.sub("", message.text)
        self._store.drop_trailing_mark(message.id, text, glyphs.has_glyphs(text))
        return True

    def _names(self, message_id: int) -> bool:
        """One stored line's "◇", named from its picture; the text is otherwise untouched."""
        message = self._store.message(message_id)
        if message is None or message.edited_at is not None or glyphs.GLYPH not in message.text:
            return False
        text = icons.by_text(message.text) or icons.name(  # by its words: no picture needed
            message.text, images.read(self._pictures.path(message.id, message.ts))
        )
        if text == message.text:
            return False
        self._store.drop_trailing_mark(message.id, text, True)
        return True

    def _again(self, message_id: int) -> bool:
        message = self._store.message(message_id)
        if message is None or message.edited_at is not None:  # fixed by hand in the meantime
            return False
        if message.ai_corrected_at is not None:  # the AI read its picture closer (#637)
            return False
        image = images.read(self._pictures.path(message.id, message.ts))
        if image is None:
            return False
        lines = parse(glyphs.mark(image, self._read(image)))
        lines = [line for line in self._identity().apply(lines) if line.kind in YAP_KINDS]
        if len(lines) == 1:  # its icons named as the stored line's are (#121)
            text = icons.name(lines[0].text, image)
            text = message.text if glyphs.unnamed(message.text) == text else text
            lines = [replace(lines[0], text=text)]
        if len(lines) != 1 or not better(message, lines[0]):
            return False  # nothing, or more than one line: can't tell which is this one
        line = lines[0]
        system = message.channel == "system"
        player = message.player_id
        if not system and line.speaker != message.speaker_raw:
            player = self._link(line.speaker, message.ts, line.confidence)
        self._store.update_message(
            message.id, channel=message.channel, text=line.text, speaker_raw=line.speaker,
            hero=line.hero, ocr_confidence=line.confidence,
            flagged="overwatch" if line.flagged else message.flagged, role=line.role,
            has_glyphs=glyphs.has_glyphs(line.text), player_id=None if system else player,
        )  # fmt: skip
        return True
