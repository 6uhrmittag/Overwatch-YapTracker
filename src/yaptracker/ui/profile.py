"""A yapper's profile (#25, docs/ui/mockup/Profile): your verdict in one click, notes that save
themselves, how often you met, and everything they said, grouped by match."""

import time
from collections.abc import Callable

from nicegui import ui

from yaptracker import config, days, hero_switches, runtime
from yaptracker.glyphs import shown
from yaptracker.ui import backlog, icons
from yaptracker.ui.components import (
    VERDICTS,
    button,
    count,
    match_queue,
    place_name,
    saved_chip,
    spicy_mark,
    switch,
    when,
)
from yaptracker.ui.line_actions import (
    delete_button,
    edit_button,
    edited_mark,
    translate_button,
)
from yaptracker.ui.quick_verdict import CLICK_NOT_DRAG, changed, keep_verdict

# Yap-o-meter: yaps per match together.
_LEVELS = [(1, "Silent type"), (3, "Casual yapper"), (8, "Certified yapper"),
           (float("inf"), "Yap lord")]  # fmt: skip
_CHANNELS = {"team": "Team", "match": "Match", "group": "Group", "system": "System"}


def yap_level(yaps: int, matches: int) -> tuple[str, float]:
    """(label, bar fill 0..1) from how much they say per match."""
    per_match = yaps / max(1, matches)
    label = next(name for limit, name in _LEVELS if per_match < limit)
    return label, min(1.0, max(0.04, per_match / 10))


def profile(player_id: int, on_back: Callable[[], None]) -> None:
    store = runtime.store
    player = store.player(player_id) if store else None
    if player is None:
        on_back()
        return
    with ui.element("div").classes("yt-columns yt-profile"):
        with ui.element("div").classes("yt-profile-main"):
            button("\u2190 All yappers", on_back, "quiet").mark("back-to-yappers")
            ui.label(player.display_name).classes("yt-profile-name")
            aliases, heroes = store.aliases(player_id), store.player_heroes(player_id)
            # the heroes they switched between in chat's system lines, after the callouts' (#262)
            switches = hero_switches.of_player(
                store.switch_lines(), [player.display_name, *aliases]
            )
            heroes += [h for h in hero_switches.heroes(switches) if h not in heroes]
            with ui.element("div").classes("yt-row"):
                if heroes:
                    ui.label("Seen as " + ", ".join(heroes)).classes("yt-hint").mark("seen-as")
                if aliases:
                    ui.label("Also read as " + ", ".join(aliases)).classes("yt-hint")
                button(
                    "Same person as someone else? Merge into\u2026",
                    lambda: _merge_dialog(player_id, player.display_name),
                    "quiet",
                ).mark("merge")
            ui.label("Your verdict").classes("yt-h2")
            verdicts = ui.element("div").classes("yt-row").mark("verdicts")
            tiles = [
                (player.matches, "matches together"),
                (player.yaps, "yaps"),
                (_day(player.first_seen), "first met"),
                (when(player.last_seen).capitalize(), "last seen"),
            ]
            with ui.element("div").classes("yt-tiles"):
                for value, label in tiles:
                    with ui.element("div").classes("yt-tile"):
                        ui.label(str(value)).classes("yt-tile-value")
                        ui.label(label).classes("yt-meta")
            if player.spicy:  # a heads-up, never a verdict (#77)
                with ui.element("div").classes("yt-row yt-heads-up").mark("spicy-count"):
                    spicy_mark()
                    ui.label(
                        f"{count(player.spicy, 'spicy yap', 'spicy yaps')}: flagged by Overwatch "
                        "or by you. Your call what that means."
                    )
            level, fill = yap_level(player.yaps, player.matches)
            with ui.element("div").classes("yt-row"):
                ui.label("Yap-o-meter").classes("yt-h2")
                ui.label(level).classes("yt-meter-level").mark("yap-level")
            with ui.element("div").classes("yt-meter"):
                ui.element("div").classes("yt-meter-fill").style(f"width: {fill:.0%}")
            with ui.element("div").classes("yt-meter-scale"):
                for _, name in _LEVELS:
                    ui.label(name)
            with ui.element("div").classes("yt-row"):
                ui.label("Notes").classes("yt-h2")
                saved = ui.element("span").classes("yt-hidden")
                with saved:
                    saved_chip()
            notes = (
                ui.textarea(
                    value=player.notes,
                    placeholder="What do you want to remember? "
                    "\u201cHype L\u00facio, greet with a wahoo.\u201d",
                )  # fmt: skip
                .props("borderless autogrow debounce=600")
                .classes("yt-notes")
                .mark("notes")
            )
            ui.label("Saves by itself. Shows up on their card when they're back.").classes(
                "yt-hint"
            )
            if config.read_aloud():  # their voice for Read chat aloud (#982)
                voice_row(store, player_id)
            ui.label("Matches together").classes("yt-h2")
            _together(player_id, hero_switches.played(switches))
        with ui.element("aside").classes("yt-card yt-profile-yaps"):
            with ui.element("div").classes("yt-card-body"):
                with ui.element("div").classes("yt-row"):
                    ui.label("Their greatest yaps").classes("yt-h2 yt-grow")
                    if player.callouts:  # comms-wheel lines: kept, but out of the way (#182)
                        switch(f"Show callouts ({player.callouts})", False,
                               lambda on: show_yaps(on)).mark("show-callouts")  # fmt: skip
                note = ui.label().classes("yt-hint yt-hidden").mark("profile-still-reading")
                backlog.follow({None: note}, backlog.player_note)  # (#502)
                said = ui.element("div").classes("yt-their-yaps")

                def show_yaps(callouts: bool) -> None:
                    said.clear()
                    with said:
                        _yaps(player_id, callouts)

                show_yaps(False)

    def render_verdicts(current: str | None) -> None:
        verdicts.clear()
        with verdicts:
            for value, (label, _) in VERDICTS.items():
                on = value == current
                b = ui.element("button").classes(f"yt-verdict yt-verdict--{value}")
                b.props(f'type="button" aria-pressed="{str(on).lower()}"').mark(f"verdict-{value}")
                if on:
                    b.classes(add="is-on")
                with b:
                    ui.element("span").classes("yt-verdict-dot")
                    ui.label(label)
                b.on("click", lambda value=value: pick(value))

    def pick(value: str) -> None:
        current = store.player(player_id).verdict
        new = None if value == current else value  # clicking it again takes it back
        keep_verdict(store, player_id, new)
        render_verdicts(new)

    def save_notes(e) -> None:
        store.set_notes(player_id, e.value or "")
        saved.classes(remove="yt-hidden")

    notes.on_value_change(save_notes)
    render_verdicts(player.verdict)


def voice_row(store, player_id: int) -> None:
    """Which voice reads this yapper (#982): it picks itself, or the one you choose here."""
    from yaptracker.voice import characters
    from yaptracker.voice.engine import VOICES
    from yaptracker.voice.service import voice_name

    with ui.element("div").classes("yt-row"):
        ui.label("Voice").classes("yt-h2")
        saved = ui.element("span").classes("yt-hidden")
        with saved:
            saved_chip()
    with ui.element("div").classes("yt-row yt-filters"):
        choices = ui.element("div").classes("yt-seg yt-seg--wrap").mark("player-voice")
        try_it = button("Try it", lambda: listen(), "quiet").mark("player-voice-try")
    ui.label(
        "For Read chat aloud. Picks itself: one of your ticked voices, the same one for a whole "
        "match. A number is a plain voice, a name one of the characters. A voice picked here "
        "is one on this PC, also with online voices."
    ).classes("yt-hint")

    def listen() -> None:
        voice = store.voice_of(player_id)
        if runtime.read_aloud is not None and voice is not None:
            runtime.read_aloud.try_it(voice)

    def choose(voice: int | None) -> None:
        store.set_voice(player_id, voice)
        saved.classes(remove="yt-hidden")
        show()

    def show() -> None:
        choices.clear()
        chosen = store.voice_of(player_id)
        running = runtime.read_aloud is not None and runtime.read_aloud.running
        if chosen is None or not running:
            try_it.props('disabled title="Pick a voice first, with Read chat aloud on"')
        else:
            try_it.props(remove="disabled title")
        with choices:
            for voice in (None, *range(VOICES), *characters.IDS):
                item = ui.element("button").classes("yt-seg-item").props('type="button"')
                item.mark("player-voice-auto" if voice is None else f"player-voice-{voice + 1}")
                if voice == chosen:
                    item.classes(add="is-active").props('aria-pressed="true"')
                with item:
                    if voice is None:
                        ui.label("Picks itself")
                    else:  # the ten by their number, a character (#1045) by its name
                        ui.label(voice_name(voice) if characters.of(voice) else str(voice + 1))
                item.on("click", lambda voice=voice: choose(voice))

    show()


def _merge_dialog(player_id: int, name: str) -> None:
    """OCR made two players of one person (#28): pick the other one, confirm, done."""
    from yaptracker import paths
    from yaptracker.store.backups import before_merge
    from yaptracker.ui.yappers import matching

    store = runtime.store
    with ui.dialog() as dialog, ui.element("section").classes("yt-card yt-merge"):
        body = ui.element("div").classes("yt-card-body")

    def pick() -> None:
        body.clear()
        with body:
            ui.label(f"Merge {name} into\u2026").classes("yt-h2")
            box = ui.input(placeholder="The name to keep").props("dense borderless autofocus")
            box.classes("yt-lookup-box").mark("merge-search")
            results = ui.element("div").classes("yt-lookup-results")

            def search(e) -> None:
                results.clear()
                others = [p for p in store.players() if p.id != player_id]
                with results:
                    for other in matching(others, store.player_names(), e.value or "")[:6]:
                        row = ui.element("div").classes("yt-lookup-row").mark("merge-pick")
                        row.on("click", lambda o=other: confirm(o.id, o.display_name))
                        with row:
                            ui.label(other.display_name).classes("yt-lookup-name")

            box.on_value_change(search)

    def confirm(target_id: int, target: str) -> None:
        body.clear()
        with body:
            ui.label(f"{name} \u2192 {target}?").classes("yt-h2")
            ui.label(
                f"Their yaps, notes and spellings move over to {target}. {name} is gone "
                "afterwards. I make a backup first, so you can undo this."
            ).classes("yt-hint")
            with ui.element("div").classes("yt-actions"):
                button("Back", pick, "quiet")
                button(f"Merge into {target}", lambda: merge(target_id), "primary").mark("merge-ok")

    def merge(target_id: int) -> None:
        before_merge(store.backup_to, paths.backup_dir())
        store.merge_players(player_id, target_id)
        changed()  # their lines, and maybe their sticker, are the other one's now
        if runtime.players is not None:
            runtime.players.reload()
        client = ui.context.client  # before closing: a closed dialog deletes itself
        dialog.close()
        client.yt_show("yappers", player_id=target_id)

    pick()
    dialog.on_value_change(lambda e: None if e.value else dialog.delete())  # gone once closed
    dialog.open()


def _day(ts: float | None) -> str:
    return time.strftime("%b %d", time.localtime(ts)).replace(" 0", " ") if ts else "-"


def _first_line(said: list):
    """Their first typed line of a match (a callout only if they typed nothing); `said`: newest
    first, as the store gives it."""
    return next((m for m in reversed(said) if not m.hero), said[-1])


def _opens_match(element: ui.element, match_id: int, line_id: int | None) -> None:
    """One click (or Enter) opens the match in Sessions at their first line there (#388); at
    its top when they only switched heroes (#573)."""

    def open_match() -> None:
        ui.context.client.yt_show("sessions", match_id=match_id, line_id=line_id)

    title = "Open this match" + (", at their first line" if line_id is not None else "")
    element.props(f'role="button" tabindex="0" title="{title}"')
    element.on("click", open_match)
    element.on("keydown.enter", open_match)


def _match_link(heading: ui.element, match_id: int, said: list) -> None:
    """A heading in their yaps opens its match (#388)."""
    heading.classes(add="yt-match-title--link").mark(f"match-link match-link-{match_id}")
    _opens_match(heading, match_id, _first_line(said).id)


def _together(player_id: int, played: dict[int | None, str]) -> None:
    """Every match they wrote or switched heroes in (#573), newest first, one click to each
    (#388, Void's idea): day and number as in Sessions, map, queue, result, the heart, how much
    they wrote, and the heroes they switched between ("Played Sierra → Vendetta", #262)."""
    from yaptracker.ui.views import _OUTCOMES  # views imports this module

    store = runtime.store
    matches = store.player_match_rows(player_id)
    if not matches:
        ui.label("No matches together yet. Once they write in a match, it's listed here.").classes(
            "yt-hint"
        ).mark("together-empty")
        return
    by_match: dict[int, list] = {}
    for message in store.player_messages(player_id, callouts=True):
        by_match.setdefault(message.match_id, []).append(message)
    numbers = store.day_numbers({m.id for m in matches})
    with ui.element("div").classes("yt-together").mark("together"):
        for match in matches:
            said = by_match.get(match.id, [])
            if not said and match.id not in played:
                continue
            key, number = numbers.get(match.id, (match.day or days.day_of(match.started_at), None))
            when_ = days.title(key, "%a, %b %d") + (f" \u00b7 Match {number}" if number else "")
            typed = sum(1 for m in said if not m.hero)
            what = [place_name(match.map) if match.map else None,
                    match_queue(match),
                    _OUTCOMES.get(match.outcome or "", None),
                    count(typed, "yap", "yaps") if typed else "callouts only" if said else None,
                    f"Played {played[match.id]}" if match.id in played else None]  # fmt: skip
            row = ui.element("div").classes("yt-together-row").mark(f"together-{match.id}")
            with row:
                ui.label(when_).classes("yt-together-when")
                if match.loved_at:  # hearted (#282)
                    ui.html(icons.HEART, sanitize=False).classes("yt-heart-mark").props(
                        'title="Loved"'
                    )
                ui.label(" \u00b7 ".join(w for w in what if w)).classes("yt-meta")
            _opens_match(row, match.id, _first_line(said).id if said else None)


def _yaps(player_id: int, callouts: bool = False) -> None:
    from yaptracker.ui.views import restyle_channel, show_picture  # views imports this module

    store = runtime.store
    messages = store.player_messages(player_id, callouts)
    if not messages:
        ui.label("They haven't written anything yet. Strong silent type.").classes("yt-hint")
        return
    by_match: dict[int | None, list] = {}
    for message in messages:
        by_match.setdefault(message.match_id, []).append(message)
    numbers = store.day_numbers(set(by_match) - {None})  # day and number, as in Sessions (#440)
    badges = {}  # a match still being read says so (#502)
    for match_id, said in by_match.items():
        key, number = numbers.get(match_id, (days.day_of(said[0].ts), None))
        day = days.title(key, "%a, %b %d")
        title = f"{day} \u00b7 Match {number}" if number else day
        with ui.element("div").classes("yt-row yt-row--wrap"):
            heading = ui.label(title).classes("yt-match-title")
            if match_id is not None:
                _match_link(heading, match_id, said)
                badges[match_id] = backlog.badge_label()
        for message in reversed(said):  # in the order they said it
            channel = message.channel if message.channel in _CHANNELS else "chat"
            callout = " yt-their-yap--callout" if message.hero else ""
            with ui.element("div").classes("yt-their-yap" + callout) as line:
                ch = ui.label(_CHANNELS.get(channel, "Chat")).classes(f"yt-line-ch yt-ch-{channel}")
                text = ui.label(shown(message.text)).classes("yt-line-text")
                edited = edited_mark(message)
                if message.hero:
                    ui.label(f"as {message.hero}").classes("yt-meta")
                if message.flagged:
                    spicy_mark()
            # its picture, channel and spicy switch, as in Live (#283)
            line.on("click", lambda m=message, ch=ch: show_picture(
                m, on_channel=lambda picked, ch=ch: restyle_channel(ch, picked)),
                js_handler=CLICK_NOT_DRAG)  # fmt: skip
            line.mark(f"their-yap line-{message.id}")
            translate_button(line, message, line)  # with Translate chat on (#468)
            edit_button(line, message.id, text, edited)  # quick fixes (#227)
            delete_button(line, lambda m=message: [m.id])
    typed = sum(1 for m in messages if not m.hero)
    ui.label(count(typed, "yap", "yaps") + " in total").classes("yt-meta")
    backlog.follow(badges, backlog.badge)
