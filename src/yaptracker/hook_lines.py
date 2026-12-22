"""The chat lines of a hook (#830): which ones, and under which name.

A yap clip's hook shows the clip's own first lines, named as the clip names them. YAPPED's
shows one (#876): the kept encore's play-of-the-year line, or my own most loved line of the
year. Lines "somebody laughed at within 8 s" were filler too often. All of them redrawn as
bubbles (#844), like a clip's lines: text we have, never the raw line pictures.

YAPPED's video goes to a public place with no switch for other players: none of their lines
is in its hook, and a line with a known name in its text is left out. My own name follows
the dialog's switch.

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
    game_lists,
    identity,
    images,
    line_cover,
    paths,
    runtime,
    video_art,
    yapped,
    yapped_ai,
    yapped_cards,
)
from yaptracker.hook import MOST, HookLine
from yaptracker.snaps import _CHANNELS, SnapLine, snap_lines
from yaptracker.yapped import Yapped
from yaptracker.yapped_ai import Encore
from yaptracker.yapped_clip import MOODS

log = logging.getLogger(__name__)
LAUGHS = ("lol", "lmao", "haha", "hehe", "xd", "rofl", "kek", "\U0001f480", "\U0001f602")
LAUGH_S = 8  # a laugh this soon after a line was about that line
# An own line in the hook: not "gg", and no longer than a big bubble holds under a logo.
OWN_SHORT, OWN_LONG, OWN_WORDS = 12, 44, 3
LAUGHERS = 2  # so many laughed, or the match has a heart: else a line is nobody's favourite
PLAY = "Play of the year"  # who "says" the encore's line
NUMBER = "chat lines"  # the words under the hook's number
_AVATAR = 360  # a hero picture is loaded this high: enough for the round avatar (#843)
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


def _hero(conn: sqlite3.Connection, match_id: int | None, speaker: str, ts: float) -> str | None:
    """The hero this speaker's wheel line nearest in time names, in the same match."""
    if match_id is None:
        return None
    row = conn.execute(
        "SELECT hero FROM live_messages WHERE match_id = ? AND speaker_raw = ? "
        "AND hero IS NOT NULL ORDER BY abs(ts - ?) LIMIT 1",
        (match_id, speaker, ts),
    ).fetchone()
    return game_lists.hero(row[0]) if row else None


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


def _art(hero: str | None) -> Image.Image | None:
    """The hero's own picture from the user's folder (#833), big enough for an avatar."""
    path = video_art.hero(hero)
    return video_art.picture(path, _AVATAR) if path else None


def _year_lines(conn: sqlite3.Connection, y: Yapped) -> int:
    """Every typed chat line of the year, whoever wrote it: the hook's big number."""
    return int(yapped._Year(conn, y.year)(
        "SELECT count(*) FROM live_messages l WHERE {lines} AND {typed}"
    )[0][0])  # fmt: skip


def _own_lines(conn: sqlite3.Connection, y: Yapped) -> list[tuple]:
    """My own typed lines of the year that may be the hook's, the most loved first: from a
    match with a heart, then by how many others laughed right after, then the newest. A line
    from a match without a heart needs `LAUGHERS` of them: one "lol" within 8 s was a
    coincidence too often (#876). All of them: the caller drops lines with a name in them.
    (speaker, text, channel, match, ts)"""
    laughed = " OR ".join("lower(r.text) LIKE ?" for _ in LAUGHS)
    rows = yapped._Year(conn, y.year)(
        "SELECT l.speaker_raw, l.text, l.channel, l.match_id, l.ts, m.loved_at IS NOT NULL, "
        "(SELECT count(DISTINCT r.speaker_raw) "
        "FROM live_messages r WHERE r.match_id = l.match_id AND r.ts > l.ts "
        f"AND r.ts <= l.ts + {LAUGH_S} AND r.speaker_raw IS NOT l.speaker_raw "
        f"AND r.hero IS NULL AND r.channel != 'system' AND ({laughed})) AS laughers "
        "FROM live_messages l JOIN matches m ON m.id = l.match_id "
        "WHERE {lines} AND {typed} AND l.role = 'me' AND l.speaker_raw IS NOT NULL "
        f"AND length(l.text) BETWEEN {OWN_SHORT} AND {OWN_LONG} "
        "ORDER BY m.loved_at IS NULL, laughers DESC, l.ts DESC",
        *(f"%{laugh}%" for laugh in LAUGHS),
    )
    return [row[:5] for row in rows
            if (row[5] or row[6] >= LAUGHERS) and len(row[1].split()) >= OWN_WORDS]  # fmt: skip


def for_year(y: Yapped, encore: Encore, crew_shown: bool,
             db: Path | None = None) -> tuple[int, list[HookLine]]:  # fmt: skip
    """YAPPED's hook (#876): the year's number of chat lines, and its one big bubble (or
    none). The bubble is the kept encore's play-of-the-year line (the AI's, checked for names
    when it was kept); without a kept one my own most loved line of the year, under my name
    only when `crew_shown` (Hide names is off), else as "Me". Never anybody else's line, and
    no line with a known name in its text. No database: my own count, and no own line."""
    said = None
    if encore.by_ai and encore.tagline.strip():
        colour = MOODS.get(yapped_cards.of(y).mood, MOODS["orange"])[0]  # as its slide
        said = HookLine(SnapLine("chat", PLAY, encore.tagline.strip()), badge=f"{y.year % 100:02}",
                        colour=colour)  # fmt: skip
    db = db or database()
    if not db.exists():
        return y.my_typed, [said] if said else []
    conn = yapped.open_read_only(db)
    try:
        count = _year_lines(conn, y)
        if said is None:
            own = own_names()
            # every name anybody has here, and mine and my crew's as Settings spell them: OCR
            # may never have stored those that way (as in `yapped_ai.lines`)
            keys = {yapped.name_key(name) for name in (*yapped.names(conn), *own)} - {""}
            for speaker, text, channel, match_id, ts in _own_lines(conn, y):
                if not yapped_ai.names_nobody(text, keys):
                    continue
                channel = channel if channel in _CHANNELS else "chat"
                # the stored role is a fuzzy match: my name shows only when it is exactly mine
                mine = {speaker.casefold(), identity.clean(speaker).casefold()} & own
                who = speaker if crew_shown and mine else "Me"
                # my own picture of the hero I played, when I have one; else "ME" or initials
                face = _art(_hero(conn, match_id, speaker, ts))
                said = HookLine(SnapLine(channel, who, text, role="me"), face)
                break
        return count, [said] if said else []
    finally:
        conn.close()
