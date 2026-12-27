"""Barcode snail (#909): a match clock. She crosses the tile once in 15 minutes and her slime
trail has a stripe wherever somebody yapped. In the queue she starts again and shows how long the
queue takes. One step every 10 s, nothing runs in between."""

from nicegui import ui

from yaptracker.silly import Feature

CROSSING_S = 15 * 60
STEP_S = 10
NAP_S = 60 * 60  # an hour without a match is no queue any more
WAITING = "the snail naps. no match, no queue."
SAYS = {"match": "in this match", "queue": "since the last match"}
CHANNELS = ("team", "match", "group")
BARS = ((12, 3), (17, 1.5), (21, 4), (27, 1.5), (31, 3), (36, 1.5))  # (x, width) on her shell
WIDTH, SNAIL = 352, 62  # the drawing's width, and hers


def clock(status, now: float) -> tuple[str, float, int] | None:
    """("match" | "queue", when it began, seconds in whole steps), None: nothing to time."""
    if status is None or status.match is None:
        return None
    kind, begun = ("queue", status.ended_at) if status.ended else ("match", status.started_at)
    if begun is None or (kind == "queue" and now - begun > NAP_S):
        return None
    return kind, begun, int(max(0.0, now - begun)) // STEP_S * STEP_S


def place(seconds: float) -> int:
    """Where that second is on the trail; after 15 minutes: its end."""
    return round(min(1.0, max(0.0, seconds / CROSSING_S)) * (WIDTH - SNAIL))


def stripes(typed, begun: float, until: float) -> tuple[tuple[int, str], ...]:
    """(place, channel) of every yap on the trail so far."""
    return tuple(dict.fromkeys(
        (place(m.ts - begun), m.channel if m.channel in CHANNELS else "chat")
        for m in typed if not m.flagged and begun <= m.ts <= until))  # fmt: skip


def drawing(at: int, marks: tuple[tuple[int, str], ...]) -> str:
    """The trail with its stripes and the snail at its end. Numbers and our own words only."""
    lines = "".join(
        f'<rect x="{x}" y="31" width="3" height="17" rx="1.5" fill="var(--yt-{channel})"/>'
        for x, channel in marks
    )
    bars = "".join(f'<rect x="{x}" y="6" width="{w}" height="34"/>' for x, w in BARS)
    return f"""<svg viewBox="0 0 {WIDTH} 52" width="100%" aria-hidden="true">
<rect x="0" y="48" width="{WIDTH}" height="2" fill="var(--yt-line)"/>
<rect x="0" y="45" width="{at + 14}" height="6" rx="3" fill="#7dffc4"/>
<rect x="4" y="46" width="{at + 6}" height="1.8" rx=".9" fill="#fff" opacity=".85"/>{lines}
<g transform="translate({at} 0)">
<path d="M2 49 Q10 38 24 40 H44 Q48 38 48 28 Q48 20 54 20 Q61 20 60 29 Q58 49 46 49 Z"
 fill="#d9b48a"/><path d="M52 21 L49 10 M57 21 L60 10" stroke="#d9b48a" stroke-width="2.4"/>
<circle cx="49" cy="9" r="2.8" fill="#f2f4f8"/><circle cx="60" cy="9" r="2.8" fill="#f2f4f8"/>
<clipPath id="yt-silly-snail-shell"><circle cx="25" cy="23" r="16"/></clipPath>
<circle cx="25" cy="23" r="18" fill="#f2f4f8"/>
<g clip-path="url(#yt-silly-snail-shell)" fill="#12151c">{bars}</g></g></svg>"""


CSS = """
.yt-silly-snail-top { display: flex; align-items: baseline; gap: 8px; }
.yt-silly-snail-time { font: var(--yt-display-style) 800 26px/1 var(--yt-display); }
.yt-silly-snail-what { font-size: 15px; line-height: 1.2; font-weight: 700;
  color: var(--yt-muted); }
.yt-silly-snail-way { margin-top: 2px; }
.yt-silly-snail-way svg { display: block; }
"""


def build(lab):
    with ui.element("div").classes("yt-silly-snail-top"):
        time_label = ui.label().classes("yt-silly-snail-time").mark("snail-time")
        what = ui.label().classes("yt-silly-snail-what")
    way = ui.html("", sanitize=False).classes("yt-silly-snail-way")
    shown = [()]

    def tick():
        found = clock(lab.status, lab.now)
        lab.sleep(found is None, WAITING)
        marks = stripes(lab.typed, found[1], lab.now) if found else ()
        if (found, marks) == shown[0]:
            return
        shown[0] = found, marks
        kind, _, seconds = found or ("", 0.0, 0)
        time_label.set_text(f"{seconds // 60}:{seconds % 60:02d}" if found else "")
        what.set_text(
            {"match": "in this match", "queue": "since the last match"}.get(kind, WAITING)
        )
        way.set_content(drawing(place(seconds), marks))

    tick()
    return tick


FEATURE = Feature(
    "snail",
    "Barcode snail",
    "A snail crosses the tile in 15 minutes. Every yap is a stripe on her trail. "
    "Between matches she shows how long you wait.",
    build,
    order=35,
    css=CSS,
)
