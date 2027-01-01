"""The repository: the only place that reads or writes the database. The UI calls these methods."""

import sqlite3
import threading
from collections.abc import Callable, Iterable
from dataclasses import dataclass, replace
from pathlib import Path
from typing import cast

from yaptracker import days, glyphs, hero_switches, paths
from yaptracker.parser import UNREADABLE
from yaptracker.store.db import connect, copy_to


@dataclass(frozen=True)
class Message:
    id: int
    match_id: int | None
    ts: float
    channel: str
    speaker_raw: str | None
    player_id: int | None
    hero: str | None
    text: str
    ocr_confidence: float | None
    flagged: str | None
    role: str | None = None  # 'me' / 'crew' (#74)
    has_glyphs: int = 0  # an emoji or icon, shown as ◇ (#128)
    edited_at: float | None = None  # fixed by hand (#227); the OCR reading is in original_text
    original_text: str | None = None
    translation: str | None = None  # DeepL's (#470), into translation_to ("EN"/"DE")
    translation_from: str | None = None  # DeepL's code of the line's language, e.g. "ES"
    translation_to: str | None = None
    ai_corrected_at: float | None = None  # the text is the AI's reading (#637)
    speaker_ocr: str | None = None  # OCR's name, when the AI changed it
    translation_note: str | None = None  # a plain version's word note (#665)

    @property
    def is_yap(self) -> bool:
        """What counts as a yap (#765): a typed line, no comms-wheel callout (#182), no system
        line. In SQL: _YAPS."""
        return not self.hero and self.channel != "system"


@dataclass(frozen=True)
class PlayerRow:
    """A yapper in the Yappers list (#24)."""

    id: int
    display_name: str
    verdict: str | None
    notes: str
    first_seen: float | None
    last_seen: float | None
    matches: int
    yaps: int
    spicy: int = 0  # flagged lines: [Report] by Overwatch or marked by you (#77)
    callouts: int = 0  # comms-wheel lines ("Enemy Sombra!"): not counted as yaps (#182)


@dataclass(frozen=True)
class SessionRow:
    """An evening in the Sessions list (#29)."""

    id: int
    started_at: float
    ended_at: float  # its end, or its last yap/match if YapTracker never saw the end
    matches: int
    yaps: int


@dataclass(frozen=True)
class MatchRow:
    """A match in a session (#29) or a day (#440)."""

    id: int
    started_at: float
    ended_at: float | None
    outcome: str | None
    map: str | None
    mode: str | None
    yaps: int
    last_yap: float | None
    loved_at: float | None = None  # hearted in Live or Sessions (#282)
    session_id: int | None = None
    day: str | None = None  # the day it was played (#440), from SQL like every day key
    queue_source: str | None = None  # 'previous': the mode is a guess (#554)


@dataclass(frozen=True)
class Hit:
    """A search result (#30): the line, where it was said, and its text with the found words
    between \x01 and \x02 (the view turns them into highlights)."""

    message: Message
    marked: str
    day: str | None  # the day of its match (#440), '2026-10-11'
    match_number: int | None  # in that day
    map: str | None


@dataclass(frozen=True)
class Stats:
    messages: int  # every stored line that is shown: callouts and the game's rows too
    sessions: int
    matches: int
    players: int
    yaps: int  # the typed ones among them (Message.is_yap): what Sessions counts (#967)


# How many yaps among the lines `c` (#765), as Message.is_yap; 0 for a match without lines.
_YAPS = "COUNT(CASE WHEN COALESCE(c.hero, '') = '' AND c.channel IS NOT 'system' THEN c.id END)"
_MESSAGE_COLUMNS = (
    "id, match_id, ts, channel, speaker_raw, player_id, hero, text, ocr_confidence, flagged, role, "
    "has_glyphs, edited_at, original_text, translation, translation_from, translation_to, "
    "ai_corrected_at, speaker_ocr, translation_note"
)
# A text fixed by hand drops the line's translation (#470), in the same UPDATE: SET sees the
# old row, so "text IS ?" (the new text) keeps it only when the text stays as it is. A better
# OCR reading keeps it: the same line, the same meaning. (Not a trigger: SQLite doesn't promise
# an order, and the full-text index must be told the old values first.)
_TRANSLATION_COLUMNS = ("translation", "translation_from", "translation_to", "translation_note")
_KEEP_TRANSLATION = ", ".join(
    f"{column} = CASE WHEN text IS ? THEN {column} END" for column in _TRANSLATION_COLUMNS
)


def _keep_args(text: str) -> tuple:
    """The new text once per column of _KEEP_TRANSLATION."""
    return (text,) * len(_TRANSLATION_COLUMNS)


def _fts_query(text: str) -> str:
    """Every word as a quoted FTS5 phrase, so user input can't break the query syntax."""
    return " ".join('"' + word.replace('"', '""') + '"' for word in text.split())


def _fts_prefixes(text: str) -> str:
    """Like _fts_query, but every word also finds longer ones: "rein" finds "reinhardt"."""
    return " ".join(f"{word}*" for word in _fts_query(text).split())


def _played(m: str) -> str:
    """SQL: match `m` was played - it has a line or a result (#270). A match with neither
    (a press of New match before #269, a lobby that never chatted) is hidden everywhere."""
    return (f"(EXISTS (SELECT 1 FROM live_messages pl WHERE pl.match_id = {m}.id) "
            f"OR {m}.outcome IS NOT NULL)")  # fmt: skip


def _day(m: str) -> str:
    """SQL: the day match `m` was played (#440), '2026-10-11'; before 05:00 the day before."""
    return f"date({m}.started_at, 'unixepoch', 'localtime', '-{days.CUT_H} hours')"


class Store:
    """Thread-safe: capture writes from its thread while the UI reads (WAL allows both)."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn
        self._lock = threading.Lock()
        self._switch_lock = threading.Lock()  # the switch index, not the connection
        self._switch_index = hero_switches.MetIndex()
        self._switch_cache: tuple[tuple, dict[int, list[hero_switches.Switch]]] | None = None

    @classmethod
    def open(cls, path: Path | None = None, backups: Path | None = None) -> "Store":
        return cls(connect(path or paths.db_file(), backups or paths.backup_dir()))

    def read_only_copy(self) -> "Store":
        """A second Store on its own read-only connection, for long reads like the export (#69):
        capture keeps writing meanwhile (WAL), nobody waits for the other's lock."""
        path = next(row[2] for row in self._read("PRAGMA database_list") if row[1] == "main")
        conn = sqlite3.connect(f"file:{Path(path).as_posix()}?mode=ro", uri=True,
                               check_same_thread=False)  # fmt: skip
        return Store(conn)

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    def backup_to(self, target: Path) -> None:
        """A consistent copy of the whole database, safe while the app runs (#125); a failed
        one leaves no file under the target's name (#461)."""
        with self._lock:
            copy_to(self._conn, target)

    def _write(self, sql: str, params: tuple = ()) -> int:
        with self._lock:
            # an INSERT's row id (#311: sqlite3 types it optional, it is set after any INSERT)
            return cast(int, self._conn.execute(sql, params).lastrowid)

    def _write_count(self, sql: str, params: tuple = ()) -> int:
        with self._lock:
            return self._conn.execute(sql, params).rowcount

    def _read(self, sql: str, params: tuple = ()) -> list[tuple]:
        with self._lock:
            return self._conn.execute(sql, params).fetchall()

    # Sessions and matches -------------------------------------------------------------------

    def start_session(self, ts: float) -> int:
        return self._write("INSERT INTO sessions (started_at) VALUES (?)", (ts,))

    def end_session(self, session_id: int, ts: float) -> None:
        self._write("UPDATE sessions SET ended_at = ? WHERE id = ?", (ts, session_id))

    def start_match(
        self,
        session_id: int,
        ts: float,
        source: str,
        mode: str | None = None,
        map_name: str | None = None,
        guessed: bool = False,
    ) -> int:
        return self._write(
            "INSERT INTO matches (session_id, started_at, source, mode, map, queue_source) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (session_id, ts, source, mode, map_name, _queue_source(mode, guessed)),
        )

    def set_match_map(self, match_id: int, map_name: str) -> None:
        """The end screen named the map of a match that had none (#383)."""
        self._write("UPDATE matches SET map = ? WHERE id = ? AND map IS NULL", (map_name, match_id))

    def set_match_source(
        self,
        match_id: int,
        source: str,
        mode: str | None,
        map_name: str | None,
        started_at: float | None = None,
        guessed: bool = False,
    ) -> None:
        """A match started by chat turned out to be a hero-select start (#93). A start by
        hand also hands over its start time (#269)."""
        self._write(
            "UPDATE matches SET source = ?, mode = ?, map = ?, queue_source = ?, "
            "started_at = COALESCE(?, started_at) WHERE id = ?",
            (source, mode, map_name, _queue_source(mode, guessed), started_at, match_id),
        )

    def drop_match(self, match_id: int) -> bool:
        """Remove a match that never got a line (#269: a start by hand nothing happened in).
        One statement, so a line arriving meanwhile keeps it. True when it was removed."""
        with self._lock:
            return bool(
                self._conn.execute(
                    "DELETE FROM matches WHERE id = ? AND NOT EXISTS "
                    "(SELECT 1 FROM chat_messages WHERE match_id = ?)",
                    (match_id, match_id),
                ).rowcount
            )

    def move_lines(self, from_match: int, to_match: int) -> int:
        """Every line of one match goes to another (#307: chat outside a match joins the match
        after it). The emptied match stays, hidden like every match without lines or result."""
        with self._lock:
            return self._conn.execute(
                "UPDATE chat_messages SET match_id = ? WHERE match_id = ?", (to_match, from_match)
            ).rowcount

    # Every match (b) with the match before it in its session (a), for repairs (#371, #377).
    _PAIRS = (
        "FROM matches b JOIN matches a ON a.id = (SELECT p.id FROM matches p WHERE p.session_id "
        "= b.session_id AND (p.started_at, p.id) < (b.started_at, b.id) "
        "ORDER BY p.started_at DESC, p.id DESC LIMIT 1) "
    )

    def same_map_pairs(self, within_s: float) -> list[tuple]:
        """Two matches in a row of one session on the same map, the first without a result,
        started within `within_s` of each other (#371): one match split at a side swap.
        (first id, second id, map, first mode, second mode), oldest first."""
        return self._read(
            f"SELECT a.id, b.id, a.map, {_READ_MODE.format('a')}, {_READ_MODE.format('b')} "
            f"{self._PAIRS}"
            "WHERE a.map IS NOT NULL AND a.map = b.map AND a.outcome IS NULL "
            "AND b.started_at - a.started_at <= ? ORDER BY a.started_at, a.id",
            (within_s,),
        )

    def quiet_split_pairs(self, longest_s: float, quiet_s: float) -> list[tuple]:
        """A hero-select match without a result, then a match the chat started `quiet_s` or more
        after its end and less than `longest_s` after its start (#377): one match a quiet chat
        split. Its end is exactly its last line, so the next start closed it, not an end
        screen or End match. (first id, second id, first mode), oldest first."""
        return self._read(
            f"SELECT a.id, b.id, {_READ_MODE.format('a')} {self._PAIRS}"
            "WHERE a.source = 'heroselect' AND a.outcome IS NULL AND b.source = 'gap' "
            "AND b.started_at - a.started_at < ? AND b.started_at - a.ended_at >= ? "
            "AND a.ended_at = (SELECT MAX(ts) FROM chat_messages WHERE match_id = a.id) "
            "ORDER BY a.started_at, a.id",
            (longest_s, quiet_s),
        )

    def merge_matches(self, first: int, second: int, mode: str | None) -> int:
        """The second match becomes part of the first (#371): its lines, end, result and heart
        move over, then it's gone. One transaction. The number of lines moved."""
        with self._lock:
            conn = self._conn
            conn.execute("BEGIN")
            try:
                moved = conn.execute("UPDATE chat_messages SET match_id = ? WHERE match_id = ?",
                                     (first, second)).rowcount  # fmt: skip
                conn.execute(
                    # a read mode, or the first half's guess kept as a guess (#554)
                    "UPDATE matches SET mode = COALESCE(?, CASE WHEN queue_source = 'previous' "
                    "THEN mode END), queue_source = CASE WHEN ? IS NOT NULL THEN 'read' "
                    "WHEN queue_source = 'previous' THEN queue_source END, "
                    "ended_at = (SELECT ended_at FROM matches WHERE id = ?), "
                    "outcome = (SELECT outcome FROM matches WHERE id = ?), "
                    "loved_at = COALESCE(loved_at, (SELECT loved_at FROM matches WHERE id = ?)) "
                    "WHERE id = ?",
                    (mode, mode, second, second, second, first),
                )
                conn.execute("DELETE FROM matches WHERE id = ?", (second,))
                conn.execute("COMMIT")
            except BaseException:
                conn.execute("ROLLBACK")
                raise
            return moved

    def newest_match(self) -> int | None:
        return self._read("SELECT MAX(id) FROM matches")[0][0]

    def set_loved(self, match_id: int, at: float | None) -> None:
        """Heart a match (#282): when it was loved, or None to take it back."""
        self._write("UPDATE matches SET loved_at = ? WHERE id = ?", (at, match_id))

    def loved(self, match_id: int) -> bool:
        rows = self._read("SELECT loved_at FROM matches WHERE id = ?", (match_id,))
        return bool(rows and rows[0][0] is not None)

    def end_match(self, match_id: int, ts: float, outcome: str | None = None) -> None:
        self._write(
            "UPDATE matches SET ended_at = ?, outcome = ? WHERE id = ?", (ts, outcome, match_id)
        )

    def latest_session(self) -> tuple[int, float] | None:
        """(id, last activity) of the newest session: when it ended, or its newest yap/match."""
        rows = self._read(
            "SELECT s.id, MAX(COALESCE(s.ended_at, s.started_at), "
            "COALESCE((SELECT MAX(ts) FROM live_messages c JOIN matches m ON m.id = c.match_id "
            "WHERE m.session_id = s.id), 0), "
            "COALESCE((SELECT MAX(started_at) FROM matches WHERE session_id = s.id), 0)) "
            "FROM sessions s ORDER BY s.id DESC LIMIT 1"
        )
        return (rows[0][0], rows[0][1]) if rows else None

    def match_closed_by_shutdown(self, session_id: int) -> tuple | None:
        """The session's newest match if YapTracker's shutdown closed it (#275): no result, and
        it ended the moment its session did. (id, started_at, ended_at, map, mode, source,
        queue_source)."""
        rows = self._read(
            "SELECT m.id, m.started_at, m.ended_at, m.map, m.mode, m.source, m.queue_source "
            "FROM matches m "
            "JOIN sessions s ON s.id = m.session_id WHERE m.session_id = ? "
            "AND m.id = (SELECT MAX(id) FROM matches WHERE session_id = ?) "
            "AND m.outcome IS NULL AND m.ended_at = s.ended_at",
            (session_id, session_id),
        )
        return rows[0] if rows else None

    def reopen_match(self, match_id: int) -> None:
        self._write("UPDATE matches SET ended_at = NULL WHERE id = ?", (match_id,))

    def reopen_session(self, session_id: int) -> None:
        self._write("UPDATE sessions SET ended_at = NULL WHERE id = ?", (session_id,))

    def session_number(self, session_id: int) -> int:
        """1 for the first session ever, 2 for the next... (ids can have holes)."""
        return self._read("SELECT COUNT(*) FROM sessions WHERE id <= ?", (session_id,))[0][0]

    def match_number(self, match_id: int) -> int:
        """1 for the first match of its day (#440), 2 for the next... Empty ones don't count."""
        return self._read(
            f"SELECT COUNT(*) FROM matches m JOIN matches t ON t.id = ? WHERE {_day('m')} = "
            f"{_day('t')} AND (m.started_at, m.id) <= (t.started_at, t.id) "
            f"AND (m.id = t.id OR {_played('m')})",
            (match_id,),
        )[0][0]

    def sessions(self) -> list[SessionRow]:
        """Every session with at least one match, newest first (#29)."""
        rows = self._read(
            "SELECT s.id, s.started_at, COALESCE(s.ended_at, MAX(s.started_at, "
            "COALESCE((SELECT MAX(c.ts) FROM live_messages c JOIN matches m ON m.id = c.match_id "
            "WHERE m.session_id = s.id), 0), "
            "COALESCE((SELECT MAX(COALESCE(ended_at, started_at)) FROM matches "
            "WHERE session_id = s.id), 0))), "
            f"(SELECT COUNT(*) FROM matches p WHERE p.session_id = s.id AND {_played('p')}) AS n, "
            f"(SELECT {_YAPS} FROM live_messages c JOIN matches m ON m.id = c.match_id "
            "WHERE m.session_id = s.id) "
            "FROM sessions s WHERE n > 0 ORDER BY s.started_at DESC, s.id DESC"
        )
        return [SessionRow(*row) for row in rows]

    def evening(self, session_id: int, low: float) -> tuple[list[tuple], tuple]:
        """One evening's quality numbers (#379): its played matches (source, map, mode, outcome,
        queue_source), and its lines, deleted ones too: (count, average confidence, below `low`,
        with ◇, fixed by hand: text, channel or deleted, read without a channel: "Chat", #403)."""
        played = self._read(
            "SELECT source, map, mode, outcome, queue_source FROM matches m WHERE session_id = ? "
            f"AND {_played('m')} ORDER BY started_at, id",
            (session_id,),
        )
        lines = self._read(
            "SELECT COUNT(*), AVG(c.ocr_confidence), COALESCE(SUM(c.ocr_confidence < ?), 0), "
            "COALESCE(SUM(c.has_glyphs), 0), COALESCE(SUM(c.edited_at IS NOT NULL OR "
            "c.channel_ocr IS NOT NULL OR c.deleted_at IS NOT NULL), 0), "
            "COALESCE(SUM(COALESCE(c.channel_ocr, c.channel) = 'unknown'), 0) FROM chat_messages c "
            "JOIN matches m ON m.id = c.match_id WHERE m.session_id = ?",
            (low, session_id),
        )[0]
        return played, lines

    def played_matches(self, day: str | None = None, also: Iterable[int] = ()) -> list[MatchRow]:
        """Every played match in play order with how much was said (#29), or those of one day
        ('2026-10-11', #440). also: matches to list even without a yap or result yet (their
        chat still waits to be read, #501)."""
        if day is None:
            return self._match_rows("", (), also)
        return self._match_rows(f"WHERE {_day('m')} = ? ", (day,), also)

    def player_match_rows(self, player_id: int) -> list[MatchRow]:
        """The matches they wrote in (the profile's "matches together", #388), newest first."""
        switched = tuple(
            self._switch_matches(self.switches_met().get(player_id, []))
        )  # a hero switch counts too (#573)
        rows = self._match_rows(
            "WHERE (m.id IN (SELECT match_id FROM live_messages WHERE player_id = ?) "
            f"OR m.id IN ({', '.join('?' * len(switched))})) ",
            (player_id, *switched),
        )
        return rows[::-1]

    def match_day(self, match_id: int) -> str | None:
        """The day a match was played (#440), '2026-10-11'; None if there's no such match."""
        rows = self._read(f"SELECT {_day('m')} FROM matches m WHERE m.id = ?", (match_id,))
        return rows[0][0] if rows else None

    def _match_rows(self, where: str, params: tuple, also: Iterable[int] = ()) -> list[MatchRow]:
        also = tuple(also)
        rows = self._read(
            f"SELECT m.id, m.started_at, m.ended_at, m.outcome, m.map, m.mode, {_YAPS}, "
            f"MAX(c.ts), m.loved_at, m.session_id, {_day('m')}, m.queue_source FROM matches m "
            f"LEFT JOIN live_messages c ON c.match_id = m.id {where}GROUP BY m.id "
            "HAVING COUNT(c.id) > 0 OR m.outcome IS NOT NULL "
            f"OR m.id IN ({', '.join('?' * len(also))}) ORDER BY m.started_at, m.id",
            params + also,
        )
        return [MatchRow(*row) for row in rows]

    # Players (#23) ---------------------------------------------------------------------------

    def add_player(self, display_name: str, ts: float) -> int:
        return self._write(
            "INSERT INTO players (display_name, first_seen, last_seen) VALUES (?, ?, ?)",
            (display_name, ts, ts),
        )

    def player_name(self, player_id: int) -> str | None:
        rows = self._read("SELECT display_name FROM players WHERE id = ?", (player_id,))
        return rows[0][0] if rows else None

    def add_alias(self, player_id: int, alias: str) -> None:
        self._write(
            "INSERT OR IGNORE INTO player_aliases (player_id, alias) VALUES (?, ?)",
            (player_id, alias),
        )

    def rename_player(self, player_id: int, display_name: str) -> None:
        self._write("UPDATE players SET display_name = ? WHERE id = ?", (display_name, player_id))

    def player_seen(self, player_id: int, ts: float) -> bool:
        """False when that player isn't there anymore (removed by a tidy-up or merged, #458)."""
        with self._lock:
            return (
                self._conn.execute(
                    "UPDATE players SET last_seen = MAX(COALESCE(last_seen, ?), ?) WHERE id = ?",
                    (ts, ts, player_id),
                ).rowcount
                > 0
            )

    def players(self) -> list[PlayerRow]:
        """Every player with how often you met them and how much they said."""
        return self._player_rows()

    def _player_rows(self, where: str = "", params: tuple = ()) -> list[PlayerRow]:
        rows = self._read(
            "SELECT p.id, p.display_name, p.verdict, p.notes, p.first_seen, p.last_seen, "
            # yaps are typed lines; comms-wheel callouts (the lines with a hero) apart (#182)
            "COUNT(DISTINCT c.match_id), COUNT(c.id) - COUNT(c.hero), COUNT(c.flagged), "
            "COUNT(c.hero) "
            f"FROM players p LEFT JOIN live_messages c ON c.player_id = p.id {where}GROUP BY p.id",
            params,
        )
        return self._with_switches([PlayerRow(*row) for row in rows])

    def switches_met(self) -> dict[int, list[hero_switches.Switch]]:
        """{player id: their hero switches} for existing players (#573): a switch counts as
        meeting them, creates nobody. The name matching runs again only when the switch lines
        or the players' names changed."""
        # Through the search index, so a Live render never walks the chat (#562). Only the text
        # as it is now: a switch a hand edit took out doesn't count here.
        rows = self._read(
            "SELECT m.match_id, m.ts, m.text FROM chat_fts JOIN live_messages m "
            "ON m.id = chat_fts.rowid WHERE chat_fts MATCH '{text}: \"switched to\" AND was' "
            "AND m.text LIKE '%switched to %(was %'"
        )
        names = self.player_names()
        key = (tuple(rows), frozenset(names))
        with self._switch_lock:
            cached = self._switch_cache
            if cached is None or cached[0] != key:
                met = self._switch_index.update(rows, names)  # only what's new (#682)
                cached = self._switch_cache = (key, met)
            return cached[1]

    @staticmethod
    def _switch_matches(
        switches: list[hero_switches.Switch], besides: int | None = None
    ) -> set[int]:
        return {s.match_id for s in switches
                if s.match_id is not None and s.match_id != besides}  # fmt: skip

    def _with_switches(self, players: list[PlayerRow]) -> list[PlayerRow]:
        """Matches where they only switched heroes count as met (#573): first/last met and
        matches together, not yaps."""
        met = self.switches_met()
        if not met:
            return players
        ids = [pid for pid in met if any(p.id == pid for p in players)]
        chat: dict[int, set[int]] = {}
        for pid, match_id in self._read(
            "SELECT DISTINCT player_id, match_id FROM live_messages WHERE match_id IS NOT NULL "
            f"AND player_id IN ({', '.join('?' * len(ids))})", tuple(ids)
        ):  # fmt: skip
            chat.setdefault(pid, set()).add(match_id)
        out = []
        for p in players:
            switches = met.get(p.id)
            if switches:
                times = [s.ts for s in switches]
                extra = self._switch_matches(switches) - chat.get(p.id, set())
                p = replace(
                    p,
                    matches=p.matches + len(extra),
                    first_seen=min(times + ([p.first_seen] if p.first_seen is not None else [])),
                    last_seen=max(times + ([p.last_seen] if p.last_seen is not None else [])),
                )
            out.append(p)
        return out

    def player(self, player_id: int) -> PlayerRow | None:
        """The same row as in players(), read for them alone (#960)."""
        found = self._player_rows("WHERE p.id = ? ", (player_id,))
        return found[0] if found else None

    def aliases(self, player_id: int) -> list[str]:
        rows = self._read(
            "SELECT alias FROM player_aliases WHERE player_id = ? ORDER BY alias", (player_id,)
        )
        return [alias for (alias,) in rows]

    def player_messages(self, player_id: int, callouts: bool = False) -> list[Message]:
        """What they typed, newest first (the profile groups it by match, #25); with
        `callouts`, their comms-wheel lines too (#182)."""
        typed = "" if callouts else " AND hero IS NULL"
        rows = self._read(
            f"SELECT {_MESSAGE_COLUMNS} FROM live_messages WHERE player_id = ?{typed} "
            "ORDER BY ts DESC, id DESC",
            (player_id,),
        )
        return [Message(*row) for row in rows]

    def earlier_lines(
        self, player_id: int, match_id: int | None, limit: int = 3
    ) -> list[tuple[str, float]]:
        """(text, time) of their last typed lines before this match, newest first: what the
        familiar-face card quotes (#740). Same rules as the profile and met_before."""
        return self._read(
            "SELECT text, ts FROM live_messages WHERE player_id = ? AND hero IS NULL "
            "AND match_id IS NOT ? ORDER BY ts DESC, id DESC LIMIT ?",
            (player_id, match_id, limit),
        )

    def good_lines(
        self, verdicts: tuple[str, ...], limit: int = -1
    ) -> list[tuple[int, int, int | None, float, str, str, str, str | None]]:
        """(id, player, match, time, text, name, verdict, map) of typed lines by players with one
        of these verdicts (the Antidote, #747): not you or crew, no callout or system line, not
        flagged or deleted, at least 3 words split by spaces. In no order; limit -1: all. Only
        those players' lines are read (the player index), so a small limit is cheap."""
        marks = ", ".join("?" * len(verdicts))
        return self._read(
            "SELECT m.id, m.player_id, m.match_id, m.ts, m.text, p.display_name, p.verdict, "
            "mt.map FROM live_messages m JOIN players p ON p.id = m.player_id "
            "LEFT JOIN matches mt ON mt.id = m.match_id "
            f"WHERE m.player_id IN (SELECT id FROM players WHERE verdict IN ({marks})) "
            "AND m.hero IS NULL AND m.role IS NULL AND m.channel != 'system' "
            "AND m.flagged IS NULL "
            "AND length(trim(m.text)) - length(replace(trim(m.text), ' ', '')) >= 2 LIMIT ?",
            (*verdicts, limit),
        )

    def my_lines(self) -> list[tuple[int, float]]:
        """(match, time) of every line you typed in a match: what a reply answers (#747)."""
        return self._read(
            "SELECT match_id, ts FROM live_messages WHERE role = 'me' AND hero IS NULL "
            "AND channel != 'system' AND match_id IS NOT NULL"
        )

    def player_heroes(self, player_id: int) -> list[str]:
        """The heroes their callouts named, most used first ("Seen as Kiriko, Lucio", #182)."""
        rows = self._read(
            "SELECT hero FROM live_messages WHERE player_id = ? AND hero IS NOT NULL "
            "GROUP BY hero ORDER BY COUNT(*) DESC, hero",
            (player_id,),
        )
        return [hero for (hero,) in rows]

    def switch_lines(self) -> list[tuple[int | None, float, str]]:
        """(match, time, text) of every line that may hold a hero switch (#262): the system line
        itself, or the yap it was read into - as first read, if a fix by hand took it out."""
        like = "LIKE '%switched to %(was %'"
        return self._read(
            f"SELECT match_id, ts, CASE WHEN text {like} THEN text ELSE original_text END "
            f"FROM live_messages WHERE text {like} OR original_text {like} ORDER BY ts, id"
        )

    def met_before(
        self, player_id: int, match_id: int | None
    ) -> tuple[int, int, float | None, int]:
        """(matches, yaps, last time, spicy yaps) with this player before the given match.
        Callouts count for the matches (they were there), not as yaps (#182); so do hero switches
        (#573)."""
        (matches, yaps, last, spicy) = self._read(
            "SELECT COUNT(DISTINCT match_id), COUNT(*) - COUNT(hero), MAX(ts), COUNT(flagged) "
            "FROM live_messages WHERE player_id = ? AND match_id IS NOT ?",
            (player_id, match_id),
        )[0]
        mine = self.switches_met().get(player_id, [])  # read once (#682)
        switched = self._switch_matches(mine, besides=match_id)  # (#573)
        if switched:
            chat = {m for (m,) in self._read(
                "SELECT DISTINCT match_id FROM live_messages WHERE player_id = ? "
                "AND match_id IS NOT ?", (player_id, match_id))}  # fmt: skip
            matches += len(switched - chat)
            times = [s.ts for s in mine if s.match_id in switched]
            last = max(times + ([last] if last is not None else []))
        return matches, yaps, last, spicy

    def edit_message(self, message_id: int, text: str, ts: float) -> None:
        """Fixed by hand (#227): the first OCR reading is kept, search follows the new text."""
        self._write(
            "UPDATE chat_messages SET original_text = COALESCE(original_text, text), text = ?, "
            f"edited_at = ?, {_KEEP_TRANSLATION} WHERE id = ?",
            (text, ts, *_keep_args(text), message_id),
        )  # wins over the AI's reading (#637) through edited_at; its mark stays for an Undo

    def ai_correct_message(self, message_id: int, *, text: str, speaker_raw: str | None,
                           has_glyphs: bool, ts: float,
                           was: tuple[str | None, str] | None = None) -> bool:  # fmt: skip
        """The AI's reading of a doubtful line (#637), never over a hand edit or on a deleted
        line: OCR's text stays in original_text, its name in speaker_ocr when the name changes,
        and a new text drops the translation. `was`: the (name, text) the AI's were compared
        with; a line OCR read anew since isn't touched (#685). True when it was stored."""
        with self._lock:
            cursor = self._conn.execute(
                "UPDATE chat_messages SET original_text = COALESCE(original_text, text), "
                "speaker_ocr = CASE WHEN speaker_raw IS NOT ? THEN COALESCE(speaker_ocr, "
                "speaker_raw) ELSE speaker_ocr END, "
                f"{_KEEP_TRANSLATION}, text = ?, speaker_raw = ?, has_glyphs = ?, "
                "ai_corrected_at = ? "
                "WHERE id = ? AND edited_at IS NULL AND deleted_at IS NULL "
                "AND (? OR (speaker_raw IS ? AND text = ?))",
                (speaker_raw, *_keep_args(text), text, speaker_raw, int(has_glyphs), ts,
                 message_id, was is None, *(was or (None, None))),
            )  # fmt: skip
            return cursor.rowcount == 1

    def reopen_for_ocr(self, message_id: int) -> bool:
        """The text of an AI-corrected line is OCR's to write again (#696): the AI's mark goes,
        so the next `update_message` stores OCR's whole reading, and the translation of the
        cut text with it. A name the AI corrected stays, with its player (`speaker_ocr` keeps
        `update_message` off both). Never a line fixed by hand. True when it was reopened."""
        return bool(self._write_count(
            "UPDATE chat_messages SET ai_corrected_at = NULL, original_text = NULL, "
            + ", ".join(f"{column} = NULL" for column in _TRANSLATION_COLUMNS)
            + " WHERE id = ? AND ai_corrected_at IS NOT NULL "
            "AND edited_at IS NULL AND deleted_at IS NULL", (message_id,)))  # fmt: skip

    def edited_speakers(self, since: float) -> set[str]:
        """Names whose lines were fixed by hand since then (#637: worth a second look)."""
        rows = self._read(
            "SELECT DISTINCT lower(speaker_raw) FROM live_messages "
            "WHERE edited_at >= ? AND speaker_raw IS NOT NULL", (since,)
        )  # fmt: skip
        return {name for (name,) in rows}

    def trusted_names(self, lines: int = 3) -> list[str]:
        """Names a misread one may be near (#637): players with notes, a verdict or a few
        lines; not aliases, and not the one-line players every misread name makes."""
        rows = self._read(
            "SELECT p.display_name FROM players p WHERE p.verdict IS NOT NULL OR "
            "COALESCE(p.notes, '') != '' OR (SELECT COUNT(*) FROM live_messages m "
            "WHERE m.player_id = p.id) >= ?", (lines,)
        )  # fmt: skip
        return [name for (name,) in rows]

    def names_read_often(self, lines: int = 3) -> list[str]:
        """Spellings OCR itself read on a few lines (#685): a name the AI may not replace,
        also when it is only an alias (the player is shown under another spelling)."""
        rows = self._read(
            "SELECT COALESCE(speaker_ocr, speaker_raw) AS name FROM live_messages "
            "WHERE channel != 'system' AND COALESCE(speaker_ocr, speaker_raw) IS NOT NULL "
            "AND COALESCE(speaker_ocr, speaker_raw) != ? "  # not the name nobody could read
            "GROUP BY name HAVING COUNT(*) >= ?", (UNREADABLE, lines)
        )  # fmt: skip
        return [name for (name,) in rows]

    def drop_player_if_unused(self, player_id: int) -> bool:
        """A player nothing points to any more (no line, notes or verdict) goes (#637)."""
        return bool(self._write_count(
            "DELETE FROM players WHERE id = ? AND verdict IS NULL AND COALESCE(notes, '') = '' "
            "AND voice_pick IS NULL "
            "AND NOT EXISTS (SELECT 1 FROM chat_messages WHERE player_id = ?)",
            (player_id, player_id)))  # fmt: skip

    def corrected_since(self, since: float) -> int:
        """Lines the AI corrected since then (#637), for Settings."""
        return self._read(
            "SELECT COUNT(*) FROM live_messages WHERE ai_corrected_at >= ?", (since,)
        )[0][0]

    def set_message_player(self, message_id: int, player_id: int | None) -> None:
        """Who said it, after the name was corrected (#637)."""
        self._write("UPDATE chat_messages SET player_id = ? WHERE id = ?", (player_id, message_id))

    def unedit_message(self, message_id: int, text: str, edited_at: float | None) -> None:
        """Undo an edit: the text and mark as they were before."""
        self._write(
            "UPDATE chat_messages SET text = ?, edited_at = ?, "
            "original_text = CASE WHEN ? IS NULL AND ai_corrected_at IS NULL THEN NULL "
            "ELSE original_text END, "  # an AI-corrected line keeps OCR's reading (#637)
            f"{_KEEP_TRANSLATION} WHERE id = ?",
            (text, edited_at, edited_at, *_keep_args(text), message_id),
        )

    def delete_message(self, message_id: int, ts: float) -> None:
        """Hidden everywhere from now on, kept in the table (#227)."""
        self._write("UPDATE chat_messages SET deleted_at = ? WHERE id = ?", (ts, message_id))

    def apply_fixes(
        self, actions: list[dict], ts: float, role: Callable[[str | None], str | None]
    ) -> tuple[list[tuple[bool, str]], list[int]]:
        """A list of fixes to stored lines, all or none (#685): (changed?, what was done) line
        by line, and the lines whose speaker is new (the caller links their player).

        {"do": "fix", "id", "was": [speaker, text], "text"?, "speaker"?, "ocr_text"?, "after"?}:
        a new text and/or speaker; ocr_text: the text is OCR's own again; after: it stands
        behind that line (see _put_after). The AI's mark goes when neither
        name nor text is the AI's any more; another text on a line the AI never read counts as
        fixed by hand (its old text kept, never read over).
        {"do": "delete", "id", "was": [speaker, text]}: hidden, as Delete in the app does.
        {"do": "add", "after": id, "speaker", "text"}: a line right after that one.
        Each is skipped, and said so, when the line is no longer what `was` says, was fixed by
        hand or deleted: a second run changes nothing. `cleanups.checked` has seen the list."""
        said: list[tuple[bool, str]] = []
        relink: list[int] = []
        with self._lock:
            conn = self._conn
            conn.execute("BEGIN")
            try:
                for action in actions:
                    if action["do"] == "add":
                        new_id, line = self._add_after(action, role)
                        said.append((new_id is not None, line))
                        relink += [new_id] if new_id is not None else []
                    elif action["do"] in ("fix", "delete"):
                        changed, line = self._fix(action, ts, role)
                        said.append((changed, line))
                        if "speaker" in action and "skipped" not in line:
                            relink.append(action["id"])  # also when it was done before
                conn.execute("COMMIT")
            except BaseException:
                conn.execute("ROLLBACK")
                raise
        return said, relink

    def _fix(self, action: dict, ts: float, role: Callable[[str | None], str | None]
             ) -> tuple[bool, str]:  # fmt: skip
        """One fix or delete (inside apply_fixes' transaction, the lock held)."""
        conn, line_id = self._conn, action["id"]
        row = conn.execute(
            "SELECT speaker_raw, text, edited_at, deleted_at, ai_corrected_at, original_text, "
            "speaker_ocr FROM chat_messages WHERE id = ?", (line_id,)
        ).fetchone()  # fmt: skip
        was = tuple(action["was"])
        text, speaker = action.get("text", was[1]), action.get("speaker", was[0])
        if row is None or row[2] is not None or row[3] is not None:
            return False, f"{line_id}: skipped (gone, deleted or fixed by hand)"
        if action["do"] == "fix" and row[:2] == (speaker, text):
            if self._put_after(action):  # only its place was left to do
                return True, f"{line_id}: moved behind {action['after']}"
            return False, f"{line_id}: already done"
        if row[:2] != was:
            return False, f"{line_id}: skipped (the line changed since the list)"
        if action["do"] == "delete":
            conn.execute("UPDATE chat_messages SET deleted_at = ? WHERE id = ?", (ts, line_id))
            return True, f"{line_id}: deleted ({action.get('why', 'a repeat')})"
        ai, original, name_ocr = row[4], row[5], row[6]
        edited = None
        if "speaker" in action:
            name_ocr = None  # OCR's name is the line's name again
        if action.get("ocr_text"):
            original = None
        elif "text" in action and ai is None:
            edited, original = ts, original if original is not None else was[1]
        if ai is not None and name_ocr is None and (original is None or original == text):
            ai, original = None, None  # nothing of the AI's is left: no mark
        elif ai is not None and original is None:
            original = text  # the name is still the AI's: the mark stays, with what OCR read
        conn.execute(
            f"UPDATE chat_messages SET {_KEEP_TRANSLATION}, text = ?, speaker_raw = ?, "
            "has_glyphs = ?, role = ?, ai_corrected_at = ?, original_text = ?, speaker_ocr = ?, "
            "edited_at = ? WHERE id = ?",
            (*_keep_args(text), text, speaker, int(glyphs.has_glyphs(text)), role(speaker), ai,
             original, name_ocr, edited, line_id),
        )  # fmt: skip
        self._put_after(action)
        what = [w for w in ("text", "speaker") if w in action]
        return True, f"{line_id}: {' and '.join(what)} put back"

    def _put_after(self, action: dict) -> bool:
        """A fix's "after": that line was said before this one, but both were first read in one
        frame and have one time; this one goes 2 ms behind it, so a line can be added between.
        True when it moved."""
        if "after" not in action:
            return False
        return bool(self._conn.execute(
            "UPDATE chat_messages SET ts = (SELECT ts FROM chat_messages WHERE id = ?) + 0.002 "
            "WHERE id = ? AND ts <= (SELECT ts FROM chat_messages WHERE id = ?)",
            (action["after"], action["id"], action["after"]),
        ).rowcount)  # fmt: skip

    def _add_after(self, action: dict, role: Callable[[str | None], str | None]
                   ) -> tuple[int | None, str]:  # fmt: skip
        """One line right after another (inside apply_fixes' transaction, the lock held):
        between that line and the next of its match, as every transcript sorts by time."""
        conn = self._conn
        above = conn.execute(
            "SELECT ts, match_id, channel FROM chat_messages WHERE id = ?", (action["after"],)
        ).fetchone()
        if above is None:
            return None, f"after {action['after']}: skipped (that line is gone)"
        there = conn.execute(
            "SELECT 1 FROM chat_messages WHERE match_id IS ? AND speaker_raw IS ? AND text = ? "
            "AND ABS(ts - ?) < 60 AND deleted_at IS NULL",
            (above[1], action["speaker"], action["text"], above[0])
        ).fetchone()  # fmt: skip
        if there is not None:
            return None, f"after {action['after']}: already there"
        later = conn.execute(
            "SELECT MIN(ts) FROM chat_messages WHERE match_id IS ? AND ts > ?", above[:2][::-1]
        ).fetchone()[0]
        at = above[0] + (min(0.001, (later - above[0]) / 2) if later is not None else 0.001)
        new_id = conn.execute(
            "INSERT INTO chat_messages (match_id, ts, channel, speaker_raw, text, has_glyphs, "
            "role) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (above[1], at, above[2], action["speaker"], action["text"],
             int(glyphs.has_glyphs(action["text"])), role(action["speaker"])),
        ).lastrowid  # fmt: skip
        return new_id, f"after {action['after']}: line added"

    def restore_message(self, message_id: int) -> None:
        """Undo a delete."""
        self._write("UPDATE chat_messages SET deleted_at = NULL WHERE id = ?", (message_id,))

    def set_flag(self, message_id: int, flagged: str | None) -> None:
        """Mark a line as spicy ('manual') or take it back (None) (#77)."""
        self._write("UPDATE chat_messages SET flagged = ? WHERE id = ?", (flagged, message_id))

    def voice_of(self, player_id: int) -> int | None:
        """The voice picked for this yapper (#982): one of the ten (0-9) or a character
        (#1045); None: it picks itself."""
        rows = self._read("SELECT voice_pick FROM players WHERE id = ?", (player_id,))
        return rows[0][0] if rows else None

    def set_voice(self, player_id: int, voice: int | None) -> None:
        self._write("UPDATE players SET voice_pick = ? WHERE id = ?", (voice, player_id))

    def set_notes(self, player_id: int, notes: str) -> None:
        self._write("UPDATE players SET notes = ? WHERE id = ?", (notes, player_id))

    def match_started(self, match_id: int) -> float | None:
        rows = self._read("SELECT started_at FROM matches WHERE id = ?", (match_id,))
        return rows[0][0] if rows else None

    def merge_players(self, source_id: int, target_id: int) -> None:
        """OCR made two players of one person (#28): source goes into target, nothing is lost.

        Their lines move over, notes are joined, source's names become target's aliases, a
        missing verdict (and picked voice, #982) is taken over, first/last met combined. One
        transaction.
        """
        with self._lock:
            conn = self._conn
            source = conn.execute(
                "SELECT display_name, verdict, notes, first_seen, last_seen, voice_pick "
                "FROM players WHERE id = ?", (source_id,)
            ).fetchone()  # fmt: skip
            target = conn.execute(
                "SELECT verdict, notes, first_seen, last_seen FROM players WHERE id = ?",
                (target_id,),
            ).fetchone()
            if source is None or target is None or source_id == target_id:
                return
            name, verdict, notes, first, last, voice = source
            joined = "\n\n".join(n.strip() for n in (target[1], notes) if n and n.strip())
            firsts = [t for t in (target[2], first) if t is not None]
            lasts = [t for t in (target[3], last) if t is not None]
            conn.execute("BEGIN")
            try:
                conn.execute(
                    "UPDATE chat_messages SET player_id = ? WHERE player_id = ?",
                    (target_id, source_id),
                )
                conn.execute(
                    "INSERT OR IGNORE INTO player_aliases (player_id, alias) "
                    "SELECT ?, alias FROM player_aliases WHERE player_id = ? UNION SELECT ?, ?",
                    (target_id, source_id, target_id, name),
                )
                conn.execute(
                    "UPDATE players SET notes = ?, verdict = COALESCE(verdict, ?), "
                    "voice_pick = COALESCE(voice_pick, ?), first_seen = ?, last_seen = ? "
                    "WHERE id = ?",
                    (joined, verdict, voice, min(firsts, default=None),
                     max(lasts, default=None), target_id),
                )  # fmt: skip
                conn.execute("DELETE FROM players WHERE id = ?", (source_id,))
                conn.execute("COMMIT")
            except Exception:
                conn.execute("ROLLBACK")
                raise

    def sticker(self, player_id: int) -> tuple[str | None, str] | None:
        """A player's verdict and notes and nothing else: asked for every line that could be
        read aloud (#984), where player() with its counts is far too much. None: no such one."""
        rows = self._read("SELECT verdict, notes FROM players WHERE id = ?", (player_id,))
        return (rows[0][0], rows[0][1] or "") if rows else None

    def set_verdict(self, player_id: int, verdict: str | None) -> None:
        self._write("UPDATE players SET verdict = ? WHERE id = ?", (verdict, player_id))

    def verdicts(self) -> dict[int, str | None]:
        """Every player's verdict, cheaply (name marks in Live, #519)."""
        return dict(self._read("SELECT id, verdict FROM players"))

    def player_names(self) -> list[tuple[int, str]]:
        """(player id, name) for every display name and alias: what a speaker is matched to."""
        return self._read(
            "SELECT id, display_name FROM players UNION SELECT player_id, alias FROM player_aliases"
        )

    # Chat -----------------------------------------------------------------------------------

    def add_message(
        self,
        *,
        ts: float,
        channel: str,
        text: str,
        speaker_raw: str | None = None,
        match_id: int | None = None,
        hero: str | None = None,
        ocr_confidence: float | None = None,
        flagged: str | None = None,
        role: str | None = None,
        has_glyphs: bool = False,
        player_id: int | None = None,
    ) -> int:
        return self._write(
            "INSERT INTO chat_messages (match_id, ts, channel, speaker_raw, hero, text, "
            "ocr_confidence, flagged, role, has_glyphs, player_id) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (match_id, ts, channel, speaker_raw, hero, text, ocr_confidence, flagged, role,
             int(has_glyphs), player_id),
        )  # fmt: skip

    def set_channel(self, message_id: int, channel: str) -> None:
        """A line's channel fixed by hand (#283); the first change keeps what OCR said."""
        self._write(
            "UPDATE chat_messages SET channel_ocr = COALESCE(channel_ocr, channel), channel = ? "
            "WHERE id = ?",
            (channel, message_id),
        )

    def channel_by_hand(self, message_id: int) -> tuple[str, str | None] | None:
        """(channel, channel_ocr): channel_ocr is None until it was changed by hand."""
        rows = self._read(
            "SELECT channel, channel_ocr FROM chat_messages WHERE id = ?", (message_id,)
        )
        return rows[0] if rows else None

    def restore_channel(self, message_id: int, channel: str, channel_ocr: str | None) -> None:
        """Undo: exactly as before, also "never changed by hand"."""
        self._write(
            "UPDATE chat_messages SET channel = ?, channel_ocr = ? WHERE id = ?",
            (channel, channel_ocr, message_id),
        )

    def lines_like(self, pattern: str) -> list[tuple[int, str]]:
        """(id, text) of lines whose text is LIKE the pattern (case-insensitive), deleted too."""
        return self._read("SELECT id, text FROM chat_messages WHERE text LIKE ?", (pattern,))

    def empty_lines(self) -> list[int]:
        """Lines stored without text or icon (#424), deleted ones too."""
        rows = self._read("SELECT id FROM chat_messages WHERE trim(text) = '' AND NOT has_glyphs")
        return [row[0] for row in rows]

    def remove_lines(self, ids: list[int]) -> int:
        """Lines that were never chat (#422) gone for good, and the players only they made
        (no other line, no notes, no verdict). One transaction; returns how many players went."""
        if not ids:
            return 0
        marks = ",".join("?" * len(ids))
        with self._lock:
            conn = self._conn
            try:
                conn.execute("BEGIN")
                players = [row[0] for row in conn.execute(
                    f"SELECT DISTINCT player_id FROM chat_messages WHERE id IN ({marks}) "
                    "AND player_id IS NOT NULL", ids)]  # fmt: skip
                conn.execute(f"DELETE FROM chat_messages WHERE id IN ({marks})", ids)
                gone = 0
                for pid in players:
                    gone += conn.execute(
                        "DELETE FROM players WHERE id = ? AND verdict IS NULL AND "
                        "voice_pick IS NULL AND COALESCE(notes, '') = '' AND NOT EXISTS "
                        "(SELECT 1 FROM chat_messages WHERE player_id = ?)", (pid, pid)
                    ).rowcount  # fmt: skip
                conn.execute("COMMIT")
            except Exception:
                conn.execute("ROLLBACK")
                raise
        return gone

    def lines_with_a_trailing_mark(self) -> list[int]:
        """Typed and system lines ending in "◇", not fixed by hand (#402): to check them once.
        Comms lines (with a hero) keep theirs: their icons are real."""
        rows = self._read(
            "SELECT id FROM chat_messages WHERE hero IS NULL AND edited_at IS NULL AND "
            "deleted_at IS NULL AND rtrim(text) LIKE ? ORDER BY id",
            ("%\u25c7",),
        )
        return [row[0] for row in rows]

    def lines_with_a_mark(self) -> list[int]:
        """Lines with a "◇" anywhere, not fixed by hand (#121): to name their icons."""
        rows = self._read(
            "SELECT id FROM chat_messages WHERE edited_at IS NULL AND deleted_at IS NULL AND "
            "text LIKE ? ORDER BY id",
            ("%\u25c7%",),
        )
        return [row[0] for row in rows]

    def drop_trailing_mark(self, message_id: int, text: str, has_glyphs: bool) -> None:
        """The line without the "◇" the map behind it made (#402), or with its icons named
        (#121); nothing else changes."""
        self._write(
            "UPDATE chat_messages SET text = ?, has_glyphs = ? WHERE id = ? AND edited_at IS NULL",
            (text, int(has_glyphs), message_id),
        )

    def update_message(
        self,
        message_id: int,
        *,
        channel: str,
        text: str,
        speaker_raw: str | None = None,
        hero: str | None = None,
        ocr_confidence: float | None = None,
        flagged: str | None = None,
        role: str | None = None,
        has_glyphs: bool = False,
        player_id: int | None = None,
    ) -> None:
        """A better reading of a stored line (#18); the full-text index follows by trigger.
        A line fixed by hand keeps its text (#227) and its channel (#283); a line marked spicy
        by hand keeps its mark, and Overwatch's [Report] mark stays when a reading missed the
        link (#460). "Nothing to translate" (#567) was said of the old text: a new one drops
        it (SET sees the old row), a translation stays (the same line, the same meaning)."""
        self._write(
            "UPDATE chat_messages SET "
            + "".join(f"{column} = CASE WHEN translation IS NULL AND edited_at IS NULL "
                      f"AND ai_corrected_at IS NULL AND text IS NOT ? THEN NULL ELSE {column} END, "
                      for column in ("translation_from", "translation_to"))
            + "channel = CASE WHEN channel_ocr IS NULL THEN ? ELSE channel END, "  # by hand (#283)
            # the AI's reading of a doubtful line stays too (#637): it read the picture closer
            "speaker_raw = CASE WHEN ai_corrected_at IS NULL AND speaker_ocr IS NULL THEN ? "
            "ELSE speaker_raw END, "
            "hero = ?, "
            "text = CASE WHEN edited_at IS NULL AND ai_corrected_at IS NULL THEN ? ELSE text END, "
            "ocr_confidence = ?, "
            "flagged = CASE WHEN flagged = 'manual' THEN flagged ELSE COALESCE(?, flagged) END, "
            "role = ?, "
            "has_glyphs = CASE WHEN ai_corrected_at IS NULL THEN ? ELSE has_glyphs END, "
            "player_id = CASE WHEN ai_corrected_at IS NULL AND speaker_ocr IS NULL THEN ? "
            "ELSE player_id END "
            "WHERE id = ?",
            (text, text, channel, speaker_raw, hero, text, ocr_confidence, flagged, role,
             int(has_glyphs), player_id, message_id),
        )  # fmt: skip

    def set_translation(self, message_id: int, text: str, source: str | None,
                        target: str, note: str | None = None) -> None:  # fmt: skip
        """DeepL's translation of a line (#470), into `target` ("EN"/"DE"); a plain version of
        slang (#665) has source == target and the AI's word note."""
        self._write(
            "UPDATE chat_messages SET translation = ?, translation_from = ?, translation_to = ?, "
            "translation_note = ? WHERE id = ?",
            (text, source, target, note or None, message_id),
        )

    def set_not_foreign(self, message_id: int, source: str, target: str) -> None:
        """DeepL looked and there's nothing to translate (#567): the line is in `source`, a
        language you read, or came back as it went. Remembered in the translation's own columns
        with no translation, so it's never sent again; a line that has one keeps it."""
        self._write(
            "UPDATE chat_messages SET translation_from = ?, translation_to = ? "
            "WHERE id = ? AND translation IS NULL",
            (source, target, message_id),
        )

    def message(self, message_id: int) -> Message | None:
        rows = self._read(f"SELECT {_MESSAGE_COLUMNS} FROM chat_messages WHERE id = ?",
                          (message_id,))  # fmt: skip
        return Message(*rows[0]) if rows else None

    def is_live(self, message_id: int) -> bool:
        """The line is there and not deleted (#422): nothing new is kept for a deleted one."""
        return bool(self._read("SELECT 1 FROM live_messages WHERE id = ?", (message_id,)))

    def live(self, ids: Iterable[int]) -> dict[int, Message]:
        """These lines as they are stored now, by id; a deleted one isn't in it (#1139)."""
        asked = list(dict.fromkeys(ids))
        found: dict[int, Message] = {}
        for at in range(0, len(asked), 500):  # under SQLite's limit of values in one query
            some = asked[at : at + 500]
            rows = self._read(f"SELECT {_MESSAGE_COLUMNS} FROM live_messages WHERE id IN "
                              f"({','.join('?' * len(some))})", tuple(some))  # fmt: skip
            found |= {row[0]: Message(*row) for row in rows}
        return found

    def messages(self, match_id: int) -> list[Message]:
        rows = self._read(
            f"SELECT {_MESSAGE_COLUMNS} FROM live_messages WHERE match_id = ? ORDER BY ts, id",
            (match_id,),
        )
        return [Message(*row) for row in rows]

    def messages_after(self, message_id: int | None, limit: int = 50) -> list[Message]:
        """Lines stored after this one, oldest first (#469); None: only the newest line's id
        matters, as a start (nothing from before is translated)."""
        if message_id is None:
            rows = self._read(f"SELECT {_MESSAGE_COLUMNS} FROM live_messages "
                              "ORDER BY id DESC LIMIT 1")  # fmt: skip
        else:
            rows = self._read(f"SELECT {_MESSAGE_COLUMNS} FROM live_messages WHERE id > ? "
                              "ORDER BY id LIMIT ?", (message_id, limit))  # fmt: skip
        return [Message(*row) for row in rows]

    def lines_since(self, ts: float) -> list[Message]:
        """Every line stored since `ts`, in any match or none, deleted ones too (#504)."""
        rows = self._read(f"SELECT {_MESSAGE_COLUMNS} FROM chat_messages WHERE ts >= ?", (ts,))
        return [Message(*row) for row in rows]

    def players_with_notes(self) -> int:
        """How many players have notes (#437, the Definition of done counts three)."""
        rows = self._read("SELECT COUNT(*) FROM players WHERE trim(COALESCE(notes, '')) != ''")
        return rows[0][0]

    def match_places(self) -> list[tuple[int, str | None, str | None]]:
        """(id, map, mode) of every match, as stored."""
        return self._read("SELECT id, map, mode FROM matches ORDER BY id")

    def set_match_place(self, match_id: int, map_name: str | None, mode: str | None) -> None:
        self._write("UPDATE matches SET map = ?, mode = ? WHERE id = ?", (map_name, mode, match_id))

    def hand_touched(self, match_id: int) -> set[int]:
        """Lines of a match someone fixed, moved, deleted or flagged by hand: a tidy-up never
        removes them (#432)."""
        rows = self._read(
            "SELECT id FROM chat_messages WHERE match_id = ? AND (edited_at IS NOT NULL OR "
            "channel_ocr IS NOT NULL OR deleted_at IS NOT NULL OR flagged = 'manual')",
            (match_id,),
        )
        return {row[0] for row in rows}

    def match_lines(self, match_id: int) -> list[tuple[Message, bool]]:
        """Every line of a match with whether it was deleted: a tidy-up must not bring a
        deleted line back as "found" (#336)."""
        rows = self._read(
            f"SELECT {_MESSAGE_COLUMNS}, deleted_at IS NOT NULL FROM chat_messages "
            "WHERE match_id = ? ORDER BY ts, id",
            (match_id,),
        )
        return [(Message(*row[:-1]), bool(row[-1])) for row in rows]

    def search(self, text: str, limit: int = 50) -> list[Message]:
        """Full-text search over what was said and who said it, best matches first."""
        if not text.strip():
            return []
        columns = ", ".join(f"m.{c.strip()}" for c in _MESSAGE_COLUMNS.split(","))
        rows = self._read(
            f"SELECT {columns} FROM chat_fts JOIN live_messages m ON m.id = chat_fts.rowid "
            "WHERE chat_fts MATCH ? ORDER BY rank LIMIT ?",
            (_fts_query(text), limit),
        )
        return [Message(*row) for row in rows]

    def find(
        self,
        text: str,
        *,
        channel: str | None = None,
        player_ids: list[int] | None = None,
        since: float | None = None,
        callouts: bool = False,
        limit: int = 100,
    ) -> list[Hit]:
        """Search all chat (#30), newest first. Words match what was said and who said it, also
        as the start of a longer word; empty text with a filter lists everything it lets through.
        Typed lines only, unless `callouts` (comms-wheel lines, #182)."""
        where: list[str] = []
        params: list[object] = []
        if channel:
            where.append("m.channel = ?")
            params.append(channel)
        if player_ids is not None:
            where.append(f"m.player_id IN ({', '.join('?' * len(player_ids))})")
            params.extend(player_ids)
        if since is not None:
            where.append("m.ts >= ?")
            params.append(since)
        columns = ", ".join(f"m.{c.strip()}" for c in _MESSAGE_COLUMNS.split(","))
        place = "mt.id, mt.map"  # mt.id becomes its day and number below (#270, #440)
        if text.strip():
            source = "chat_fts JOIN live_messages m ON m.id = chat_fts.rowid"
            marked = "highlight(chat_fts, 0, char(1), char(2))"
            where.insert(0, "chat_fts MATCH ?")
            params.insert(0, _fts_prefixes(text))
        elif where:
            source, marked = "live_messages m", "m.text"
        else:
            return []
        if not callouts:
            where.append("m.hero IS NULL")
        rows = self._read(
            f"SELECT {columns}, {marked}, {place} FROM {source} "
            f"LEFT JOIN matches mt ON mt.id = m.match_id WHERE {' AND '.join(where)} "
            "ORDER BY m.ts DESC, m.id DESC LIMIT ?",
            (*params, limit),
        )
        n = len(_MESSAGE_COLUMNS.split(","))
        numbers = self.day_numbers({row[n + 1] for row in rows} - {None})
        hits = []
        for row in rows:
            day, number = numbers.get(row[n + 1], (None, None))
            hits.append(Hit(Message(*row[:n]), row[n], day, number, row[n + 2]))
        return hits

    def day_numbers(self, match_ids: set[int]) -> dict[int, tuple[str, int]]:
        """{match id: (its day, its number in that day)} (#440) for every played match of those
        matches' days, empty matches not counted (#270). One query for a whole search or profile."""
        if not match_ids:
            return {}
        rows = self._read(
            f"SELECT m.id, {_day('m')} FROM matches m WHERE {_day('m')} IN (SELECT {_day('t')} "
            f"FROM matches t WHERE t.id IN ({', '.join('?' * len(match_ids))})) "
            f"AND {_played('m')} ORDER BY 2, m.started_at, m.id",
            tuple(match_ids),
        )
        numbers: dict[int, tuple[str, int]] = {}
        counts: dict[str, int] = {}
        for match_id, day in rows:
            counts[day] = counts.get(day, 0) + 1
            numbers[match_id] = (day, counts[day])
        return numbers

    # Export (#69) -------------------------------------------------------------------------------

    def all_sessions(self) -> list[tuple[int, float, float | None]]:
        return self._read("SELECT id, started_at, ended_at FROM sessions ORDER BY id")

    def all_matches(self) -> list[tuple]:
        """(id, session_id, started, ended, outcome, map, mode, source, loved_at, queue_source),
        play order."""
        return self._read(
            "SELECT id, session_id, started_at, ended_at, outcome, map, mode, source, loved_at, "
            "queue_source "
            f"FROM matches m WHERE {_played('m')} ORDER BY session_id, started_at, id"
        )

    def messages_outside_matches(self) -> list[Message]:
        rows = self._read(
            f"SELECT {_MESSAGE_COLUMNS} FROM live_messages WHERE match_id IS NULL ORDER BY ts, id"
        )
        return [Message(*row) for row in rows]

    def all_gaps(self) -> list[tuple[float, float | None, str]]:
        return self._read("SELECT started_at, ended_at, reason FROM capture_gaps ORDER BY id")

    # Capture gaps (#75) -----------------------------------------------------------------------

    def open_gap(self, ts: float, reason: str) -> int:
        return self._write(
            "INSERT INTO capture_gaps (started_at, reason) VALUES (?, ?)", (ts, reason)
        )

    def close_gap(self, gap_id: int, ts: float) -> None:
        self._write("UPDATE capture_gaps SET ended_at = ? WHERE id = ?", (ts, gap_id))

    def close_open_gaps(self) -> int:
        """At start, before capture (#463): a gap still open is from a run that was killed (a pause
        or broken capture at shutdown, a power cut). It ends at the last thing recorded after it
        began, else where it began: open, it overlapped every later match. Returns how many."""
        last = (
            "MAX(started_at, COALESCE((SELECT MAX(ts) FROM chat_messages), 0), "
            "COALESCE((SELECT MAX(COALESCE(ended_at, started_at)) FROM matches), 0), "
            "COALESCE((SELECT MAX(COALESCE(ended_at, started_at)) FROM sessions), 0))"
        )
        rows = self._read("SELECT COUNT(*) FROM capture_gaps WHERE ended_at IS NULL")
        if rows[0][0]:
            self._write(f"UPDATE capture_gaps SET ended_at = {last} WHERE ended_at IS NULL")
        return rows[0][0]

    def gaps_between(self, start: float, end: float) -> list[tuple[float, float | None, str]]:
        """(started, ended, reason) of every gap overlapping (start, end); None = still open.
        Touching doesn't count: a pause that ends as the next match starts left no hole in it."""
        return self._read(
            "SELECT started_at, ended_at, reason FROM capture_gaps "
            "WHERE started_at < ? AND (ended_at IS NULL OR ended_at > ?) ORDER BY started_at, id",
            (end, start),
        )

    # Overview -------------------------------------------------------------------------------

    def stats(self) -> Stats:
        (row,) = self._read(
            "SELECT (SELECT COUNT(*) FROM live_messages), (SELECT COUNT(*) FROM sessions), "
            f"(SELECT COUNT(*) FROM matches m WHERE {_played('m')}), "
            f"(SELECT COUNT(*) FROM players), (SELECT {_YAPS} FROM live_messages c)"
        )
        return Stats(*row)


GUESSED = "previous"  # matches.queue_source of a mode taken from the match before (#554)
# A match's mode as read, a guess counting as none (#554): repairs and rounds trust no guess.
_READ_MODE = "CASE WHEN {0}.queue_source = 'previous' THEN NULL ELSE {0}.mode END"


def _queue_source(mode: str | None, guessed: bool) -> str | None:
    """matches.queue_source (#554): how the mode is known."""
    return None if mode is None else GUESSED if guessed else "read"
