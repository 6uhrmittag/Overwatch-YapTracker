"""Star map (#944): every match is a star, and the map of this match lights up as a constellation
with a silly name of its own. Results are never shown."""

from collections.abc import Sequence
from math import dist
from random import Random
from zlib import crc32

from nicegui import ui

from yaptracker.silly import Feature
from yaptracker.ui.components import count, place_name

NEWEST = 2000  # matches that are read and drawn: years of evenings
BRIGHT = 24  # joined at most: more is a net, not a constellation
PLAYED = (  # as everywhere in the app (#270): a match with neither a line nor a result is hidden
    "SELECT id, map FROM matches WHERE outcome IS NOT NULL OR EXISTS "
    "(SELECT 1 FROM live_messages l WHERE l.match_id = matches.id) ORDER BY id DESC LIMIT ?"
)
WIDTH, HEIGHT, EDGE = 360, 92, 9
EMPTY = "no stars yet. every match lights one."
MOODS = ("Sleepy", "Wobbly", "Damp", "Tiny", "Forgotten", "Polite", "Crunchy", "Suspicious",
         "Upside-down", "Humming", "Second-best", "Lukewarm", "Royal", "Borrowed")  # fmt: skip
THINGS = ("Noodle", "Teapot", "Pigeon", "Sock", "Goose", "Umbrella", "Pancake", "Spoon",
          "Snail", "Lamp", "Pickle", "Bus", "Moustache", "Toaster", "Duck", "Ladder")  # fmt: skip
DUST = ((1.8, "#c3cad8"), (2.4, "#9fb7ff"), (3.0, "#ffe3b0"))  # size and colour of the others

Star = tuple[float, float]


def place(match_id: int) -> Star:
    """Where a match's star is, for good: evenly spread, with a little luck."""
    luck = Random(match_id)
    x = (match_id * 0.754878 + luck.random() * 0.12) % 1
    y = (match_id * 0.569840 + luck.random() * 0.12) % 1
    return (round(EDGE + x * (WIDTH - 2 * EDGE), 1), round(EDGE + y * (HEIGHT - 2 * EDGE), 1))


def key(map_name: str | None) -> str:
    return place_name(map_name or "").strip().casefold()


def constellation(map_name: str) -> str:
    luck = crc32(key(map_name).encode())
    return f"The {MOODS[luck % len(MOODS)]} {THINGS[luck // 997 % len(THINGS)]}"


def join(stars: Sequence[Star]) -> list[tuple[Star, Star]]:
    """The shortest lines that reach every star: what makes dots look like a constellation."""
    if not stars:
        return []
    near = {star: stars[0] for star in stars[1:]}  # star -> the closest one that is joined
    near.pop(stars[0], None)
    lines = []
    while near:
        star = min(near, key=lambda s: dist(s, near[s]))
        joined = near.pop(star)
        lines.append((joined, star))
        near = {s: min(n, star, key=lambda other: dist(s, other)) for s, n in near.items()}
    return lines


def sky(others: Sequence[int], here: Sequence[int], now: int | None) -> str:
    """The picture, from match ids only. `here` are the ids on this map without this match."""
    dim = [*others, *here[BRIGHT:]]
    parts = []
    for n, (size, colour) in enumerate(DUST):  # one path of dots per size: small, also for 2000
        dots = "".join("M{} {}h0".format(*place(i)) for i in dim if i % len(DUST) == n)
        parts.append(f'<path d="{dots}" stroke="{colour}" stroke-width="{size}" '
                     'stroke-linecap="round" opacity=".7"/>')  # fmt: skip
    bright = [place(i) for i in here[:BRIGHT]]
    current = place(now) if now is not None else None
    lines = join([*([current] if current else []), *bright])
    path = "".join(f"M{a[0]} {a[1]}L{b[0]} {b[1]}" for a, b in lines)
    parts.append(f'<path class="yt-silly-stars-lines" d="{path}" fill="none" stroke="#9fb7ff" '
                 'stroke-width="1.3" opacity=".75"/>')  # fmt: skip
    parts += [f'<circle cx="{x}" cy="{y}" r="6" fill="#9fb7ff" opacity=".22"/>'
              f'<circle cx="{x}" cy="{y}" r="2.8" fill="#fff"/>' for x, y in bright]  # fmt: skip
    if current:
        x, y = current
        parts.append(
            f'<g transform="translate({x} {y})"><g class="yt-silly-stars-now">'
            '<circle r="9" fill="var(--yt-accent)" opacity=".28"/><path fill="var(--yt-accent)" '
            'd="M0-8.5L2.1-2.1L8.5 0L2.1 2.1L0 8.5L-2.1 2.1L-8.5 0L-2.1-2.1Z"/>'
            "</g></g>")  # fmt: skip
    return f'<svg viewBox="0 0 {WIDTH} {HEIGHT}" aria-hidden="true">{"".join(parts)}</svg>'


def build(lab):
    with ui.element("div").classes("yt-silly-stars"):
        picture = ui.html(sanitize=False).classes("yt-silly-stars-sky")
        name = ui.label(EMPTY).classes("yt-silly-stars-name").mark("silly-stars-name")
        small = ui.label().classes("yt-silly-stars-small").mark("silly-stars-small")
    drawn: list = [()]

    def tick() -> None:
        on = lab.status.map_name if lab.status and lab.match_id is not None else None
        if (lab.match_id, on) == drawn[0]:
            return
        drawn[0] = lab.match_id, on
        rows = lab.read(PLAYED, (NEWEST,))
        rows = [(i, key(m)) for i, m in rows if i != lab.match_id]
        here = [i for i, m in rows if on and m == key(on)]
        others = [i for i, m in rows if not on or m != key(on)]
        picture.set_content(sky(others, here, lab.match_id))
        total = len(rows) + (lab.match_id is not None)
        lab.sleep(not total, EMPTY)
        if on:
            name.set_text(constellation(on))
            small.set_text(f"{place_name(on)} · {count(len(here) + 1, 'star', 'stars')}, "
                           "orange is this match")  # fmt: skip
        elif total:
            name.set_text("Your sky")
            small.set_text(f"{count(total, 'match', 'matches')}. a map joins its stars.")
        else:
            name.set_text(EMPTY)
            small.set_text("")

    return tick


CSS = """
.yt-silly-stars-sky { border-radius: var(--yt-radius-row); overflow: hidden; background: linear-gradient(#0b0f24, #1b1740); }
.yt-silly-stars-sky svg { display: block; width: 100%; height: auto; }
.yt-silly-stars-name { margin-top: 6px; font: var(--yt-display-style) 800 26px/1.1 var(--yt-display); text-transform: var(--yt-display-case); color: var(--yt-text); }
.yt-silly-stars-small { font-size: 15px; line-height: 1.3; color: var(--yt-muted); }
.yt-silly-stars-lines { animation: yt-silly-stars-in 1.2s ease-out; }
.yt-silly-stars-now { animation: yt-silly-stars-pop .6s ease-out; }
@keyframes yt-silly-stars-in { from { opacity: 0; } }
@keyframes yt-silly-stars-pop { from { transform: scale(0) rotate(-90deg); } 70% { transform: scale(1.5); } to { transform: none; } }
@media (prefers-reduced-motion: reduce) { .yt-silly-stars-lines, .yt-silly-stars-now { animation: none; } }
"""  # noqa: E501

FEATURE = Feature(
    "stars",
    "Star map",
    "Every match you played is a star. The map you play now joins its stars into a picture.",
    build,
    order=50,
    css=CSS,
)
