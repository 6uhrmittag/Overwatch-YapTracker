"""Star sign of the night (#1065): the Star map's popup for one day in Sessions. Every match lights
up as a star with its map and one line you typed in it, the stars join into a picture, and the
night gets a silly name. It plays once and in CSS only: no timer here, nothing left once it's
closed. Results are never shown."""

from collections.abc import Callable, Sequence
from math import ceil, sqrt
from random import Random

from nicegui import ui

from yaptracker import days
from yaptracker.silly import _lab, slug, stars
from yaptracker.store.repo import MatchRow
from yaptracker.ui.components import button, count, place_name

FEWEST = 3  # matches: fewer stars are no picture
LABEL = "Star sign of the night"
HINT = "This day as a little sky: one star per match, and a name for the night."
SKIP = "Click the sky to skip to the end."
WIDTH = 1100  # px the popup's sky is about wide; places are in percent of the real width
STARS_S, JOIN_S, POP_S = 10.5, 2.6, 0.9  # about 15 s together
SLOWEST = 2.6  # seconds from one star to the next, at most
SHORT = 60  # letters: a line that fits under its star
FULL = 24  # more matches than this: one row of text per line, so the sky still fits a screen
ABOVE, BELOW, BELOW_FULL = 12, 68, 51  # px a star and its words need over and under its middle


def night_name(day: str) -> str:
    """By the day alone, so it stays the same when a match or a line is added or deleted."""
    return stars.constellation(day)


def layout(ids: Sequence[int]) -> tuple[list[tuple[float, float]], float, int]:
    """Where each match's star is (x in percent, y in px), how wide its words may be (percent) and
    how high the sky is. Each star takes the free field closest to its `stars.place`: a field has
    room for one star and its words, so nothing ever lies on something else."""
    n = len(ids)
    columns = min(6, max(4, ceil(sqrt(n * 1.5))))
    rows = max(3, ceil(n * 1.35 / columns))
    need = ABOVE + (BELOW if n <= FULL else BELOW_FULL)
    field_w, field_h = 100 / columns, max(need + 12, min(150, 560 / (rows + 0.5)))
    height = ceil(field_h * (rows + 0.5))  # every second column sits half a field lower
    free = [((c + 0.5) * field_w, (r + (c % 2) / 2) * field_h)
            for c in range(columns) for r in range(rows)]  # fmt: skip
    play_x, play_y = field_w * 0.07, field_h - need - 4  # what a star may move in its field
    spots = []
    for match_id in ids:
        x, y = stars.place(match_id, WIDTH, height)
        x = x / WIDTH * 100
        field = min(free, key=lambda f: ((f[0] - x) * WIDTH / 100) ** 2
                    + (f[1] + field_h / 2 - y) ** 2)  # fmt: skip
        free.remove(field)
        left, top = field
        top += ABOVE + 2
        spots.append((round(min(max(x, left - play_x), left + play_x), 2),
                      round(min(max(y, top), top + play_y), 1)))  # fmt: skip
    return spots, round(field_w - 2 * play_x - 1, 2), height  # 1: air between two words


def own_line(lab: _lab.Lab, match_id: int, keys: set[str]) -> str:
    """One line you typed in this match, always the same one; "" when there's none to show. None
    with a name in it, flagged or deleted (Lab.own_lines), and none about the result."""
    typed = [o.text for o in lab.own_lines(match_id, 20, keys) if o.who == "you"]
    typed = [text for text in typed if slug.calm(text)]
    short = [text for text in typed if len(text) <= SHORT]
    best = [text for text in short if len(text.split()) > 2] or short or typed
    return Random(match_id).choice(best) if best else ""


def sign_button(day: str, matches: Callable[[], Sequence[MatchRow]], redraw) -> None:
    """In a day's header, while the Star map is on and the day has enough matches. `matches`
    reads the day's again when it's clicked."""
    if not _lab.is_on(stars.FEATURE) or len(matches()) < FEWEST:
        return
    lab = _lab.Lab(stars.FEATURE, _lab.Moment())

    def click() -> None:
        now = matches()
        if not _lab.is_on(stars.FEATURE) or len(now) < FEWEST:  # changed since the page was drawn
            redraw()
            return
        popup(lab, day, now)

    button(LABEL, lab.safe(click), "quiet").mark("star-sign").props(f'title="{HINT}"')


def popup(lab: _lab.Lab, day: str, matches: Sequence[MatchRow]) -> None:
    keys = lab.name_keys()
    words = [(place_name(m.map) if m.map else "Some map", own_line(lab, m.id, keys))
             for m in matches]  # fmt: skip
    spots, wide, height = layout([m.id for m in matches])
    with ui.dialog() as dialog, ui.element("section").classes("yt-card yt-silly-stars-sign"):
        ui.html(f"<style>{CSS}</style>", sanitize=False).classes("yt-lab-css")
        with ui.element("div").classes("yt-card-body yt-silly-stars-sign-body"):
            stage = ui.element("div").classes("yt-silly-stars-sign-stage").mark("star-sign-stage")

            def play() -> None:
                stage.clear()  # new elements: their animations start over
                stage.classes(remove="yt-silly-stars-sign--done")
                with stage:
                    _picture(day, words, spots, wide, height)

            def finish() -> None:
                stage.classes(add="yt-silly-stars-sign--done")

            stage.on("click", lab.safe(finish))
            play()
            with ui.element("div").classes("yt-row"):
                button("Again", lab.safe(play)).mark("star-sign-again")
                ui.element("div").classes("yt-grow")
                button("Close", dialog.close, "quiet").mark("star-sign-close")
    dialog.on_value_change(lambda e: None if e.value else dialog.delete())  # gone once closed
    dialog.open()


def _picture(day: str, words, spots, wide: float, height: int) -> None:
    """The finished picture. What moves only comes in later (`backwards`), so without animations
    it is simply all there."""
    step = min(SLOWEST, STARS_S / len(spots))
    joined = step * len(spots)
    flat = [(x * WIDTH / 100, y) for x, y in spots]
    lines = stars.join(flat)
    with ui.element("div").classes("yt-silly-stars-sign-scroll"):
        with ui.element("div").classes("yt-silly-stars-sign-sky").style(f"height: {height}px"):
            drawn = "".join(
                f'<path d="M{a[0]:.1f} {a[1]}L{b[0]:.1f} {b[1]}" '
                f'style="animation-delay: {joined + JOIN_S * n / len(lines):.2f}s"/>'
                for n, (a, b) in enumerate(lines)
            )
            ui.html(f'<svg viewBox="0 0 {WIDTH} {height}" preserveAspectRatio="none" '
                    f'aria-hidden="true">{drawn}</svg>', sanitize=False).mark(
                        "star-sign-lines")  # fmt: skip
            for n, ((x, y), (map_name, line)) in enumerate(zip(spots, words, strict=True)):
                star = ui.element("div").classes("yt-silly-stars-sign-star").mark("star-sign-star")
                star.style(f"left: {x}%; top: {y}px; width: {wide}%; "
                           f"animation-delay: {n * step:.2f}s")  # fmt: skip
                with star:
                    ui.element("div").classes("yt-silly-stars-sign-dot").style(
                        f"animation-delay: {n * step:.2f}s")  # fmt: skip
                    ui.label(map_name).classes("yt-silly-stars-sign-map")
                    if line:
                        said = ui.label(line).classes("yt-silly-stars-sign-line")
                        if len(spots) > FULL:
                            said.classes(add="yt-silly-stars-sign-line--one")
    end = joined + JOIN_S
    with ui.element("div").classes("yt-silly-stars-sign-foot"):
        ui.label(SKIP).classes("yt-silly-stars-sign-skip").style(f"animation-delay: {end:.2f}s")
        with (
            ui.element("div")
            .classes("yt-silly-stars-sign-end")
            .style(f"animation-delay: {end:.2f}s")
        ):
            ui.label(night_name(day)).classes("yt-silly-stars-sign-name").mark("star-sign-name")
            ui.label(f"{days.title(day)} \u00b7 {count(len(spots), 'match', 'matches')}").classes(
                "yt-silly-stars-sign-small")  # fmt: skip


CSS = """
.yt-silly-stars-sign { width: min(1180px, 96vw); max-width: none !important; }
.yt-silly-stars-sign-body { box-sizing: border-box; max-height: calc(100vh - 50px); display: flex; flex-direction: column; gap: 10px; }
.yt-silly-stars-sign-stage { min-height: 0; display: flex; flex-direction: column; gap: 8px; cursor: pointer; }
.yt-silly-stars-sign-scroll { min-height: 0; overflow-y: auto; border-radius: var(--yt-radius-row); background: linear-gradient(#0b0f24, #1b1740); }
.yt-silly-stars-sign-sky { position: relative; overflow: hidden; }
.yt-silly-stars-sign-sky svg { position: absolute; inset: 0; width: 100%; height: 100%; }
.yt-silly-stars-sign-sky path { fill: none; stroke: #9fb7ff; stroke-width: 2; opacity: .6; vector-effect: non-scaling-stroke; animation: yt-silly-stars-sign-in .7s ease-out backwards; }
.yt-silly-stars-sign-star { position: absolute; transform: translateX(-50%); padding-top: 14px; box-sizing: border-box; text-align: center; color: #fff; text-shadow: 0 0 4px #0b0f24, 0 0 4px #0b0f24, 0 0 8px #0b0f24; animation: yt-silly-stars-sign-in .5s ease-out backwards; }
.yt-silly-stars-sign-dot { position: absolute; left: 50%; top: 0; width: 22px; height: 22px; margin: -11px 0 0 -11px; background: var(--yt-accent); clip-path: polygon(50% 0, 62% 38%, 100% 50%, 62% 62%, 50% 100%, 38% 62%, 0 50%, 38% 38%); animation: yt-silly-stars-sign-pop .7s ease-out backwards; }
.yt-silly-stars-sign-map, .yt-silly-stars-sign-line { width: fit-content; max-width: 100%; margin: 0 auto; background: rgba(18, 18, 48, .85); }
.yt-silly-stars-sign-map { font-size: 16px; line-height: 19px; font-weight: 800; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.yt-silly-stars-sign-line { font-family: var(--yt-chat-font); font-size: 15px; line-height: 17px; color: #d5dbee; overflow: hidden; overflow-wrap: anywhere; display: -webkit-box; -webkit-box-orient: vertical; -webkit-line-clamp: 2; }
.yt-silly-stars-sign-line--one { -webkit-line-clamp: 1; }
.yt-silly-stars-sign-foot { position: relative; flex-shrink: 0; }
.yt-silly-stars-sign-end { text-align: center; animation: yt-silly-stars-sign-big .9s ease-out backwards; }
.yt-silly-stars-sign-name { font: var(--yt-display-style) 800 56px/1.05 var(--yt-display); text-transform: var(--yt-display-case); color: var(--yt-accent-text); }
.yt-silly-stars-sign-small { font-size: 16px; color: var(--yt-muted); }
.yt-silly-stars-sign-skip { position: absolute; inset: 0; display: grid; place-items: center; font-size: 15px; color: var(--yt-muted); opacity: 0; animation: yt-silly-stars-sign-out .3s backwards; }
.yt-silly-stars-sign--done { cursor: default; }
.yt-silly-stars-sign--done * { animation: none !important; }
@keyframes yt-silly-stars-sign-in { from { opacity: 0; } }
@keyframes yt-silly-stars-sign-out { from { opacity: 1; } }
@keyframes yt-silly-stars-sign-pop { from { transform: scale(0) rotate(-90deg); } 60% { transform: scale(1.9); } to { transform: none; } }
@keyframes yt-silly-stars-sign-big { from { opacity: 0; transform: scale(.6); } 60% { opacity: 1; transform: scale(1.06); } to { transform: none; } }
@media (prefers-reduced-motion: reduce) { .yt-silly-stars-sign * { animation: none !important; } }
"""  # noqa: E501
