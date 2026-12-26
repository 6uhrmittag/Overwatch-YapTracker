"""Hero switches from chat (#262): Overwatch writes "Name switched to Ashe (was Sierra)." into
the chat box. They are read from the stored lines whenever a profile opens, so old evenings have
them too and nothing extra is stored. Older lines carry the switch at the end of somebody else's
yap (the row was read as a wrap), which is why it is searched at the end of any line and the
switcher is found by name, not by who the line belongs to.
Only the English wording is known; no German sample yet."""

import re
from collections.abc import Iterable
from dataclasses import dataclass

from rapidfuzz import fuzz, process

from yaptracker import game_lists

# At the end of the line. OCR loses the dot, the closing bracket or the hero's end ("(was D.V"),
# reads the icon in front as a mark ("*Name") and a speck after the bracket as a letter.
_SWITCH = re.compile(
    r"(?:^|\s)[^\w\s]*(?P<name>\S+) switched to (?P<to>[^()]+?)\s*"
    r"\(was (?P<was>[^()]+?)(?:\)\.?\s*\S{0,2})?\s*$"
)
_STARTS = re.compile(r"^\S+ switched to [^()]+\(was ")
SAME_S = 20.0  # one switch read into two stored lines; later, they switched back and forth


@dataclass(frozen=True)
class Switch:
    name: str
    to: str
    was: str
    match_id: int | None = None
    ts: float = 0.0


def find(text: str) -> Switch | None:
    """The switch a line ends with. Both heroes must be real ones (fuzzy, "llari" -> Illari):
    "i switched to tank (was bored)" is somebody talking."""
    m = _SWITCH.search(text)
    if m is None:
        return None
    to, was = game_lists.hero(m["to"]), game_lists.hero(m["was"])
    return Switch(m["name"], to, was) if to and was and to != was else None


def line(text: str) -> Switch | None:
    """The switch a chat row is, on its own (parser): then it's no wrap of the yap above."""
    return find(text) if _STARTS.match(text) else None


def of_player(rows: list[tuple[int | None, float, str]], names: list[str]) -> list[Switch]:
    """One player's switches, oldest first. rows: (match, time, text) of the lines that may hold
    one; names: their name and its other spellings, matched as speakers are (#23)."""
    from yaptracker.identity import MATCH, clean  # identity imports the parser, which imports us
    from yaptracker.players import similarity

    found: list[Switch] = []
    last: dict[tuple, float] = {}
    for match_id, ts, text in sorted(rows, key=lambda row: row[1]):
        switch = find(text)
        if switch and any(similarity(clean(switch.name), clean(n)) >= MATCH for n in names):
            key = (match_id, switch.to, switch.was)
            if ts - last.get(key, float("-inf")) > SAME_S:
                found.append(Switch(switch.name, switch.to, switch.was, match_id, ts))
            last[key] = ts
    return found


def heroes(switches: list[Switch]) -> list[str]:
    """Every hero the switches name, the latest first."""
    seen: dict[str, None] = {}
    for switch in reversed(switches):
        seen.setdefault(switch.to)
        seen.setdefault(switch.was)
    return list(seen)


def played(switches: list[Switch]) -> dict[int | None, str]:
    """Per match what they played, in order: "Sierra → Vendetta → Ashe"."""
    chains: dict[int | None, list[str]] = {}
    for switch in switches:
        chain = chains.setdefault(switch.match_id, [switch.was])
        if chain[-1] != switch.was:  # a switch in between wasn't read
            chain.append(switch.was)
        chain.append(switch.to)
    return {match_id: " → ".join(chain) for match_id, chain in chains.items()}


def met(
    rows: list[tuple[int | None, float, str]], names: list[tuple[int, str]]
) -> dict[int, list[Switch]]:
    """{player id: their switches, oldest first} for players that already exist (#573, Marv's
    option 2): a switch counts as meeting them, but creates nobody. Each switch goes to the one
    player whose name or alias is closest to the switcher's, by the speaker rule (#23); a name
    like nobody's is left out. rows: (match, time, text) as in of_player; names: (player id,
    name or alias)."""
    return MetIndex().update(rows, names)


class MetIndex:
    """met(), kept up to date step by step (#682): every switch line keeps its owner, a new name
    is only tried against the known lines, and only a name that went away (merge, rename)
    starts over. Live adds a name for every new speaker; that must not re-match everything."""

    def __init__(self) -> None:
        self._names: frozenset[tuple[int, str]] = frozenset()
        # text -> (its switch, owner, score): the same text always has the same owner
        self._owners: dict[str, tuple[Switch | None, int | None, float]] = {}

    def update(
        self, rows: list[tuple[int | None, float, str]], names: list[tuple[int, str]]
    ) -> dict[int, list[Switch]]:
        from yaptracker.identity import clean

        known = frozenset(names)
        if not self._names <= known:
            self._names, self._owners = frozenset(), {}
        new, every = _Known(known - self._names), None
        owners: dict[str, tuple[Switch | None, int | None, float]] = {}
        for _, _, text in rows:
            if text in owners:
                continue
            if text in self._owners:
                switch, who, score = self._owners[text]
                found = _closest(clean(switch.name), new) if switch and new else None
            else:
                switch, who, score = find(text), None, 0.0
                if switch and every is None:  # only when there's a line to match (#943)
                    every = _Known(known)
                found = _closest(clean(switch.name), every) if switch else None
            if found and (found[1], -found[0]) > (score, -(who or 0)):
                who, score = found
            owners[text] = (switch, who, score)
        self._names, self._owners = known, owners
        return _grouped(rows, owners)


def _grouped(rows, owners) -> dict[int, list[Switch]]:
    found: dict[int, list[Switch]] = {}
    last: dict[tuple, float] = {}
    for match_id, ts, text in sorted(rows, key=lambda row: row[1]):
        switch, who, _ = owners[text]
        if switch is None or who is None:
            continue
        key = (who, match_id, switch.to, switch.was)
        if ts - last.get(key, float("-inf")) > SAME_S:
            found.setdefault(who, []).append(
                Switch(switch.name, switch.to, switch.was, match_id, ts)
            )
        last[key] = ts
    return found


class _Known:
    """Names ready to compare: cleaned and lower-cased once, not again for every line (#943)."""

    def __init__(self, names: Iterable[tuple[int, str]]) -> None:
        from yaptracker.identity import clean

        self.names = [(player_id, clean(name)) for player_id, name in names]
        self.lower = [name.lower() for _, name in self.names]

    def __len__(self) -> int:
        return len(self.names)


def _closest(name: str, known: _Known) -> tuple[int, float] | None:
    """The best (player id, score) at or above the speaker rule's bar; on a tie the lower id.
    rapidfuzz picks the few names near enough in one go, the speaker rule decides among them:
    whoever it accepts has at least this ratio (an exact short name has 100)."""
    from yaptracker.identity import MATCH
    from yaptracker.players import similarity

    best: tuple[int, float] | None = None
    near = process.extract(name.lower(), known.lower, scorer=fuzz.ratio, score_cutoff=MATCH,
                           limit=None)  # fmt: skip
    for _, _, at in near:
        player_id, close = known.names[at]
        score = similarity(name, close)
        if score >= MATCH and (best is None or (score, -player_id) > (best[1], -best[0])):
            best = (player_id, score)
    return best
