"""Tea timer (#931): in the queue it says how long your own last gaps between two matches of this
queue usually were. It can't know this one, so it never counts down."""

from collections.abc import Sequence
from statistics import median

from nicegui import ui

from yaptracker.silly import Feature
from yaptracker.ui.components import place_name

LAST = 20  # gaps looked at
ENOUGH = 5
SHORTEST_S, LONGEST_S = 10.0, 15 * 60.0  # shorter: one match read as two; longer: a break
TEA_MIN = 3.0
LOOK_AT = 600  # newest matches read
WAITING = "the kettle waits for the queue"
IDK = "idk yet (._.)"

# started, ended, mode, source, was its end screen seen (never which result it showed)
Row = tuple[float, float | None, str | None, str, int]


def gaps(newest_first: Sequence[Row], mode: str) -> list[float]:
    """Seconds from the end of a match to the start of the next, both in this queue."""
    found, queue = [], mode.casefold()
    # chat outside a match can stand between two as a match without a start or an end
    newest_first = [m for m in newest_first if m[3] != "gap" or m[4]]
    for later, before in zip(newest_first, newest_first[1:], strict=False):
        same = all((m[2] or "").casefold() == queue for m in (later, before))
        # found by its chat ("gap"): it began earlier; no end screen: it ended later than we know
        if not same or before[1] is None or not before[4] or later[3] == "gap":
            continue
        if SHORTEST_S <= later[0] - before[1] <= LONGEST_S:
            found.append(later[0] - before[1])
            if len(found) == LAST:
                break
    return found


def half_minutes(seconds: float) -> float:
    return max(0.5, int(seconds / 30 + 0.5) / 2)


def minutes(number: float) -> str:
    """3.0 -> "3 min", 2.5 -> "2½ min"."""
    return f"{int(number) or ''}{'½' if number % 1 else ''} min"


def teas(number: float) -> str:
    whole = int(number // TEA_MIN)
    if whole:
        return f"enough for {whole} tea{'s' if whole > 1 else ''}"
    return "enough for half a tea" if number >= TEA_MIN / 2 else "enough for one sip"


def words(found: Sequence[float], mode: str | None) -> tuple[str, str]:
    """(big, small)"""
    if not mode:
        return IDK, "I couldn't read which queue this is."
    place = place_name(mode)
    if len(found) < ENOUGH:
        return IDK, f"{place}: I know {len(found)} of the {ENOUGH} waits I need."
    usual = half_minutes(median(found))
    return f"usually about {minutes(usual)}", (
        f"{teas(usual)}\nyour last {len(found)} {place} waits"
    )


CUP = (
    '<svg viewBox="0 0 64 60" width="64" height="60" aria-hidden="true">'
    '<g class="yt-silly-tea-steam" fill="none" stroke="var(--yt-muted)" stroke-width="3" '
    'stroke-linecap="round"><path d="M20 18q-5 -5 0 -9t0 -8M34 18q-5 -5 0 -9t0 -8"/></g>'
    '<path d="M46 30h5q9 0 7 9t-14 8" fill="none" stroke="var(--yt-accent)" stroke-width="5"/>'
    '<path d="M6 24h42v14q0 16 -14 16H20Q6 54 6 38z" fill="var(--yt-accent)"/>'
    '<ellipse cx="27" cy="25" rx="21" ry="4.5" fill="#7a4a1e"/>'
    '<circle cx="20" cy="38" r="2.6" fill="#3a2412"/><circle cx="34" cy="38" r="2.6" '
    'fill="#3a2412"/><path d="M23 43q4 4 8 0" fill="none" stroke="#3a2412" stroke-width="2.4" '
    'stroke-linecap="round"/></svg>'
)


def build(lab):
    with ui.element("div").classes("yt-silly-tea") as box:
        ui.html(CUP, sanitize=False).classes("yt-silly-tea-cup")
        with ui.element("div").classes("yt-silly-tea-side"):
            big = ui.label().classes("yt-silly-tea-big").mark("silly-tea-big")
            small = ui.label(WAITING).classes("yt-silly-tea-small")
    big.set_visibility(False)
    shown: list = [None]

    def tick() -> None:
        over = lab.match_id is not None and not lab.in_match
        lab.sleep(not over, WAITING)
        key = (lab.match_id, lab.status.mode) if over else None
        if key == shown[0]:
            return
        shown[0] = key
        big.set_visibility(over)
        box.classes(**{"add" if over else "remove": "yt-silly-tea--hot"})
        if not over:
            small.set_text(WAITING)
            return
        mode = lab.status.mode
        rows = lab.read(
            "SELECT started_at, ended_at, mode, source, outcome IS NOT NULL FROM matches "
            "ORDER BY id DESC LIMIT ?",
            (LOOK_AT,),
        )
        for label, text in zip((big, small), words(gaps(rows, mode or ""), mode), strict=True):
            label.set_text(text)

    return tick


CSS = """
.yt-silly-tea { display: flex; align-items: center; gap: 16px; min-height: 60px; }
.yt-silly-tea-cup { flex: none; line-height: 0; }
.yt-silly-tea-side { flex: 1; min-width: 0; }
.yt-silly-tea-big { font: var(--yt-display-style) 800 30px/1.05 var(--yt-display); }
.yt-silly-tea-small { white-space: pre-line; line-height: 1.3; font-size: 15px; font-weight: 700; color: var(--yt-muted); }
.yt-silly-tea-steam { opacity: 0; }
.yt-silly-tea--hot .yt-silly-tea-steam { opacity: 1; animation: yt-silly-tea-puff 1.2s ease-out; }
@keyframes yt-silly-tea-puff { from { opacity: 0; transform: translateY(12px); } to { opacity: 1; transform: none; } }
@media (prefers-reduced-motion: reduce) { .yt-silly-tea--hot .yt-silly-tea-steam { animation: none; } }
"""  # noqa: E501

FEATURE = Feature(
    "tea",
    "Tea timer",
    "Shows in the queue how long the wait usually is. It uses your own last 20 waits.",
    build,
    order=42,
    css=CSS,
)
