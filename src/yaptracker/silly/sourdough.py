"""Sourdough (#915): a jar that rises one line every evening you play and never shrinks. Its
bubbles are words you typed tonight. The tenth evening makes it a loaf, then a new jar starts."""

import re
from collections.abc import Sequence
from random import Random

from nicegui import ui

from yaptracker import days
from yaptracker.auto_translate import outgoing
from yaptracker.silly import Feature
from yaptracker.silly._ai import OwnLine
from yaptracker.ui.components import count

FULL = 10  # evenings to a loaf
BUBBLES = 4
SHELF = 5  # loaves drawn
WAITING = "the jar sits there. it likes it here."
STILL = "blub."
_WORD = re.compile(r"[^\W\d_]{4,12}")


def fed(state: dict, day: str) -> dict:
    """One evening more, once per evening; going back in time changes nothing."""
    if day <= str(state.get("last") or ""):
        return state
    return {"evenings": int(state.get("evenings") or 0) + 1, "last": day}


def jar(evenings: int) -> tuple[int, int]:
    """(lines the dough stands at, whole loaves). The tenth evening is still this jar: full."""
    return ((evenings - 1) % FULL + 1 if evenings else 0), evenings // FULL


def bubbles(lines: Sequence[OwnLine], tonight: set[str]) -> list[str]:
    """The longest word of your newest lines of tonight, the newest first."""
    found: dict[str, None] = {}
    for line in reversed(lines):
        words = _WORD.findall(line.text) if line.who == "you" and line.text in tonight else []
        if words:
            found.setdefault(max(words, key=len).lower())
    return list(found)[:BUBBLES]


def typed_tonight(lab, day: str) -> set[str]:
    rows = lab.read(
        "SELECT ts, text FROM live_messages WHERE role = 'me' AND hero IS NULL AND ts > ?",
        (lab.now - 86400,),
    )
    return {outgoing(text or "") for ts, text in rows if days.day_of(ts) == day}


def face(luck: Random, x: float, y: float) -> str:
    mouth = luck.choice(("q4 5 8 0", "h8", "q4 8 8 0", "q2 4 4 0q2 4 4 0"))
    return (
        f'<circle cx="{x - 7}" cy="{y}" r="2.6" fill="#3a2412"/>'
        f'<circle cx="{x + 7}" cy="{y}" r="2.6" fill="#3a2412"/>'
        f'<path d="M{x - 4} {y + 6}{mouth}" fill="none" stroke="#3a2412" stroke-width="2.4" '
        'stroke-linecap="round"/>'
    )


def loaf_svg(number: int, width: int) -> str:
    """Loaf number 1, 2, ...: each has its own face, for good."""
    return (
        f'<svg viewBox="0 0 64 48" width="{width}" height="{width * 3 // 4}" aria-hidden="true" '
        'class="yt-silly-sourdough-new"><path d="M8 44C2 30 4 6 32 6s30 24 24 38z" fill="#c9843f" '
        'stroke="#8a5222" stroke-width="3" stroke-linejoin="round"/><path d="M20 14l6 7M31 11l6 7'
        'M42 13l5 6" stroke="#f3d9ad" stroke-width="3.5" stroke-linecap="round"/>'
        f"{face(Random(f'loaf {number}'), 32, 29)}</svg>"
    )


def jar_svg(lines: int) -> str:
    top = 70 - 5.4 * lines  # the face fits under line 1
    marks = "".join(f'<path d="M58 {70 - 5.4 * n:.1f}h8"/>' for n in range(1, FULL + 1))
    dough = (
        f'<path d="M9 84V{top:.1f}q7 -6 15 0t15 0t15 0t3 0V84q0 4 -4 4H13q-4 0 -4 -4z" '
        f'fill="#f0dcb4"/>{face(Random("jar"), 32, 75)}'
    )
    return (
        '<svg viewBox="0 0 72 94" width="72" height="94" aria-hidden="true">'
        f'<g class="yt-silly-sourdough-new">{dough if lines else ""}</g>'
        '<g fill="none" stroke="var(--yt-muted)" stroke-width="2">'
        f'{marks}</g><path d="M12 10h42M9 14q-3 4 -3 8v60q0 9 8 9h38q8 0 8 -9V22q0 -4 -3 -8z" '
        'fill="none" stroke="#a9c7d8" stroke-width="3" stroke-linecap="round"/>'
        '<rect x="10" y="3" width="46" height="9" rx="3" fill="var(--yt-accent)"/></svg>'
    )


def build(lab):
    with ui.element("div").classes("yt-silly-sourdough"):
        picture = ui.html("", sanitize=False).classes("yt-silly-sourdough-picture")
        with ui.element("div").classes("yt-silly-sourdough-side"):
            big = ui.label().classes("yt-silly-sourdough-big").mark("silly-sourdough-big")
            foam = ui.element("div").classes("yt-silly-sourdough-foam")
            shelf = ui.element("div").classes("yt-silly-sourdough-shelf")
    now: dict = {"state": lab.state, "event": None, "words": None}

    def draw_jar() -> None:
        lines, loaves = jar(int(now["state"].get("evenings") or 0))
        full = lines == FULL
        picture.set_content(loaf_svg(loaves, 88) if full else jar_svg(lines))
        big.set_text("it's a loaf!" if full else f"evening {lines} of {FULL}")
        shelf.clear()
        shelf.set_visibility(loaves > 0)
        with shelf:
            for number in range(max(1, loaves - SHELF + 1), loaves + 1):
                ui.html(loaf_svg(number, 36), sanitize=False)
            ui.label(count(loaves, "loaf", "loaves"))

    def draw_words(words: list[str], waiting: str) -> None:
        if (words, waiting) == now["words"]:
            return
        now["words"] = (words, waiting)
        foam.clear()
        with foam:
            for word in words:
                ui.label(word).classes("yt-silly-sourdough-bubble")
            if not words:
                ui.label(waiting).classes("yt-silly-sourdough-still")

    def tick() -> None:
        status = lab.status if lab.match_id is not None else None
        if status is None or status.started_at is None:
            lab.sleep(not now["state"].get("evenings"), WAITING)  # a jar with dough shows it
            draw_words([], WAITING)
            return
        lab.sleep(False)
        day = days.day_of(status.started_at)  # an app left open over night isn't an evening
        # a better reading of your line is an event too
        mine = [(m.id, m.text) for m in lab.typed if m.role == "me" and not m.flagged]
        event = (day, lab.match_id, mine)
        if event == now["event"]:
            return
        now["event"] = event
        state = fed(now["state"], day)
        if state != now["state"]:
            now["state"] = state
            lab.save(state)
            draw_jar()
        draw_words(bubbles(lab.own_lines(limit=30), typed_tonight(lab, day)), STILL)

    draw_jar()
    return tick


CSS = """
.yt-silly-sourdough { display: flex; align-items: center; gap: 16px; min-height: 94px; }
.yt-silly-sourdough-picture { flex: none; line-height: 0; }
.yt-silly-sourdough-side { flex: 1; min-width: 0; }
.yt-silly-sourdough-big { font: var(--yt-display-style) 800 28px/1 var(--yt-display); text-transform: var(--yt-display-case); }
.yt-silly-sourdough-foam { display: flex; flex-wrap: wrap; gap: 5px; margin-top: 6px; }
.yt-silly-sourdough-bubble { padding: 1px 10px 2px; border-radius: 99px; background: #f0dcb4; color: #3a2412; font-size: 15px; font-weight: 800; }
.yt-silly-sourdough-still { font-size: 15px; font-weight: 700; color: var(--yt-muted); }
.yt-silly-sourdough-shelf { display: flex; align-items: flex-end; gap: 4px; margin-top: 6px; padding-bottom: 2px; line-height: 1; border-bottom: 3px solid #8a5222; font-size: 15px; font-weight: 700; color: var(--yt-muted); }
.yt-silly-sourdough-new { transform-box: fill-box; transform-origin: bottom; animation: yt-silly-sourdough-rise .9s ease-out; }
@keyframes yt-silly-sourdough-rise { from { transform: scaleY(.6); } 70% { transform: scaleY(1.08); } to { transform: none; } }
@media (prefers-reduced-motion: reduce) { .yt-silly-sourdough-new { animation: none; } }
"""  # noqa: E501

FEATURE = Feature(
    "sourdough",
    "Sourdough",
    "A jar that rises one line every evening you play. Its bubbles are words you typed tonight.",
    build,
    order=60,
    css=CSS,
)
