"""YAPPED (#705), slides 11-14 and the reserves: the people of your year. The Bestie podium,
reunions, the Nope wall, your loudest match; then the slides that only fill in when others
are too thin. Texts from docs/yapped.md."""

from dataclasses import dataclass
from pathlib import Path

from nicegui import ui
from PIL import Image

from yaptracker.ui.components import sticker
from yaptracker.ui.yapped_show import Slide, number
from yaptracker.yapped import Yapped
from yaptracker.yapped_ai import Finale

COMMITTED = 10  # matches together from which a friendship is "commitment"
REPLAY_LINES = 60  # of the loudest match, as many scroll by


@dataclass(frozen=True)
class Line:
    """A chat line shown on a slide: its picture as it looked in Overwatch, else its text."""

    who: str
    text: str
    channel: str = "match"
    picture: Path | None = None


@dataclass(frozen=True)
class Extras:
    """What the slides need beyond the numbers: names and lines, looked up by the caller."""

    crew: str = "your crew"  # its name, or "your crew" for several
    loudest: tuple[Line, ...] = ()  # the loudest match's typed lines, in order
    first: Line | None = None  # my first yap of the year
    last: Line | None = None
    finale: Finale | None = None  # the encore: the AI's answer or the template, and how to ask


def _size(picture: Path | None) -> tuple[int, int] | None:
    """The picture's size, None when there is none to show (gone, or not a picture)."""
    if picture is None:
        return None
    try:
        with Image.open(picture) as file:
            width, height = file.size
    except OSError:
        return None
    return (width, height) if width and height else None


def _line(line: Line) -> None:
    size = _size(line.picture)
    if size is not None and line.picture is not None:
        # the size is said here: a picture without one has no width inside the rolling column.
        # Loaded at once: the browser's lazy loading doesn't see lines that roll in later.
        # Half its pixels: line pictures are kept enlarged for reading (#169).
        width, height = size
        ui.image(line.picture).classes("yp-chat-picture").props(
            f"no-spinner no-transition loading=eager ratio={width / height:.4f}"
        ).style(f"width: min(100%, {width / 2:.0f}px)")
        return
    with ui.element("div").classes(f"yp-chat-line yp-chat-line--{line.channel}"):
        ui.label(f"[{line.who}]:" if line.who else "").classes("yp-chat-who")
        ui.label(line.text)


def _bestie_podium(y: Yapped, x: Extras) -> Slide:
    first, rest = y.podium[0], y.podium[1:]
    besties = all(p.verdict == "friend" for p in y.podium)
    noted = " yp-podium--noted" if any(p.note for p in y.podium) else ""  # taller steps

    def podium() -> None:
        with ui.element("div").classes("yp-podium yp-podium--people" + noted).mark("yapped-podium"):
            for person in [*rest[:1], first, *rest[1:2]]:  # second, first, third
                place = 1 + y.podium.index(person)
                with ui.element("div").classes(f"yp-step yp-step--{place}"):
                    ui.label(person.name).classes("yp-step-name")
                    if person.note:  # your note's first line (#754): only here, with the name
                        ui.label(f"\u201c{person.note}\u201d").classes("yp-step-note").mark(
                            "yapped-podium-note"
                        )
                    if person.verdict:
                        sticker(person.verdict).classes("yt-sticker--mini")
                    ui.label(_matches(person.together)).classes("yp-step-sub")

    return Slide(
        "bestie_podium",
        "Your Bestie podium \U0001f947\U0001f948\U0001f949" if besties else "Your podium "
        "\U0001f947\U0001f948\U0001f949",
        "{n} matches together. That's commitment." if first.together >= COMMITTED
        else "Your longest friendship lasted {n} " + _plural(first.together, "match", "matches")
        + ". It was beautiful.",
        count=first.together, mood="yellow", confetti=True, extra=podium,
    )  # fmt: skip


def _plural(n: int, one: str, many: str) -> str:
    return one if n == 1 else many


def _matches(n: int) -> str:
    return f"{number(n)} {_plural(n, 'match', 'matches')}"


def _look_whos_back(y: Yapped, x: Extras) -> Slide:
    def chips() -> None:
        with ui.element("div").classes("yp-stickers").mark("yapped-met"):
            for n, text in enumerate((f"{number(y.yappers_met)} yappers met",
                                      f"{number(y.returners)} came back")):  # fmt: skip
                with ui.element("div").classes("yp-sticker").style(f"--yp-n: {n}"):
                    ui.label(text)

    once = f"{number(y.met_once)} {_plural(y.met_once, 'person', 'people')} met you exactly once."
    return Slide(
        "look_whos_back", "{n} " + _plural(y.reunions, "reunion", "reunions") + ". \U0001f501",
        once + " They're fine. Probably.", kicker="Look who's back!", count=y.reunions,
        mood="cyan", extra=chips,
    )  # fmt: skip


def _nope_wall(y: Yapped, x: Extras) -> Slide:
    def wall() -> None:
        # A checkbox per name: a click shows it, with no script and no trip to the app.
        with ui.element("div").classes("yp-wall").mark("yapped-wall").props("data-yp-own-click"):
            for n, person in enumerate(y.nopes):
                with ui.element("label").classes("yp-nope").style(f"--yp-n: {n}"):
                    ui.element("input").props('type="checkbox" aria-label="Show this name"')
                    ui.label(person.name).classes("yp-nope-name")
            ui.label("Names are blurred. Click one to see it.").classes("yp-wall-hint")

    count = len(y.nopes)
    return Slide(
        "nope_wall", "The Nope wall \U0001f6ab",
        f"{count} {_plural(count, 'person', 'people')}. You know what they did.",
        small=f"Overwatch offered a Report link on {number(y.spicy_lines)} yaps this year."
        if y.spicy_lines else "",
        mood="red", shake=True, extra=wall,
    )  # fmt: skip


_AFTER = {"victory": " And you still won.", "defeat": " You lost. Obviously."}


def _chattiest_match(y: Yapped, x: Extras) -> Slide:
    loud = y.loudest
    assert loud is not None  # the slide list only offers it with a loudest match
    lines = x.loudest[:REPLAY_LINES]

    def replay() -> None:
        with ui.element("div").classes("yp-replay").mark("yapped-replay"):
            # as long as its lines: the more lines, the longer the scroll takes
            with ui.element("div").classes("yp-replay-roll").style(f"--yp-lines: {len(lines)}"):
                for line in lines:
                    _line(line)

    minutes = round(loud.minutes) if loud.minutes else 0
    return Slide(
        "chattiest_match",
        "{n} yaps in " + f"{minutes} {_plural(minutes, 'minute', 'minutes')}. \U0001f525" if minutes
        else "{n} yaps in one match. \U0001f525",
        # what it was picked by (#754): how many typed in it, not its yaps alone
        f"{loud.yappers} {_plural(loud.yappers, 'person', 'people')} typed in it. "
        "Nobody touched the objective." + _AFTER.get(loud.outcome or "", ""),
        kicker="Your loudest match" + (f" · {loud.map}" if loud.map else ""),
        count=loud.yaps, mood="orange", shake=True, extra=replay if lines else None,
    )  # fmt: skip


# Reserves: only shown while the year has fewer than 13 slides. The languages slide is always
# in for The Translator (#754), after the reunions.


def _endorse_ledger(y: Yapped, x: Extras) -> Slide:
    return Slide("endorse_ledger", "You endorsed {n} people. \U0001faf6",
                 f"You got {number(y.endorsements_received)} back. Generous. Or needy.",
                 count=y.endorsed, mood="green")  # fmt: skip


def _switch_aholics(y: Yapped, x: Extras) -> Slide:
    return Slide("switch_aholics", "{n} hero switches seen. \U0001f500",
                 f"Most abandoned hero: {y.most_left_hero}. It's not you. It's them.",
                 count=y.switches, mood="purple")  # fmt: skip


def _languages(y: Yapped, x: Extras) -> Slide:
    return Slide("languages", "Yaps in {n} languages. \U0001f30d",
                 f"You understood {number(y.foreign_lines)} of them. With help.",
                 count=y.languages_heard, mood="cyan")  # fmt: skip


def _first_and_last(y: Yapped, x: Extras) -> Slide | None:
    if x.first is None:  # the line wasn't looked up (or is gone): nothing to begin with
        return None
    first, last = x.first, x.last

    def both() -> None:
        with ui.element("div").classes("yp-two-lines").mark("yapped-first-last"):
            _line(first)
            if last is not None:
                _line(last)

    return Slide("first_and_last", "It began with this.",
                 f"And this is where {y.year} left you." if last else "",
                 kicker="Your first yap", mood="indigo", extra=both)  # fmt: skip


BUILDERS = {
    "bestie_podium": _bestie_podium,
    "look_whos_back": _look_whos_back,
    "nope_wall": _nope_wall,
    "chattiest_match": _chattiest_match,
    "endorse_ledger": _endorse_ledger,
    "switch_aholics": _switch_aholics,
    "languages": _languages,
    "first_and_last": _first_and_last,
}
