"""Switchboard (#940): who is talking with whom, as cables between telephone jacks. Chat never says
whom a line is for, so there are two plain rules: it has the other one's name in it, or it comes
within 40 s after the other one's line in the same channel. In the queue: the busiest pairs."""

import re
from collections import Counter
from dataclasses import dataclass

from nicegui import ui

from yaptracker import identity
from yaptracker.parser import UNREADABLE
from yaptracker.silly import Feature

ANSWER_S = 40.0
STAYS_S = 180.0
NEW_S = 3.0  # only a call this young plugs in: a page drawn again doesn't replay the others
CABLES = 3
JACKS = [(x, y) for y in (20, 58) for x in (59, 176, 293)]  # two rows of three
YOU = "me"
WAITING = "the operator is knitting. nobody is talking."
NOW = "who is talking with whom"
AFTER = "the cables of this match"
CHANNELS = ("team", "match", "group")


@dataclass(frozen=True)
class Call:
    pair: frozenset  # two people
    id: int  # the line that made it
    ts: float
    channel: str


def person(message) -> object:
    if message.role == "me":
        return YOU
    return message.player_id or (message.speaker_raw or "").casefold()


def calls(typed, me=()) -> tuple[list[Call], dict]:
    """Every call, oldest first, and everybody's name. `me`: your own names."""
    lines = [m for m in typed if not m.flagged and m.speaker_raw]
    names = {person(m): m.speaker_raw for m in lines if m.speaker_raw != UNREADABLE}
    spoken = [(YOU, identity.clean(n)) for n in me]
    spoken += [(who, n) for who, n in names.items() if who != YOU]
    called = [(who, re.compile(rf"(?<!\w){re.escape(n)}(?!\w)", re.IGNORECASE))
              for who, n in spoken if len(n) > 2]  # fmt: skip
    names[YOU] = "you"
    found, last = [], {}
    for m in lines:
        who, before = person(m), last.get(m.channel)
        last[m.channel] = m
        if m.speaker_raw == UNREADABLE:  # could be anybody: no call to them, nor past them
            continue
        other = next((o for o, name in called if o != who and name.search(m.text or "")), None)
        if other is None and before and m.ts - before.ts <= ANSWER_S:
            other = person(before)
        if other in names and other != who:
            found.append(Call(frozenset((who, other)), m.id, m.ts, m.channel))
    return found, names


def running(found: list[Call], now: float) -> list[Call]:
    """The newest call of the last 3 pairs, for 3 minutes."""
    newest = {c.pair: c for c in found if now - c.ts < STAYS_S}
    return sorted(newest.values(), key=lambda c: c.id)[-CABLES:]


def busiest(found: list[Call]) -> list[Call]:
    """The 3 pairs with the most calls, a tie goes to the newer one."""
    newest = {c.pair: c for c in found}
    count = Counter(c.pair for c in found)
    best = sorted(newest.values(), key=lambda c: (count[c.pair], c.id))[-CABLES:]
    return sorted(best, key=lambda c: c.id)


def seat(seats: list, cables: list[Call]) -> list:
    """Who sits at which jack: people stay where they are, new ones take the first free one."""
    wanted = list(dict.fromkeys(who for c in cables for who in sorted(c.pair, key=str)))
    kept = [who if who in wanted else None for who in seats]
    for who in wanted:
        if who not in kept:
            kept[kept.index(None)] = who
    return kept


def drawing(cables: list[Call], seats: list, fresh: set[int]) -> str:
    """The board: numbers and our own words only, the names are labels around it."""
    used = {who for c in cables for who in c.pair}
    holes = "".join(
        f'<circle cx="{x}" cy="{y}" r="13" fill="#c9a25a"/>'
        f'<circle cx="{x}" cy="{y}" r="10.5" fill="#8a6a32"/>'
        f'<circle cx="{x}" cy="{y}" r="6.5" fill="#0b0d12"/>'
        f'<circle cx="{x + 24}" cy="{y}" r="4.5" fill="{lamp}" stroke="#0b0d12" '
        'stroke-width="1.5"/>'
        for (x, y), who in zip(JACKS, seats, strict=True)
        for lamp in ["#ffd98a" if who in used else "#3a2c20"]
    )
    ropes = ""
    for n, call in enumerate(cables):
        (x1, y1), (x2, y2) = sorted(JACKS[seats.index(who)] for who in call.pair)
        deep = max(y1, y2) + 26 + 7 * n
        path = f"M{x1} {y1} C{x1} {deep} {x2} {deep} {x2} {y2}"
        colour = f"var(--yt-{call.channel if call.channel in CHANNELS else 'chat'})"
        wide = 10 if YOU in call.pair else 5  # you find yours first
        plugs = "".join(
            f'<circle cx="{x}" cy="{y}" r="8" fill="{colour}" stroke="#0b0d12" stroke-width="2"/>'
            f'<circle cx="{x - 2}" cy="{y - 2.5}" r="2.2" fill="#fff" opacity=".75"/>'
            for x, y in ((x1, y1), (x2, y2))
        )
        new = " yt-silly-switchboard-cable--new" if call.id in fresh else ""
        ropes += (
            f'<g class="yt-silly-switchboard-cable{new}"><g fill="none" stroke-linecap="round">'
            f'<path d="{path}" stroke="#0b0d12" stroke-width="{wide + 4}" opacity=".55"/>'
            f'<path d="{path}" stroke="{colour}" stroke-width="{wide}"/>'
            f'<path d="{path}" stroke="#fff" stroke-width="1.6" stroke-dasharray="5 7" '
            f'opacity=".45"/></g>{plugs}</g>'
        )
    return (
        '<svg viewBox="0 0 352 100" width="100%" aria-hidden="true">'
        '<rect x="1" y="1" width="350" height="98" rx="10" fill="#4a3524" stroke="#6b4e35" '
        'stroke-width="2"/><path d="M8 13H344M8 39H344M8 78H344" stroke="#3d2b1d" '
        f'stroke-width="1.5"/>{holes}{ropes}</svg>'
    )


CSS = """
.yt-silly-switchboard { max-width: 376px; margin: 0 auto; }
.yt-silly-switchboard-names { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); height: 20px; }
.yt-silly-switchboard-name { text-align: center; font-size: 15px; line-height: 20px; font-weight: 800; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; padding: 0 3px; }
.yt-silly-switchboard-name--you { color: var(--yt-accent-text); font: var(--yt-display-style) 800 20px/20px var(--yt-display); text-transform: var(--yt-display-case); }
.yt-silly-switchboard-board svg { display: block; }
.yt-silly-switchboard-what { text-align: center; font-size: 15px; line-height: 1.2; font-weight: 700; color: var(--yt-muted); }
.yt-silly-switchboard-cable { transform-box: fill-box; transform-origin: 50% 0; }
.yt-silly-switchboard-cable--new { animation: yt-silly-switchboard-plug .7s ease-out; }
@keyframes yt-silly-switchboard-plug { from { transform: translateY(-16px) scaleY(.4); opacity: 0; } 45% { transform: scaleY(1.22); opacity: 1; } 70% { transform: scaleY(.92); } to { transform: none; } }
@media (prefers-reduced-motion: reduce) { .yt-silly-switchboard-cable--new { animation: none; } }
"""  # noqa: E501


def build(lab):
    plates = []
    with ui.element("div").classes("yt-silly-switchboard"):
        for row in range(2):
            with ui.element("div").classes("yt-silly-switchboard-names"):
                plates += [ui.label().classes("yt-silly-switchboard-name") for _ in range(3)]
            if row == 0:
                board = ui.html("", sanitize=False).classes("yt-silly-switchboard-board")
        what = ui.label().classes("yt-silly-switchboard-what")
    state: dict = {"seats": [None] * len(JACKS), "shown": None, "lines": None, "calls": ([], {})}

    def tick() -> None:
        typed = lab.typed
        lines = [(m.id, m.ts, m.text, m.channel, m.speaker_raw, m.player_id, m.role, m.flagged)
                 for m in typed]  # fmt: skip
        if lines != state["lines"]:  # a line can still get a better reading, or a flag
            state["lines"], state["calls"] = lines, calls(typed, lab.identity.me)
        found, names = state["calls"]
        cables = running(found, lab.now) if lab.in_match else busiest(found)
        lab.sleep(not cables, WAITING)
        shown = cables, names, lab.in_match
        if shown == state["shown"]:
            return
        state["shown"] = shown
        seats = state["seats"] = seat(state["seats"], cables)
        for plate, who in zip(plates, seats, strict=True):
            plate.set_text(names.get(who, ""))
            add = "add" if who == YOU else "remove"
            plate.classes(**{add: "yt-silly-switchboard-name--you"})
        fresh = {c.id for c in cables if lab.in_match and lab.now - c.ts < NEW_S}
        board.set_content(drawing(cables, seats, fresh))
        what.set_text(WAITING if not cables else NOW if lab.in_match else AFTER)

    tick()
    return tick


FEATURE = Feature(
    "switchboard",
    "Switchboard",
    "A cable shows who is talking with whom. "
    "It goes by who writes right after whom, and by names in a line.",
    build,
    order=25,
    css=CSS,
)
