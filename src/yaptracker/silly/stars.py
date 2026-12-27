"""Star map (#944): every match is a star, and the map of this match lights up as a constellation
with a silly name of its own. A click on the sky opens it big, with every map to pick (#1015).
Results are never shown."""

from collections.abc import Sequence
from math import dist
from random import Random
from zlib import crc32

from nicegui import ui

from yaptracker.silly import Feature
from yaptracker.ui.components import button, count, place_name

NEWEST = 2000  # matches that are read and drawn: years of evenings
BRIGHT = 24  # joined at most: more is a net, not a constellation
PLAYED = (  # as everywhere in the app (#270): a match with neither a line nor a result is hidden
    "SELECT id, map FROM matches WHERE outcome IS NOT NULL OR EXISTS "
    "(SELECT 1 FROM live_messages l WHERE l.match_id = matches.id) ORDER BY id DESC LIMIT ?"
)
WIDTH, HEIGHT, EDGE = 360, 92, 9
BIG = (640, 356)  # the sky in the popup: the same stars with room between them
BIG_BRIGHT = 48
OPEN = "big sky"
WHOLE = "Whole sky"
EMPTY = "no stars yet. every match lights one."
MOODS = ("Sleepy", "Wobbly", "Damp", "Tiny", "Forgotten", "Polite", "Crunchy", "Suspicious",
         "Upside-down", "Humming", "Second-best", "Lukewarm", "Royal", "Borrowed")  # fmt: skip
THINGS = ("Noodle", "Teapot", "Pigeon", "Sock", "Goose", "Umbrella", "Pancake", "Spoon",
          "Snail", "Lamp", "Pickle", "Bus", "Moustache", "Toaster", "Duck", "Ladder")  # fmt: skip
DUST = ((1.8, "#c3cad8"), (2.4, "#9fb7ff"), (3.0, "#ffe3b0"))  # size and colour of the others

Star = tuple[float, float]


def place(match_id: int, width: int = WIDTH, height: int = HEIGHT) -> Star:
    """Where a match's star is, for good: evenly spread, with a little luck."""
    luck = Random(match_id)
    x = (match_id * 0.754878 + luck.random() * 0.12) % 1
    y = (match_id * 0.569840 + luck.random() * 0.12) % 1
    return (round(EDGE + x * (width - 2 * EDGE), 1), round(EDGE + y * (height - 2 * EDGE), 1))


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


def sky(others: Sequence[int], here: Sequence[int], now: int | None, room=(WIDTH, HEIGHT),
        bright: int = BRIGHT, joined: bool = True) -> str:  # fmt: skip
    """The picture, from match ids only. `here` are the ids on this map without this match.
    `joined` False: this match is on another map, so its star stands alone."""
    dim = [*others, *here[bright:]]
    parts = []
    for n, (size, colour) in enumerate(DUST):  # one path of dots per size: small, also for 2000
        dots = "".join("M{} {}h0".format(*place(i, *room)) for i in dim if i % len(DUST) == n)
        parts.append(f'<path d="{dots}" stroke="{colour}" stroke-width="{size}" '
                     'stroke-linecap="round" opacity=".7"/>')  # fmt: skip
    bright = [place(i, *room) for i in here[:bright]]
    current = place(now, *room) if now is not None else None
    lines = join([*([current] if current and joined else []), *bright])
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
    return f'<svg viewBox="0 0 {room[0]} {room[1]}" aria-hidden="true">{"".join(parts)}</svg>'


def big(lab) -> None:
    """The popup: the whole sky with room, and every map you played to pick. Read once, when it
    opens: nothing ticks in here."""
    now = lab.match_id
    on = key(lab.status.map_name) if lab.status and now is not None and lab.status.map_name else ""
    read = lab.read(PLAYED, (NEWEST,))
    rows = [(i, key(m)) for i, m in read if i != now]
    names = {key(m): place_name(m or "") for _, m in reversed(read)}  # its newest spelling wins
    maps: dict[str, list[int]] = {on: []} if on else {}
    if on:
        names[on] = place_name(lab.status.map_name)
    for match_id, k in rows:
        if k:
            maps.setdefault(k, []).append(match_id)
    order = sorted(maps, key=lambda k: (k != on, -len(maps[k]), k))
    with ui.dialog() as dialog, ui.element("section").classes("yt-card yt-silly-stars-big"):
        with ui.element("div").classes("yt-card-body yt-silly-stars-body"):
            picture = ui.html(sanitize=False).classes("yt-silly-stars-sky")
            picture.mark("silly-stars-big")
            name = ui.label().classes("yt-silly-stars-name").mark("silly-stars-big-name")
            small = ui.label().classes("yt-silly-stars-small").mark("silly-stars-big-small")
            picks: dict[str, ui.element] = {}

            def show(k: str) -> None:
                here = maps.get(k, [])
                others = [i for i, m in rows if not k or m != k]
                picture.set_content(
                    sky(others, here, now, BIG, BIG_BRIGHT, joined=bool(k) and k == on)
                )
                orange = ", orange is this match" if now is not None else ""
                total = len(rows) + (now is not None)
                if not total:
                    name.set_text(EMPTY)
                    small.set_text("")
                elif k:
                    name.set_text(constellation(k))
                    stars = len(here) + (k == on)
                    small.set_text(f"{names[k]} · {count(stars, 'star', 'stars')}{orange}")
                else:
                    name.set_text("Your sky")
                    small.set_text(f"{count(total, 'match', 'matches')}{orange}. "
                                   "pick a map to join its stars.")  # fmt: skip
                for other, pick in picks.items():
                    chosen = "yt-silly-stars-pick--on"
                    pick.classes(add=chosen) if other == k else pick.classes(remove=chosen)
                    pick.props(f'aria-pressed="{str(other == k).lower()}"')

            if maps:
                with ui.element("div").classes("yt-silly-stars-picks"):
                    for k in ["", *order]:
                        pick = ui.element("button").classes("yt-silly-stars-pick")
                        pick.props('type="button"').on("click", lab.safe(lambda k=k: show(k)))
                        with pick:
                            ui.label(names[k] if k else WHOLE)
                            if k:
                                ui.label(str(len(maps[k]) + (k == on))).classes("yt-silly-stars-n")
                        picks[k] = pick.mark(f"silly-stars-pick-{k.replace(' ', '-') or 'all'}")
            show(on)
            button("Close", dialog.close, "quiet").classes("yt-silly-stars-close").mark(
                "silly-stars-close"
            )
    dialog.on_value_change(lambda e: None if e.value else dialog.delete())  # gone once closed
    dialog.open()


def build(lab):
    with ui.element("div").classes("yt-silly-stars"):
        door = ui.element("button").classes("yt-silly-stars-open").mark("silly-stars-open")
        door.props('type="button" title="Open the big sky"').on("click", lab.safe(lambda: big(lab)))
        with door:
            picture = ui.html(sanitize=False).classes("yt-silly-stars-sky")
            ui.label(OPEN).classes("yt-silly-stars-door")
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
.yt-silly-stars-open { position: relative; display: block; width: 100%; padding: 0; border: 0; background: none; color: inherit; font: inherit; text-align: left; cursor: pointer; border-radius: var(--yt-radius-row); }
.yt-silly-stars-open:focus-visible { outline: 2px solid var(--yt-accent); outline-offset: 2px; }
.yt-silly-stars-door { position: absolute; right: 6px; bottom: 5px; padding: 1px 8px; border-radius: 999px; background: rgba(11, 15, 36, .8); color: #c3cad8; font-size: 12px; font-weight: 800; opacity: .75; transition: opacity .15s; }
.yt-silly-stars-open:hover .yt-silly-stars-door, .yt-silly-stars-open:focus-visible .yt-silly-stars-door { opacity: 1; color: #fff; }
.yt-silly-stars-big { width: min(980px, 94vw); max-width: none !important; }
.yt-silly-stars-body { display: flex; flex-direction: column; gap: 8px; }
.yt-silly-stars-big .yt-silly-stars-name { margin-top: 2px; font-size: 34px; }
.yt-silly-stars-close { align-self: flex-end; }
.yt-silly-stars-picks { display: flex; flex-wrap: wrap; gap: 6px; max-height: 132px; overflow-y: auto; }
.yt-silly-stars-pick { display: inline-flex; align-items: center; gap: 6px; padding: 4px 11px; border-radius: 999px; border: 1px solid var(--yt-line-strong); background: none; color: var(--yt-text); font: inherit; font-size: 14px; font-weight: 800; cursor: pointer; }
.yt-silly-stars-pick:hover { border-color: #9fb7ff; }
.yt-silly-stars-pick:focus-visible { outline: 2px solid var(--yt-accent); outline-offset: 2px; }
.yt-silly-stars-pick--on { background: #9fb7ff; border-color: #9fb7ff; color: #0b0f24; }
.yt-silly-stars-n { opacity: .7; font-weight: 700; }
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
    "Every match you played is a star. The map you play now joins its stars into a picture. "
    "Click the sky to see it big.",
    build,
    order=50,
    css=CSS,
)
