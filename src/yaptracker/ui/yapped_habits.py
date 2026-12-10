"""YAPPED (#705), slides 6-10: your habits. Hello!, your hero, your maps, winning against
yapping, you against your crew. Texts from docs/yapped.md; each picture is plain CSS."""

from nicegui import ui

from yaptracker import game_lists
from yaptracker.ui.yapped_people import Extras
from yaptracker.ui.yapped_show import Slide, number
from yaptracker.yapped import Yapped

BUBBLES = 12  # speech bubbles on the Hello! slide
ONE_TRICK = 0.60  # from this share of the wheel lines on, the hero slide roasts
CURSED_BELOW = 0.45  # a map's win rate under this is cursed; else the lucky map is shown
CLEAR_POINTS = 3  # win rates this many points apart are a difference
BOTH_GG = 0.8  # the rarer gg-sayer says it at least this often of the other: both do


def _hello_counter(y: Yapped, x: Extras) -> Slide:
    lonely = y.hello_unanswered * 2 > y.my_hellos
    answered = round(BUBBLES * y.hello_answered / y.my_hellos)

    def bubbles() -> None:
        with ui.element("div").classes("yp-bubbles").mark("yapped-bubbles"):
            for n in range(BUBBLES):
                # the answered ones spread over the row, not all at its start
                back = answered and (n * answered) // BUBBLES != ((n + 1) * answered) // BUBBLES
                bubble = ui.label("Hello!").classes("yp-bubble").style(f"--yp-n: {n}")
                bubble.classes("is-back" if back else "is-lost")

    return Slide(
        "hello_counter", "You said Hello! {n} times. \U0001f44b",
        f"{number(y.hello_unanswered)} got no answer. The wheel is a lonely place." if lonely
        else f"{number(y.hello_answered)} people said it back. You are loved.",
        count=y.my_hellos, mood="cyan", extra=bubbles,
    )  # fmt: skip


def _main_hero(y: Yapped, x: Extras) -> Slide:
    share = y.top_hero_lines / y.hero_lines
    others = [h for h in game_lists.lists()["heroes"] if h != y.top_hero]

    def tags() -> None:
        with ui.element("div").classes("yp-tags").mark("yapped-heroes").props('aria-hidden="true"'):
            for n, hero in enumerate(others):
                ui.label(hero).classes("yp-tag").style(f"--yp-n: {n}")

    if share < ONE_TRICK:
        return Slide("main_hero", str(y.top_hero), "You also see other people. Healthy. "
                     "\U0001f3ad", kicker="Your top hero", mood="purple", extra=tags)  # fmt: skip
    return Slide(
        "main_hero", "{n} % " + f"{y.top_hero}.",
        f"Have you met the other {len(others)} heroes? They seem nice. \U0001f3ad",
        count=round(share * 100), mood="purple", shake=True, extra=tags,
    )  # fmt: skip


def win_rate(wins: int, decided: int) -> int:
    return round(100 * wins / decided) if decided else 0


def _map_of_yaps(y: Yapped, x: Extras) -> Slide:
    (top, played), rest = y.top_maps[0], y.top_maps[1:]
    line = f"{number(played)} matches. You basically live there."
    if y.cursed_map and y.cursed_map[1] / y.cursed_map[2] < CURSED_BELOW:
        name, wins, decided = y.cursed_map
        line = (f"Cursed map: {name}. {win_rate(wins, decided)} % wins in {decided} tries. "
                "Stop going there. ⛈️")  # fmt: skip
    elif y.lucky_map:
        name, wins, decided = y.lucky_map
        line = f"Lucky map: {name}. {win_rate(wins, decided)} % wins. Move in. \U0001f340"

    def podium() -> None:
        # second, first, third: like a real podium
        order = [*rest[:1], (top, played), *rest[1:2]]
        with ui.element("div").classes("yp-podium").mark("yapped-maps"):
            for name, matches in order:
                place = 1 + [m[0] for m in y.top_maps].index(name)
                with ui.element("div").classes(f"yp-step yp-step--{place}"):
                    ui.label(name).classes("yp-step-name")
                    ui.label(f"{number(matches)} matches").classes("yp-step-sub")

    return Slide("map_of_yaps", f"\U0001f451 {top}", line, kicker="Your map of yaps",
                 mood="green", confetti=True, extra=podium if rest else None)  # fmt: skip


def _win_vs_yap(y: Yapped, x: Extras) -> Slide:
    chatty, quiet = win_rate(y.chatty[1], y.chatty[0]), win_rate(y.quiet[1], y.quiet[0])
    diff = 100 * (y.chatty[1] / y.chatty[0] - y.quiet[1] / y.quiet[0])

    def race() -> None:
        with ui.element("div").classes("yp-race").mark("yapped-race"):
            for label, rate, lost in (("Chatty", chatty, diff <= -CLEAR_POINTS),
                                      ("Quiet", quiet, diff >= CLEAR_POINTS)):  # fmt: skip
                with ui.element("div").classes("yp-racer" + (" is-loser" if lost else "")):
                    ui.element("i").style(f"--yp-v: {rate / 100:.2f}")
                    ui.label(f"{rate} %").classes("yp-racer-rate")
                    ui.label(label).classes("yp-racer-name")

    if diff <= -CLEAR_POINTS:
        return Slide("win_vs_yap", "You win {n} % more when you shut up. \U0001f910",
                     f"Chatty: {chatty} %. Quiet: {quiet} %. Science has spoken.",
                     count=round(-diff), mood="red", shake=True, extra=race)  # fmt: skip
    if diff >= CLEAR_POINTS:
        return Slide("win_vs_yap", "You win {n} % more when you yap. \U0001f4e3",
                     "Keep talking. It's basically a strategy.",
                     count=round(diff), mood="green", confetti=True, extra=race)  # fmt: skip
    return Slide("win_vs_yap", "Yapping changes nothing.",
                 f"{chatty} % vs {quiet} %. You do it for love. \U0001f49b", mood="yellow",
                 extra=race)  # fmt: skip


def _crew_chemistry(y: Yapped, x: Extras) -> Slide:
    crew = x.crew
    name = crew[:1].upper() + crew[1:]
    if not (y.my_gg or y.crew_gg):
        line = "Nobody here says gg. Savages. \U0001f480"
    elif min(y.my_gg, y.crew_gg) >= BOTH_GG * max(y.my_gg, y.crew_gg):
        line = "You both say gg. Disgustingly wholesome. \U0001f91d"
    elif y.my_gg < y.crew_gg:
        line = (f"{name} said gg {number(y.crew_gg)} times. You: {number(y.my_gg)}. "
                "Manners: outsourced. \U0001f91d")  # fmt: skip
    else:
        line = (f"You said gg {number(y.my_gg)} times. {name}: {number(y.crew_gg)}. "
                "Somebody has to.")  # fmt: skip
    mine = y.my_typed / (y.my_typed + y.crew_typed)

    def tug() -> None:
        with ui.element("div").classes("yp-tug").mark("yapped-tug").style(f"--yp-v: {mine:.3f}"):
            with ui.element("div").classes("yp-tug-side"):
                ui.label("You").classes("yp-tug-name")
                ui.label(number(y.my_typed)).classes("yp-tug-n")
            with ui.element("div").classes("yp-rope"):
                ui.element("i")
            with ui.element("div").classes("yp-tug-side"):
                ui.label(name).classes("yp-tug-name")
                ui.label(number(y.crew_typed)).classes("yp-tug-n")

    return Slide("crew_chemistry", "Who yaps more?", line, kicker=f"You vs {crew}",
                 mood="orange", extra=tug)  # fmt: skip


BUILDERS = {
    "hello_counter": _hello_counter,
    "main_hero": _main_hero,
    "map_of_yaps": _map_of_yaps,
    "win_vs_yap": _win_vs_yap,
    "crew_chemistry": _crew_chemistry,
}
