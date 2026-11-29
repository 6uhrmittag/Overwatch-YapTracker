"""Settings -> About: Last evenings (#379). How well each evening was read, newest first, so a
real drop shows at a glance. A table, no charts (parked)."""

import time
from html import escape

from nicegui import ui

from yaptracker import runtime
from yaptracker.evenings import percent, queue_known

COLUMNS = ("Evening", "Matches", "Map", "Queue", "Result", "Lines", "Unsure", "Chat", "Fixed",
           "CPU")  # fmt: skip
# What each column counts, on hover (#649: the legend under the table was too long to read).
EXPLAINED = {
    "Map": "Matches where I read the map at hero select.",
    "Queue": "Matches where I read the queue at hero select.",
    "Result": "Matches where I read the result.",
    "Unsure": "Lines I wasn't sure I read right.",
    "Chat": "Lines I couldn't place in Team, Match or Group.",
    "Fixed": "Lines you edited, moved or deleted.",
    "CPU": "All of YapTracker, as a share of one CPU core.",
}
EMPTY = (
    "After your first evening, a row shows up here. It lists matches, maps, results and "
    "reading quality."
)
HINT = "One row per evening, to spot a real drop. Hover a column name to see what it counts."


def evenings_table() -> None:
    rows = runtime.evenings.last(7) if runtime.evenings is not None else []
    ui.label("Last evenings").classes("yt-meta")
    if not rows:
        ui.label(EMPTY).classes("yt-hint").mark("evenings-empty")
        return
    head = "".join(
        f'<th title="{escape(EXPLAINED[name])}">{name}</th>' if name in EXPLAINED
        else f"<th>{name}</th>" for name in COLUMNS
    )  # fmt: skip
    body = "".join(
        "<tr>" + "".join(f"<td>{escape(str(cell))}</td>" for cell in _cells(e)) + "</tr>"
        for e in rows
    )
    ui.html(
        f'<div class="yt-evenings"><table><thead><tr>{head}</tr></thead>'
        f"<tbody>{body}</tbody></table></div>",
        sanitize=False,  # numbers and dates only, escaped
    ).mark("evenings")
    ui.label(HINT).classes("yt-hint")


def _cells(e: dict) -> tuple:
    day = time.strftime("%a %b %d", time.strptime(e["date"], "%Y-%m-%d")).replace(" 0", " ")
    return (day, e["matches"], percent(e["map"]), queue_known(e), percent(e["result"]),
            e["lines"], percent(e["low"]), percent(e.get("unknown")), e["fixed"],
            percent(e["cpu"]))  # fmt: skip
