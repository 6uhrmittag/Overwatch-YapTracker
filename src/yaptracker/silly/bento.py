"""Hero bento (#905): the heroes heard in chat as snacks, the newest first: who wants what, and
who swapped. Only what chat says, so it is no roster, and it shows no player names."""

from collections.abc import Sequence
from dataclasses import dataclass, replace
from zlib import crc32

from nicegui import ui

from yaptracker import callouts, hero_switches
from yaptracker.identity import same_name
from yaptracker.silly import Feature
from yaptracker.store.repo import Message

GONE_S = 90.0
ROWS = 3
TITLE = "Hero bento · heard in chat"
EMPTY = "empty box. nobody pinged yet."
CLOSED = "lunch is over. box is closed."
SNACKS = "🍙🍤🍡🍣🥟🍥🥕🍓"


@dataclass(frozen=True)
class Snack:
    hero: str
    ping: str
    ts: float
    times: int = 1
    was: str = ""  # the hero before, when they swapped
    swapped: float = 0.0


def snack_of(hero: str) -> str:
    """The same hero is the same snack on every PC and every evening."""
    return SNACKS[crc32(hero.encode()) % len(SNACKS)]


def ping_of(text: str) -> str:
    """Only what the comms wheel can say: a misread one may hold a name."""
    said = callouts.normalise(text)
    return said if said and callouts.is_phrase(said) else "beep!"


def pack(messages: Sequence[Message], now: float) -> list[Snack]:
    """The match's lines, oldest first -> at most ROWS snacks, the newest first."""
    box: dict[str, Snack] = {}  # by speaker, who is never shown
    for m in messages:
        if m.flagged or m.role == "me":
            continue
        switch = None if m.hero else hero_switches.find(m.text)
        who = switch.name if switch else m.speaker_raw
        if not who or not (switch or m.hero):
            continue
        who = next((known for known in box if same_name(who, known)), who)
        old = box.get(who)
        if switch:
            box[who] = Snack(switch.to, "swapped!", m.ts, was=switch.was, swapped=m.ts)
            continue
        ping = ping_of(m.text)
        if old and old.hero != m.hero:
            box[who] = Snack(m.hero, ping, m.ts, was=old.hero, swapped=m.ts)
        elif old and old.ping == ping and m.ts - old.ts <= GONE_S:
            box[who] = replace(old, ts=m.ts, times=old.times + 1)
        elif old:
            box[who] = replace(old, ping=ping, ts=m.ts, times=1)
        else:
            box[who] = Snack(m.hero, ping, m.ts)
    fresh = [
        s if now - s.swapped <= GONE_S else replace(s, was="")
        for s in box.values()
        if now - s.ts <= GONE_S
    ]
    return sorted(fresh, key=lambda s: -s.ts)[:ROWS]


def fade(age: float) -> int:
    """0 fresh, 1, 2 nearly gone: one step every 30 s."""
    return min(2, int(max(0.0, age) // (GONE_S / 3)))


def words(snack: Snack, now: float) -> tuple[str, str, str]:
    """(hero, ping, how often and how long ago); the age in steps of 5 s."""
    hero = f"{snack.was} → {snack.hero}" if snack.was else snack.hero
    age = f"{int(max(0.0, now - snack.ts) // 5 * 5)} s"
    return hero, snack.ping, f"x{snack.times} · {age}" if snack.times > 1 else age


def build(lab):
    ui.label(TITLE).classes("yt-silly-bento-title")
    empty = ui.label(EMPTY).classes("yt-silly-bento-empty")
    rows = []
    for _ in range(ROWS):
        with ui.element("div").classes("yt-silly-bento-row") as row:
            parts = [ui.label().classes(f"yt-silly-bento-{p}") for p in ("snack", "hero", "ping")]
            parts.append(ui.label().classes("yt-silly-bento-age"))
        row.set_visibility(False)
        rows.append((row, parts))
    shown: list = [None]

    def tick() -> None:
        box = pack(lab.messages, lab.now) if lab.in_match else []
        closed = lab.match_id is not None and not lab.in_match
        now = [(snack_of(s.hero), *words(s, lab.now), fade(lab.now - s.ts)) for s in box]
        lab.sleep(not now, CLOSED if closed else EMPTY)
        if shown[0] == (closed, now):
            return
        shown[0] = (closed, now)
        empty.set_text(CLOSED if closed else EMPTY)
        empty.set_visibility(not now)
        for n, (row, parts) in enumerate(rows):
            row.set_visibility(n < len(now))
            if n < len(now):
                *texts, old = now[n]
                for part, text in zip(parts, texts, strict=True):
                    part.set_text(text)
                row.classes(
                    remove="yt-silly-bento-row--old1 yt-silly-bento-row--old2",
                    add=f"yt-silly-bento-row--old{old}" if old else "",
                )

    return tick


CSS = """
.yt-silly-bento-title { font-size: 15px; font-weight: 700; color: var(--yt-muted); }
.yt-silly-bento-empty { font-size: 18px; font-weight: 700; padding: 6px 0 2px; }
.yt-silly-bento-row { display: grid; grid-template-columns: 40px auto minmax(0, 1fr) auto; column-gap: 8px; align-items: center; margin-top: 5px; padding: 3px 10px 3px 6px; border-radius: var(--yt-radius-row); background: var(--yt-panel-inset); border-left: 4px solid var(--yt-team); transition: opacity .6s; }
.yt-silly-bento-row--old1 { opacity: .65; }
.yt-silly-bento-row--old2 { opacity: .4; }
.yt-silly-bento-snack { font-size: 34px; line-height: 38px; }
.yt-silly-bento-hero { font: var(--yt-display-style) 800 24px/1.1 var(--yt-display); text-transform: var(--yt-display-case); white-space: nowrap; }
.yt-silly-bento-ping { font-size: 16px; font-weight: 700; line-height: 1.2; color: var(--yt-text-soft); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.yt-silly-bento-age { font-size: 15px; font-weight: 700; color: var(--yt-muted); white-space: nowrap; }
@media (prefers-reduced-motion: reduce) { .yt-silly-bento-row { transition: none; } }
"""  # noqa: E501

FEATURE = Feature(
    "bento",
    "Hero bento",
    "Shows which hero pinged what, and who swapped. It only knows heroes heard in chat.",
    build,
    order=10,
    css=CSS,
)
