"""YAPPED (#705): your year in yaps. Every number a slide shows is worked out here.

Read-only, on its own connection, so it can run in a background thread while the app writes.
The rules (what a typed yap is, where a day ends, which words count) are in docs/yapped.md,
section 2; a number whose source is empty stays None or 0 and its slide is skipped.
"""

import re
import sqlite3
import statistics
from collections import Counter, defaultdict
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import NamedTuple
from urllib.parse import quote

from yaptracker import days, game_lists, hero_switches
from yaptracker.glyphs import unnamed
from yaptracker.parser import UNREADABLE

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
_GG = re.compile(r"(?i)(?<![^\W\d_])g+g+(s|wp|ez)?(?![^\W\d_])")  # gg, ggs, GGWP, ggez as a word
_CUTE = re.compile(r"uwu|owo|nya|(he){2,}|rawr")  # a whole word key; plus :3 and >w<
_CUTE_FACE = re.compile(r"(?<!\d):3(?!\d)|>w<", re.IGNORECASE)  # no clock, no score
_LETTER = re.compile(r"[^\W\d_]")
SAME_SWITCH_S = 20  # one switch read twice (the system line and inside a yap) counts once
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
class Person:
    """A stranger on a slide."""

    player_id: int
    name: str
    verdict: str | None
    together: int  # matches with a line of theirs
    yaps: int  # typed
    # The first line of your note about them, cut short; "" without one. It may hold a name:
    # it is shown only where their name is, and never leaves the app (#754).
    note: str = ""


@dataclass(frozen=True)
class Loudest:
    """The match where the most people typed (#754), among those with LOUDEST_MIN typed yaps."""

    match_id: int
    yaps: int
    yappers: int  # who typed in it: the number it was picked by
    minutes: float | None  # None while it has no end
    outcome: str | None
    map: str | None
    line_ids: tuple[int, ...]  # its typed lines in order, for their pictures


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
    share_word: tuple[str, int] | None = None  # the first of them that is nobody's name
    nameless_words: tuple[tuple[str, int], ...] = ()  # all of them that are nobody's name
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
    crew_typed: int = 0
    my_gg: int = 0  # typed yaps with a gg
    crew_gg: int = 0
    my_gg_matches: int = 0  # matches with a typed gg of mine
    cute_lines: int = 0  # my yaps with uwu, :3, hehe...
    caps_lines: int = 0  # MY YAPS IN CAPITALS (4 letters or more)
    first_yap_id: int | None = None
    last_yap_id: int | None = None
    # Strangers: players with a line this year who are neither me nor crew.
    yappers_met: int = 0
    returners: int = 0  # met in 2 matches or more
    met_once: int = 0
    reunions: int = 0  # every match with somebody after the first one
    verdicts: tuple[tuple[str, int], ...] = ()  # (verdict, strangers), by verdict
    podium: tuple[Person, ...] = ()  # up to 3: Besties first, by matches together
    nopes: tuple[Person, ...] = ()  # verdict avoid, the newest first
    spicy_lines: int = 0  # Overwatch offered its Report link
    loudest: Loudest | None = None
    foreign_lines: int = 0  # translated from another language
    languages_heard: int = 0
    endorsed: int = 0
    endorsements_received: int = 0
    switches: int = 0  # hero switches seen
    most_left_hero: str | None = None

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
    """My typed yaps as (text, 'HH:MM', match, id) in order, and what is counted straight off
    them."""
    mine = q(
        "SELECT l.text, strftime('%H:%M', l.ts, 'unixepoch', 'localtime'), l.match_id, l.id "
        "FROM live_messages l WHERE {lines} AND {typed} AND l.role = 'me' ORDER BY l.ts, l.id"
    )
    wheel = q("SELECT count(*) FROM live_messages l WHERE {lines} AND {wheel} AND l.role = 'me'")
    speakers = q(
        "SELECT coalesce(l.role, 'p' || l.player_id, 's' || l.speaker_raw), count(*) "
        "FROM live_messages l WHERE {lines} AND {typed} GROUP BY 1"
    )
    hours = [0] * 24
    for _, clock, _, _ in mine:
        hours[int(clock[:2])] += 1
    night = [clock for _, clock, _, _ in mine if clock < f"{days.CUT_H:02d}:00"]
    return {
        "my_typed": len(mine),
        "my_words": sum(text.count(" ") + 1 for text, _, _, _ in mine),
        "my_wheel": wheel[0][0],
        "my_typed_matches": len({match for _, _, match, _ in mine if match}),
        "speakers": len(speakers),
        "my_rank": 1 + sum(1 for _, n in speakers if n > len(mine)) if mine else 0,
        "hours": tuple(hours),
        "latest_clock": max(night or [clock for _, clock, _, _ in mine], default=None),
        "my_gg": sum(1 for text, _, _, _ in mine if _GG.search(text)),
        "my_gg_matches": len({m for text, _, m, _ in mine if m and _GG.search(text)}),
        "cute_lines": sum(1 for text, _, _, _ in mine if is_cute(text)),
        "caps_lines": sum(1 for text, _, _, _ in mine if is_caps(text)),
        "first_yap_id": mine[0][3] if mine else None,
        "last_yap_id": mine[-1][3] if mine else None,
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


_NAMED = re.compile(r"\[([^\]]+)\]|You endorsed (.+?)!|\bto ([^\s:(]+) \(")
# the game's rows with a name but no brackets; the "!" may be lost
_GAME_ROW = re.compile(r"You endorsed (.+?)[!.\s]*$|(\S+)['\u2019]s group wants to stay as a team")


def row_names(message) -> list[str]:
    """The names a stored row has besides who typed it (#817): in every kind of row the game
    writes (`parser._NAMED_SYSTEM`, `_NAMELESS_SYSTEM`), whom a wheel line is to, and a hero
    switch, which old lines have glued onto the end of a yap. The one reader of them: Hide
    names in a snap or clip and `names` below both ask here (#858)."""
    said, system = unnamed(message.text), message.channel == "system"  # an icon's tag is no name
    found = [message.speaker_raw or ""] if system else []
    if switch := hero_switches.find(said):
        found.append(switch.name)
    if system or getattr(message, "hero", None):
        said = said.replace(" switched to ", " ")  # "to Ashe (was Sierra)": a hero, nobody
        found += [name for names in _NAMED.findall(said) for name in names]
    if system and (row := _GAME_ROW.match(said)):
        # "X! 0": the "!" is there and junk was read after it; `_NAMED` has the name already
        found += [name for name in row.groups() if name and "!" not in name]
    names = (name.strip() for name in found)
    return [name for name in names if name and name.casefold() not in ("you", UNREADABLE)]


class _Row(NamedTuple):
    """What `row_names` reads of a stored row."""

    channel: str
    speaker_raw: str | None
    hero: str | None
    text: str


def names(conn: sqlite3.Connection) -> set[str]:
    """Every name anybody has here, casefolded: a speaker of any year, a player, an alias, and
    names only the game's own rows hold (`row_names`)."""
    known = {name.casefold() for (name,) in conn.execute(
        "SELECT speaker_raw FROM chat_messages WHERE speaker_raw IS NOT NULL "
        "UNION SELECT display_name FROM players UNION SELECT alias FROM player_aliases"
    ) if name}  # fmt: skip
    # the game's rows, the wheel's, and yaps an old hero switch may be glued onto
    for row in conn.execute(
        "SELECT channel, speaker_raw, hero, text FROM chat_messages "
        "WHERE channel = 'system' OR hero IS NOT NULL OR text LIKE '% switched to %'"
    ):
        channel, speaker, hero, text = row
        known.update(n.casefold() for n in row_names(_Row(channel, speaker, hero, text or "")))
    known.discard("you")  # nobody: a speaker or alias read as "You" would drop every line with it
    return known


def name_key(text: str) -> str:
    """A name or word without what people add to it: letters only, repeats collapsed
    ("PixelPandaaa", "pixel_panda99" and "Pixel Panda" are one)."""
    return word_key("".join(ch for ch in text.casefold() if ch.isalpha()))


def _no_name(conn: sqlite3.Connection,
             top: tuple[tuple[str, int], ...]) -> tuple[tuple[str, int], ...]:  # fmt: skip
    """The top words that leave the app (the share picture, the AI encore): only those that
    aren't a name, so no name gets out by being typed a lot."""
    known = {name_key(name) for name in names(conn)}
    return tuple(found for found in top if name_key(found[0]) not in known)


def is_cute(text: str) -> bool:
    if _CUTE_FACE.search(text):
        return True
    return any(_CUTE.fullmatch(word_key(w)) for w in words(text))


def is_caps(text: str) -> bool:
    """4 letters or more and none of them small. Icons aren't letters, "ß" has no capital,
    and letters without a case (Chinese, Arabic) are not shouting."""
    letters = _LETTER.findall(_ICON.sub(" ", text))
    return (len(letters) >= 4 and any(c.isupper() for c in letters)
            and not any(c.islower() and c != "ß" for c in letters))  # fmt: skip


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


def _crew(q: _Year) -> dict:
    texts = [t for (t,) in q("SELECT l.text FROM live_messages l "
                             "WHERE {lines} AND {typed} AND l.role = 'crew'")]  # fmt: skip
    return {"crew_typed": len(texts), "crew_gg": sum(1 for t in texts if _GG.search(t))}


NOTE_CHARS = 28  # the note's first line under a name on the podium: what fits on a step


def note_line(note: str | None) -> str:
    """The first line of a note that has text, cut at a word to NOTE_CHARS; "" when there is
    none."""
    line = next((part.strip() for part in (note or "").splitlines() if part.strip()), "")
    if len(line) <= NOTE_CHARS:
        return line
    return line[: NOTE_CHARS - 1].rsplit(" ", 1)[0].rstrip(" ,;:-") + "\u2026"


def _traded(q: _Year) -> dict[int, int]:
    """Lines traded with me, per player (#754): in every match where both of us typed, the
    smaller of their typed lines and mine (an exchange takes two), summed over those matches."""
    return dict(q(
        "WITH mine AS (SELECT l.match_id, count(*) AS n FROM live_messages l "
        "WHERE {lines} AND {typed} AND l.role = 'me' AND l.match_id IS NOT NULL GROUP BY 1), "
        "theirs AS (SELECT l.player_id, l.match_id, count(*) AS n FROM live_messages l "
        "WHERE {lines} AND {typed} AND l.player_id IS NOT NULL AND l.match_id IS NOT NULL "
        "GROUP BY 1, 2) "
        "SELECT t.player_id, sum(min(t.n, m.n)) FROM theirs t JOIN mine m USING (match_id) "
        "GROUP BY 1"
    ))  # fmt: skip


def _people(q: _Year) -> dict:
    """Strangers: who came back, the verdicts, the podium and the Nope wall. `together` counts
    the matches with a line of theirs, wheel lines too."""
    rows = q(
        "SELECT p.id, p.display_name, p.verdict, count(DISTINCT l.match_id), "
        "sum({typed}), p.first_seen, p.last_seen, p.notes FROM live_messages l "
        "JOIN players p ON p.id = l.player_id WHERE {lines} AND l.player_id NOT IN "
        "(SELECT r.player_id FROM live_messages r WHERE r.role IS NOT NULL "
        "AND r.player_id IS NOT NULL) GROUP BY p.id"
    )
    people = [(Person(*row[:5], note=note_line(row[7])), row[5] or 0.0, row[6] or 0.0)
              for row in rows]  # fmt: skip
    traded = _traded(q)

    def ranked(verdict: str) -> list[Person]:
        """Most matches together first; among equals (#754) the ones you wrote a note about,
        then the ones you traded the most lines with, then the most yaps, met first, id."""
        of = [(p, first) for p, first, _ in people if p.verdict == verdict]
        return [p for p, _ in sorted(of, key=lambda x: (
            -x[0].together, not x[0].note, -traded.get(x[0].player_id, 0), -x[0].yaps, x[1],
            x[0].player_id))]  # fmt: skip

    besties = ranked("friend")
    nopes = sorted((x for x in people if x[0].verdict == "avoid"),
                   key=lambda x: (-x[2], x[0].player_id))  # fmt: skip
    return {
        "yappers_met": len(people),
        "returners": sum(1 for p, _, _ in people if p.together >= 2),
        "met_once": sum(1 for p, _, _ in people if p.together <= 1),  # 0: only outside a match
        "reunions": sum(max(0, p.together - 1) for p, _, _ in people),
        "verdicts": tuple(sorted(Counter(p.verdict for p, _, _ in people if p.verdict).items())),
        "podium": tuple((besties if len(besties) >= 3 else besties + ranked("fun"))[:3]),
        "nopes": tuple(p for p, _, _ in nopes),
    }


LOUDEST_MIN = 20  # typed yaps a match needs to be the loudest: enough lines to scroll by


def _loudest(q: _Year) -> Loudest | None:
    """The match where the most different people typed (#754): a full lobby talking beats two
    people with a lot to say to each other. You and your crew count, the wheel doesn't; ties go
    to more typed yaps, then the earlier match. Only a match with LOUDEST_MIN typed yaps."""
    top = q(
        "SELECT m.id, count(*), count(DISTINCT coalesce(l.role, 'p' || l.player_id, "
        "'s' || l.speaker_raw)), (m.ended_at - m.started_at) / 60.0, m.outcome, m.map "
        "FROM live_messages l JOIN matches m ON m.id = l.match_id "
        "WHERE {matches} AND {typed} GROUP BY m.id HAVING count(*) >= ? "
        "ORDER BY 3 DESC, 2 DESC, m.started_at, m.id LIMIT 1",
        LOUDEST_MIN,
    )
    if not top:
        return None
    match_id, yaps, yappers, minutes, outcome, map_name = top[0]
    ids = q("SELECT l.id FROM live_messages l WHERE l.match_id = ? AND {typed} "
            "ORDER BY l.ts, l.id", match_id)  # fmt: skip
    return Loudest(match_id, yaps, yappers, minutes, outcome,
                   game_lists.display(map_name) if map_name else None,
                   tuple(i for (i,) in ids))  # fmt: skip


def _odds(q: _Year) -> dict:
    """Spicy lines, languages, endorsements, hero switches."""
    spicy, foreign, languages, endorsed, received = q(
        "SELECT coalesce(sum(l.flagged = 'overwatch'), 0), "
        "coalesce(sum(l.translation IS NOT NULL AND l.translation_from != l.translation_to), 0), "
        "count(DISTINCT CASE WHEN l.translation IS NOT NULL "
        "AND l.translation_from != l.translation_to THEN l.translation_from END), "
        "coalesce(sum(l.channel = 'system' AND l.text LIKE 'You endorsed %'), 0), "
        "coalesce(sum(l.channel = 'system' AND l.text LIKE 'Endorsement Received%'), 0) "
        "FROM live_messages l WHERE {lines}"
    )[0]
    like = "LIKE '%switched to %(was %'"  # as repo.switch_lines
    left: Counter[str] = Counter()
    last: dict[tuple, float] = {}
    for match, ts, text in q(
        f"SELECT l.match_id, l.ts, CASE WHEN l.text {like} THEN l.text ELSE l.original_text END "
        f"FROM live_messages l WHERE {{lines}} AND (l.text {like} OR l.original_text {like}) "
        "ORDER BY l.ts, l.id"
    ):
        switch = hero_switches.find(text)
        if switch is None:
            continue
        key = (match, switch.name.lower(), switch.to, switch.was)
        if ts - last.get(key, float("-inf")) > SAME_SWITCH_S:
            left[switch.was] += 1
        last[key] = ts
    return {
        "spicy_lines": spicy, "foreign_lines": foreign, "languages_heard": languages,
        "endorsed": endorsed, "endorsements_received": received,
        "switches": sum(left.values()),
        "most_left_hero": min(left, key=lambda h: (-left[h], h), default=None),
    }  # fmt: skip


# Personality cards (docs/yapped.md, section 5): each has a share of the year and a bar.
# score = share / bar, at most 3; the highest score from 1 up wins, the earlier card on a tie.
CARDS = ("uwu", "gg", "hello", "one_trick", "night", "translator", "caps", "silent")
CERTIFIED, FRESH = "certified", "fresh"  # nothing stands out; a tiny database
MAX_SCORE = 3.0
MIN_TYPED = 50  # a chat habit is never read off a handful of yaps


def _share(part: float, whole: float) -> float:
    return part / whole if whole else 0.0


def card_scores(y: Yapped) -> dict[str, float]:
    chat = y.my_typed >= MIN_TYPED
    scores = {
        "uwu": _share(y.cute_lines, y.my_typed) / 0.10 if chat else 0.0,
        "gg": _share(y.my_gg_matches, y.my_typed_matches) / 0.50 if chat else 0.0,
        "hello": _share(y.my_wheel, y.my_wheel + y.my_typed) / 0.50 if chat else 0.0,
        "one_trick": (_share(y.top_hero_lines, y.hero_lines) / 0.90
                      if chat and y.hero_lines >= 50 else 0.0),
        "night": y.night_share / 0.25 if chat else 0.0,
        "translator": (_share(y.foreign_lines, y.played_matches) / 0.05
                       if chat and y.languages_heard >= 3 else 0.0),
        "caps": _share(y.caps_lines, y.my_typed) / 0.10 if chat else 0.0,
        # under 1 yap a match; no yap at all is as silent as it gets
        "silent": ((_share(y.played_matches, y.my_typed) if y.my_typed else MAX_SCORE)
                   if y.played_matches >= 20 else 0.0),
    }  # fmt: skip
    # not rounded: 0.996 is under the bar, and the higher of two close scores wins
    return {card: min(MAX_SCORE, scores[card]) for card in CARDS}


def is_fresh(y: Yapped) -> bool:
    """Too little to say anything about: the show is the short version."""
    return y.played_matches < 5 or y.my_typed + y.my_wheel < 30


def card(y: Yapped) -> str:
    """The one card a database gets, always."""
    if is_fresh(y):
        return FRESH
    scores = card_scores(y)
    best = max(CARDS, key=lambda c: (scores[c], -CARDS.index(c)))
    return best if scores[best] >= 1 else CERTIFIED


def _heard_enough(y: Yapped) -> bool:
    """The languages slide's own skip rule; The Translator's guard always meets it."""
    return y.languages_heard >= 3


# The show, in order (docs/yapped.md, section 4): each slide with what makes its data too thin.
_SLIDES: tuple[tuple[str, Callable[[Yapped], bool]], ...] = (
    ("opener", lambda y: True),
    ("total_yaps", lambda y: y.my_typed >= 50),
    ("top_percent", lambda y: y.speakers >= 20 and y.my_rank > 0),
    ("word_of_year", lambda y: bool(y.top_words) and y.top_words[0][1] >= 10),
    ("yap_clock", lambda y: y.my_typed >= 100),
    ("hello_counter", lambda y: y.my_hellos >= 20),
    ("main_hero", lambda y: y.hero_lines >= 50),
    ("map_of_yaps", lambda y: y.matches_with_map >= 20),
    ("win_vs_yap", lambda y: y.decided_matches >= 40 and min(y.chatty[0], y.quiet[0]) >= 15),
    ("crew_chemistry", lambda y: y.crew_typed >= 20),
    ("bestie_podium", lambda y: len(y.podium) >= 3),
    ("look_whos_back", lambda y: y.returners >= 3),
    # The Translator's own slide (#754): always in for that card, here among the people and not
    # right before the reveal (it would give the card away). For every other card a reserve.
    ("languages", lambda y: card(y) == "translator" and _heard_enough(y)),
    ("nope_wall", lambda y: bool(y.nopes)),
    ("chattiest_match", lambda y: y.loudest is not None),  # it has LOUDEST_MIN yaps
)
# Only shown while fewer than MIN_SLIDES are left, in this order, right before the card.
# A reserve already in the show (The Translator's languages) isn't shown twice.
_RESERVES: tuple[tuple[str, Callable[[Yapped], bool]], ...] = (
    ("endorse_ledger", lambda y: y.endorsed >= 20),
    ("switch_aholics", lambda y: y.switches >= 20),
    ("languages", _heard_enough),
    ("first_and_last", lambda y: y.my_typed >= 2),
)
_ENDING = ("personality", "encore", "share_card")
MIN_SLIDES = 13  # with the card, the encore and the share picture


def slides(y: Yapped) -> list[str]:
    """The slides this year has enough data for, in show order."""
    if is_fresh(y):
        return ["opener", *_ENDING]
    show = [key for key, enough in _SLIDES if enough(y)]
    for key, enough in _RESERVES:
        if len(show) + len(_ENDING) >= MIN_SLIDES:
            break
        if enough(y) and key not in show:
            show.append(key)
    return [*show, *_ENDING]


def open_read_only(db: Path) -> sqlite3.Connection:
    # quoted: a "#" or "?" in the data folder's path would cut the address short
    return sqlite3.connect(f"file:{quote(db.as_posix(), safe='/:')}?mode=ro", uri=True)


def compute(db: Path, year: int) -> Yapped:
    """The year's numbers from the database file, read-only."""
    conn = open_read_only(db)
    try:
        q = _Year(conn, year)
        counted, mine = _mine(q)
        top = top_words([text for text, _, _, _ in mine])
        nameless = _no_name(conn, top)
        return Yapped(
            year=year,
            **_span(q),
            **counted,
            top_words=top,
            share_word=nameless[0] if nameless else None,
            nameless_words=nameless,
            **_hellos(q),
            **_hero(q),
            **_maps(q),
            **_win_vs_yap(q),
            **_crew(q),
            **_people(q),
            loudest=_loudest(q),
            **_odds(q),
        )
    finally:
        conn.close()


@dataclass(frozen=True)
class Said:
    """A chat line as a slide quotes it."""

    id: int
    ts: float
    who: str
    text: str
    channel: str


@dataclass(frozen=True)
class Quotes:
    """The lines the slides show: the loudest match's typed lines, my first and last yap."""

    loudest: tuple[Said, ...] = ()
    first: Said | None = None
    last: Said | None = None


QUOTED = 60  # lines of the loudest match that scroll by: enough for the slide's time


def quotes(db: Path, y: Yapped) -> Quotes:
    """The lines a year's slides quote, read-only like the numbers."""
    said = "l.id, l.ts, coalesce(l.speaker_raw, ''), l.text, l.channel"
    ids = y.loudest.line_ids[:QUOTED] if y.loudest else ()
    conn = open_read_only(db)
    try:
        q = _Year(conn, y.year)
        marks = ",".join("?" * len(ids))
        lines = {row[0]: Said(*row) for row in q(
            f"SELECT {said} FROM live_messages l WHERE l.id IN ({marks})", *ids)}  # fmt: skip
        mine = (f"SELECT {said} FROM live_messages l "
                "WHERE {lines} AND {typed} AND l.role = 'me' ")  # fmt: skip
        first = q(mine + "ORDER BY l.ts, l.id LIMIT 1")
        last = q(mine + "ORDER BY l.ts DESC, l.id DESC LIMIT 1")
    finally:
        conn.close()
    return Quotes(
        loudest=tuple(lines[i] for i in ids if i in lines),
        first=Said(*first[0]) if first else None,
        last=Said(*last[0]) if last and last != first else None,
    )
