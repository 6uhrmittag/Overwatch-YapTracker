"""The egg (#914): one per match, with a new crack every minute. When the match is over it hatches
into a 7x7 pixel guy grown from the map, the minutes and the number of yaps, never the result.
Tonight's guys sit in the nest; the next evening starts with an empty one."""

from dataclasses import dataclass
from random import Random

from nicegui import ui

from yaptracker import days
from yaptracker.silly import Feature
from yaptracker.ui.components import count

WAITING = "no egg yet. it comes with the match."
MOST_CRACKS = 14  # more don't fit on an egg
NEST = 9  # guys shown
_NAME = (("g", "gl", "b", "bl", "sn", "m", "z", "w", "fl", "gr"), "ou",
         ("rp", "nk", "mp", "rb", "zz", "lb"))  # fmt: skip


@dataclass(frozen=True)
class Guy:
    match: int
    place: str
    minutes: int
    yaps: int

    @property
    def luck(self) -> Random:
        return Random(f"{self.place.casefold()}|{self.minutes}|{self.yaps}")


def cracks(started_at: float | None, now: float) -> int:
    return max(0, int((now - (started_at or now)) // 60))


def name(guy: Guy) -> str:
    luck = guy.luck
    return "".join(luck.choice(part) for part in _NAME)


def pixels(guy: Guy) -> list[str]:
    """7 rows of 7: "#" body, "o" eye, "." nothing; the same left and right."""
    luck, rows = guy.luck, []
    for y in range(7):
        middle = 2 <= y <= 4  # a solid belly, wild ears, arms and feet
        half = [luck.random() < (0.35 if x == 0 else 0.6 if not middle else 0.95) for x in range(3)]
        cells = ["#" if on else "." for on in (*half, middle or luck.random() < 0.6)]
        if y == 2:
            cells[2] = "o"
        rows.append("".join(cells + cells[2::-1]))
    return rows


def guy_svg(guy: Guy, size: int) -> str:
    hue = Random(name(guy)).randrange(360)
    body, eye = f"hsl({hue} 75% 65%)", "#fff"
    dots = "".join(
        f'<rect x="{x}" y="{y}" width="1.04" height="1.04" fill="{body}"/>'
        + (f'<rect x="{x + 0.1}" y="{y + 0.1}" width=".8" height=".8" fill="{eye}"/>'
           f'<rect x="{x + 0.4}" y="{y + 0.4}" width=".4" height=".4" fill="#111"/>'
           if cell == "o" else "")
        for y, row in enumerate(pixels(guy)) for x, cell in enumerate(row) if cell != "."
    )  # fmt: skip
    return (f'<svg viewBox="0 0 7.1 7.1" width="{size}" height="{size}" aria-hidden="true" '
            f'class="yt-silly-egg-new">{dots}</svg>')  # fmt: skip


def egg_svg(minutes: int) -> str:
    lines = []
    for n in range(min(minutes, MOST_CRACKS)):
        luck = Random(f"crack {n}")  # a crack stays where it is when the next one comes
        x, y = 16 + luck.random() * 24, 18 + (n * 29 % 44)
        path = f"M{x:.0f} {y:.0f}"
        for step in range(4):
            up = (-1) ** (step + n) * (3 + luck.random() * 4)
            path += f"l{4 + luck.random() * 3:.0f} {up:.0f}"
        lines.append(path)
    return (
        '<svg viewBox="0 0 64 76" width="64" height="76" aria-hidden="true" '
        'class="yt-silly-egg-new"><clipPath id="yt-silly-egg-clip"><path d="M32 3C50 3 61 30 61 46'
        'S48 73 32 73 3 62 3 46 14 3 32 3z"/></clipPath><path d="M32 3C50 3 61 30 61 46S48 73 32 '
        '73 3 62 3 46 14 3 32 3z" fill="#f6ead2" stroke="#cbb88f" stroke-width="3"/>'
        f'<path clip-path="url(#yt-silly-egg-clip)" d="{"".join(lines)}" fill="none" '
        'stroke="#5b4a2c" stroke-width="2.5" stroke-linejoin="round"/></svg>'
    )


def played(lab, day: str) -> list[Guy]:
    """This evening's matches that are over, from the database."""
    rows = lab.read(
        "SELECT id, map, started_at, ended_at, (SELECT COUNT(*) FROM live_messages c WHERE "
        "c.match_id = m.id AND c.hero IS NULL AND c.channel != 'system') FROM matches m "
        "WHERE ended_at IS NOT NULL AND started_at > ? ORDER BY id",
        (lab.now - 2 * 86400,),
    )
    guys = [(began, Guy(match, place or "", cracks(began, end), yaps))
            for match, place, began, end, yaps in rows]  # fmt: skip
    return [g for began, g in guys if days.day_of(began) == day and (g.yaps or g.minutes)]


def nest(lab, state: dict, day: str, new: Guy | None) -> list[Guy]:
    """Tonight's guys. One that hatched stays as it is, even if its match gets more yaps later."""
    running = lab.match_id if lab.in_match else None  # an end taken back: it hatches again
    kept = [Guy(*g) for g in state.get("guys", [])] if state.get("day") == day else []
    kept = [g for g in kept if g.match != running]
    known = {g.match for g in kept}
    for guy in [*([new] if new else []), *played(lab, day)]:
        if guy.match not in known and guy.match != running:
            known.add(guy.match)
            kept.append(guy)
    return sorted(kept, key=lambda g: g.match)


def build(lab):
    with ui.element("div").classes("yt-silly-egg"):
        picture = ui.html("", sanitize=False).classes("yt-silly-egg-picture")
        with ui.element("div").classes("yt-silly-egg-side"):
            big = ui.label().classes("yt-silly-egg-big").mark("silly-egg-big")
            small = ui.label().classes("yt-silly-egg-small")
            home = ui.element("div").classes("yt-silly-egg-nest").mark("silly-egg-nest")
    now: dict = {"key": None, "scene": None, "seen": (None, 0)}

    def draw_nest(guys: list[Guy]) -> None:
        home.clear()
        with home:
            for guy in guys[-NEST:]:
                ui.html(guy_svg(guy, 24), sanitize=False).props(f'title="{name(guy)}"')
            if len(guys) > NEST:
                ui.label(f"+{len(guys) - NEST}")

    def tick() -> None:
        status, match, day = lab.status, lab.match_id, days.day_of(lab.now)
        over = match is not None and not lab.in_match
        key = (match, over, day)
        if key != now["key"]:
            now["key"] = key
            new = None
            if over and days.day_of(status.started_at or lab.now) == day:
                minutes = cracks(status.started_at, status.ended_at or lab.now)
                if now["seen"][0] == match:  # the end is known late: never fewer than were seen
                    minutes = max(minutes, now["seen"][1])
                new = Guy(match, status.map_name or "", minutes, len(lab.typed))
            state = lab.state
            guys = nest(lab, state, day, new)
            saved = {"day": day, "guys": [[g.match, g.place, g.minutes, g.yaps] for g in guys]}
            if saved != state:
                lab.save(saved)
            now["guy"] = next((g for g in guys if g.match == match), None) if over else None
            now["nest"] = len(guys)
            draw_nest(guys)
        guy = now["guy"]
        scene = guy or (cracks(status.started_at, lab.now) if lab.in_match else "none")
        lab.sleep(scene == "none" and not now["nest"], WAITING)
        if scene == now["scene"]:
            return
        now["scene"] = scene
        if isinstance(scene, int):
            now["seen"] = (match, scene)
        big.set_visibility(scene != "none")
        if guy:
            picture.set_content(guy_svg(guy, 76))
            big.set_text(name(guy))
            small.set_text(f"hatched after {guy.minutes} min and {count(guy.yaps, 'yap', 'yaps')}")
        elif scene == "none":
            picture.set_content("")
            small.set_text(WAITING)
        else:
            picture.set_content(egg_svg(scene))
            big.set_text(count(scene, "crack", "cracks"))
            small.set_text("something is in there")

    return tick


CSS = """
.yt-silly-egg { display: flex; align-items: center; gap: 16px; min-height: 48px; }
.yt-silly-egg-picture { flex: none; line-height: 0; }
.yt-silly-egg-picture:empty { display: none; }
.yt-silly-egg-side { flex: 1; min-width: 0; }
.yt-silly-egg-big { font: var(--yt-display-style) 800 32px/1 var(--yt-display); text-transform: var(--yt-display-case); }
.yt-silly-egg-small { font-size: 15px; font-weight: 700; color: var(--yt-muted); }
.yt-silly-egg-nest { display: flex; align-items: center; gap: 6px; margin-top: 6px; line-height: 0; }
.yt-silly-egg-nest .yt-silly-egg-new { animation: none; }
.yt-silly-egg-new { animation: yt-silly-egg-shake .5s ease-out; }
@keyframes yt-silly-egg-shake { 20% { transform: rotate(-9deg); } 45% { transform: rotate(8deg) translateY(-4px); } 70% { transform: rotate(-4deg); } to { transform: none; } }
@media (prefers-reduced-motion: reduce) { .yt-silly-egg-new { animation: none; } }
"""  # noqa: E501

FEATURE = Feature(
    "egg",
    "The egg",
    "Gets a crack every minute of the match. After the match somebody hatches.",
    build,
    order=45,
    css=CSS,
)
