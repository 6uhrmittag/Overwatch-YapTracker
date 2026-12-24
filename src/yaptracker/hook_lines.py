"""The chat lines of a hook (#830): which ones, and under which name.

A yap clip's hook shows the clip's own first lines, named as the clip names them. YAPPED's
shows one (#876): the kept encore's play-of-the-year line; without a kept encore none
(#884). All of them redrawn as bubbles (#844), like a clip's lines: text we have, never the
raw line pictures.

YAPPED's video goes to a public place with no switch for other players: no chat line is in
its hook at all.

`sources()`, `_covered()` and `receipt()` are not the hook's: they make a line's real picture
with every name covered (`line_cover.py`), for a yap clip's optional receipt (#845).
"""

import logging
import sqlite3
import threading
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from pathlib import Path

from PIL import Image

from yaptracker import (
    config,
    identity,
    images,
    line_cover,
    paths,
    runtime,
    video_art,
    yapped,
    yapped_cards,
)
from yaptracker.hook import MOST, HookLine
from yaptracker.snaps import SnapLine, snap_lines
from yaptracker.yapped import Yapped
from yaptracker.yapped_ai import Encore
from yaptracker.yapped_clip import MOODS

log = logging.getLogger(__name__)
PLAY = "Play of the year"  # who "says" the encore's line
NUMBER = "chat lines logged in {year}"  # under the hook's number: everybody's, not mine
_reading = threading.Lock()  # one picture at a time: a preview and the video share a cache


@dataclass(frozen=True)
class Sources:
    """What covering a line picture needs."""

    db: Path
    read: line_cover.Read
    path: Callable[[int, float], Path]  # a line's picture
    names: frozenset[str]  # every name anybody has here, casefolded
    own: frozenset[str]  # mine and my crew's


def database() -> Path:
    """The open database's own file (in tests and --dev it isn't the usual one)."""
    if runtime.store is not None:
        rows = runtime.store._read("PRAGMA database_list")
        return Path(next(row[2] for row in rows if row[1] == "main"))
    return paths.db_file()


def sources(db: Path | None = None) -> Sources | None:
    """None: no line pictures now (a match runs, pictures are off, this OCR has no box for
    each letter). Blocks: loads the OCR engine and reads every name once."""
    if runtime.pictures is None or (runtime.matches is not None and runtime.matches.running):
        return None
    read = line_cover.reader(config.ocr_engine())
    if read is None:
        return None
    db = db or database()
    conn = yapped.open_read_only(db)
    try:
        names = frozenset(yapped.names(conn))
    finally:
        conn.close()
    return Sources(db, read, runtime.pictures.path, names, own_names())


def own_names() -> frozenset[str]:
    """My names and my crew's as Settings has them now, casefolded."""
    who = config.identity()
    own = {name.casefold() for name in (*who.me, *who.crew)}
    return frozenset(own | {identity.clean(name).casefold() for name in (*who.me, *who.crew)})


def _covered(src: Sources, cache: dict, line: tuple, label: str | None,
             keep_own: bool, hero: str | None = None) -> Image.Image | None:  # fmt: skip
    """The line's picture with the names gone, or None. line: id, ts, speaker, text. `hero`:
    the label is this hero, whose own picture the user may have put in the video-art folder."""
    message_id, ts, speaker, text = line
    art = video_art.hero(hero) if hero and label == hero else None
    try:  # a picture swapped under the same name is another picture
        key = (message_id, label, keep_own, art, art.stat().st_mtime_ns if art else 0)
    except OSError:
        art, key = None, (message_id, label, keep_own, None, 0)
    with _reading:  # whoever comes second waits for the answer, never for a placeholder
        if key not in cache:
            made = None
            try:
                picture = images.read(src.path(message_id, ts))
                if picture is not None:
                    hidden = set(src.names) - (src.own if keep_own else set())
                    if label is not None:
                        hidden.add(speaker.casefold())
                    else:  # kept by its role, as the clip's own card keeps it: Settings may
                        hidden.discard(speaker.casefold())  # spell the name another way
                    badge = video_art.picture(art, 64) if art else None
                    made = line_cover.cover(picture, speaker, text, hidden, label, src.read,
                                            badge=badge)  # fmt: skip
            except Exception:  # a broken file, an OCR hiccup: the redrawn line stands in
                log.exception("hook: line picture %s not used", message_id)
            cache[key] = made
        return cache[key]  # type: ignore[no-any-return]


def receipt(
    messages: list,
    hide: bool,
    crew: bool,
    started_at: float | None,
    src: Sources | None,
    cache: dict,
) -> Image.Image | None:
    """The real picture of a yap clip's punchline (its last message), names covered, or None:
    no sources, not a typed line, or not safe to show for sure. `hide`, `crew`: the dialog's
    switches. Other players are always hidden in a picture, also with Hide names off; my own
    name and my crew's follow the switches. Blocks (two readings)."""
    if src is None or not messages:
        return None
    keep = crew if hide else True  # may my own name and my crew's show?
    try:
        last = messages[-1]  # the clip's punchline, also when it has more lines than it shows
        if last.channel == "system" or getattr(last, "hero", None) or not last.speaker_raw:
            return None  # only "[Name]: text" can be covered; never another line's picture
        kept = keep and last.role in ("me", "crew")
        # what the clip's bubble calls this speaker with the others hidden
        label = None if kept else snap_lines(messages, True, keep, started_at)[-1].who
        # and mine as Settings spell them: the database may never have stored them that way
        src = replace(src, names=src.names | src.own)
        line = (last.id, last.ts, last.speaker_raw, last.text)
        return _covered(src, cache, line, label, keep)
    except Exception:  # a proof is a nicety: without it the clip is as it was
        log.exception("yap clip: no receipt")
        return None


def for_clip(
    messages: list,
    hide: bool,
    crew: bool,
    started_at: float | None,
    art: Sequence[Image.Image | None] | None = None,
    known: Sequence = (),
) -> list[HookLine]:
    """A yap clip's hook: the clip's first lines, exactly as its own bubbles show them.
    `hide`, `crew`: the dialog's switches, as the clip got them. `art`: the user's hero
    picture for each message, `known`: whose names to hide too, both as the clip got them."""
    picks = [i for i, m in enumerate(messages) if m.channel != "system"][:MOST]
    if not picks:
        return []
    # all of them: the clip's numbering
    shown = snap_lines(messages, hide, crew, started_at, known)
    return [HookLine(shown[i], art[i] if art and i < len(art) else None) for i in picks]


def _year_lines(conn: sqlite3.Connection, y: Yapped) -> int:
    """Every typed chat line of the year, whoever wrote it: the hook's big number."""
    return int(yapped._Year(conn, y.year)(
        "SELECT count(*) FROM live_messages l WHERE {lines} AND {typed}"
    )[0][0])  # fmt: skip


def for_year(y: Yapped, encore: Encore,
             db: Path | None = None) -> tuple[int, list[HookLine]]:  # fmt: skip
    """YAPPED's hook (#876): the year's number of chat lines, whoever wrote them, and its one
    big bubble: the kept encore's play-of-the-year line (the AI's, checked for names when it
    was kept). Without a kept one there is no bubble (#884). No database: no number (0), as
    my own count is not the one its words say."""
    said = []
    if encore.by_ai and encore.tagline.strip():
        colour = MOODS.get(yapped_cards.of(y).mood, MOODS["orange"])[0]  # as its slide
        said = [HookLine(SnapLine("chat", PLAY, encore.tagline.strip()), badge=f"{y.year % 100:02}",
                         colour=colour)]  # fmt: skip
    db = db or database()
    if not db.exists():
        return 0, said
    conn = yapped.open_read_only(db)
    try:
        return _year_lines(conn, y), said
    finally:
        conn.close()
