"""Goodbye bouquet (#911): the match is over, here is one gg line to copy. It says bye to people
of this match who have your Bestie or Fun sticker. With a key the AI writes the line from the map
and your own old gg lines; names are put in here, on this PC, and are never sent."""

import re
from collections.abc import Sequence
from zlib import crc32

from nicegui import ui

from yaptracker.silly import Feature
from yaptracker.silly._ai import OwnLine
from yaptracker.ui.components import button, place_name, set_button_label

HOUSE = (
    "gg all, thanks for the yaps",
    "gg everybody, drink some water",
    "gg, i leave you this flower @}-,-'--",
    "gg all, the bus is here, bye",
    "gg, may your snacks be crunchy",
    "gg all, i have to feed my keyboard now",
    "gg, same place in 10 years?",
    "gg, tell your cat i said hi",
)
WAITING = "the flowers grow until the match is over"
NAMES = 3
LONGEST = 90
TASK = (
    "Write one short, friendly and slightly silly goodbye line for a game's text chat after a "
    "match. It starts with gg. At most 12 words, one line, no emoji. Add one small silly detail "
    "about a thing on the map. Never say how the match or the map was: not good, bad, fun, close, "
    "a blast or great. Never say or guess who won. If there are lines, they are older goodbyes of "
    "the same person: match their language and style."
)
DEMO = "gg all, i leave my umbrella on the payload"
FLOWERS = (
    '<svg viewBox="0 0 48 56" width="48" height="56" aria-hidden="true">'
    '<g stroke="#5fae5b" stroke-width="3" fill="none" stroke-linecap="round">'
    '<path d="M24 46L12 18M24 46V12M24 46L36 18M22 50l-4 5M26 50l4 5"/></g>'
    + "".join(
        "".join(f'<circle cx="{x + dx}" cy="{y + dy}" r="4.4" fill="{colour}"/>'
                for dx, dy in ((0, -5), (5, -1), (3, 5), (-3, 5), (-5, -1)))
        + f'<circle cx="{x}" cy="{y}" r="3.4" fill="#ffe08a"/>'
        for x, y, colour in ((11, 18, "#ff8fb8"), (37, 18, "#b98cff"), (24, 11, "#ff5c66"))
    )
    + '<path d="M9 30l15 6 15-6-11 20h-8z" fill="var(--yt-accent)"/>'
    '<path d="M24 36l-4 14h8z" fill="var(--yt-accent-shadow)"/></svg>'
)  # fmt: skip
_GG = re.compile(r"\b(?:gg\w*|good game|bye|cya|tschüss?|ciao)\b", re.IGNORECASE)


def house(match_id: int) -> str:
    return HOUSE[crc32(str(match_id).encode()) % len(HOUSE)]


def usable(answer: str | None) -> str:
    """The AI's line if it can stand in a chat, else ""."""
    line = (answer or "").strip()
    return line if line and len(line) <= LONGEST and "\n" not in line else ""


def old_ggs(lines: Sequence[OwnLine]) -> list[OwnLine]:
    return [line for line in lines if line.who == "you" and _GG.search(line.text)][-5:]


def bye(names: Sequence[str]) -> str:
    if not names:
        return ""
    *most, last = names
    return f"bye {f'{", ".join(most)} and {last}' if most else last} <3"


def friends(lab, players: Sequence[int]) -> list[str]:
    """Those of these players with your Bestie or Fun sticker, in the order they wrote."""
    if not players:
        return []
    rows = lab.read(
        "SELECT id, display_name FROM players WHERE verdict IN ('friend', 'fun') "
        f"AND id IN ({', '.join('?' * len(players))})",
        tuple(players),
    )
    names = dict(rows)
    return [names[p] for p in players if p in names][:NAMES]


def build(lab):
    with ui.element("div").classes("yt-silly-bouquet") as box:
        ui.html(FLOWERS, sanitize=False).classes("yt-silly-bouquet-flower")
        with ui.element("div").classes("yt-silly-bouquet-side"):
            line = ui.label(WAITING).classes("yt-silly-bouquet-line").mark("silly-bouquet-line")
            people = ui.label().classes("yt-silly-bouquet-names").mark("silly-bouquet-names")
        copy = button("Copy", lab.safe(lambda: take())).mark("silly-bouquet-copy")
    copy.set_visibility(False)
    now: dict = {"match": None, "players": None, "names": [], "copied": False}

    def take() -> None:
        ui.clipboard.write(". ".join(t for t in (line.text, people.text) if t))
        now["copied"] = True  # what you copied stays on screen
        set_button_label(copy, "Copied")

    def ask(match_id: int) -> None:
        status = lab.status
        place = place_name(status.map_name) if status.map_name else None
        if not lab.ai.ask(f"bouquet:{match_id}", TASK, {"map": place},
                          old_ggs(lab.own_lines(limit=200)), DEMO):  # fmt: skip
            now["ai"] = ""

    def tick() -> None:
        over = lab.match_id if lab.match_id is not None and not lab.in_match else None
        lab.sleep(over is None, WAITING)
        if over != now["match"]:
            now.update(match=over, players=None, names=[], copied=False, ai=None)
            copy.set_visibility(over is not None)
            set_button_label(copy, "Copy")
            box.classes(**{"add" if over is not None else "remove": "yt-silly-bouquet--over"})
            if over is None:
                line.set_text(WAITING)
                people.set_text("")
            else:
                ask(over)
        if over is None or now["copied"]:
            return
        # lines can still come in after the end: the reader may be behind
        wrote = list(dict.fromkeys(
            m.player_id for m in lab.typed if m.player_id and not m.role and not m.flagged
        ))  # fmt: skip
        if wrote != now["players"]:
            now.update(players=wrote, names=friends(lab, wrote))
        if now["ai"] is None:
            now["ai"] = lab.ai.answer(f"bouquet:{over}")
        line.set_text(usable(now["ai"]) or house(over))  # the same text again changes nothing
        people.set_text(bye(now["names"]))

    return tick


CSS = """
.yt-silly-bouquet { display: flex; align-items: center; gap: 12px; min-height: 48px; }
.yt-silly-bouquet-flower { flex: none; line-height: 0; opacity: .5; }
.yt-silly-bouquet-side { flex: 1; min-width: 0; }
.yt-silly-bouquet-names { font-size: 20px; line-height: 1.25; font-weight: 800; color: var(--yt-accent-text); }
.yt-silly-bouquet-line { font-size: 17px; font-weight: 700; color: var(--yt-muted); }
.yt-silly-bouquet--over .yt-silly-bouquet-line { font-size: 20px; line-height: 1.25; color: var(--yt-text); }
.yt-silly-bouquet--over .yt-silly-bouquet-flower { opacity: 1; animation: yt-silly-bouquet-up .5s ease-out; }
@keyframes yt-silly-bouquet-up { from { transform: translateY(40px) rotate(-25deg); } 70% { transform: translateY(-4px) rotate(8deg); } to { transform: none; } }
@media (prefers-reduced-motion: reduce) { .yt-silly-bouquet--over .yt-silly-bouquet-flower { animation: none; } }
"""  # noqa: E501

FEATURE = Feature(
    "bouquet",
    "Goodbye bouquet",
    "Gives you a gg line to copy when the match is over. With your OpenRouter key an AI writes "
    "it. It sends the map and your old gg lines, never names.",
    build,
    ai=True,
    order=35,
    css=CSS,
)
