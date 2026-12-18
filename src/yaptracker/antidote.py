"""The Antidote (#747): after a Nope, one remembered line from somebody you gave a Fun or Bestie
sticker. You told the app who was fun, so it never guesses what "nice" is.

Which line (the issue's rule 4, with its comment's correction): typed by a Fun or Bestie yapper;
never you, your crew, a callout or a system line; not flagged (a Report link or by you), not
deleted; at least MIN_WORDS words and not only "gg"-like. A line from the match of the Nope counts
too: the people who spoke up are in it, and the Noped player's own lines are out anyway (their
sticker is Nope now). Replies come first: a line at most REPLY_S after one of your own typed lines
in the same match. Within that, an order of the day, so it isn't always the same line. Nothing
about the match counts: not its result, Report links or how many Nopes there were (rule 2).
"""

import bisect
import zlib
from collections.abc import Sequence
from dataclasses import dataclass
from itertools import islice

from yaptracker.store.repo import Store
from yaptracker.translate import only_shorthand

GOOD = ("friend", "fun")  # Bestie, Fun
REPLY_S = 20.0  # a line this soon after one of yours answers it (as theories.ANSWER_S)
MIN_WORDS = 3
PEEK = 50  # the button's check reads this many lines first, all only if none of them will do
MOST = 100  # "Another" walks this many lines, then starts again
_FILLER = frozenset({"all", "everyone", "guys", "team", "yall", "u", "you"})  # "gg wp all"


@dataclass(frozen=True)
class Good:
    """A line that can be shown, as Store.good_lines reads it."""

    id: int
    player_id: int
    match_id: int | None
    ts: float
    text: str
    name: str
    verdict: str
    map: str | None
    reply: bool = False


def usable(text: str) -> bool:
    """At least MIN_WORDS words with a letter or digit, and more than "gg wp all"."""
    words = [w for w in text.split() if any(c.isalnum() for c in w)]
    rest = " ".join(w for w in words if w.strip(".,!?").casefold() not in _FILLER)
    return len(words) >= MIN_WORDS and bool(rest) and not only_shorthand(rest)


def _times(mine: Sequence[tuple[int, float]]) -> dict[int, list[float]]:
    """Your lines' times by match, in order."""
    times: dict[int, list[float]] = {}
    for match_id, ts in sorted(mine, key=lambda row: row[1]):
        times.setdefault(match_id, []).append(ts)
    return times


def _answers(times: dict[int, list[float]], match_id: int | None, ts: float) -> bool:
    """One of your lines came at most REPLY_S before this time, in the same match."""
    found = times.get(match_id, []) if match_id is not None else []
    n = bisect.bisect_right(found, ts)
    return n > 0 and ts - found[n - 1] <= REPLY_S


def lines(store: Store, day: str) -> list[Good]:
    """Up to MOST lines the card can show, in their order: replies first, then an order of the
    day (the same all evening, another one tomorrow). No randomness: the same data, the same
    order. On the click: it reads them all, but checks the words of only as many as it needs."""
    times = _times(store.my_lines())
    keyed = sorted((not _answers(times, row[2], row[3]), zlib.crc32(f"{day}/{row[0]}".encode()),
                    row[0], row) for row in store.good_lines(GOOD))  # fmt: skip
    found = (Good(*row, reply=not later) for later, _, _, row in keyed if usable(row[4]))
    return list(islice(found, MOST))


def any_line(store: Store) -> bool:
    """Is there a line to show? Asked after every Nope, so cheap: PEEK lines first. The same
    rule as `lines`, so the button never opens an empty card."""
    peek = store.good_lines(GOOD, PEEK)
    if any(usable(row[4]) for row in peek):
        return True
    return len(peek) == PEEK and any(usable(row[4]) for row in store.good_lines(GOOD))


def pick(lines: Sequence[Good], turn: int) -> Good | None:
    """The line for this turn: "Another" steps on, after the last one the first again."""
    return lines[turn % len(lines)] if lines else None


def hero(messages: Sequence, line: Good) -> str | None:
    """Their hero when they wrote it, from their callouts in that match (a typed line has none):
    the last one before it, else the first after. None: not known."""
    if line.match_id is None:
        return None
    calls = sorted((m.ts, m.hero) for m in messages if m.hero and m.match_id == line.match_id)
    before = [name for ts, name in calls if ts <= line.ts]
    return before[-1] if before else calls[0][1] if calls else None
