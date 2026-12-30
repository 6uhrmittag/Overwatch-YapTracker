"""The five views behind the icon rail. Placeholders until their milestones land."""

import html
import time
from types import SimpleNamespace

import numpy as np
from nicegui import run, ui
from PIL import Image

from yaptracker import __version__, config, days, game_lists, logs, paths, runtime, system_info
from yaptracker import reading_mode as modes
from yaptracker.capture.black import SAY as BLACK_SAY
from yaptracker.capture.stats import CAPTURE
from yaptracker.capture.watcher import fps
from yaptracker.debug import DISK_LOW_SAY
from yaptracker.glyphs import GLYPH
from yaptracker.glyphs import shown as with_emoji
from yaptracker.matches import AFTER_END_GAP_S
from yaptracker.reader import FAIL_LIMIT
from yaptracker.snaps import MAX_LINES
from yaptracker.store.backups import last_backup
from yaptracker.ui import backlog, tiktok_lab, timing, yapped_entry
from yaptracker.ui.calibrate import calibrate
from yaptracker.ui.chat_colours import chat_colours_card
from yaptracker.ui.components import (
    SPICY,
    VERDICTS,
    button,
    callout_toggle,
    count,
    queue_name,
    saved_chip,
    set_button_label,
    size_label,
    sub_page,
    switch,
)
from yaptracker.ui.crew import crew_card
from yaptracker.ui.evenings import evenings_table
from yaptracker.ui.exports import export_card
from yaptracker.ui.familiar_cards import FacesStrip
from yaptracker.ui.heart import Heart
from yaptracker.ui.hotkeys import hotkeys_card
from yaptracker.ui.line_actions import (
    delete_button,
    edit_button,
    edited_mark,
    show_line_mark,
    translate_button,
)
from yaptracker.ui.lookup import lookup_card
from yaptracker.ui.name_marks import FRESH_S, NameMarks, system_name, update_mark
from yaptracker.ui.picker import LinePicker, visible_lines
from yaptracker.ui.picture_cap import picture_cap
from yaptracker.ui.quick_verdict import CLICK_NOT_DRAG, changes, clickable_name, link_name
from yaptracker.ui.reading import reading_card
from yaptracker.ui.setup import setup_wizard, startup_card
from yaptracker.ui.silly_lab import LabArea, experimental_card
from yaptracker.ui.snap_dialog import snap_dialog
from yaptracker.ui.theme_card import theme_card
from yaptracker.ui.translate_card import translate_card
from yaptracker.ui.updates import update_banner, update_section
from yaptracker.ui.voice_card import read_aloud_card
from yaptracker.ui.who_wrote import WhoWrote


def _header(title: str) -> None:
    with ui.element("header").classes("yt-header"):
        ui.label(title).classes("yt-h1")


# Why capture stopped, for the Live banner (#75). Orange heads-up, not a red alarm.
_WHY = {
    "crash": "capture stopped",
    "no_frames": "no picture from Overwatch",
    "window_lost": "lost the Overwatch window",
}
# ... and what to do about it (#137): mostly nothing, it fixes itself.
_TODO = {
    "crash": "I'm restarting it. If this keeps coming back, Settings \u2192 Open logs shows why.",
    "no_frames": "Is Overwatch minimised? Bring it up once, I keep trying.",
    "window_lost": "I'm looking for it again, nothing to do.",
}
# Read from the screen, a window over the chat box isn't chat (#497): said while it lasts.
COVERED_SAY = ("Another window covers Overwatch's chat box ({what}), so I'm not reading it. "
               "Move it off the chat box. I read again as soon as it's free.")  # fmt: skip


def _backup_text() -> str:
    """'Last backup: today 18:02 · 7 kept' (#125)."""
    newest = last_backup(paths.backup_dir())
    if newest is None:
        return "No daily backup yet. I make the first one when Overwatch isn't running."
    when, kept = newest
    day = time.strftime("%Y-%m-%d", time.localtime(when))
    today = time.strftime("%Y-%m-%d")
    yesterday = time.strftime("%Y-%m-%d", time.localtime(time.time() - 86400))
    label = {today: "today", yesterday: "yesterday"}.get(day, day)
    return f"Last backup: {label} {time.strftime('%H:%M', time.localtime(when))} \u00b7 {kept} kept"


# How an ended match shows in the Live header (#94).
_OUTCOMES = {"victory": "won", "defeat": "lost", "draw": "draw"}
_RESULTS = {"victory": "Victory", "defeat": "Defeat", "draw": "Draw"}
BETWEEN = "In the queue or menu \u00b7 the next match starts at hero select"
MATCH_HINT = "Usually not needed: matches start at hero select and end at the result screen."


def _name(text: str) -> str:
    """ "KING'S ROW" -> "King's Row"; "Throne of Anubis" stays."""
    return game_lists.display(text)


def _minutes(seconds: float) -> str:
    minutes, seconds = divmod(max(0, int(seconds)), 60)
    return f"{minutes}:{seconds:02d}"


def match_state(where, now: float) -> tuple[str, str]:
    """The match in words for the Live header (#268): the pill's text and the line under it.
    Post-match chat still belongs to the match for AFTER_END_GAP_S, then it's the queue."""
    if where is None or where.match is None:
        return "Between matches", BETWEEN
    if not where.ended:
        mode = queue_name(where.mode, where.mode_guessed) if where.mode else None  # (#554)
        place = " \u00b7 ".join(p for p in (_name(where.map_name) if where.map_name else None,
                                              mode) if p)  # fmt: skip
        return (
            "In a match",
            f"{place or f'Match {where.match}'} \u00b7 {_minutes(now - where.started_at)}",
        )
    if where.ended_at is None or now - where.ended_at >= AFTER_END_GAP_S:
        return "Between matches", BETWEEN
    on_map = f" on {_name(where.map_name)}" if where.map_name else ""
    return "Match over", (f"{_RESULTS.get(where.outcome, 'Over')}{on_map} \u00b7 "
                          f"{_minutes(where.ended_at - where.started_at)} \u00b7 waiting for the "
                          "next one")  # fmt: skip


# Chat line chips (docs/ui/mockup/Live): the channel, in its colour. Unsure typed lines say "Chat".
_CHANNELS = {"team": "Team", "match": "Match", "group": "Group", "system": "System"}


def same_callout(a, b) -> bool:
    """The same comms-wheel callout again ("Enemy Sombra!" x4): shown once with a count (#185)."""
    return (a is not None and a.hero is not None and (a.speaker_raw, a.hero, a.text)
            == (b.speaker_raw, b.hero, b.text))  # fmt: skip


def repeat(row: dict, message_id: int | None = None) -> None:
    row["times"] += 1
    if message_id is not None:
        row["ids"].append(message_id)  # deleting the row deletes them all (#227)
    row["count"].set_text(f"\u00d7{row['times']}").classes(remove="yt-hidden")


# A click that ends a text selection isn't a pick (#221, #325); shift-click picks a stretch.
PICK_NOT_DRAG = "(e) => { if (window.getSelection().isCollapsed) emit({shiftKey: e.shiftKey}); }"


def colour_line(line: ui.element, verdict: str | None) -> None:
    """A known player's line: the underline and tint in their verdict colour, or neither."""
    old = " ".join(["yt-line--known", *(f"yt-known--{v}" for v in VERDICTS)])
    new = f"yt-line--known yt-known--{verdict}" if verdict else ""
    line.classes(add=new, remove=old)


def chat_line(
    message, started_at: float | None, verdict: str | None = None, on_click=None, marks=None
) -> dict:
    """One chat row (Live feed, transcripts #29): time in the match, channel, who (you for own
    lines, a crew tag for crew), text. Known players get their verdict colour (docs/ui.md) and,
    with `marks` (NameMarks), a small verdict mark next to the name, system lines too (#519).
    Comms-wheel callouts are small and dimmed, with the hero (#185)."""
    channel = message.channel if message.channel in _CHANNELS else "chat"
    callout = " yt-line--callout" if message.hero else ""
    with (
        ui.element("div")
        .classes(f"yt-line yt-line--{channel}{callout}")
        .mark(f"chat-line line-{message.id}") as line
    ):
        colour_line(line, verdict)
        seconds = int(message.ts - started_at) if started_at else 0
        before = "-" if seconds < 0 else ""  # chat before the match started (#307)
        seconds = abs(seconds)
        ui.label(f"{before}{seconds // 60}:{seconds % 60:02d}").classes("yt-line-time")
        ch = ui.label(_CHANNELS.get(channel, "Chat")).classes(f"yt-line-ch yt-ch-{channel}")
        # Name, chips, text and hero flow like one sentence: in a narrow window the text wraps
        # under the name, never a few letters per line (#226).
        with ui.element("div").classes("yt-line-body"):
            at_end = system_name(message)[1]  # "You endorsed x!": the name ends the line
            mark = marks.add(message) if marks is not None and not at_end else None  # (#519)
            name = ui.label().classes(f"yt-line-name yt-ch-{channel}")
            clickable_name(name, message)  # verdict, note, profile in one click (#220)
            if message.role == "crew":
                ui.label("crew").classes("yt-crew-badge")
            text = ui.html("", sanitize=False).classes("yt-line-text")
            if marks is not None and at_end:
                mark = marks.add(message)
            edited = edited_mark(message)  # fixed by hand (#227)
            if message.hero:
                ui.label(f"\u00b7 as {message.hero}").classes("yt-line-hero")
            times = ui.label().classes("yt-line-times yt-hidden").mark("repeat-count")
    if on_click:  # picking lines for a snap (#64): on_click(shift); not when it ends a selection
        line.on("click", lambda e: on_click(bool((e.args or {}).get("shiftKey"))),
                js_handler=PICK_NOT_DRAG)  # fmt: skip
    else:
        # how it looked (#120, #128); not when the click ends a text selection (#221)
        line.on("click", lambda: show_picture(message, row), js_handler=CLICK_NOT_DRAG)
    row = {"name": name, "text": text, "shown": None, "line": line, "count": times, "times": 1,
           "ids": [message.id], "edited": edited, "ch": ch, "channel": channel,
           "mark": mark, "message": message}  # fmt: skip
    # Translate flows after the text: no width off it (#226)
    body = row["body"] = text.parent_slot.parent
    row["translated"] = translate_button(body, message, body)  # Translate chat on (#468, #469)
    edit_button(line, message.id, text, edited)  # a misread line: fixed in place (#227)
    delete_button(line, lambda: row["ids"])  # a doubled or wrong line: gone in one click (#227)
    fill_line(row, message)
    return row


AGAIN_HINT = "It fixes misread lines from their pictures. Lines I never saw can't be found."


def show_picture(message, row: dict | None = None, on_channel=None) -> None:
    """A click on a line: its picture (#120, #128), its channel (#283) and the spicy switch
    (#77). `row`: the chat row to update when the channel changes; or `on_channel(channel)`
    for rows of another shape (profiles)."""
    message = runtime.store.message(message.id) if runtime.store else None
    if message is None:
        return
    path = runtime.pictures.path(message.id, message.ts) if runtime.pictures else None
    with ui.dialog() as dialog, ui.element("section").classes("yt-card yt-picture"):
        with ui.element("div").classes("yt-card-body"):
            if path is not None and path.exists():
                ui.image(path).classes("yt-picture-image").mark("line-picture")
                ui.label("The line as it looked in Overwatch.").classes("yt-hint")
                if (message.edited_at is None and message.ai_corrected_at is None
                        and runtime.read_again is not None):  # fmt: skip
                    _read_line_again(message, row)
            _channel_picker(message, row, path, on_channel)
            spicy = message.flagged is not None
            ui.label(
                "Overwatch marked this line ([Report])." if message.flagged == "overwatch"
                else "You marked this line as spicy." if spicy
                else "A bit much? Mark it, and you get a heads-up when they're back."
            ).classes("yt-hint")  # fmt: skip

            def toggle() -> None:
                runtime.store.set_flag(message.id, None if spicy else "manual")
                dialog.close()

            button("Not spicy" if spicy else "Mark as spicy", toggle).mark("spicy-toggle")
    dialog.on_value_change(lambda e: None if e.value else dialog.delete())  # gone once closed
    dialog.open()


def _read_line_again(message, row: dict | None) -> None:
    """The "Read this line again" button (#333): the best reader, and how it went in words."""
    state = ui.label().classes("yt-hint yt-hidden").mark("read-line-again-state")
    job = {"now": None}

    def start() -> None:
        job["now"] = runtime.read_again.line(message.id)
        state.classes(remove="yt-hidden")
        follow()

    def follow() -> None:
        now = job["now"]
        if now is None:
            return
        if now.finished:
            state.set_text("Read again: better now." if now.better else
                           "Read again: that was already the best reading.")  # fmt: skip
            fresh = runtime.store.message(message.id)
            if now.better and row is not None and fresh is not None:
                fill_line(row, fresh)
            job["now"] = None
        elif (waiting := runtime.read_again.waiting("it")) is not None:
            state.set_text(waiting)
        else:
            state.set_text("Reading it again\u2026")

    button("Read this line again", start, "quiet").mark("read-line-again")
    ui.timer(0.5, follow)


_FIXABLE = ("team", "match", "group", "system")


def restyle_channel(label, channel: str) -> None:
    """A line's channel chip shows another channel (#283)."""
    label.classes(remove=" ".join(f"yt-ch-{c}" for c in (*_CHANNELS, "chat")),
                  add=f"yt-ch-{channel}")  # fmt: skip
    label.set_text(_CHANNELS.get(channel, "Chat"))


def _channel_picker(message, row: dict | None, picture, on_channel=None) -> None:
    """The line's channel, fixable in one click (#283): the picture above shows the real icon.
    Saved + Undo; a later reading never changes it back; the fix is a debug sample."""
    store = runtime.store
    ui.label("Wrong channel? Pick the right one.").classes("yt-hint")
    seg = ui.element("div").classes("yt-seg yt-channel-seg").mark("channel-seg")

    def render(current: str) -> None:
        seg.clear()
        with seg:
            for channel in _FIXABLE:
                item = ui.element("button").classes(f"yt-seg-item yt-ch-{channel}")
                item.props('type="button"').mark(f"channel-{channel}")
                if channel == current:
                    item.classes(add="is-active").props('aria-pressed="true"')
                with item:
                    ui.label(_CHANNELS[channel])
                item.on("click", lambda channel=channel: choose(channel))

    def follow() -> None:
        fresh = store.message(message.id)
        if fresh is None:
            return
        if row is not None:
            fill_line(row, fresh)
        if on_channel is not None:
            on_channel(fresh.channel)

    def choose(channel: str) -> None:
        before = store.channel_by_hand(message.id)
        if before is None or before[0] == channel:
            return
        bar = getattr(ui.context.client, "yt_undo", None)
        store.set_channel(message.id, channel)
        if runtime.debug is not None:
            runtime.debug.channel_correction(message, channel, picture)
        render(channel)
        follow()

        def undo() -> None:
            store.restore_channel(message.id, *before)
            render(before[0])
            follow()

        if bar is not None:
            bar.show(f"Channel: {_CHANNELS[channel]}", undo)

    render(message.channel)


def fill_line(row: dict, message) -> None:
    shown = (message.speaker_raw, message.role, message.text, message.flagged, message.edited_at,
             message.channel, message.ai_corrected_at, message.player_id)  # fmt: skip
    if shown == row["shown"]:
        return
    row["shown"] = shown
    channel = message.channel if message.channel in _CHANNELS else "chat"
    if "ch" in row and channel != row["channel"]:  # fixed by hand (#283): chip and colours follow
        old, row["channel"] = row["channel"], channel
        row["line"].classes(remove=f"yt-line--{old}", add=f"yt-line--{channel}")
        row["ch"].classes(remove=f"yt-ch-{old}", add=f"yt-ch-{channel}")
        row["name"].classes(remove=f"yt-ch-{old}", add=f"yt-ch-{channel}")
        row["ch"].set_text(_CHANNELS.get(channel, "Chat"))
    show_line_mark(row["edited"], message)  # by hand, or the AI's reading (#637)
    # System lines carry the name in their text ("[gremlin.exe] started playing Overwatch.").
    who = message.speaker_raw if message.channel != "system" else ""
    who = "you" if who and message.role == "me" else who
    row["name"].set_text(f"{who}:" if who else "")
    link_name(row["name"], message)  # linked to somebody after it was drawn (#855)
    # Escaped text; an emoji or icon OCR couldn't spell shows as a ◇ chip (#128).
    chip = f'<span class="yt-glyph" title="An emoji or icon: click for the picture">{GLYPH}</span>'
    text = html.escape(with_emoji(message.text), quote=False).replace(GLYPH, chip)
    if message.flagged:  # spicy (#77): a small chili, no judgement
        text += " " + SPICY
    row["text"].set_content(text)


# Pill colour per Live state: trouble shares the orange of paused - a heads-up, not an alarm.
_PILLS = {"paused": "paused", "trouble": "paused", "listening": "listening", "waiting": "waiting",
          "reconnecting": "waiting"}  # fmt: skip


def live() -> None:
    """Live, or the setup wizard in its place on the very first start (#76)."""
    if config.setup_state() is not None:
        _live()
        return
    body = ui.element("div").classes("yt-view")

    def done() -> None:
        body.clear()
        with body:
            _live()

    with body:
        setup_wizard(on_done=done)


def _toggle_mute() -> None:
    """Read chat aloud's Mute (#984): silence at once, or speaking again."""
    if runtime.live_voice is not None:
        runtime.live_voice.mute()


def _live() -> None:
    watcher = runtime.watcher
    with ui.element("header").classes("yt-header"):
        ui.label("Live").classes("yt-h1")
        with ui.element("div").classes("yt-pill yt-pill--waiting").mark("status") as pill:
            ui.element("span").classes("yt-pill-dot")
            status = ui.label("Waiting for Overwatch")
        # One line each, cut with an ellipsis in a narrow window (#226); fps also in the tooltip
        with ui.element("div").classes("yt-header-status"):
            match_info = ui.label().classes("yt-meta yt-ellipsis").mark("match-info")
            meta = ui.label().classes("yt-hint yt-ellipsis yt-status-meta").mark("status-meta")
        with ui.element("div").classes("yt-header-actions"):  # a row of their own when narrow
            peek = button("Show what I see", lambda: toggle_preview(), "quiet")
            peek.mark("toggle-preview")
            match_button = button(
                "Start match", lambda: new_match(), keycap=runtime.keycap("new_match")
            ).mark("new-match")
            match_button.props(f'title="{MATCH_HINT}"')  # rarely needed (#269)
            # Read chat aloud's Mute (#984): there whenever the voice is on, never hotkey-only
            mute_button = button("Mute voice", lambda: (_toggle_mute(), refresh()), "quiet",
                                 keycap=runtime.keycap("mute")).mark("mute-voice")  # fmt: skip
            mute_button.classes(add="yt-hidden")
            pause_button = button("Pause", lambda: toggle_pause(), keycap=runtime.keycap("pause"))
            pause_button.mark("pause")
    with ui.element("div").classes("yt-banner yt-hidden").mark("health") as health_banner:
        health_text = ui.label().classes("yt-grow")
    with ui.element("div").classes("yt-banner yt-hidden").mark("black-picture") as black_hint:
        ui.label(BLACK_SAY).classes("yt-grow")  # (#217)
    with ui.element("div").classes("yt-banner yt-hidden").mark("reads-failing") as failing_hint:
        ui.label(
            "Reading the chat keeps failing. I keep trying. The reason is in the log: "
            "Settings \u2192 Your data \u2192 Open logs."
        ).classes("yt-grow")  # (#457)
    with ui.element("div").classes("yt-banner yt-hidden").mark("disk-low") as disk_hint:
        ui.label(DISK_LOW_SAY).classes("yt-grow")  # (#452)
    with ui.element("div").classes("yt-banner yt-hidden").mark("config-broken") as broken_hint:
        ui.label(
            "Your settings file was broken, so the defaults are back. The old file is in the "
            "data folder."
        ).classes("yt-grow")  # (#456)
        button("Got it", lambda: broken_seen(), "quiet").mark("config-broken-ok")
    with ui.element("div").classes("yt-banner yt-hidden").mark("no-name") as name_hint:
        ui.label("I don't know your name yet, so I might greet you as a stranger.").classes(
            "yt-grow"
        )
        button("Add my name", lambda: ui.context.client.yt_show("settings"), "quiet").mark(
            "add-my-name"
        )
    with ui.element("div").classes("yt-banner yt-hidden").mark("size-hint") as size_hint:
        size_text = ui.label().classes("yt-grow")
        button("Got it", lambda: size_checked(), "quiet").mark("size-ok")
    update_refresh = update_banner()  # a newer YapTracker is out (#46)
    yapped_refresh = yapped_entry.banner()  # "Your YAPPED 2026 is ready!" (#705)
    timing.lap("header and banners")  # parts for the "ui: live took" line (#562)
    if config.setup_state() == "skipped":  # once, after skipping setup (#76)
        with ui.element("div").classes("yt-banner").mark("setup-hint") as setup_hint:
            ui.label(
                "Setup skipped: I'm using the usual chat spot and don't know your name yet. "
                "Settings \u2192 Run setup takes 30 seconds."
            ).classes("yt-grow")
            button("Got it", lambda: setup_seen(), "quiet").mark("setup-ok")

        def setup_seen() -> None:
            config.save_setup_state("skipped-seen")
            setup_hint.classes(add="yt-hidden")

    # one line above the chat, the same height with 0 or 6 faces: the chat never moves (#518)
    strip = FacesStrip(lambda pid: ui.context.client.yt_show("yappers", player_id=pid))
    strip.element.props('aria-label="Familiar faces"')
    with ui.element("div").classes("yt-columns"):
        with ui.element("section").classes("yt-card yt-card--chat").props('aria-label="Chat"'):
            with ui.element("div").classes("yt-card-head"):
                card_title = ui.label("This match").classes("yt-h2").mark("match-card-title")
                heart = Heart(lambda match_id: match_heart_title())  # (#282)
                who = WhoWrote()  # "80 yaps · 11 yappers": opens who wrote (#752)
                ui.element("div").classes("yt-grow")
                picker = LinePicker(
                    lambda chosen: open_snap(chosen), visible_lines
                )  # snaps from Live (#325)
                snap_these = button("Snap these", lambda: open_snap(chat["selected"]), "quiet")
                snap_these.classes("yt-hidden").mark("snap-these")
                picker.start_button()
                with ui.element("div").classes("yt-legend"):
                    for channel in ("Team", "Match", "Group", "System"):
                        ui.label(channel).classes(f"yt-ch-{channel.lower()}")
                    toggle_slot = ui.element("div")  # the Callouts switch, once the feed exists
            who.strip()
            picker.bar()
            with ui.element("div").classes("yt-card-body yt-feed"):
                # follows new yaps in the browser (static/follow.js, #166) until you scroll up;
                # a selection over 2+ lines offers "Snap these" (static/copy.js, #325)
                with (
                    ui.element("div")
                    .classes("yt-lines yt-follow yt-snap-source")
                    .mark("feed") as feed
                ):
                    lines = ui.element("div").classes("yt-lines-inner").mark("lines")
                ui.label("New yaps \u2193").classes("yt-new-yaps yt-hidden").mark("new-yaps")
                hint = ui.label("Waiting for Overwatch. I'll be right here.").classes("yt-hint")
            with toggle_slot:
                count_callouts = callout_toggle(
                    lines, picker.drop_hidden
                )  # hidden by default (#289)
        with ui.element("aside").classes("yt-aside"):
            with ui.element("section").classes("yt-card yt-hidden").mark("preview") as preview:
                with ui.element("div").classes("yt-card-body"):
                    with ui.element("div").classes("yt-row"):
                        ui.label("What I see").classes("yt-h2 yt-grow")
                        button("Hide", lambda: toggle_preview(False), "quiet").mark("preview-hide")
                    picture = ui.image().classes("yt-crop").props("no-spinner no-transition")
                    picture_info = ui.label().classes("yt-meta")
            lab = LabArea()  # the Silly Lab's features that are on (#902)
            ui.element("div").classes("yt-grow")
            lookup = lookup_card()  # bottom right, as in the Live mockup (#27)
    ui.context.client.yt_focus_lookup = lambda: lookup.run_method("focus")

    meter = fps(watcher) if watcher else (lambda: 0.0)
    shown = {"frame": None}
    chat = {"match": None, "rows": {}, "last": None, "dom": {}, "selected": []}

    def open_snap(chosen: list) -> None:
        where = runtime.matches.status() if runtime.matches else None
        started = runtime.matches.match_started_at if runtime.matches else None
        snap_dialog(chosen, snap_title(where, started, time.time()), started)

    def selected(e) -> None:
        """Lines selected with the mouse (#325): 2 or more offer "Snap these"."""
        ids = (e.args or {}).get("detail") or []
        chat["selected"] = [chat["dom"][i] for i in ids if i in chat["dom"]][:MAX_LINES]
        many = len(chat["selected"]) >= 2
        snap_these.classes(**{"remove" if many else "add": "yt-hidden"})

    feed.on("ytselected", selected, ["detail"])

    def clicked(message, shift: bool) -> None:
        if not picker.clicked(message, shift):
            show_picture(message, chat["rows"].get(message.id))

    def refresh_chat() -> None:
        _refresh_chat(chat, lines, picker, who, count_callouts, clicked)

    def toggle_pause() -> None:
        runtime.pause.toggle()
        refresh()

    def match_heart_title() -> str:
        where = runtime.matches.status() if runtime.matches else None
        return f"the match on {_name(where.map_name)}" if where and where.map_name else "this match"

    def new_match() -> None:
        if runtime.matches is not None:
            runtime.matches.toggle()  # End match in a match, Start match otherwise (#269)
        refresh()

    peeking = {"closed": False}  # you hid it: it doesn't open by itself again on this page

    def toggle_preview(on: bool | None = None) -> None:
        """The "What I see" picture (#163): hidden by default, it distracts during play."""
        on = not config.show_what_i_see() if on is None else on
        config.save_show_what_i_see(on)
        peeking["closed"] = not on
        refresh()

    def broken_seen() -> None:
        config.broken = None
        broken_hint.classes(add="yt-hidden")

    def size_checked() -> None:
        if runtime.window_size:
            config.mark_size_checked(*runtime.window_size)
        size_hint.classes(add="yt-hidden")

    def refresh_faces() -> None:
        """Familiar faces (#26, #518), newest first; the quiet hint when there are none."""
        strip.show(runtime.familiar.active() if runtime.familiar else [])

    w = SimpleNamespace(
        pill=pill,
        status=status,
        meta=meta,
        hint=hint,
        match_info=match_info,
        peek=peek,
        pause_button=pause_button,
        mute_button=mute_button,
        match_button=match_button,
        card_title=card_title,
        heart=heart,
        health_banner=health_banner,
        health_text=health_text,
        black_hint=black_hint,
        disk_hint=disk_hint,
        failing_hint=failing_hint,
        broken_hint=broken_hint,
        name_hint=name_hint,
        size_hint=size_hint,
        size_text=size_text,
        preview=preview,
        picture=picture,
        picture_info=picture_info,
        shown=shown,
        peeking=peeking,
    )  # the parts refresh() fills in (#311: module-level steps below _live)

    def refresh() -> None:
        timing.lap("layout")  # only in the first one, while Live is being built (#562)
        refresh_chat()
        timing.lap("chat lines")
        refresh_faces()
        timing.lap("familiar faces")
        paused = runtime.pause.paused
        capturing, covered, gap, lost = _capture_now(watcher)
        broken = lost == "lost" and gap is not None  # banner only after 10 s (#506)
        state = live_state(paused, broken, lost, capturing)
        where = runtime.matches.status() if runtime.matches else None
        said, line = match_state(where, time.time())  # the match in words (#268)
        _show_status(w, state, paused, capturing, meter, said)
        _show_match(w, state, where, line)
        error = watcher.last_error if watcher is not None else None
        check_size = _show_banners(w, health_words(covered, broken, gap, error), capturing)
        update_refresh()
        yapped_refresh()
        _show_preview(w, watcher, state, check_size)
        lab.refresh()

    ui.timer(1.0, refresh)
    refresh()
    timing.lap("status and banners")


def _came_late(messages, drawn: dict) -> bool:
    """A line not in the feed yet belongs before one that is (#653): stored late (seen twice in
    the opened chat, #602) with the time it was said. `messages` is in time order. While lines
    are being picked the feed stays as it is: building it again would drop the selection."""
    last = max((n for n, m in enumerate(messages) if m.id in drawn), default=-1)
    return any(m.id not in drawn for m in messages[:last])


def record_chat_row() -> None:
    """Settings -> Debug samples: record the chat box for one evening (#654), to count lost
    lines. Off by default; it switches itself off after 12 hours."""
    from yaptracker.recorder import RECORD_S

    def choose(on: bool) -> None:
        config.save_record_chat_until(time.time() + RECORD_S if on else 0)
        if runtime.recorder is not None:
            runtime.recorder.refresh()  # the next frame already knows
        state.set_text(words())

    def words() -> str:
        until = config.record_chat_until()
        if until > time.time():
            return f"Recording until {time.strftime('%H:%M', time.localtime(until))}."
        return "Not recording."

    switch(
        "Record the chat box for one evening",
        config.record_chat_until() > time.time(),
        choose,
        hint="Records the chat box for 12 hours, to find lost lines. About 2 GB per hour at "
        "4K, kept for 14 days. It shows other players' names and never leaves this PC.",
    ).mark("record-switch")
    with ui.element("div").classes("yt-row"):
        state = ui.label(words()).classes("yt-meta").mark("record-state")
        size, fill = size_label(
            lambda: runtime.recorder.size_bytes() if runtime.recorder else 0,
            lambda size: f"Recordings: {size}",
        )
        size.mark("record-size")
    # it grows while recording, and the 12 hours end by themselves
    ui.timer(10.0, lambda: (fill(), state.set_text(words())))


def _refresh_chat(chat: dict, lines, picker, who, count_callouts, clicked) -> None:
    """The match's lines into Live's feed: new ones added, better readings filled in (#311: out
    of _live)."""
    match_id = runtime.matches.match_id if runtime.matches else None
    tidied = runtime.reader.tidied if runtime.reader is not None else None
    if tidied != chat.get("tidied"):  # found lines go in between: built again (#336)
        chat.update(match=None, tidied=tidied)
    if match_id != chat["match"]:  # a new match starts with an empty feed
        chat.update(match=match_id, rows={}, last=None, dom={})
        lines.clear()
        picker.clear_rows()
        if picker.on:
            picker.pick(False)
    if match_id is None or runtime.store is None:
        who.show(None, [])
        count_callouts(0)
        return
    messages = runtime.store.messages(match_id)
    if not picker.on and _came_late(messages, chat["rows"]):  # in its place, not at the end
        chat.update(rows={}, last=None, dom={})  # built again, like a tidied match (#653)
        lines.clear()
        picker.clear_rows()
    count_callouts(sum(1 for m in messages if m.hero))
    marks = _live_marks(chat, match_id, messages)
    for message in messages:
        if message.id in chat["rows"]:
            row = chat["rows"][message.id]
            fill_line(row, message)  # a better reading came in
            if row.get("translated"):  # translated by itself meanwhile (#469, #470)
                row["translated"](message)
            continue
        last = chat["last"]
        if last and same_callout(last[0], message):
            repeat(last[1], message.id)  # the same callout again: counted, not repeated (#185)
            chat["rows"][message.id] = last[1]
            picker.add(message, last[1]["line"])
        else:
            pick = lambda shift, m=message: clicked(m, shift)  # noqa: E731
            with lines:
                row = chat_line(message, runtime.matches.match_started_at, on_click=pick,
                                marks=marks)  # fmt: skip
            chat["rows"][message.id] = row
            chat["last"] = (message, row)
            chat["dom"][f"c{row['line'].id}"] = message
            picker.add(message, row["line"])
    _hide_gone(chat, {message.id for message in messages})
    who.show(match_id, messages)  # the yap count and who wrote (#752)


def _hide_gone(chat: dict, live: set[int]) -> None:
    """A line hidden behind Live's back (AI correction: a fading line read once more, #691)
    leaves the feed with the next refresh, not only when it is built again (#776); and it is
    back when its hiding is undone. A callout shown once with ×4 goes when all four are gone."""
    for row in {id(r): r for r in chat["rows"].values()}.values():
        gone = not any(message_id in live for message_id in row["ids"])
        if gone != row.get("gone", False):
            row["gone"] = gone
            row["line"].classes(**{"add" if gone else "remove": "yt-hidden"})


def _live_marks(chat: dict, match_id: int, messages: list) -> NameMarks:
    """Who's known in this match's lines (#519): read again at most every FRESH_S, when a
    line arrived, and at once after a quick verdict or its Undo (#758); either way the marks of
    the lines already shown are updated."""
    marks = chat.get("marks")
    new = any(m.id not in chat["rows"] for m in messages)
    stuck, chat["stuck"] = chat.get("stuck"), changes()
    fresh = (
        marks
        and marks.match_id == match_id
        and stuck == chat["stuck"]
        and (not new or time.monotonic() - marks.read_at < FRESH_S)
    )
    if fresh:
        return marks
    marks = chat["marks"] = NameMarks(match_id, messages, before=marks)
    said = {m.id: m for m in messages}
    for row in {id(r): r for r in chat["rows"].values()}.values():
        # who said it may have changed since it was drawn (AI correction, a better reading)
        row["message"] = said.get(row["message"].id, row["message"])
        update_mark(row, marks)
    return marks


def snap_title(where, started: float | None, now: float) -> str:
    """A snap from Live (#325): "Match 3 on Ilios · Unranked · Sun Nov 22, 2026" (its day, #440)."""
    title = f"Match {where.match}" if where and where.match else "Live"
    if where and where.map_name:
        title += f" on {_name(where.map_name)}"
    if where and where.mode:
        title += f" \u00b7 {queue_name(where.mode, where.mode_guessed)}"
    return f"{title} \u00b7 {days.title(days.day_of(started or now), '%a %b %d, %Y')}"


def _capture_now(watcher) -> tuple[bool, str | None, object, str | None]:
    """(capturing, what covers the chat box, the open gap, lost): lost is None, "reconnecting" or
    "lost"; a window in the way isn't Windows reconnecting (#497)."""
    capturing = watcher is not None and watcher.state == "capturing"
    gap = runtime.health.gap if runtime.health else None
    lost = runtime.health.state() if runtime.health else None  # the game runs, capture not
    covered = getattr(watcher, "covered", None)
    if covered and lost:
        lost = "lost"
    return capturing, covered, gap, lost


def live_state(paused: bool, broken: bool, lost: str | None, capturing: bool) -> str:
    """The Live pill's state: paused, trouble, reconnecting, listening or waiting."""
    if paused:
        return "paused"
    if broken:
        return "trouble"
    if lost == "reconnecting":
        return "reconnecting"
    return "listening" if capturing else "waiting"


def health_words(covered: str | None, broken: bool, gap, error: str | None) -> str | None:
    """The orange banner's text, or None: no banner. A window over the chat box (#497) first;
    paused has its own pill (#20)."""
    if covered:  # read from the screen, another window is in the way
        return COVERED_SAY.format(what=covered[:60])
    if not broken:
        return None
    since = time.strftime("%H:%M", time.localtime(gap.since))
    error = (error or "").strip()
    said = f" Windows says: \u201c{error[:160]}\u201d" if error else ""  # (#216)
    return f"Not recording since {since} ({_WHY[gap.reason]}).{said} {_TODO[gap.reason]}"


def size_words(size: tuple[int, int]) -> str:
    return (f"Overwatch runs at {size[0]}\u00d7{size[1]} now. I resized the chat box to fit. "
            "Check it in Settings \u2192 Calibrate, it takes 10 seconds.")  # fmt: skip


def _shown(element: ui.element, on: bool) -> None:
    element.classes(**{"remove" if on else "add": "yt-hidden"})


_STATUS = {
    "paused": "Paused",
    "trouble": "Not recording",
    "reconnecting": "Reconnecting to Overwatch\u2026",
    "waiting": "Waiting for Overwatch",
}
_HINTS = {
    "paused": "Ears covered. Nothing is being saved.",
    "trouble": "Overwatch is running, but I can't see it right now. Trying again.",
    "reconnecting": "Windows dropped the game window for a moment. I'm picking it up again, "
    "nothing to do.",
    "waiting": "Waiting for Overwatch. I'll be right here.",
}  # fmt: skip


def _show_status(w, state: str, paused: bool, capturing: bool, meter, said: str) -> None:
    """The pill, the line under it and the chat card's hint."""
    w.pill.classes(
        add=f"yt-pill--{_PILLS[state]}",
        remove=" ".join(f"yt-pill--{p}" for p in set(_PILLS.values()) if p != _PILLS[state]),
    )
    listening = said if runtime.matches else "Listening for yaps"
    w.status.set_text(listening if state == "listening" else _STATUS[state])
    if paused:
        minutes = max(1, round(runtime.pause.remaining_s() / 60))
        w.meta.set_text(f"until next match, {minutes} min at most")
    elif capturing:
        skipped = f", {runtime.changes.skipped_share:.0%} skipped" if runtime.changes else ""
        # reading from the screen is a normal way to work: said quietly, no banner (#560)
        screen = "" if CAPTURE.how == "WGC" else ", reading from the screen"
        w.meta.set_text(f"{meter():.1f} fps{skipped}{screen}")
    else:
        w.meta.set_text("")  # the banner says what's wrong and what to do; details are in the log
    # In a narrow window the fps line is hidden: the pill's tooltip still has it (#226).
    if w.meta.text:
        w.pill.props(f'title="{html.escape(w.meta.text)}"')
    else:
        w.pill.props(remove="title")
    waiting = backlog.now()  # kept chat read now, also from the last session (#474, #501)
    if waiting and not waiting.deferring and state in ("listening", "waiting"):
        w.hint.set_text(backlog.live(waiting))
    else:
        w.hint.set_text(_listening(waiting) if state == "listening" else _HINTS[state])
    set_button_label(w.pause_button, "Resume" if paused else "Pause")
    voice = runtime.live_voice if config.read_aloud() else None
    w.mute_button.classes(add="" if voice else "yt-hidden", remove="yt-hidden" if voice else "")
    if voice is not None:
        set_button_label(w.mute_button, "Unmute voice" if voice.muted else "Mute voice")


def _show_match(w, state: str, where, line: str) -> None:
    """The match line in the header, the button, and the chat card's title and heart."""
    running = runtime.matches is not None and runtime.matches.running
    set_button_label(w.match_button, "End match" if running else "Start match")
    w.match_info.set_text(
        line if runtime.matches and state in ("listening", "paused", "reconnecting") else ""
    )
    w.match_info.props(f'title="{html.escape(w.match_info.text)}"')  # cut short when narrow
    ended = where is not None and where.ended
    result = _RESULTS.get(where.outcome) if ended else None
    title = "Last match" if ended else "This match"  # its lines stay until the next (#268)
    w.card_title.set_text(f"{title} \u00b7 {result}" if result else title)
    match_id = runtime.matches.match_id if runtime.matches else None
    if match_id != w.heart.match_id:  # the current match, or the last one until the next
        w.heart.show(match_id)


def _show_banners(w, health: str | None, capturing: bool) -> bool:
    """Every banner shown or hidden; True when the window size wants a look (#84)."""
    if health is not None:
        w.health_text.set_text(health)
    _shown(w.health_banner, health is not None)
    _shown(w.black_hint, runtime.black is not None and runtime.black.black)
    _shown(w.disk_hint, runtime.debug is not None and config.debug_samples()
           and runtime.debug.disk_low())  # fmt: skip
    _shown(w.failing_hint, runtime.reader is not None
           and getattr(runtime.reader, "failing", 0) >= FAIL_LIMIT)  # fmt: skip
    _shown(w.broken_hint, config.broken is not None)
    # no own name: your own lines would greet you with "Look who's back!" (#168)
    _shown(w.name_hint, not config.identity().me)
    size = runtime.window_size
    check_size = bool(capturing and size and config.size_needs_check(*size))
    if check_size:
        w.size_text.set_text(size_words(size))
    _shown(w.size_hint, check_size)
    return check_size


def _show_preview(w, watcher, state: str, check_size: bool) -> None:
    """The "What I see" picture (#163): only while wanted; hidden, no pictures are sent."""
    frame = watcher.last_frame if watcher else None
    wanted = config.show_what_i_see() or (check_size and not w.peeking["closed"])
    set_button_label(w.peek, "Hide what I see" if config.show_what_i_see() else "Show what I see")
    if state == "listening" and frame is not None and wanted:
        w.preview.classes(remove="yt-hidden")
        if frame is not w.shown["frame"]:
            w.shown["frame"] = frame
            w.picture.set_source(Image.fromarray(np.ascontiguousarray(frame.image[:, :, ::-1])))
            height, width = frame.image.shape[:2]
            w.picture_info.set_text(f"Chat box {width} \u00d7 {height} px, {watcher.frames} frames")
    else:
        w.preview.classes(add="yt-hidden")


def _listening(waiting) -> str:
    """The chat card's line while capturing: reading after the match is said in words (#335)."""
    if runtime.reading is not None and runtime.reading.now() == modes.AFTER:
        kind = "Competitive" if modes.competitive(runtime.matches.match_mode) else "This match"
        return backlog.during(kind, waiting)
    tidying = len(runtime.reader.tidy_frames) if runtime.reader is not None else 0
    if tidying and not runtime.matches.running:  # (#336)
        pictures = count(tidying, "chat picture", "chat pictures")
        return f"Tidying up the last match with the best reader: {pictures} to go."
    tidied = runtime.reader.tidied if runtime.reader is not None else None
    if tidied and tidied[0] == runtime.matches.match_id and (tidied[1] or tidied[2]):
        fixed, found = count(tidied[1], "line", "lines"), tidied[2]
        return f"Tidied up the last match: {fixed} fixed, {found} found."
    return "Ears open. No new yaps right now."


def settings() -> None:  # noqa: C901 - a page builder: its handlers need the page's elements (#311)
    body = ui.element("div").classes("yt-view")

    def overview(saved: bool = False) -> None:
        sub_page(None)
        body.clear()
        with body:
            _header("Settings")
            with ui.element("section").classes("yt-card").mark("chat-box"):
                with ui.element("div").classes("yt-card-head"):
                    ui.label("Chat box").classes("yt-h2")
                    if saved:
                        saved_chip()
                    ui.element("div").classes("yt-grow")
                    button("Run setup again", open_setup, "quiet").mark("run-setup")
                    button("Calibrate", open_calibration).mark("calibrate")
                with ui.element("div").classes("yt-card-body"):
                    boxes = config.saved_chat_boxes()
                    for ratio, saved in boxes.items():
                        w, h = saved.calibrated_at
                        r = saved.box.to_pixels(w, h)
                        drawn = (
                            f"drawn at {w}\u00d7{h}, {r.width} \u00d7 {r.height} px at {r.x}, {r.y}"
                        )
                        ui.label(f"{ratio} screens: {drawn}. Other sizes scale along.").classes(
                            "yt-meta"
                        )
                    if not boxes:
                        ui.label(
                            "Not calibrated yet. I use the usual spot. It fits 16:9 screens."
                        ).classes("yt-hint")
                    else:
                        ui.label(
                            "Chat moved, or lines are cut off? Calibrate again. It takes one "
                            "click while Overwatch runs."
                        ).classes("yt-hint")
            reading_card()
            crew_card()
            translate_card()  # DeepL, opt-in (#468)
            read_aloud_card()  # a local voice for the chat, opt-in (#982)
            theme_card(lambda: chat_again())  # (#981)
            chat_again = chat_colours_card()
            startup_card()
            hotkeys_card()
            experimental_card()  # the Silly Lab (#902)
            tiktok_lab.settings_card()  # (#1064)
            with ui.element("section").classes("yt-card").mark("data"):
                with ui.element("div").classes("yt-card-head"):
                    ui.label("Your data").classes("yt-h2")
                    ui.element("div").classes("yt-grow")
                    open_data = button(
                        "Open data folder", lambda: logs.open_folder(paths.data_dir()), "quiet"
                    ).mark("open-data")
                    open_logs = button("Open logs", lambda: logs.open_folder()).mark("open-logs")
                    if not logs.folder_opens():
                        for b in (open_data, open_logs):
                            b.props('disabled title="Opens Explorer, so only on Windows"')
                with ui.element("div").classes("yt-card-body"):
                    ui.label(str(paths.data_dir())).classes("yt-meta yt-mono")
                    if runtime.store is not None:
                        with timing.part("stats"):
                            stats, db = runtime.store.stats(), paths.db_file()
                        size = db.stat().st_size / 1_000_000 if db.exists() else 0.0
                        ui.label(
                            f"{count(stats.messages, 'yap', 'yaps')}, "
                            f"{count(stats.matches, 'match', 'matches')}, "
                            f"{count(stats.players, 'yapper', 'yappers')}, {size:.1f} MB"
                        ).classes("yt-meta").mark("data-stats")
                    yapped_entry.settings_row()  # the year in review, any time (#705)
                    with ui.element("div").classes("yt-row"):
                        backup_info = (
                            ui.label(_backup_text()).classes("yt-meta").mark("backup-info")
                        )
                        backup_now = button("Back up now", lambda: back_up(), "quiet").mark(
                            "backup-now"
                        )
                        if runtime.backups is None:
                            backup_now.props("disabled")
                        open_backups = button(
                            "Open backups", lambda: logs.open_folder(paths.backup_dir()), "quiet"
                        ).mark("open-backups")
                        if not logs.folder_opens():
                            open_backups.props("disabled")

                    async def back_up() -> None:
                        backup_now.props("loading")
                        await run.io_bound(runtime.backups.now)
                        backup_now.props(remove="loading")
                        backup_info.set_text(_backup_text())

                    switch(
                        "Keep line pictures", config.line_pictures(), config.save_line_pictures
                    ).mark("pictures-switch")
                    with timing.part("pictures"):  # counted at start, never walked here
                        picture_cap()  # how much space they may take (#389)
                    ui.label(
                        "A copy goes to the backups folder every day, never during a match. "
                        "I also make one before every database update. Updating YapTracker never "
                        "touches this folder."
                    ).classes("yt-hint")
            export_card()
            with ui.element("section").classes("yt-card").mark("debug"):
                with ui.element("div").classes("yt-card-head"):
                    ui.label("Debug samples").classes("yt-h2")
                    ui.element("div").classes("yt-grow")
                    open_debug = button(
                        "Open folder", lambda: logs.open_folder(paths.debug_dir())
                    ).mark("open-debug")
                    if not logs.folder_opens():
                        open_debug.props('disabled title="Opens Explorer, so only on Windows"')
                with ui.element("div").classes("yt-card-body"):
                    switch(
                        "Collect debug samples", config.debug_samples(), config.save_debug_samples
                    ).mark("debug-switch")
                    with timing.part("debug"):
                        size_label(
                            lambda: runtime.debug.size_bytes() if runtime.debug else 0,
                            lambda size: f"Debug samples: {size}, kept 14 days and 1 GB at most",
                        )[0].mark("debug-size")
                    ui.label(
                        "Saves match screens and chat I found hard, so they can be fixed later. "
                        "They show other players' names. They never leave this PC."
                    ).classes("yt-hint")
                    record_chat_row()  # one evening of the chat box (#654)
                    with ui.element("div").classes("yt-row"):
                        button(
                            "Save the last 20 s",
                            lambda: save_chat(),
                            keycap=runtime.keycap("save"),
                        ).mark("save-chat")
                        saved_chat = ui.label().classes("yt-hint").mark("save-chat-result")

                    def save_chat() -> None:
                        sample = runtime.debug.save_chat() if runtime.debug else None
                        saved_chat.set_text(
                            f"Kept in {sample.parent.name}\\{sample.name}."
                            if sample
                            else "Nothing read in the last 20 s: play a bit, then press it."
                        )

            with ui.element("section").classes("yt-card").mark("about"):
                with ui.element("div").classes("yt-card-head"):
                    ui.label("About").classes("yt-h2")
                with ui.element("div").classes("yt-card-body"):
                    ui.label(f"YapTracker {__version__}").classes("yt-meta")
                    update_section()  # once a day: a newer version? (#46)
                    rate, asked = CAPTURE.per_second(), CAPTURE.asked_fps  # really delivered (#187)
                    ui.label(
                        f"Capture: {rate:.1f} frames/s from Windows (asked for {asked:g})"
                        if rate is not None
                        else "Capture: not running right now"
                    ).classes("yt-meta").mark("capture-rate")
                    if runtime.screen is not None and runtime.screen.screen:  # (#236)
                        ui.label(runtime.screen.say).classes("yt-hint").mark("capture-screen")
                    elif CAPTURE.how != "WGC":  # Windows 10 and 11 before 24H2 (#248)
                        ui.label(
                            "On this Windows I copy the chat box 2 times a second. Keep other "
                            "windows off the chat box. I read what's on top."
                        ).classes("yt-hint").mark("capture-gdi")
                    elif CAPTURE.cannot:  # settings this Windows lacks are left out (#216)
                        ui.label(
                            f"This Windows can't {' or '.join(CAPTURE.cannot)}, so I skip the "
                            "extra frames myself. Windows 11 24H2 does it better."
                        ).classes("yt-hint").mark("capture-cannot")
                    with ui.element("div").mark("system-info"):  # to compare PCs (#214)
                        for line in system_info.summary():
                            ui.label(line).classes("yt-meta")
                    with ui.element("div").classes("yt-row"):
                        button("Copy system info", lambda: copy_system_info()).mark("copy-system")
                        copied = ui.label().classes("yt-hint").mark("copy-system-result")
                    ui.label(
                        "Your PC, Windows and settings, to compare speed with friends. No names, "
                        "no chat. It all stays on this PC."
                    ).classes("yt-hint")

                    def copy_system_info() -> None:
                        ui.clipboard.write("\n".join(system_info.summary()))
                        copied.set_text("Copied. Paste it into a chat.")

                    evenings_table()  # how well each evening was read (#379)

                    with ui.element("div").classes("yt-row"):  # opens where you left it (#253)
                        button("Reset window position", lambda: reset_place(), "quiet").mark(
                            "reset-window"
                        )
                        moved = ui.label().classes("yt-hint").mark("reset-window-result")
                    ui.label(
                        "YapTracker opens where you left it. If you can't reach it, this moves "
                        "it to your main screen."
                    ).classes("yt-hint")

                    def reset_place() -> None:
                        from yaptracker import window_place

                        moved.set_text(
                            "Done: middle of the main screen."
                            if window_place.reset()
                            else "Forgotten. The next start opens at the usual place."
                        )

    def open_calibration() -> None:
        sub_page(overview)  # the Settings icon goes back to the overview (#404)
        body.clear()
        with body:
            calibrate(on_done=overview)

    def open_setup() -> None:
        sub_page(overview)
        body.clear()
        with body:
            setup_wizard(on_done=overview)

    overview()
