"""Haunted shell (#910): a hermit crab lives in one shell per map and whispers a line you typed on
this map before. A line with a name I know, or a flagged one, is never whispered."""

from dataclasses import dataclass
from random import Random
from zlib import crc32

from nicegui import ui

from yaptracker.silly import Feature
from yaptracker.ui.components import button, place_name, set_button_label, when

WAITING = "the crab is looking for a map..."
NEW = "new shell! never been here."
QUIET = "you typed nothing here yet. the crab hums."
LOOK_AT = 3  # matches whose lines are read: each one costs a look at every known name


@dataclass(frozen=True)
class Visit:
    number: int  # this one included
    last: float | None  # when the one before began
    line: str = ""  # typed by you


def visit(lab, map_name: str) -> Visit:
    """Read once per match."""
    here = "map = ? COLLATE NOCASE AND id != ?"
    args = (map_name, lab.match_id)
    count = f"SELECT COUNT(*), MAX(started_at) FROM matches WHERE {here}"
    ((before, last),) = lab.read(count, args)
    if not before:
        return Visit(1, None)
    rows = lab.read(
        "SELECT match_id FROM live_messages WHERE role = 'me' AND hero IS NULL AND flagged IS NULL "
        f"AND channel != 'system' AND match_id IN (SELECT id FROM matches WHERE {here}) "
        "GROUP BY match_id ORDER BY MAX(ts) DESC LIMIT 12",
        args,
    )
    luck = Random(f"shell {lab.match_id}")  # the same match whispers the same line
    matches = [match for (match,) in rows]
    for match in luck.sample(matches, min(LOOK_AT, len(matches))):
        lines = [o.text for o in lab.own_lines(match, limit=20) if o.who == "you"]
        if lines:
            return Visit(before + 1, last, luck.choice(lines))
    return Visit(before + 1, last)


def drawing(map_name: str) -> str:
    """The crab in this map's shell: only numbers from the name go into the picture."""
    luck = crc32(map_name.casefold().encode())
    hue, pattern, tilt = luck % 360, luck // 360 % 4, luck // 1440 % 5 * 6 - 12
    light, dark = f"hsl({hue} 65% 68%)", f"hsl({hue} 50% 38%)"
    marks = (
        f'<path d="M46 40a10 10 0 1 1-10-10a15 15 0 0 1 15 15" fill="none" stroke="{dark}" '
        'stroke-width="4" stroke-linecap="round"/>',
        f'<path d="M28 20v34M40 14v42M52 20v34" stroke="{dark}" stroke-width="5"/>',
        "".join(f'<circle cx="{x}" cy="{y}" r="4.5" fill="{dark}"/>'
                for x, y in ((28, 30), (42, 22), (54, 34), (40, 42), (26, 46))),
        f'<path d="M20 34l7-8 7 8 7-8 7 8 7-8 6 8M20 48l7-8 7 8 7-8 7 8 7-8 6 8" fill="none" '
        f'stroke="{dark}" stroke-width="4"/>',
    )  # fmt: skip
    return (
        '<svg viewBox="0 0 96 72" width="96" height="72" aria-hidden="true">'
        '<g stroke="#e8663c" stroke-width="4" stroke-linecap="round" fill="none">'
        '<path d="M34 58l-6 9M46 60l-3 9M58 60l3 9M72 52l12-8"/></g>'
        f'<g transform="rotate({tilt} 40 36)"><path d="M14 56C10 26 26 8 42 8s30 18 24 48z" '
        f'fill="{light}" stroke="{dark}" stroke-width="3"/>{marks[pattern]}</g>'
        '<ellipse cx="66" cy="54" rx="14" ry="10" fill="#e8663c"/>'
        '<path d="M64 46v-10M74 47v-10" stroke="#e8663c" stroke-width="3"/>'
        '<circle cx="64" cy="34" r="4.5" fill="#fff"/><circle cx="74" cy="35" r="4.5" fill="#fff"/>'
        '<circle cx="65" cy="34" r="2" fill="#111"/><circle cx="75" cy="35" r="2" fill="#111"/>'
        # an open claw: a hole, not a wedge in the card's colour, which can be see-through (#981)
        '<path d="M87 41L92.6 36.8A7 7 0 1 0 93.95 41.87z" fill="#e8663c"/></svg>'
    )


def head(found: Visit, now: float) -> str:
    if found.last is None:
        return "visit #1"
    return f"visit #{found.number} · last: {when(found.last, now)}"


def build(lab):
    with ui.element("div").classes("yt-silly-shell"):
        crab = ui.html("", sanitize=False).classes("yt-silly-shell-crab")
        with ui.element("div").classes("yt-silly-shell-side"):
            where = ui.label().classes("yt-silly-shell-map")
            top = ui.label().classes("yt-silly-shell-top")
            line = ui.label(WAITING).classes("yt-silly-shell-line").mark("silly-shell-line")
        copy = button("Copy", lab.safe(lambda: take())).mark("silly-shell-copy")
    copy.set_visibility(False)
    crab.set_visibility(False)
    now: dict = {"key": None, "text": ""}

    def take() -> None:
        ui.clipboard.write(now["text"])
        set_button_label(copy, "Copied")

    def tick() -> None:
        place = lab.status.map_name if lab.status and lab.match_id is not None else None
        key = (lab.match_id, place) if place else None
        lab.sleep(key is None, WAITING)
        if key == now["key"]:
            return
        now["key"] = key
        found = visit(lab, place) if place else None
        now["text"] = found.line if found else ""
        crab.set_visibility(found is not None)
        top.set_text(head(found, lab.now) if found else "")
        top.set_visibility(found is not None)
        where.set_text(place_name(place) if place else "")
        where.set_visibility(found is not None)
        copy.set_visibility(bool(now["text"]))
        set_button_label(copy, "Copy")
        if found is None:
            line.set_text(WAITING)
            return
        crab.set_content(drawing(place))
        line.set_text(f"“{found.line}”" if found.line else NEW if found.last is None else QUIET)

    return tick


CSS = """
.yt-silly-shell { display: flex; align-items: center; gap: 12px; min-height: 48px; }
.yt-silly-shell-crab { flex: none; line-height: 0; animation: yt-silly-shell-walk .8s ease-out; }
.yt-silly-shell-side { flex: 1; min-width: 0; }
.yt-silly-shell-map { font: var(--yt-display-style) 800 26px/1 var(--yt-display); text-transform: var(--yt-display-case); }
.yt-silly-shell-top { font-size: 15px; font-weight: 700; color: var(--yt-muted); }
.yt-silly-shell-line { font-size: 18px; font-weight: 700; line-height: 1.2; margin-top: 2px; display: -webkit-box; -webkit-line-clamp: 3; -webkit-box-orient: vertical; overflow: hidden; }
@keyframes yt-silly-shell-walk { from { transform: translateX(-90px); } 30% { transform: translateX(-60px) rotate(-6deg); } 60% { transform: translateX(-25px) rotate(6deg); } to { transform: none; } }
@media (prefers-reduced-motion: reduce) { .yt-silly-shell-crab { animation: none; } }
"""  # noqa: E501

FEATURE = Feature(
    "shell",
    "Haunted shell",
    "A crab whispers something you typed on this map before. You can copy it.",
    build,
    order=30,
    css=CSS,
)
