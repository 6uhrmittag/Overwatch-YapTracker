"""YAPPED (#705): what the slides say. The numbers come from yapped.py, the stage from
yapped_show.py; here a year becomes its slides, in the words of docs/yapped.md.

Every text is a template: nothing is made up, a line that needs a number the year doesn't have
is another line. Slides not built yet are left out.
"""

from collections.abc import Callable

from nicegui import ui

from yaptracker import days, yapped
from yaptracker.ui import (
    yapped_encore,
    yapped_habits,
    yapped_people,
    yapped_reveal,
    yapped_share_slide,
)
from yaptracker.ui.yapped_people import Extras
from yaptracker.ui.yapped_show import Slide, number
from yaptracker.yapped import Yapped

NOVEL_WORDS = 80_000
FULL_YEAR_DAYS = 300  # from here on "your year" really is a year


def title(y: Yapped) -> str:
    return f"YAPPED {y.year}"


def _opener(y: Yapped, x: Extras) -> Slide:
    whole = y.days_tracked >= FULL_YEAR_DAYS
    born = days.title(y.first_day, "%b %d") if y.first_day and not whole else ""
    return Slide(
        "opener", title(y), kicker="Your year in yaps",
        line="All 12 months of it. \U0001f389" if whole else "All {n} days of it. \U0001f389",
        count=None if whole else y.days_tracked,
        small=f"YapTracker was born on {born}. Before that, your yaps were lost to science."
        if born else "",
        confetti=True,
    )  # fmt: skip


def _total_yaps(y: Yapped, x: Extras) -> Slide:
    if y.my_words >= NOVEL_WORDS:
        line = f"That's {number(y.my_words)} words. That's a novel. A bad one. \U0001f4d6"
    else:
        line = (f"That's {number(y.my_words)} words. A novel has {number(NOVEL_WORDS)}. "
                "You wrote the blurb. \U0001f4d6")  # fmt: skip
    return Slide("total_yaps", "You yapped {n} times.", line, count=y.my_typed, mood="purple",
                 shake=True)  # fmt: skip


def percent(value: float) -> str:
    """0.1 -> "0.1", 20.0 -> "20"."""
    return f"{value:.1f}".removesuffix(".0")


def _top_percent(y: Yapped, x: Extras) -> Slide:
    if y.my_rank > 1:
        return Slide("top_percent", "Rank {n}. \U0001f948", "Somebody out-yapped you in your "
                     "own app. Rude.", kicker="Among your own yappers", count=y.my_rank,
                     mood="yellow")  # fmt: skip
    return Slide(
        "top_percent", f"Top {percent(y.my_top_percent)} % of yappers \U0001f3c6",
        f"Among the {number(y.speakers)} people in your own database. Still counts.",
        kicker="You're in the", mood="yellow", confetti=True, shake=True,
    )  # fmt: skip


def _word_of_year(y: Yapped, x: Extras) -> Slide:
    (word, times), others = y.top_words[0], y.top_words[1:]

    def runners_up() -> None:
        with ui.element("div").classes("yp-stickers").mark("yapped-runners-up"):
            for n, (other, count) in enumerate(others):
                with ui.element("div").classes("yp-sticker").style(f"--yp-n: {n}"):
                    ui.label(other)
                    ui.label(f"×{number(count)}").classes("yp-times")

    return Slide("word_of_year", word, "You wrote it {n} times. Nobody asked. \U0001f485",
                 kicker="Your word of the year", count=times, mood="pink", confetti=True,
                 extra=runners_up if others else None)  # fmt: skip


# The skyline's night (darker band) and the two hours everybody knows.
NIGHT_STARTS, NIGHT_ENDS = 22, 6
_AXIS = {0: "\U0001f319 0", 12: "\u2600\ufe0f 12"}


def _yap_clock(y: Yapped, x: Extras) -> Slide:
    latest = y.latest_clock or ""
    late = latest < f"{days.CUT_H:02d}:00" or latest >= "23:00"
    most = max(y.hours) or 1

    def skyline() -> None:
        # 24 bars from midnight to midnight, left to right: nobody reads that the wrong way
        # round (#727). Quiet hours are short bars, the night is darker, the peak says its hour.
        with ui.element("div").classes("yp-sky").mark("yapped-skyline"):
            for hour, yaps in enumerate(y.hours):
                column = ui.element("div").classes("yp-sky-h")
                column.style(f"--yp-h: {hour}; --yp-v: {yaps / most:.3f}")
                if hour < NIGHT_ENDS or hour >= NIGHT_STARTS:
                    column.classes("is-night")
                with column:
                    ui.element("i")
                    if hour == y.peak_hour:
                        column.classes("is-peak")
                        side = "is-left" if hour < 4 else "is-right" if hour > 19 else ""
                        with ui.element("span").classes(f"yp-sky-peak {side}"):
                            ui.label(f"{hour}:00").mark("yapped-peak-label")
                            ui.label("you, yapping")
                    if hour % 3 == 0:
                        ui.label(_AXIS.get(hour, str(hour))).classes("yp-sky-at")

    return Slide(
        "yap_clock", "Peak yap hour: {n}:00 \U0001f558",
        f"{y.peak_share:.0%} of your yaps happen then."
        + (f" Latest one: {latest}. " + ("Go to bed." if late else "Very responsible.")
           if latest else ""),
        count=y.peak_hour, mood="indigo", extra=skyline,
    )  # fmt: skip


_BUILDERS: dict[str, Callable[[Yapped, Extras], Slide | None]] = {
    "opener": _opener,
    "total_yaps": _total_yaps,
    "top_percent": _top_percent,
    "word_of_year": _word_of_year,
    "yap_clock": _yap_clock,
    **yapped_habits.BUILDERS,
    **yapped_people.BUILDERS,
    **yapped_reveal.BUILDERS,
    **yapped_encore.BUILDERS,
    **yapped_share_slide.BUILDERS,
}


def build(y: Yapped, extras: Extras | None = None) -> list[Slide]:
    """The year's slides in show order: those it has the data for and that are built.
    `extras`: the crew's name and the chat lines some slides show."""
    x = extras or Extras()
    built = (_BUILDERS[key](y, x) for key in yapped.slides(y) if key in _BUILDERS)
    return [slide for slide in built if slide is not None]  # None: its lines are missing
