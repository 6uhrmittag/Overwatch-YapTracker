"""IOU goblin (#930): he holds up a promise you typed ("next time i play mercy") until the match is
over, and again when somebody who chatted in that match writes in a later one. Only your own words,
only whole lines that fit one of a few fixed phrases: spotting promises by guessing misfires.
"Done" and "Not a promise" make one go for good."""

import re
from dataclasses import dataclass, field

from nicegui import ui

from yaptracker import game_lists
from yaptracker.silly import Feature
from yaptracker.ui.components import button

WAITING = "the goblin guards an empty jar. no promises in it."
REMEMBERS_S = 60 * 86400.0
_NICKNAMES = "rein torb hog ball junk soldier bap widow zen sym ram doom cree lucio"
NICKNAMES = frozenset(_NICKNAMES.split())
_LEAD = r"(?:(?:ok|okay|sorry|sry|my bad|haha|lol|gg|ja|sry) )*"
_TAIL = r"(?: (?:i promise|promise|versprochen|guys|haha|lol|sorry|sry|xd|ok))*"
_TREAT = r"(?:one|a beer|a coffee|a pizza|a cookie|a drink)"
_TREAT_DE = r"(?:was|einen|eins|ein bier|einen kaffee|eine pizza|einen keks)"
PHRASES = [re.compile(_LEAD + core + _TAIL) for core in (
    r"(?:i |ill |i will )?swap next (?:round|match|game)",
    r"next (?:time|round|match|game) (?:i|ill|i will) (?:play|go|pick|swap to) (?P<hero>.+?)",
    r"i owe (?:you|u|ya) " + _TREAT,
    r"(?:ich )?(?:wechsel|wechsle) (?:in der )?nächsten? runde",
    r"nächste runde (?:wechsel|wechsle) ich",
    r"nächstes? (?:mal|runde|match|spiel) (?:spiel|spiele|nehm|nehme) ich (?P<hero>.+?)",
    r"ich schuld(?:e)? (?:dir|euch) " + _TREAT_DE,
)]  # fmt: skip


def _is_hero(words: str) -> bool:
    """A hero of the game, letter for letter: "next time i go home" is no plan."""
    said = game_lists.plain_letters(words)
    names = {game_lists.plain_letters(name) for name in game_lists.lists()["heroes"]}
    return said in names or said in NICKNAMES


def is_promise(text: str) -> bool:
    """The whole line is one of the phrases: "next time i uninstall" or "can you swap next round"
    is none."""
    plain = " ".join(re.sub(r"[^\w\s]", " ", re.sub(r"['’`]", "", text.lower())).split())
    for phrase in PHRASES:
        if found := phrase.fullmatch(plain):
            hero = found.groupdict().get("hero")
            return hero is None or _is_hero(hero)
    return False


@dataclass
class Promise:
    id: int  # the line's
    text: str
    match: int | None
    there: dict[int, str] = field(default_factory=dict)  # who chatted in that match: id -> name


def earlier(lab) -> list[Promise]:
    """Your promises of the last 60 days from the matches before this one, newest first, with who
    chatted there. Read when a match starts, not in every tick."""
    rows = lab.read(
        "SELECT id, text, match_id FROM live_messages WHERE role = 'me' AND hero IS NULL AND "
        "channel != 'system' AND flagged IS NULL AND ts > ? AND match_id IS NOT NULL AND "
        "match_id IS NOT ? ORDER BY id DESC LIMIT 5000",
        (lab.now - REMEMBERS_S, lab.match_id),
    )
    found = [Promise(i, text, match) for i, text, match in rows if is_promise(text or "")][:50]
    places = sorted({p.match for p in found})
    there: dict[int | None, dict[int, str]] = {}
    if places:
        for match, player, name in lab.read(
            "SELECT DISTINCT m.match_id, m.player_id, p.display_name FROM live_messages m JOIN "
            f"players p ON p.id = m.player_id WHERE m.match_id IN ({','.join('?' * len(places))}) "
            "AND m.role IS NULL AND m.hero IS NULL AND m.channel != 'system' AND m.flagged IS NULL",
            tuple(places),
        ):
            there.setdefault(match, {})[player] = name
    for promise in found:
        promise.there = there.get(promise.match, {})
    return found


def held(typed, before: list[Promise], gone: set[int]) -> tuple[int, str, str] | None:
    """(line id, your words, why he holds them up) of the one to show: this match's newest, else
    the newest somebody here was there for."""
    clean = [m for m in typed if not m.flagged]
    for m in reversed(clean):
        if m.role == "me" and m.id not in gone and is_promise(m.text):
            return m.id, m.text, "you typed this in this match"
    here = {m.player_id for m in clean if m.role is None and m.player_id is not None}
    for promise in before:
        if promise.id not in gone and (back := here & promise.there.keys()):
            return (
                promise.id,
                promise.text,
                f"{promise.there[max(back)]} was there when you typed it",
            )
    return None


GOBLIN = """<svg viewBox="0 0 72 76" width="72" height="76" aria-hidden="true"
 style="overflow:visible">
<path d="M16 26 L0 14 L12 40 Z M56 26 L72 14 L60 40 Z" fill="#7faf52"/>
<path d="M22 50 H50 L54 76 H18 Z" fill="#6b4a2f"/>
<ellipse cx="36" cy="32" rx="22" ry="21" fill="#94c763"/>
<path d="M19 23 L32 28 M53 23 L40 28" stroke="#3f5f26" stroke-width="3.4" stroke-linecap="round"/>
<circle cx="28" cy="32" r="4.4" fill="#fff"/><circle cx="44" cy="32" r="4.4" fill="#fff"/>
<circle cx="29" cy="33" r="2" fill="#12151c"/><circle cx="43" cy="33" r="2" fill="#12151c"/>
<path d="M29 45 H43" stroke="#3f5f26" stroke-width="2.6" stroke-linecap="round"/>
<path d="M31 45 V49 L34 45 Z" fill="#fff"/><path d="M50 58 L85 30" stroke="#94c763"
 stroke-width="6" stroke-linecap="round"/></svg>"""
CSS = """
.yt-silly-iou { display: flex; align-items: center; gap: 12px; }
.yt-silly-iou-pet { flex: none; height: 76px; }
.yt-silly-iou-side { flex: 1; min-width: 0; }
.yt-silly-iou-note { width: fit-content; max-width: 100%; box-sizing: border-box; rotate: -1deg;
  padding: 7px 14px; border-radius: 4px; background: #ffe9a8; color: #2b2210; font-size: 22px;
  line-height: 1.2; font-weight: 800; box-shadow: 0 3px 0 #b98d4f; }
.yt-silly-iou-why { margin-top: 7px; font-weight: 700; line-height: 1.2; color: var(--yt-muted); }
.yt-silly-iou-buttons { display: flex; gap: 4px; margin: 3px 0 0 -8px; }
.yt-silly-iou-btn { height: 32px; padding: 0 8px; font-size: 15px; }
.yt-silly-iou-waiting { padding-left: 16px; font-weight: 700; color: var(--yt-muted); }
"""


def build(lab):
    with ui.element("div").classes("yt-silly-iou"):
        ui.html(GOBLIN, sanitize=False).classes("yt-silly-iou-pet")
        side = ui.element("div").classes("yt-silly-iou-side")
    gone = {i for i in lab.state.get("gone", []) if isinstance(i, int)}
    before: list[Promise] = []
    seen, shown = [()], [()]

    def tick():
        if lab.match_id != seen[0]:
            seen[0] = lab.match_id
            before[:] = earlier(lab)
        found = held(lab.typed, before, gone) if lab.in_match else None
        lab.sleep(found is None, WAITING)
        if found != shown[0]:
            shown[0] = found
            draw(found)

    def let_go(line: int) -> None:
        gone.add(line)
        lab.save({"gone": sorted(gone)[-500:]})
        tick()

    def draw(found) -> None:
        side.clear()
        with side:
            if found is None:
                ui.label(WAITING).classes("yt-silly-iou-waiting")
                return
            line, words, why = found
            ui.label(words).classes("yt-silly-iou-note").mark("iou-note")
            ui.label(why).classes("yt-silly-iou-why")
            with ui.element("div").classes("yt-silly-iou-buttons"):
                for label, marker in (("Done", "iou-done"), ("Not a promise", "iou-no")):
                    button(label, lab.safe(lambda *_: let_go(line)), "quiet").classes(
                        "yt-silly-iou-btn"
                    ).mark(marker)

    tick()
    return tick


FEATURE = Feature(
    "iou",
    "IOU goblin",
    'A goblin holds up a promise you typed, like "next time i play mercy". '
    "He shows it again when somebody from that match writes.",
    build,
    order=40,
    css=CSS,
)
