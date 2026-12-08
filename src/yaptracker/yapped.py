"""YAPPED (#705): your year in yaps. Every number a slide shows is worked out here.

Read-only, on its own connection, so it can run in a background thread while the app writes.
The rules (what a typed yap is, where a day ends, which words count) are in docs/yapped.md,
section 2; a number whose source is empty stays None or 0 and its slide is skipped.
"""

import re
import sqlite3
import statistics
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import quote

from yaptracker import days, game_lists

TYPED = "hero IS NULL AND channel != 'system'"  # chat somebody wrote (repo.player_messages)
WHEEL = "hero IS NOT NULL"  # a comms-wheel line ("Hello!")
HELLO_BACK_S = 20  # a hello from someone else this soon after yours is an answer (an estimate)
MIN_MAP_DECIDED = 8  # a map is cursed or lucky only after this many matches with a result
# English and German function words: never a word of the year. Chat words (gg, lol) do count.
_STOP = (
    "a an the and or but if so to of in on at for with from by as is are was were be been am i "
    "you he she it we they me my your our their this that these those there here not no yes do "
    "does did have has had will would can could should just very too also what who how why when "
    "where which than then them his her its im dont u ur r ya oh ok okay ich du er sie es wir "
    "ihr der die das ein eine und oder aber nicht ist bin bist sind war mit auf für von zu den "
    "dem des ja nein was wie wo wer auch nur noch schon mal"
)
STOP_WORDS = frozenset(_STOP.split())
_ICON = re.compile(r"\[icon:[^\]]*\]")
_WORD = re.compile(r"[^\W\d_]+")
_REPEATS = re.compile(r"(.)\1+")
_GREETINGS = frozenset(re.findall(r"\w+", "hi hey helo halo yo hola moin sup heya hai"))  # keys


def words(text: str) -> list[str]:
    """The words of a yap, lower case: runs of letters, without icons and apostrophes."""
    return _WORD.findall(_ICON.sub(" ", text).lower().replace("'", "").replace("’", ""))


def word_key(word: str) -> str:
    """ "funnn" and "fun" are one word: every repeated letter collapses ("uwwu" = "uwu")."""
    return _REPEATS.sub(r"\1", word)


def _day(column: str = "ts") -> str:
    """SQL: the day of a moment as days.day_of sees it (an evening ends at 05:00)."""
    return f"date({column}, 'unixepoch', 'localtime', '-{days.CUT_H} hours')"


@dataclass(frozen=True)
class Yapped:
    """A year's numbers. "My" is role = 'me'; everything is limited to the year."""

    year: int
    first_day: str | None = None  # '2026-10-01'
    last_day: str | None = None
    days_tracked: int = 0  # from the first day to the last, both counted
    evenings: int = 0  # days with any line
    played_matches: int = 0
    decided_matches: int = 0  # victory or defeat: the only ones in a win rate
    victories: int = 0
    my_typed: int = 0
    my_words: int = 0
    my_wheel: int = 0
    my_typed_matches: int = 0  # matches I wrote in
    speakers: int = 0  # everybody who typed, me included
    my_rank: int = 0  # by typed yaps among them; 0 without a yap
    top_words: tuple[tuple[str, int], ...] = ()  # up to 5 (spelling, times)
    hours: tuple[int, ...] = (0,) * 24  # my typed yaps per local hour
    latest_clock: str | None = None  # '01:34': the latest yap of a night, else of a day
    my_hellos: int = 0  # the wheel's Hello! by me
    hello_answered: int = 0
    hero_lines: int = 0  # my wheel lines with a hero the game lists know
    top_hero: str | None = None
    top_hero_lines: int = 0
    matches_with_map: int = 0
    top_maps: tuple[tuple[str, int], ...] = ()  # up to 3 (map, matches)
    cursed_map: tuple[str, int, int] | None = None  # (map, wins, decided): the lowest win rate
    lucky_map: tuple[str, int, int] | None = None  # the highest
    yap_median: float = 0.0  # my typed yaps in a decided match, the median
    chatty: tuple[int, int] = (0, 0)  # (matches, wins) where I yapped more than that
    quiet: tuple[int, int] = (0, 0)  # the rest

    @property
    def my_top_percent(self) -> float:
        """ "Top 0.1 %" of the yappers in your own database."""
        if not (self.my_rank and self.speakers):
            return 100.0
        return max(0.1, round(100 * self.my_rank / self.speakers, 1))

    @property
    def peak_hour(self) -> int:
        """The busiest hour; of two equally busy ones the later."""
        return max(range(24), key=lambda h: (self.hours[h], h))

    @property
    def peak_share(self) -> float:
        return self.hours[self.peak_hour] / self.my_typed if self.my_typed else 0.0

    @property
    def night_share(self) -> float:
        """Yaps from 23:00 to 04:59."""
        night = sum(self.hours[h] for h in (23, 0, 1, 2, 3, 4))
        return night / self.my_typed if self.my_typed else 0.0

    @property
    def hello_unanswered(self) -> int:
        return self.my_hellos - self.hello_answered


class _Year:
    """One connection, one year: `{lines}` and `{matches}` in a query are the year's window."""

    def __init__(self, conn: sqlite3.Connection, year: int) -> None:
        self._conn = conn
        window = f"BETWEEN '{int(year)}-01-01' AND '{int(year)}-12-31'"
        self._window = {
            "lines": f"{_day('l.ts')} {window}",
            "matches": f"{_day('m.started_at')} {window} AND (m.outcome IS NOT NULL OR EXISTS "
                       "(SELECT 1 FROM live_messages pl WHERE pl.match_id = m.id))",
            "typed": "l.hero IS NULL AND l.channel != 'system'",
            "wheel": "l.hero IS NOT NULL",
        }  # fmt: skip

    def __call__(self, sql: str, *params) -> list[tuple]:
        return self._conn.execute(sql.format(**self._window), params).fetchall()


def _span(q: _Year) -> dict:
    first, last, evenings = q(
        f"SELECT min({_day('l.ts')}), max({_day('l.ts')}), count(DISTINCT {_day('l.ts')}) "
        "FROM live_messages l WHERE {lines}"
    )[0]
    tracked = q("SELECT julianday(?) - julianday(?) + 1", last, first)[0][0] if first else 0
    played, decided, won = q(
        "SELECT count(*), coalesce(sum(m.outcome IN ('victory', 'defeat')), 0), "
        "coalesce(sum(m.outcome = 'victory'), 0) FROM matches m WHERE {matches}"
    )[0]
    return {"first_day": first, "last_day": last, "evenings": evenings,
            "days_tracked": int(tracked), "played_matches": played, "decided_matches": decided,
            "victories": won}  # fmt: skip


def _mine(q: _Year) -> tuple[dict, list[tuple]]:
    """My typed yaps as (text, 'HH:MM', match) in order, and what is counted straight off them."""
    mine = q(
        "SELECT l.text, strftime('%H:%M', l.ts, 'unixepoch', 'localtime'), l.match_id "
        "FROM live_messages l WHERE {lines} AND {typed} AND l.role = 'me' ORDER BY l.ts, l.id"
    )
    wheel = q("SELECT count(*) FROM live_messages l WHERE {lines} AND {wheel} AND l.role = 'me'")
    speakers = q(
        "SELECT coalesce(l.role, 'p' || l.player_id, 's' || l.speaker_raw), count(*) "
        "FROM live_messages l WHERE {lines} AND {typed} GROUP BY 1"
    )
    hours = [0] * 24
    for _, clock, _ in mine:
        hours[int(clock[:2])] += 1
    night = [clock for _, clock, _ in mine if clock < f"{days.CUT_H:02d}:00"]
    return {
        "my_typed": len(mine),
        "my_words": sum(text.count(" ") + 1 for text, _, _ in mine),
        "my_wheel": wheel[0][0],
        "my_typed_matches": len({match for _, _, match in mine if match}),
        "speakers": len(speakers),
        "my_rank": 1 + sum(1 for _, n in speakers if n > len(mine)) if mine else 0,
        "hours": tuple(hours),
        "latest_clock": max(night or [clock for _, clock, _ in mine], default=None),
    }, mine


def top_words(texts: list[str], limit: int = 5) -> tuple[tuple[str, int], ...]:
    """The words written most, as (most common spelling, times). Not counted: one letter as
    written (so "gg" counts, though its key is "g") and stop words. Equal counts: the word in
    more yaps first, then by alphabet."""
    count: Counter[str] = Counter()
    lines: Counter[str] = Counter()
    spelling: defaultdict[str, Counter[str]] = defaultdict(Counter)
    for text in texts:
        keys = set()
        for word in words(text):
            key = word_key(word)
            if len(word) < 2 or word in STOP_WORDS or key in STOP_WORDS:
                continue
            count[key] += 1
            spelling[key][word] += 1
            keys.add(key)
        lines.update(keys)
    top = sorted(count, key=lambda k: (-count[k], -lines[k], k))[:limit]
    return tuple((min(spelling[k], key=lambda w: (-spelling[k][w], w)), count[k]) for k in top)


def _hellos(q: _Year) -> dict:
    """My Hello! on the wheel, and how many got one back: in the same match, within
    HELLO_BACK_S, somebody else's wheel Hello! or a typed line that starts with a greeting."""
    rows = q(
        "SELECT l.match_id, l.ts, l.role, l.hero IS NOT NULL, l.text FROM live_messages l "
        "WHERE {lines} AND l.channel != 'system' ORDER BY l.ts, l.id"
    )
    mine, others = [], defaultdict(list)
    for match, ts, role, wheel, text in rows:
        if wheel:
            hello = text.startswith(("Hello!", "Hallo!"))
        else:
            first = words(text)[:1]
            hello = bool(first) and word_key(first[0]) in _GREETINGS
        if hello and wheel and role == "me":
            mine.append((match, ts))
        elif hello and role != "me" and match is not None:
            others[match].append(ts)
    answered = sum(
        1 for match, ts in mine if any(0 < other - ts <= HELLO_BACK_S for other in others[match])
    )
    return {"my_hellos": len(mine), "hello_answered": answered}


def _hero(q: _Year) -> dict:
    """The hero I spoke as on the wheel. The column holds misreads: only known heroes count."""
    heroes: Counter[str] = Counter()
    for read, n in q(
        "SELECT l.hero, count(*) FROM live_messages l "
        "WHERE {lines} AND {wheel} AND l.role = 'me' GROUP BY 1"
    ):
        known = game_lists.hero(read)
        if known:
            heroes[known] += n
    if not heroes:
        return {}
    top = min(heroes, key=lambda h: (-heroes[h], h))
    return {"hero_lines": sum(heroes.values()), "top_hero": top, "top_hero_lines": heroes[top]}


def _maps(q: _Year) -> dict:
    maps = [
        (game_lists.display(name), n, decided, won)
        for name, n, decided, won in q(
            "SELECT m.map, count(*), coalesce(sum(m.outcome IN ('victory', 'defeat')), 0), "
            "coalesce(sum(m.outcome = 'victory'), 0) FROM matches m "
            "WHERE {matches} AND m.map IS NOT NULL GROUP BY 1"
        )
    ]
    rated = [(name, won, decided) for name, _, decided, won in maps if decided >= MIN_MAP_DECIDED]
    return {
        "matches_with_map": sum(n for _, n, _, _ in maps),
        "top_maps": tuple((m[0], m[1]) for m in sorted(maps, key=lambda m: (-m[1], m[0]))[:3]),
        "cursed_map": min(rated, key=lambda m: (m[1] / m[2], -m[2], m[0]), default=None),
        "lucky_map": min(rated, key=lambda m: (-m[1] / m[2], -m[2], m[0]), default=None),
    }  # fmt: skip


def _win_vs_yap(q: _Year) -> dict:
    """Decided matches split at the median of my typed yaps: more than that is chatty."""
    matches = q(
        "SELECT m.outcome = 'victory', (SELECT count(*) FROM live_messages l "
        "WHERE l.match_id = m.id AND l.role = 'me' AND {typed}) FROM matches m "
        "WHERE {matches} AND m.outcome IN ('victory', 'defeat')"
    )
    if not matches:
        return {}
    median = statistics.median(n for _, n in matches)
    chatty = [won for won, n in matches if n > median]
    quiet = [won for won, n in matches if n <= median]
    return {"yap_median": float(median), "chatty": (len(chatty), sum(chatty)),
            "quiet": (len(quiet), sum(quiet))}  # fmt: skip


def compute(db: Path, year: int) -> Yapped:
    """The year's numbers from the database file, read-only."""
    # quoted: a "#" or "?" in the data folder's path would cut the address short
    conn = sqlite3.connect(f"file:{quote(db.as_posix(), safe='/:')}?mode=ro", uri=True)
    try:
        q = _Year(conn, year)
        counted, mine = _mine(q)
        return Yapped(
            year=year,
            **_span(q),
            **counted,
            top_words=top_words([text for text, _, _ in mine]),
            **_hellos(q),
            **_hero(q),
            **_maps(q),
            **_win_vs_yap(q),
        )
    finally:
        conn.close()
