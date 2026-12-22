"""The chat lines of a hook (#830): which ones, and under which name.

A yap clip's hook shows the clip's own first lines, named as the clip names them; YAPPED's
shows lines of the year that somebody laughed at. All of them redrawn as bubbles (#844), like
a clip's lines: text we have, never the raw line pictures.

YAPPED's video goes to a public place with no switch for other players: their lines are
"Player 1", "Player 2" (or the hero they played, when one of their wheel lines says it),
never a name, and a line with a known name in its text is left out. My own name and my
crew's follow the dialog's switch.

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
)
from yaptracker.hook import MOST, HookLine
from yaptracker.snaps import _CHANNELS, SnapLine, snap_lines
from yaptracker.yapped import Yapped

log = logging.getLogger(__name__)
LAUGHS = ("lol", "lmao", "haha", "hehe", "xd", "rofl", "kek", "\U0001f480", "\U0001f602")
LAUGH_S = 8  # a laugh this soon after a line was about that line
FOUND = 40  # lines of a year looked at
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
    # and by name: a line of theirs may be stored without its player, or under another row
    named = {person.name for person in (*y.podium, *y.nopes)}
    marks = ",".join("?" * len(banned))
    named.update(name for (name,) in conn.execute(
        "SELECT display_name FROM players WHERE verdict = 'avoid' "
        f"OR id IN ({marks}) UNION SELECT alias FROM player_aliases WHERE player_id IN "
        f"(SELECT id FROM players WHERE verdict = 'avoid' OR id IN ({marks}))",
        (*banned, *banned),
    ) if name)  # fmt: skip
    names = {form.casefold() for name in named for form in (name, identity.clean(name))}
    seen: set[str] = set()
    kept = []
    for row in rows:
        speaker = {row[2].casefold(), identity.clean(row[2]).casefold()}
        if row[7] in banned or speaker & names or row[3].casefold() in seen:
            continue
        seen.add(row[3].casefold())
        kept.append(row)
        if len(kept) == FOUND:
            break
    return kept


def for_year(y: Yapped, crew_shown: bool, db: Path | None = None) -> list[HookLine]:
    """YAPPED's hook: up to three lines of the year. `crew_shown`: Hide names is off, so my
    own name and my crew's may show. Nothing found: no lines, the text alone is the hook.

    Somebody else is "Player 1", "Player 2" in the order shown, or the hero they played
    (then the user's own picture of that hero is the avatar, else the player's number). No
    line with a known name in its text, whoever wrote it."""
    db = db or database()
    if not db.exists():  # no database yet: the text alone is the hook
        return []
    conn = yapped.open_read_only(db)
    try:
        found = _candidates(conn, y)
        own = own_names()
        # every name anybody has here, and mine and my crew's as Settings spell them: OCR
        # may never have stored those that way (as in `yapped_ai.lines`)
        keys = {yapped.name_key(name) for name in (*yapped.names(conn), *own)} - {""}
        numbers: dict[str, str] = {}  # speaker -> "2": taken only when a line shows it
        lines: list[HookLine] = []
        for _id, ts, speaker, text, role, channel, match_id, _player in found:
            if not yapped_ai.names_nobody(text, keys):
                continue
            channel = channel if channel in _CHANNELS else "chat"
            # My own name or my crew's, and it may show. The stored role alone isn't
            # enough: it is a fuzzy match, and may be from an old crew (as in yapped_ai).
            mine = {speaker.casefold(), identity.clean(speaker).casefold()} & own
            if crew_shown and role in ("me", "crew") and mine:
                lines.append(HookLine(SnapLine(channel, speaker, text)))
            elif role == "me":
                lines.append(HookLine(SnapLine(channel, "Me", text)))
            else:
                hero = _hero(conn, match_id, speaker, ts)
                face = _art(hero)
                if hero and face is not None:  # no number in sight: none is used up
                    lines.append(HookLine(SnapLine(channel, hero, text), face))
                else:
                    number = numbers.setdefault(speaker.casefold(), str(len(numbers) + 1))
                    who = hero or f"Player {number}"
                    lines.append(HookLine(SnapLine(channel, who, text), badge=number))
            if len(lines) == MOST:
                break
        return lines
    finally:
        conn.close()
