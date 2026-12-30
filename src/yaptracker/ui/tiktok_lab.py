"""The TikTok Lab in the UI (#1064): its card in Settings and the "TikTok" tab, which the menu
shows only while an idea is on. The ideas are in yaptracker/tiktok_lab/, one module each."""

import logging
import time
from collections.abc import Callable

from nicegui import app, run, ui

from yaptracker import config, days, video_art
from yaptracker.silly import _ai
from yaptracker.tiktok_lab import Idea, _make, _night, _state, _voice, ideas
from yaptracker.tiktok_lab._night import evenings, today
from yaptracker.tiktok_lab._worker import worker
from yaptracker.ui.clip_done import done_screen
from yaptracker.ui.components import button, switch

log = logging.getLogger(__name__)

KEY = "tiktok"
ICON = (
    '<svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" '
    'stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'
    '<rect x="6" y="2.5" width="12" height="19" rx="2.5"/><path d="M10.5 9v6l4.5-3z"/></svg>'
)
MEDIA = "/tiktok-lab/drafts"
INTRO = (
    "Videos YapTracker makes from an evening, all off at first. With one on, the menu gets a "
    "TikTok tab. The app never posts anything."
)
EVENING = (
    "Five minutes after Overwatch closes, one draft waits in the TikTok tab. The last 30 stay "
    "in your data folder, under tiktok-lab. Your Videos folder gets one only on Make the video."
)
NO_VOICE = (
    "The voice isn't downloaded yet (Read chat aloud, above). Until then the videos have "
    "music and text only."
)
NO_KEY = "No OpenRouter key yet, so it uses its house version."
AI_LABEL = "TikTok asks for its AI label when a voice sounds real. Switch it on when posting."
AI_VIDEO_LABEL = "TikTok asks for its AI label on AI-made video. Switch it on when posting."
LOGO = (
    "Your own logo from the video-art folder. A short card with it opens every video. "
    "The same switch as in YAPPED."
)
NAMES = (
    "Who stands over a line: nobody, the name from chat, or their hero. A preview in view is "
    "made again, except the slug's. Hidden again at every start."
)
WITH = {"names": "With player names", "heroes": "With hero names"}


def what(idea: Idea) -> str:
    """What this idea's video is, for a card with no draft yet: the first sentence of its
    hint in Settings (the rest is about what is sent)."""
    return idea.hint.split(". ")[0].rstrip(".") + "."


def about(draft: _make.Draft) -> str:
    """A preview in words: how long, what sounds, who stands over its lines."""
    sound = "with a voice" if draft.voiced else "music only" if draft.sound else "no sound"
    named = f" \u00b7 {WITH[draft.names].lower()}" if draft.names in WITH else ""
    return f"{round(draft.seconds)} s \u00b7 {sound}{named}"


MORE_DAYS = 7  # evenings to pick besides tonight
_served = [False]


def shown() -> bool:
    """The tab is in the menu: an idea is on."""
    return bool(_state.active())


def unseen() -> int:
    return worker.unseen


def settings_card() -> None:
    """Settings → TikTok Lab: a switch per idea with its hint, All off, Draft after the evening."""
    with ui.element("section").classes("yt-card").mark("tiktok-lab"):
        with ui.element("div").classes("yt-card-head"):
            ui.label("TikTok Lab").classes("yt-h2")
            ui.element("div").classes("yt-grow")
            if ideas():
                button("All off", lambda: change(_state.all_off), "quiet").mark("tiktok-all-off")
        with ui.element("div").classes("yt-card-body"):
            ui.label(INTRO).classes("yt-hint")
            rows = ui.element("div").classes("yt-lab-switches")

    def draw() -> None:
        rows.clear()
        now, broken = _state.on(), _state.crashed_ids()
        with rows:
            if not ideas():
                ui.label("No video ideas in this build yet.").classes("yt-hint")
                return
            if not _voice.available():
                ui.label(NO_VOICE).classes("yt-hint").mark("tiktok-no-voice")
            for idea in ideas():
                _row(idea, idea.id in now, idea.id in broken, draw)
            switch("Draft after the evening", _state.evening(), flip_evening,
                   hint=EVENING).mark("tiktok-evening")  # fmt: skip

    def flip_evening(now_on: bool) -> None:
        _state.switch_evening(now_on)
        worker.sync()

    def change(action: Callable[[], None]) -> None:
        action()
        worker.sync()
        draw()

    draw()


def _row(idea: Idea, on: bool, broken: bool, draw: Callable[[], None]) -> None:
    def flip(now_on: bool) -> None:
        _state.switch(idea.id, now_on)
        worker.sync()
        if broken:
            draw()

    switch(idea.title, on, flip, hint=idea.hint).mark(f"tiktok-switch-{idea.id}")
    if idea.ai and not _ai.has_key():
        ui.label(NO_KEY).classes("yt-hint").mark(f"tiktok-no-key-{idea.id}")
    if broken:
        ui.label(_state.CRASHED).classes("yt-hint yt-lab-crashed").mark(f"tiktok-crashed-{idea.id}")


def _serve() -> None:
    """The drafts' files for the page's own video player; only this PC can ask for them."""
    if not _served[0]:
        folder = _make.drafts_dir()
        folder.mkdir(parents=True, exist_ok=True)
        app.add_media_files(MEDIA, folder)
        _served[0] = True


def _url(draft: _make.Draft) -> str:
    return f"{MEDIA}/{draft.video.parent.name}/video.mp4?v={int(draft.made_at)}"


def _look(names_row: ui.element, logo_row: ui.element, state: dict, seg: Callable,
          picked: Callable[[], None]) -> None:  # fmt: skip
    """Who stands over a line (#1110), and the Logo switch, only with a logo in the video-art
    folder (#1109; the one YAPPED has)."""

    def pick_names(choice: str) -> None:
        _state.pick_names(choice)
        picked()

    def pick_logo(on: bool) -> None:
        config.save_clip_choices({**config.clip_choices(), "logo": on})

    seg(names_row, _night.NAMES, _night.saved_names(), pick_names, "tiktok-names")
    there = bool(video_art.logo() or video_art.logo_dark())
    if state.get("logo") == there:
        return
    state["logo"] = there
    logo_row.clear()
    if there:
        with logo_row:
            switch("Logo", config.clip_choices().get("logo") is not False, pick_logo,
                   hint=LOGO).mark("tiktok-logo")  # fmt: skip


def page() -> None:
    """The tab: pick an evening, then a card per idea that is on."""
    _serve()
    worker.seen()
    tonight = today(time.time())
    older = [day for day in evenings(MORE_DAYS + 1) if day != tonight][:MORE_DAYS]
    state = {"day": tonight, "seen": (worker.done, _state.version()), "picks": {},
             "drawn": {}, "notes": {}, "shelf": None}  # fmt: skip
    with ui.element("div").classes("yt-view yt-tiktok").mark("tiktok-page"):
        with ui.element("div").classes("yt-header"):
            ui.label("TikTok").classes("yt-h1")
        ui.label(
            "Drafts from your evenings. Preview makes one, with sound. Nothing leaves this PC "
            "until you post it yourself."
        ).classes("yt-hint")
        with ui.element("div").classes("yt-tiktok-choices"):  # three rows, one left edge
            with ui.element("div").classes("yt-tiktok-choice"):
                ui.label("Evening").classes("yt-meta")
                with (
                    ui.element("div").classes("yt-seg yt-seg--wrap").mark("tiktok-days") as day_row
                ):
                    pass
            with ui.element("div").classes("yt-tiktok-choice"):
                ui.label("Sound").classes("yt-meta")
                with ui.element("div").classes("yt-seg").mark("tiktok-sound") as sound_row:
                    pass
            with ui.element("div").classes("yt-tiktok-choice"):
                ui.label("Names").classes("yt-meta")
                with ui.element("div").classes("yt-seg").mark("tiktok-names") as names_row:
                    pass
            ui.label(NAMES).classes("yt-hint yt-tiktok-under")
        logo_row = ui.element("div").classes("yt-switches")
        cards = ui.element("div").classes("yt-tiktok-cards")
        shelf = ui.element("div")
        state["dialogs"] = ui.element("div")  # never cleared: an open dialog survives a redraw

    def seg(row: ui.element, items: dict[str, str], chosen: str, pick: Callable[[str], None],
            marker: str) -> None:  # fmt: skip
        row.clear()
        with row:
            for key, label in items.items():
                item = ui.element("button").classes("yt-seg-item").props('type="button"')
                item.props(f'aria-pressed="{str(key == chosen).lower()}"')
                if key == chosen:
                    item.classes(add="is-active")
                with item:
                    ui.label(label)
                item.on("click", lambda key=key: pick(key)).mark(f"{marker}-{key}")

    def pick_day(day: str) -> None:
        state["day"] = day
        draw()

    def pick_sound(choice: str) -> None:
        _state.save_sound(choice)
        draw()

    def renamed() -> None:
        """Another Names choice: every preview in view is made again with it, same lines. A
        click that changes nothing in view looks broken (Marv, 2026-12-30, #1127)."""
        chosen, made, day = _state.names(), _make.drafts(), state["day"]
        for idea in _state.active():
            shown = next((d for d in made if d.idea == idea.id and d.day == day), None)
            # One on its way was asked for with another choice, maybe: it is asked for again
            # (the worker drops a waiting job of that card; the same job twice is one).
            waits = worker.busy(idea.id, day)
            if not idea.labels or not (waits or (shown is not None and shown.names != chosen)):
                continue
            # the lines last asked for: "Another one" may be on its way
            pick = state["picks"].get((idea.id, day), shown.pick if shown else 0)
            said = worker.ask(idea.id, day, pick, _state.sound(), chosen)
            label = state["notes"].get(idea.id)
            if label is not None and not label.is_deleted:
                label.set_text(said)
        draw()

    def draw() -> None:
        state["seen"] = (worker.done, _state.version())
        names = {tonight: "Tonight", **{day: days.title(day, "%a, %b %d") for day in older}}
        seg(day_row, names, state["day"], pick_day, "tiktok-day")
        seg(sound_row, _state.SOUNDS, _state.sound(), pick_sound, "tiktok-sound")
        _look(names_row, logo_row, state, seg, renamed)
        made = _make.drafts()
        active = _state.active()
        drawn: dict = state["drawn"]
        if list(drawn) != [idea.id for idea in active]:
            cards.clear()
            drawn.clear()
            with cards:
                for idea in active:
                    drawn[idea.id] = [None, ui.element("div")]
        for idea in active:  # only a card whose draft changed is built again: a video that
            newest = next((d for d in made if d.idea == idea.id and d.day == state["day"]),
                          None)  # fmt: skip
            sign = (state["day"], newest.folder if newest else "")  # plays in another goes on
            if drawn[idea.id][0] != sign:
                drawn[idea.id][0] = sign
                drawn[idea.id][1].clear()
                with drawn[idea.id][1]:
                    _card(idea, newest, state)
        kept = [draft.folder for draft in made]
        if state["shelf"] != kept:
            state["shelf"] = kept
            shelf.clear()
            with shelf:
                _shelf(made, state)

    def tick() -> None:
        for idea, label in state["notes"].items():
            said = worker.notes.get((idea, state["day"]))
            if said is not None and label.text != said and not label.is_deleted:
                label.set_text(said)
        if state["seen"] != (worker.done, _state.version()):
            worker.seen()
            draw()

    draw()
    ui.timer(1.0, tick)


def _card(idea: Idea, draft: _make.Draft | None, state: dict) -> None:
    def ask(step: int) -> None:
        picks = state["picks"]
        key = (idea.id, state["day"])
        picks[key] = picks.get(key, draft.pick if draft else 0) + step if draft else 0
        note.set_text(worker.ask(idea.id, state["day"], picks[key], _state.sound(), _state.names()))

    with ui.element("section").classes("yt-card yt-tiktok-card").mark(f"tiktok-idea-{idea.id}"):
        with ui.element("div").classes("yt-card-head"):
            ui.label(idea.title).classes("yt-h2")
        with ui.element("div").classes("yt-card-body"):
            if draft is not None:
                _player(draft)
                # what it is and shows, whatever the choices are by now
                ui.label(about(draft)).classes("yt-meta yt-tiktok-about").mark(
                    f"tiktok-with-{idea.id}"
                )
            else:
                ui.label(what(idea)).classes("yt-tiktok-what")
            said = worker.notes.get((idea.id, state["day"]), "")
            note = ui.label(said).classes("yt-hint").mark(f"tiktok-note-{idea.id}")
            state["notes"][idea.id] = note
            two = " yt-tiktok-actions--two" if draft is not None else ""
            with ui.element("div").classes("yt-tiktok-actions" + two):
                if draft is None:
                    button("Preview", lambda: ask(0), "primary").mark(f"tiktok-preview-{idea.id}")
                else:
                    button("Make the video", lambda: _post(draft, state), "primary").mark(
                        f"tiktok-make-{idea.id}"
                    )
                    button("Another one", lambda: ask(1)).mark(f"tiktok-another-{idea.id}")
            if idea.more is not None:
                with ui.element("details").classes("yt-tiktok-more"):
                    with ui.element("summary"):
                        ui.label("More")
                    try:
                        idea.more(ui)
                    except Exception:
                        _state.crashed(idea)


def _player(draft: _make.Draft) -> None:
    ui.html(
        f'<video class="yt-tiktok-video" src="{_url(draft)}" controls loop playsinline '
        f'preload="metadata" poster="{MEDIA}/{draft.video.parent.name}/cover.jpg"></video>',
        sanitize=False,
    ).mark(f"tiktok-video-{draft.idea}")


def _shelf(made: list[_make.Draft], state: dict) -> None:
    """Every kept draft, newest first: the evening's own draft waits here too."""
    if not made:
        return
    titles = {idea.id: idea.title for idea in ideas()}
    with ui.element("section").classes("yt-card").mark("tiktok-drafts"):
        with ui.element("div").classes("yt-card-head"):
            ui.label("Drafts").classes("yt-h2")
        with ui.element("div").classes("yt-card-body"):
            ui.label(f"The last {_make.KEEP} are kept.").classes("yt-hint")
            for draft in made:
                with ui.element("div").classes("yt-tiktok-draft"):
                    ui.label(
                        f"{titles.get(draft.idea, draft.idea)} \u00b7 "
                        f"{days.title(draft.day, '%a, %b %d')} \u00b7 {about(draft)}"
                    ).classes("yt-meta")
                    ui.element("div").classes("yt-grow")
                    button("Play", lambda d=draft: _play(d, state), "quiet")
                    button("Make the video", lambda d=draft: _post(d, state), "quiet")


def _play(draft: _make.Draft, state: dict) -> None:
    with (
        state["dialogs"],
        ui.dialog() as dialog,
        ui.element("section").classes("yt-card yt-tiktok-dialog"),
    ):
        with ui.element("div").classes("yt-card-body"):
            _player(draft)
            button("Close", dialog.close, "quiet")
    dialog.on_value_change(lambda e: None if e.value else dialog.delete())
    dialog.open()


async def _post(draft: _make.Draft, state: dict) -> None:
    """The draft into the Videos folder, then the done screen every clip has."""
    try:
        kit = await run.io_bound(_make.post, draft)
    except OSError as error:
        ui.notify(f"The video couldn't be copied to your Videos folder: {error}.")
        return
    with (
        state["dialogs"],
        ui.dialog() as dialog,
        ui.element("section").classes("yt-card yt-tiktok-dialog"),
    ):
        with ui.element("div").classes("yt-card-body").mark("tiktok-done"):
            done_screen(kit)
            if draft.voiced or draft.acted:
                reminder = AI_VIDEO_LABEL if draft.acted else AI_LABEL
                ui.label(reminder).classes("yt-hint").mark("tiktok-ai-label")
            button("Close", dialog.close, "quiet")
    dialog.on_value_change(lambda e: None if e.value else dialog.delete())
    dialog.open()
