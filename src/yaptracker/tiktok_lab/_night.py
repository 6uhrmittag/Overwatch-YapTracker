"""One evening, read-only, as a video idea may see it (#1064).

Every line an idea gets came through here, and what may never be in a video stays out for
all of them at once: deleted and flagged lines, lines of a Nope player, lines with anybody's
name in them, lines about the result or about how somebody played (#753), and the game's own
rows. Names never come out: a line is by "me", "my duo" or "somebody". Results don't either.
"""

import contextlib
import logging
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timedelta
from functools import cached_property
from pathlib import Path
from types import SimpleNamespace

from yaptracker import config, days, game_lists, hero_switches, paths, yapped, yapped_ai
from yaptracker.auto_translate import outgoing
from yaptracker.identity import MATCH, Identity, clean
from yaptracker.silly import _files, slug
from yaptracker.silly._ai import OwnLine, lab_ai
from yaptracker.voice import words

log = logging.getLogger(__name__)
ME, DUO, SOMEBODY = "me", "my duo", "somebody"
_PLAYED = ("(m.outcome IS NOT NULL OR EXISTS "
           "(SELECT 1 FROM live_messages l WHERE l.match_id = m.id))")  # fmt: skip


@dataclass(frozen=True)
class Match:
    id: int
    map: str  # "" when the app never saw it
    mode: str
    started_at: float
    minutes: int


@dataclass(frozen=True)
class Line:
    who: str  # "me" | "my duo" | "somebody"
    text: str
    ts: float
    match: int
    speaker: int  # 0 me, 1 my duo, 2.. each somebody of this evening: for a voice, never a name
    channel: str
    wheel: bool = False  # a comms wheel line ("Group up with me!")
    # What stands over the line in the picture (#1110): `who`, or with Names on the name as
    # it stands in chat, or the hero they were on. Ideas ask `who` for what they do and
    # `label` for what they show.
    label: str = ""

    @property
    def own(self) -> bool:
        return self.who != SOMEBODY

    @property
    def over(self) -> str:
        """For `_draw.bubble(..., label=)`: the label when it isn't just `who`."""
        return "" if self.label == self.who else self.label


NAMES = {"hidden": "Hidden", "names": "Player names", "heroes": "Hero names"}
# An Overwatch name has 12 letters at most and the longest hero 13; more is a misread, and a
# subtitle row has no room for it.
LONGEST = 16


def saved_names() -> str:
    """The Names choice of the TikTok tab (#1110): hidden at every start of the app, like
    Hide names of the clips (#789: a video goes to a public place)."""
    from yaptracker.tiktok_lab import _state  # it imports the ideas, which import us

    return _state.names()


def _like_any(raw: str, names: list[str]) -> bool:
    """`raw` reads like one of these names, as speakers are matched (#23)."""
    from yaptracker.players import similarity

    read = clean(words.no_account(raw.strip()))
    return bool(read) and any(similarity(read, name) >= MATCH for name in names)


def _fits(label: str) -> bool:
    """A label a video can carry: letters the fonts draw (no empty boxes over a line), at
    most LONGEST of them, and no word the lab leaves out of every line."""
    return len(label) <= LONGEST and all(ord(c) < 0x180 for c in label) and slug.calm(label)


def _one_word(name: str) -> bool:
    """An Overwatch name is one word. With a space or a bracket in it, the reader glued
    something else to the name (a hero, the start of the line): not for a video."""
    return bool(name) and not any(c.isspace() or c in "()[]:" for c in name)


def _nearest(known: list[tuple[float, str]] | None, ts: float) -> str:
    """The hero they were on when they typed: the last one seen before the line, else the
    first one seen after it."""
    if not known:
        return ""
    before = [hero for when, hero in known if when <= ts]
    return before[-1] if before else known[0][1]


def _span(day: str) -> tuple[float, float]:
    """A day runs from 05:00 to 05:00 (days.py)."""
    start = datetime.fromisoformat(day) + timedelta(hours=days.CUT_H)
    return start.timestamp(), (start + timedelta(days=1)).timestamp()


def today(now: float) -> str:
    return days.day_of(now)


class Night:
    def __init__(self, day: str, db: Path | None = None, identity: Identity | None = None,
                 names: str | None = None) -> None:  # fmt: skip
        self.day = day
        # None: the tab's choice. Anything it doesn't know means no names.
        self.names = saved_names() if names is None else names if names in NAMES else "hidden"
        self._db = db or paths.db_file()
        self._identity = identity or config.identity()
        self.ai = lab_ai  # .ask("tiktok.<idea>:<what>", TASK, facts, night.sendable(lines))

    def read(self, sql: str, params: tuple = ()) -> list[tuple]:
        """A read-only query. Lines for a video come from `lines`, never from here."""
        try:
            with contextlib.closing(yapped.open_read_only(self._db)) as conn:
                return conn.execute(sql, params).fetchall()
        except sqlite3.OperationalError:
            return []  # no database yet

    @cached_property
    def matches(self) -> list[Match]:
        """The evening's matches in play order. No results: a video never shows one."""
        start, end = _span(self.day)
        rows = self.read(
            "SELECT m.id, m.map, m.mode, m.started_at, m.ended_at FROM matches m WHERE "
            f"m.started_at >= ? AND m.started_at < ? AND {_PLAYED} ORDER BY m.started_at, m.id",
            (start, end))  # fmt: skip
        return [Match(i, place or "", mode or "", begun,
                      max(0, round(((over or begun) - begun) / 60)))
                for i, place, mode, begun, over in rows]  # fmt: skip

    @cached_property
    def _keys(self) -> set[str]:
        """Every name anybody has here, the user's and their crew's too."""
        with contextlib.closing(yapped.open_read_only(self._db)) as conn:
            names = yapped.names(conn)
        names |= {*self._identity.me, *self._identity.crew}
        return {yapped.name_key(name) for name in names} - {""}

    def nameless(self, text: str) -> bool:
        """No known name in it. The names can't be read (a locked database): nothing is
        nameless, so nothing is shown; never the other way round."""
        try:
            keys = self._keys
        except sqlite3.Error:
            log.warning("tiktok lab: the names can't be read, so no line is used")
            return False
        return yapped_ai.names_nobody(text, keys)

    @cached_property
    def _tonight(self) -> set[str]:
        """The names of that evening: who typed, whom the game's own rows and wheel lines
        name, and everybody with a sticker or a note, whenever they were met. Of 3 letters
        or digits and more (a shorter "name" is nearly always a misread, and would drop every
        page); the user's and their crew's whatever their length. No match read: an error,
        so nothing is called free of names."""
        ids = [match.id for match in self.matches]
        if not ids:
            raise sqlite3.OperationalError("no match of that evening was read")
        with contextlib.closing(yapped.open_read_only(self._db)) as conn:
            marks = ",".join("?" * len(ids))
            rows = conn.execute("SELECT channel, speaker_raw, hero, text FROM chat_messages "
                                f"WHERE match_id IN ({marks})", tuple(ids)).fetchall()  # fmt: skip
            kept = conn.execute(
                "SELECT display_name FROM players WHERE verdict IS NOT NULL OR "
                "COALESCE(notes, '') != '' UNION SELECT a.alias FROM player_aliases a JOIN "
                "players p ON p.id = a.player_id WHERE p.verdict IS NOT NULL OR "
                "COALESCE(p.notes, '') != ''").fetchall()  # fmt: skip
        names = {name or "" for (name,) in kept}
        for channel, speaker, hero, text in rows:
            if channel != "system":
                names.add(speaker or "")
            row = SimpleNamespace(channel=channel, speaker_raw=speaker, hero=hero, text=text or "")
            names.update(yapped.row_names(row))
        long = {name for name in names if sum(c.isalnum() for c in name) >= 3}
        long |= {*self._identity.me, *self._identity.crew}
        return {yapped.name_key(name) for name in long} - {
            "",
            "you",
        }  # "you": a misread speaker, would drop every line with it

    def names_nobody_here(self, text: str) -> bool:
        """For words that are not a chat line (a page of the slug's diary): no name of
        anybody who typed that evening is in it. Her prose is full of words that somebody,
        some day, had as a name (the commonest little words); against every name ever,
        `nameless`, no page would pass. Names can't be read: False."""
        try:
            return yapped_ai.names_nobody(text, self._tonight)
        except sqlite3.Error:
            return False

    @cached_property
    def _all(self) -> list[Line]:
        ids = [match.id for match in self.matches]
        if not ids:
            return []
        rows = self.read(
            "SELECT c.ts, c.channel, c.speaker_raw, c.text, c.role, c.match_id, c.hero, "
            "p.verdict FROM live_messages c LEFT JOIN players p ON p.id = c.player_id WHERE "
            f"c.match_id IN ({','.join('?' * len(ids))}) AND c.channel != 'system' AND "
            "c.flagged IS NULL ORDER BY c.ts, c.id", tuple(ids))  # fmt: skip
        speakers: dict[str, int] = {}
        found = []
        heroes = self._heroes(ids) if self.names == "heroes" else {}
        nope = self._nope_names() if self.names != "hidden" else []
        for ts, channel, raw, text, role, match, hero, verdict in rows:
            now = self._identity.role(raw)
            plain = outgoing(text or "").strip()
            if now is None and (role in ("me", "crew") or not (raw or "").strip()):
                continue  # nobody we can label, or a stored role Settings doesn't back
            if verdict == "avoid" or not plain or not slug.calm(plain):
                continue
            if not self.nameless(plain):
                continue
            if now == "me":
                who, speaker = ME, 0
            elif now == "crew":
                who, speaker = DUO, 1
            else:
                who = SOMEBODY
                speaker = speakers.setdefault(raw.strip().casefold(), len(speakers) + 2)
            label = who
            if self.names == "names":  # as it stands in chat, without a BattleTag's number
                label = words.no_account((raw or "").strip())
                label = label if _one_word(label) else who
            elif self.names == "heroes":
                label = _nearest(heroes.get((match, (raw or "").strip().casefold())), ts) or who
            if label != who and _like_any(raw or "", nope):
                continue  # a Nope player's line the app filed under another reading of the name
            if label != who and not _fits(label):
                label = who
            found.append(Line(who, plain, ts, match, speaker, channel or "", bool(hero), label))
        return found

    def _heroes(self, ids: list[int]) -> dict[tuple[int, str], list[tuple[float, str]]]:
        """(match, speaker) -> [(when, hero)]: what the app knows of who played whom, from
        comms wheel lines and the game's "switched to" rows, in the game's own spelling."""
        rows = self.read(
            "SELECT match_id, ts, speaker_raw, hero, text FROM live_messages WHERE "
            f"match_id IN ({','.join('?' * len(ids))}) AND "
            "(hero IS NOT NULL OR text LIKE '%switched to%') ORDER BY ts", tuple(ids))  # fmt: skip
        known: dict[tuple[int, str], list[tuple[float, str]]] = {}
        for match, ts, raw, hero, text in rows:
            switch = None if hero else hero_switches.find(text or "")
            name, played = (raw, game_lists.hero(hero)) if hero else (
                (switch.name, switch.to) if switch else (None, None))  # fmt: skip
            if name and played:
                seen = known.setdefault((match, name.strip().casefold()), [])
                if switch and not seen:  # the row says who they were on until now
                    seen.append((float("-inf"), switch.was))
                seen.append((ts, played))
        return known

    def _nope_names(self) -> list[str]:
        """Every name and other spelling of the players with a Nope sticker. Not readable:
        the error goes up and `lines` is empty."""
        rows = self.read(
            "SELECT p.display_name FROM players p WHERE p.verdict = 'avoid' UNION "
            "SELECT a.alias FROM player_aliases a JOIN players p ON p.id = a.player_id "
            "WHERE p.verdict = 'avoid'")  # fmt: skip
        return [clean(name) for (name,) in rows if name and clean(name)]

    @property
    def labels(self) -> set[str]:
        """The names and heroes handed out as labels: what a video may show over a line
        although it is somebody's name. Empty with Names hidden."""
        return {line.label for line in self._all if line.label != line.who}

    def lines(self, match: int | None = None, own: bool = False) -> list[Line]:
        """What people typed, oldest first (no comms wheel). `own`: only me and my duo."""
        return [line for line in self._all if not line.wheel
                and (match is None or line.match == match) and (line.own or not own)]  # fmt: skip

    def wheel(self, match: int | None = None) -> list[Line]:
        """Comms wheel lines of me and my duo, oldest first."""
        return [line for line in self._all if line.wheel and line.own
                and (match is None or line.match == match)]  # fmt: skip

    def quiet(self, start: float, end: float) -> bool:
        """Nobody typed anything between these two times, and nothing went unrecorded: also
        no line that `lines` leaves out (a flagged one, a deleted one, one with a name in it).
        For an idea that says "nothing came for 4 minutes": only then is that true."""
        typed = self.read(
            "SELECT COUNT(*) FROM chat_messages WHERE ts > ? AND ts < ? AND channel != 'system' "
            "AND hero IS NULL", (start, end))  # fmt: skip
        gaps = self.read(
            "SELECT COUNT(*) FROM capture_gaps WHERE started_at < ? AND "
            "COALESCE(ended_at, 1e18) > ?", (end, start))  # fmt: skip
        return bool(typed) and bool(gaps) and typed[0][0] == 0 and gaps[0][0] == 0

    def sendable(self, lines: list[Line]) -> list[OwnLine]:
        """These lines as the AI's door takes them: only mine and my duo's, never somebody's."""
        return [OwnLine("you" if line.who == ME else "crew", line.text)
                for line in lines if line.own]  # fmt: skip

    def slug_pages(self) -> list[dict]:
        """The pages the slug wrote on this evening (Silly Lab, #912), oldest first, each with
        its number in her whole diary ("page"). A page with the name of somebody of that
        evening in it, or a word about the result, is left out; the lines she quotes are the
        idea's to check against `lines` (a flagged or deleted one since she wrote)."""
        book = slug.diary(_files.load("slug").get("pages"))
        # a line fixed since she wrote is fixed in her quote (#1139), before anything is checked
        mine = [{**page, "text": slug.quoted_now(page, self.read), "page": number}
                for number, page in enumerate(book, 1) if page.get("day") == self.day]  # fmt: skip
        here = {match.id for match in self.matches}  # her match: one whose names we know
        return [page for page in mine if page.get("match") in here and self._page_ok(page)]

    def _page_ok(self, page: dict) -> bool:
        text = str(page.get("text") or "")
        return slug.calm(text) and self.names_nobody_here(text)


def evenings(limit: int = 30, db: Path | None = None) -> list[str]:
    """The days with a match, newest first."""
    night = Night("1970-01-01", db)
    rows = night.read(f"SELECT m.started_at FROM matches m WHERE {_PLAYED} "
                      "ORDER BY m.started_at DESC LIMIT 4000")  # fmt: skip
    found: dict[str, None] = {}
    for (begun,) in rows:
        found.setdefault(days.day_of(begun), None)
        if len(found) >= limit:
            break
    return list(found)
