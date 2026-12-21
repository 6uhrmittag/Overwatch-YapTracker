"""The chat lines of a hook (#830): which ones, and as what.

A yap clip's hook shows the clip's own first lines; YAPPED's shows lines of the year that
somebody laughed at. Each as its real picture with the names covered (`line_cover.py`) where
that is sure, else redrawn like a clip's card.

In a line picture every name that isn't mine or my crew's is gone, whatever Hide names says:
the speaker becomes the hero they played in that match (when one of their wheel lines says
it) or "Player 1", as on the clip's cards. My own name and my crew's follow the dialog's
switch. Pictures need a reading of their own (OCR in this process), so never while a match
runs: then the lines are redrawn.
"""

import logging
import sqlite3
import threading
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from PIL import Image

from yaptracker import (
    config,
    game_lists,
    hook,
    identity,
    images,
    line_cover,
    paths,
    runtime,
    video_art,
    yapped,
    yapped_ai,
)
from yaptracker.clip import _card
from yaptracker.snaps import SnapLine, Style, snap_lines
from yaptracker.yapped import Yapped

log = logging.getLogger(__name__)
LAUGHS = ("lol", "lmao", "haha", "hehe", "xd", "rofl", "kek", "\U0001f480", "\U0001f602")
LAUGH_S = 8  # a laugh this soon after a line was about that line
FOUND = 40  # lines of a year looked at
TRIED = 10  # line pictures read for one hook at most (a quarter of a second each)
REDRAWN = 2  # redrawn cards are tall: two of them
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


def for_clip(  # noqa: PLR0913
    messages: list,
    hide: bool,
    crew: bool,
    style: Style,
    started_at: float | None,
    src: Sources | None,
    cache: dict,
) -> list[Image.Image]:
    """A yap clip's hook: its first lines. `hide`, `crew`: the dialog's switches."""
    picks = [i for i, m in enumerate(messages) if m.channel != "system"][: hook.MOST]
    if not picks:
        return []
    keep = crew if hide else True  # may my own name and my crew's show?
    pictures = []
    if src is not None:
        safe = snap_lines(messages, True, keep, started_at)  # the others are always hidden
        conn = yapped.open_read_only(src.db)
        try:
            for i in picks:
                m = messages[i]
                if m.hero or not m.speaker_raw:
                    continue
                kept = keep and m.role in ("me", "crew")
                hero = None if kept else _hero(conn, m.match_id, m.speaker_raw, m.ts)
                label = None if kept else (hero or safe[i].who)
                line = (m.id, m.ts, m.speaker_raw, m.text)
                picture = _covered(src, cache, line, label, keep, hero)
                if picture is not None:
                    pictures.append(picture)
        finally:
            conn.close()
    if pictures:
        return hook.cards(pictures)
    shown = snap_lines(messages, hide, crew, started_at)  # as the clip's own cards show them
    return [_card(shown[i], style, art=_art(messages[i].hero)) for i in picks[:REDRAWN]]


def _art(hero: str | None) -> Image.Image | None:
    """The hero's own picture from the user's folder, as the clip's cards show it (#833)."""
    path = video_art.hero(hero)
    return video_art.picture(path, 112) if path else None


def _candidates(conn: sqlite3.Connection, y: Yapped) -> list[tuple]:
    """Typed lines of the year that somebody else laughed at right after, loved matches
    first, the newest first. Never a line of somebody on the podium or with a Nope."""
    laughed = " OR ".join("lower(r.text) LIKE ?" for _ in LAUGHS)
    rows = yapped._Year(conn, y.year)(
        "SELECT l.id, l.ts, l.speaker_raw, l.text, l.role, l.channel, l.match_id, l.player_id "
        "FROM live_messages l JOIN matches m ON m.id = l.match_id "
        "WHERE {lines} AND {typed} AND l.speaker_raw IS NOT NULL AND l.speaker_raw != '?' "
        "AND length(l.text) BETWEEN 6 AND 60 AND l.edited_at IS NULL "
        "AND (l.player_id IS NULL OR l.player_id NOT IN "
        "(SELECT id FROM players WHERE verdict = 'avoid')) "
        "AND EXISTS (SELECT 1 FROM live_messages r WHERE r.match_id = l.match_id "
        f"AND r.ts > l.ts AND r.ts <= l.ts + {LAUGH_S} AND r.speaker_raw IS NOT l.speaker_raw "
        f"AND r.hero IS NULL AND r.channel != 'system' AND ({laughed})) "
        "ORDER BY m.loved_at IS NULL, l.ts DESC",
        *(f"%{laugh}%" for laugh in LAUGHS),
    )
    banned = {person.player_id for person in (*y.podium, *y.nopes)}
    seen: set[str] = set()
    kept = []
    for row in rows:
        if row[7] in banned or row[3].casefold() in seen:
            continue
        seen.add(row[3].casefold())
        kept.append(row)
        if len(kept) == FOUND:
            break
    return kept


def for_year(y: Yapped, crew_shown: bool, src: Sources | None, cache: dict,
             db: Path | None = None) -> list[Image.Image]:  # fmt: skip
    """YAPPED's hook: up to three lines of the year. `crew_shown`: Hide names is off, so my
    own name and my crew's may show. Nothing found: no lines, the text alone is the hook."""
    db = db or (src.db if src else database())
    if not db.exists():  # no database yet: the text alone is the hook
        return []
    conn = yapped.open_read_only(db)
    try:
        found = _candidates(conn, y)
        own = src.own if src else own_names()
        numbered: dict[str, str] = {}

        def kept(speaker: str, role: str | None) -> bool:
            """My own name or my crew's, and it may show. The stored role alone isn't
            enough: it is a fuzzy match, and may be from an old crew (as in yapped_ai)."""
            mine = {speaker.casefold(), identity.clean(speaker).casefold()} & own
            return crew_shown and role in ("me", "crew") and bool(mine)

        def label(speaker: str, role: str | None) -> str:
            """ "Me", or the next free "Player N": taken only once the line is used."""
            if role == "me":
                return "Me"
            return numbered.get(speaker.casefold(), f"Player {len(numbered) + 1}")

        def used(speaker: str, said: str) -> None:
            if said.startswith("Player "):
                numbered.setdefault(speaker.casefold(), said)

        pictures: list[Image.Image] = []
        if src is not None:
            for message_id, ts, speaker, text, role, _channel, match_id, _player in found[:TRIED]:
                said = None if kept(speaker, role) else label(speaker, role)
                hero = None
                if said is not None and said != "Me":
                    hero = _hero(conn, match_id, speaker, ts)
                    said = hero or said
                picture = _covered(src, cache, (message_id, ts, speaker, text), said, crew_shown,
                                   hero)  # fmt: skip
                if picture is not None:
                    pictures.append(picture)
                    used(speaker, said or "")
                if len(pictures) == hook.MOST:
                    break
        if pictures:
            return hook.cards(pictures)
        # Redrawn: only lines without any known name in them, under a label
        keys = {yapped.name_key(name) for name in yapped.names(conn)} - {""}
        numbered.clear()
        cards = []
        for _id, _ts, speaker, text, role, channel, _match, _player in found:
            if not yapped_ai.names_nobody(text, keys):
                continue
            who = speaker if kept(speaker, role) else label(speaker, role)
            used(speaker, who)
            cards.append(_card(SnapLine(channel, who, text, ""), Style()))
            if len(cards) == REDRAWN:
                break
        return cards
    finally:
        conn.close()
