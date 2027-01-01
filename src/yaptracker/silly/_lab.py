"""The lab's engine (#901): which features are on, what they may see, and what happens when one
crashes: it's logged, switched off and says so in Settings. Live and the chat never notice.
"""

import contextlib
import functools
import inspect
import logging
import random
import sqlite3
import time
from collections.abc import Awaitable, Callable
from functools import cached_property

from yaptracker import config, days, identity, paths, runtime, yapped, yapped_ai
from yaptracker.auto_translate import outgoing
from yaptracker.familiar import Card
from yaptracker.identity import Identity
from yaptracker.matches import Status
from yaptracker.silly import Feature, _files, features
from yaptracker.silly._ai import OtherLine, OwnLine, lab_ai
from yaptracker.store.repo import Message

log = logging.getLogger(__name__)

CRASHED = "It crashed, so I switched it off. The reason is in the log."
SURPRISE = 3
_version = [0]  # up with every switch: an open Live builds its lab again


def version() -> int:
    return _version[0]


def is_on(feature: Feature) -> bool:
    return feature.id in config.silly_on()


def active() -> list[Feature]:
    on = config.silly_on()
    return [f for f in features() if f.id in on] if on else []


def switch(feature_id: str, on: bool) -> None:
    """By hand. A crash note goes with either."""
    config.save_silly(feature_id, on, evening=days.day_of(time.time()))
    _version[0] += 1


def all_off() -> None:
    config.save_silly_off(days.day_of(time.time()))
    _version[0] += 1


def switch_evening(on: bool) -> None:
    config.save_silly_evening(on)
    _version[0] += 1  # an open Live looks at the switch again


def evening_surprise(evening: str) -> None:
    """The evening's 3 instead of its last 3 (#936), once per evening. Not among them: what is on
    by hand, what you switched off this evening, what crashed, and what needs a key. Last time's
    only when there is nothing else."""
    on, last = config.silly_evening()
    if not on or last == evening:
        return
    before, refused = config.silly_picks(evening)
    out = (config.silly_on() - before) | refused | config.silly_crashed()
    free = [f.id for f in features() if not f.ai and f.id not in out]
    random.shuffle(free)
    free.sort(key=lambda i: i in before)
    config.save_silly_picks(evening, free[:SURPRISE])
    _version[0] += 1


def crashed(feature: Feature) -> None:
    """Call inside `except`."""
    log.exception("silly: %s crashed and is off now", feature.id)
    config.save_silly(feature.id, False, crashed=True)
    _version[0] += 1


class Lab:
    """What one feature may see and use. Read-only, fresh in every tick, and only read from the
    database when the feature asks for it."""

    def __init__(self, feature: Feature, shared: "Moment") -> None:
        self.feature, self._shared = feature, shared
        self.asleep, self.nap_words = False, ""  # LabArea reads them after every tick
        self.ai = lab_ai  # .ask(job, task, facts, lines, demo_answer) / .answer(job)

    def sleep(self, asleep: bool, words: str = "") -> None:
        """True: nothing to show and nothing to press right now. The tile becomes one thin row
        with these words (your waiting line), below the awake ones. False: back up at once."""
        self.asleep, self.nap_words = bool(asleep), str(words) if asleep else ""

    @property
    def now(self) -> float:
        return self._shared.now

    @property
    def status(self) -> Status | None:
        """Map, mode, start, end, result; None before capture ever started."""
        return self._shared.status

    @property
    def match_id(self) -> int | None:
        """This match, or the one just over; None before the first one."""
        return self._shared.match_id

    @property
    def in_match(self) -> bool:
        """A match runs right now (not over, not in the queue)."""
        return self.match_id is not None and self.status is not None and not self.status.ended

    @property
    def messages(self) -> list[Message]:
        """The match's lines, oldest first: typed, callouts (.hero) and system lines (.channel
        "system"). Your own have .role "me", your crew's "crew"."""
        return self._shared.messages

    @property
    def typed(self) -> list[Message]:
        """Only what people typed: no callouts, no system lines."""
        return [m for m in self.messages if not m.hero and m.channel != "system"]

    @property
    def faces(self) -> list[Card]:
        """The familiar faces of the "Look who's back!" strip, newest first."""
        return self._shared.faces

    @property
    def identity(self) -> Identity:
        """Your names and your crew's; .role(name) -> "me" | "crew" | None."""
        return self._shared.identity

    def read(self, sql: str, params: tuple = ()) -> list[tuple]:
        """A read-only query, e.g. on `live_messages` (chat without deleted lines), `matches`,
        `players`. On the UI's thread: keep it small and never in every tick."""
        with contextlib.closing(self._connect()) as conn:
            return conn.execute(sql, params).fetchall()

    @staticmethod
    def _connect() -> sqlite3.Connection:
        return yapped.open_read_only(paths.db_file())

    @property
    def state(self) -> dict:
        """What this feature saved (data/silly/<id>.json), {} at first."""
        return _files.load(self.feature.id)

    def save(self, data: dict) -> None:
        _files.save(self.feature.id, data)

    def name_keys(self) -> set[str]:
        """Every known name as names_nobody compares it: yours, your crew's and all players'."""
        names = self.read("SELECT display_name FROM players UNION SELECT alias FROM player_aliases")
        own = (*self.identity.me, *self.identity.crew)
        return {yapped.name_key(n) for n in (*own, *(name for (name,) in names if name))} - {""}

    def own_lines(
        self, match_id: int | None = None, limit: int = 5, keys: set[str] | None = None
    ) -> list[OwnLine]:
        """The newest lines typed by you and your crew (of one match), oldest first: none that is
        flagged and none with a player's name. Before one goes to the AI, `ask` checks it again
        against every name in the chat (_ai.nameless; too slow for the UI's thread). Asking for
        many matches at once? Read name_keys() once and pass it as `keys`."""
        me = self.identity
        where, params = ("AND match_id = ? ", (match_id,)) if match_id is not None else ("", ())
        rows = self.read(
            "SELECT speaker_raw, text FROM live_messages WHERE role IN ('me', 'crew') AND hero IS "
            f"NULL AND channel != 'system' AND flagged IS NULL {where}ORDER BY ts DESC, id DESC "
            "LIMIT 200", params)  # fmt: skip
        if not rows:
            return []
        own = {identity.clean(n).casefold(): "crew" for n in me.crew}
        own |= {identity.clean(n).casefold(): "you" for n in me.me}
        own.pop("", None)  # a name that cleans to nothing is nobody's
        keys = self.name_keys() if keys is None else keys
        found: list[OwnLine] = []
        for speaker, text in rows:
            who, plain = own.get(identity.clean(speaker or "").casefold()), outgoing(text or "")
            if who and plain.strip() and yapped_ai.names_nobody(plain, keys):
                found.append(OwnLine(who, plain))
                if len(found) == limit:
                    break
        return found[::-1]

    def chat_lines(
        self, match_id: int, own: int = 3, others: int = 3,
        fits: Callable[[str], bool] | None = None,
    ) -> list[OwnLine | OtherLine]:  # fmt: skip
        """A match's typed lines in the order they were typed (#972): up to `own` of yours and
        your crew's, and up to `others` of everybody else's, spread over the match. The others
        are "other 1", "other 2" by who wrote first, never a name. None that is flagged or
        deleted, none with a player's name in it (checked again before one goes out, as for
        own_lines), and none that `fits` turns down. Only a feature in _ai.WHOLE_CHAT may send
        the others."""
        return [line for _, line in self.chat_lines_by_id(match_id, own, others, fits)]

    def chat_lines_by_id(
        self, match_id: int, own: int = 3, others: int = 3,
        fits: Callable[[str], bool] | None = None,
    ) -> list[tuple[int, OwnLine | OtherLine]]:  # fmt: skip
        """`chat_lines`, each with the id of its stored line beside it (#1139): for a feature
        that keeps which line it used. The id stays on the PC: it is no part of the line, so
        it can't go out with it."""
        rows = self.read(
            "SELECT speaker_raw, text, role, id FROM live_messages WHERE match_id = ? AND hero "
            "IS NULL AND channel != 'system' AND flagged IS NULL ORDER BY ts, id LIMIT 500",
            (match_id,))  # fmt: skip
        if not rows:
            return []
        me = self.identity
        mine = {identity.clean(n).casefold(): "crew" for n in me.crew}
        mine |= {identity.clean(n).casefold(): "you" for n in me.me}
        mine.pop("", None)  # a name that cleans to nothing is nobody's
        names = self.read("SELECT display_name FROM players UNION SELECT alias FROM player_aliases")
        keys = {yapped.name_key(n) for n in (*mine, *(name for (name,) in names if name))} - {""}
        labels: dict[str, str] = {}
        found: list[tuple[int, OwnLine | OtherLine]] = []
        ids: dict[int, int] = {}  # a row -> its line's id
        for n, (raw, text, role, line_id) in enumerate(rows):
            ids[n] = line_id
            speaker, plain = identity.clean(raw or "").casefold(), outgoing(text or "").strip()
            now = me.role(raw)  # as Live decides who is "you": a misread name still counts
            if now is not None:
                line = OwnLine("you" if now == "me" else "crew", plain)
            elif speaker and role not in ("me", "crew"):
                who = labels.setdefault(speaker, f"other {len(labels) + 1}")
                line = OtherLine(who, plain)
            else:
                continue  # no speaker, or a stored role the names in Settings don't back
            if plain and (fits is None or fits(plain)) and yapped_ai.names_nobody(plain, keys):
                found.append((n, line))
        picked = [*_spread([f for f in found if isinstance(f[1], OwnLine)], own),
                  *_spread([f for f in found if isinstance(f[1], OtherLine)], others)]  # fmt: skip
        return [(ids[n], line) for n, line in sorted(picked, key=lambda f: f[0])]

    def safe(self, action: Callable) -> Callable:
        """Wrap every click handler in this, async ones too: a crash there switches the feature
        off, and the handler sees the app as it is now."""

        async def finish(waiting: Awaitable) -> None:
            try:
                await waiting
            except Exception:
                crashed(self.feature)

        @functools.wraps(action)  # NiceGUI passes the event only when the signature takes one
        def run(*args):
            try:
                self._shared.next()
                result = action(*args)
            except Exception:
                crashed(self.feature)
                return None
            return finish(result) if inspect.isawaitable(result) else result

        return run


def _spread(items: list, count: int) -> list:
    """At most `count` of them, evenly from the first to the last."""
    if len(items) <= count or count < 1:
        return items[: max(count, 0)]
    if count == 1:
        return [items[-1]]
    return [items[round(n * (len(items) - 1) / (count - 1))] for n in range(count)]


class Moment:
    """One second of the app, read once and only when somebody asks, for all features."""

    def __init__(self) -> None:
        self.next()

    def next(self) -> None:
        for name in ("status", "messages", "faces", "identity"):
            self.__dict__.pop(name, None)
        self.now = time.time()
        self.match_id = runtime.matches.match_id if runtime.matches else None

    @cached_property
    def status(self) -> Status | None:
        return runtime.matches.status() if runtime.matches else None

    @cached_property
    def messages(self) -> list[Message]:
        if self.match_id is None or runtime.store is None:
            return []
        return runtime.store.messages(self.match_id)

    @cached_property
    def faces(self) -> list[Card]:
        return runtime.familiar.active() if runtime.familiar else []

    @cached_property
    def identity(self) -> Identity:
        return config.identity()
