"""YAPPED's way in (#705): the "is ready!" banner on Live (December to 15 January) and the
link that stays in Settings -> Your data. Both only read the day's result (yapped_ready)."""

from collections.abc import Callable
from datetime import date

from nicegui import ui

from yaptracker import ai_translate, config, demo, paths, runtime, yapped_ai
from yaptracker.ui import yapped_demo, yapped_show, yapped_slides
from yaptracker.ui.components import button
from yaptracker.ui.yapped_people import Extras, Line
from yaptracker.yapped import Quotes, Said, Yapped
from yaptracker.yapped_ai import Encore, Finale
from yaptracker.yapped_ready import Ready, banner_days, year_of

ready = Ready()  # the app's one; tests put their own here

today: Callable[[], date] = date.today  # tests set the day


def _in_match() -> bool:
    return runtime.matches is not None and runtime.matches.running


def _line(said: Said | None) -> Line | None:
    if said is None:
        return None
    picture = runtime.pictures.path(said.id, said.ts) if runtime.pictures is not None else None
    return Line(said.who, said.text, said.channel, picture)


AI_SPEND = "ai_spend.json"  # the month's AI spend, shared with translation (app.py)
AI_KEPT = "yapped_ai.json"  # the AI's finale, kept for the year


def finale(year: Yapped) -> Finale:
    """The encore: the AI's kept answer, else the house version; with an OpenRouter key also
    the way to ask (only a click does)."""
    cache = yapped_ai.Cache(paths.data_dir() / AI_KEPT)
    db = paths.db_file()

    def ask(with_lines: bool) -> Encore | str:
        if _in_match():  # reading a year of lines is for outside a match, like the numbers
            return yapped_ai.IN_MATCH
        who = config.identity()  # read before the network wait
        spend = runtime.ai_spend or ai_translate.Spend(paths.data_dir() / AI_SPEND)
        return yapped_ai.write(db, year, config.openrouter_key(), who.me, who.crew,
                               config.ai_cap(), spend, cache, with_lines)  # fmt: skip

    kept = cache.get(year.year) or yapped_ai.template(year)
    return Finale(kept, ask if config.openrouter_key().strip() else None)


def extras(quotes: Quotes, year: Yapped | None = None) -> Extras:
    """The names and lines for the slides: the crew as Settings knows it, lines with their
    pictures (#120) where those still exist."""
    crew = config.identity().crew
    return Extras(
        crew=crew[0] if len(crew) == 1 else Extras.crew,
        loudest=tuple(line for line in map(_line, quotes.loudest) if line is not None),
        first=_line(quotes.first),
        last=_line(quotes.last),
        finale=finale(year) if year is not None else None,
    )


def state() -> tuple[str, Yapped | None, Quotes | None]:
    """("ready", year, quotes), or why there is no show: "empty" (nothing in that year),
    "match" (worked out after the match), "working", "failed" (the next try waits), "off"
    (no database here)."""
    if demo.ENABLED:  # --dev: the made-up year
        return "ready", yapped_demo.year(), None
    if runtime.store is None:
        return "off", None, None
    day = today()
    ready.poke(paths.db_file(), day, _in_match())
    result = ready.get(day)
    if result is None:
        if ready.working:
            return "working", None, None
        return ("match" if _in_match() else "failed" if ready.failed else "working"), None, None
    return ("empty" if result.empty else "ready"), result.year, result.quotes


def watch() -> bool:
    """Open the show over the window. False: it isn't ready (the caller says why)."""
    what, year, quotes = state()
    if what != "ready" or year is None:
        return False
    x = yapped_demo.extras() if quotes is None else extras(quotes, year)
    yapped_show.show(yapped_slides.build(year, x), yapped_slides.title(year))
    if not demo.ENABLED:
        config.save_yapped_seen(year.year)  # its banner is done; Settings keeps the link
    return True


def banner() -> Callable[[], None]:
    """Live's "Your YAPPED 2026 is ready!"; returns its refresh. Gone once watched; "Later"
    hides it until the app is opened again."""
    client = ui.context.client  # "Later" holds for this window, whichever view is open
    seen = None if demo.ENABLED else config.yapped_seen()
    # pinned: YAPPED's own look under every theme (#981)
    look = "yt-banner yt-yapped-ready yt-pinned yt-hidden"
    with ui.element("div").classes(look).mark("yapped") as box:
        with ui.element("div").classes("yt-grow"):
            text = ui.label().classes("yt-yapped-ready-title").mark("yapped-ready-title")
            ui.label("Your whole year in yaps, as a loud little show.").classes("yt-hint")
        button("Later", lambda: hide(), "quiet").mark("yapped-later")
        button("Watch it", lambda: open_it(), "primary").mark("yapped-watch")

    def hide() -> None:
        client.yt_yapped_later = True
        box.classes(add="yt-hidden")

    def open_it() -> None:
        nonlocal seen
        if watch():
            seen = None if demo.ENABLED else config.yapped_seen()
            refresh()

    def refresh() -> None:
        day = today()
        done = seen == year_of(day)  # watched: nothing to work out for a banner
        if getattr(client, "yt_yapped_later", False) or not banner_days(day) or done:
            box.classes(add="yt-hidden")
            return
        what, year, _ = state()
        if what == "ready" and year is not None:
            text.set_text(f"Your YAPPED {year.year} is ready!")
            box.classes(remove="yt-hidden")
        else:
            box.classes(add="yt-hidden")

    return refresh


_WHY = {
    "empty": "Nothing to show yet: it needs a match with chat in {year}.",
    "match": "It gets ready right after this match.",
    "working": "Getting it ready…",
    "off": "Needs the database, which isn't open here.",
    "failed": "Couldn't read the database just now. Trying again in a few minutes.",
}


def settings_row() -> None:
    """Settings -> Your data: the link that stays, with its state in words."""
    with ui.element("div").classes("yt-row yt-wrap").mark("yapped-settings"):
        open_it = button("Watch YAPPED", lambda: open_show(), "secondary").mark("yapped-open")
        label = next(iter(open_it.default_slot.children))
        hint = ui.label().classes("yt-hint").mark("yapped-state")

    def open_show() -> None:
        if not watch():  # no longer ready (a new day's year): say the state again
            timer.activate()
            refresh()

    def refresh() -> None:
        what, shown, _ = state()
        year = shown.year if shown is not None else year_of(today())
        label.set_text(f"Watch YAPPED {year}")
        if what == "ready":
            open_it.props(remove="disabled")
            hint.set_text("Your year in yaps, as a show. Worked out on this PC, once a day.")
            timer.deactivate()  # nothing more to wait for
        else:
            open_it.props("disabled")
            hint.set_text(_WHY[what].format(year=year))

    timer = ui.timer(1.0, refresh)
    refresh()
