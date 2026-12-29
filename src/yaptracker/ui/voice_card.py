"""Settings -> Read chat aloud (#982): off by default. The voice is a download the user starts
(its size and source are on the button's line), it runs on this PC in its own process, and it
can be deleted again. Ten voices, each to try and to tick: only ticked ones are given to players.

Only the voices in use are shown (#1079): with online voices on and a key set, the PC's voices,
the characters and "Voice fits the hero" are hidden. What was ticked stays, and deals the
backup voice.
"""

from nicegui import ui

from yaptracker import config, runtime
from yaptracker.ui.components import button, megabytes, saved_chip, set_switch, switch
from yaptracker.ui.online_voices import PRIVATE_ONLINE, online_voices
from yaptracker.voice import characters
from yaptracker.voice import model as voice_model
from yaptracker.voice.engine import VOICES
from yaptracker.voice.service import voice_name

ABOUT = (
    f"The voice is a {voice_model.SIZE / 1e6:.0f} MB download from GitHub ({voice_model.SOURCE})."
)
PRIVATE = "It runs on your PC. No chat text is sent anywhere. Only you hear it."
SWITCH_HINT = "A voice on your PC reads new chat lines from others. No callouts. Mute is in Live."
WHOSE = {"everybody": "Everybody", "known": "People I know and my crew"}
WHOSE_HINT = "People I know: yappers with a sticker (not Nope) or notes."
NAMES_HINT = "Says the name first whenever somebody else starts talking."
HERO_HINT = (
    "A hero known before a yapper's first line gives them its character all match. "
    "I know a hero from a callout or a hero switch. A profile voice wins, and so do online "
    "voices."
)
OWN_HINT = "What you type yourself is read out as well, without your name."
TRANSLATION_HINT = (
    "A line with a translation is read in your language. I wait 3 s for it at most. "
    "Needs Translate chat."
)
SPEEDS = {0.9: "slow", 1.0: "calm", 1.1: "normal", 1.2: "fast", 1.3: "very fast"}
NOT_ON = "Switch on Read chat aloud and download the voice first"
LAST_ONE = "One voice has to stay ticked."
CHARACTERS_HINT = (
    "Our own characters, made on this PC from the voices above. Two voices blended, the pitch "
    "moved, an effect on top. Tick the ones you like."
)


def download_text(done: int, total: int | None) -> tuple[str, float]:
    """ "41 of 129 MB" and how full the bar is."""
    total = total or voice_model.SIZE
    return f"{done / 1e6:.0f} of {total / 1e6:.0f} MB", min(1.0, done / total)


def state_text(service) -> str:
    """One plain line: where the voice is right now."""
    state = service.model.state
    if state == "downloading":
        return "Downloading the voice. YapTracker keeps reading chat meanwhile."
    if state == "unpacking":
        return "Unpacking the voice. A few seconds."
    if state == "missing":
        return "No voice on this PC yet."
    if not config.read_aloud():
        return "The voice is on this PC. It's off, so it uses no memory."
    if service.running and not service.ready:
        return "The voice is waking up."
    return "The voice is ready." if service.running else "The voice is on this PC."


def read_aloud_card() -> None:  # noqa: C901 - a card builder: its handlers need its elements
    service = runtime.read_aloud
    if service is None:
        return
    with ui.element("section").classes("yt-card").mark("read-aloud").props('id="read-aloud"'):
        with ui.element("div").classes("yt-card-head"):
            ui.label("Read chat aloud").classes("yt-h2")
            status = ui.element("div")
        with ui.element("div").classes("yt-card-body"):
            on_off = switch("Read chat aloud", config.read_aloud(), lambda on: flip(on),
                            hint=SWITCH_HINT).mark("read-aloud-switch")  # fmt: skip
            said = ui.label().classes("yt-meta").mark("voice-said")
            problem = ui.label().classes("yt-hint yt-hint--warn").mark("voice-problem")
            with ui.element("div").classes("yt-row yt-filters") as get_row:
                button(f"Download the voice ({voice_model.SIZE / 1e6:.0f} MB)",
                       lambda: begin(), "secondary").mark("voice-download")  # fmt: skip
                ui.link("The voice's license: OpenRAIL-M", voice_model.LICENSE_URL,
                        new_tab=True).classes("yt-hint").mark("voice-license")  # fmt: skip
            with ui.element("div").classes("yt-update-bar yt-hidden").mark("voice-bar") as bar:
                with ui.element("div").classes("yt-meter"):
                    fill = ui.element("div").classes("yt-meter-fill")
                numbers = ui.label().classes("yt-meta").mark("voice-numbers")
                button("Cancel", lambda: cancel(), "quiet").mark("voice-cancel")
            ui.label(ABOUT).classes("yt-hint")
            private = ui.label().classes("yt-hint").mark("voice-private")
            # where the voices come from (#1032): this PC, or OpenRouter with the user's key
            online_refresh = online_voices(lambda: saved(), lambda: show_where())
            # shown only while the PC's voices are the ones in use (#1079)
            pc_only = [
                ui.label("Voices on this PC").classes("yt-setting-name"),
                ui.label(
                    "Every yapper gets one of the ticked voices and keeps it. Voice 1 to 5 are "
                    "higher, 6 to 10 are lower."
                ).classes("yt-hint"),
            ]
            tries, ticks = [], {}

            def voice_rows(voices, mark: str, named: bool = False) -> None:
                wide = " yt-voices--named" if named else ""
                with ui.element("div").classes("yt-voices" + wide).mark(mark) as rows:
                    pc_only.append(rows)
                    for index in voices:
                        with ui.element("div").classes("yt-voice-row"):
                            ui.label(voice_name(index)).classes("yt-switch-label")
                            tries.append(
                                button("Try it", lambda index=index: try_it(index), "quiet")
                                .mark(f"voice-try-{index + 1}")
                            )  # fmt: skip
                            tick = ui.element("button").classes("yt-seg-item yt-voice-tick")
                            tick.props('type="button"').mark(f"voice-use-{index + 1}")
                            with tick:
                                ui.label("Use it")
                            tick.on("click", lambda index=index: use(index))
                            ticks[index] = tick

            voice_rows(range(VOICES), "voices")
            pc_only.append(ui.label("Characters").classes("yt-setting-name"))
            pc_only.append(ui.label(CHARACTERS_HINT).classes("yt-hint"))
            voice_rows(characters.IDS, "voice-characters", named=True)
            last_one = ui.label().classes("yt-hint").mark("voice-last-one")
            pc_only.append(last_one)
            with ui.element("div").classes("yt-row yt-cap"):
                loud = ui.label().classes("yt-switch-label").mark("voice-volume-label")
                volume = ui.slider(min=0, max=100, step=5, value=config.read_aloud_volume())
                volume.classes("yt-grow").mark("voice-volume")
            with ui.element("div").classes("yt-row yt-cap"):
                fast = ui.label().classes("yt-switch-label").mark("voice-speed-label")
                steps = list(SPEEDS)
                speed = ui.slider(min=0, max=len(steps) - 1, step=1,
                                  value=steps.index(config.read_aloud_speed()))  # fmt: skip
                speed.classes("yt-grow").props("markers snap").mark("voice-speed")
            with ui.element("div").classes("yt-row yt-filters"):
                ui.label("Read lines from").classes("yt-setting-name")
                whose = ui.element("div").classes("yt-seg").mark("voice-whose")
            ui.label(WHOSE_HINT).classes("yt-hint")
            switch("Say who is talking", config.read_aloud_names(),
                   lambda on: (config.save_read_aloud_names(on), saved()),
                   hint=NAMES_HINT).mark("voice-names-switch")  # fmt: skip
            with ui.element("div").mark("voice-hero") as hero_row:  # the switch and its hint
                switch("Voice fits the hero", config.read_aloud_hero(),
                       lambda on: (config.save_read_aloud_hero(on), saved()),
                       hint=HERO_HINT).mark("voice-hero-switch")  # fmt: skip
            pc_only.append(hero_row)
            switch("Read my own lines too", config.read_aloud_own(),
                   lambda on: (config.save_read_aloud_own(on), saved()),
                   hint=OWN_HINT).mark("voice-own-switch")  # fmt: skip
            switch("Read the translation", config.read_aloud_translation(),
                   lambda on: (config.save_read_aloud_translation(on), saved()),
                   hint=TRANSLATION_HINT).mark("voice-translation-switch")  # fmt: skip
            with ui.element("div").classes("yt-row yt-filters yt-hidden") as have_row:
                size = ui.label().classes("yt-meta").mark("voice-size")
                ui.element("div").classes("yt-grow")
                button("Delete the voice", lambda: delete(), "quiet").mark("voice-delete")

    shown: dict = {"state": None, "can_try": None, "online": None}

    def saved() -> None:
        status.clear()
        with status:
            saved_chip()

    def show(element: ui.element, on: bool) -> None:
        element.classes(add="" if on else "yt-hidden", remove="yt-hidden" if on else "")

    def show_where() -> None:
        """ "No chat text is sent anywhere" only while that is true, and the PC's voices only
        while they are the ones in use: not with online voices on and a key set. Their ticks
        and the hero switch stay as they are (the ticked ones deal the backup voice)."""
        private.set_text(PRIVATE_ONLINE if config.read_aloud_online() else PRIVATE)
        online = config.read_aloud_online() and bool(config.openrouter_key().strip())
        if online != shown["online"]:
            shown["online"] = online
            for element in pc_only:
                show(element, not online)

    def show_ticks() -> None:
        chosen = config.read_aloud_voices()
        for index, tick in ticks.items():
            on = index in chosen
            tick.classes(add="is-active" if on else "", remove="" if on else "is-active")
            tick.props(f'aria-pressed="{str(on).lower()}"')

    def show_whose() -> None:
        whose.clear()
        chosen = config.read_aloud_whose()
        with whose:
            for key, name in WHOSE.items():
                item = ui.element("button").classes("yt-seg-item").props('type="button"')
                item.mark(f"voice-whose-{key}")
                if key == chosen:
                    item.classes(add="is-active").props('aria-pressed="true"')
                with item:
                    ui.label(name)
                item.on("click", lambda key=key: choose_whose(key))

    def choose_whose(key: str) -> None:
        config.save_read_aloud_whose(key)
        saved()
        show_whose()

    def show_sliders() -> None:
        loud.set_text(f"Volume: {int(volume.value)} %")
        fast.set_text(f"Speed: {SPEEDS[steps[int(speed.value)]]}")

    def refresh() -> None:
        online_refresh()
        show_where()  # a key put in or taken out elsewhere in Settings counts at once
        state = service.model.state
        if state == "downloading":
            progress = service.model.progress()
            if progress is not None:
                text, share = download_text(progress.done, progress.total)
                numbers.set_text(text)
                fill.style(f"width: {share * 100:.1f}%")
        said.set_text(state_text(service))
        wrong = service.problem or service.model.problem or ""
        problem.set_text(wrong)
        show(problem, bool(wrong))
        if config.read_aloud() != (on_off.props.get("aria-checked") == "true"):
            set_switch(on_off, config.read_aloud())  # it switched itself off: the voice died
        can_try = service.running
        if can_try != shown["can_try"]:
            shown["can_try"] = can_try
            for b in tries:
                if can_try:
                    b.props(remove="disabled title")
                else:
                    b.props(f'disabled title="{NOT_ON}"')
        if state == shown["state"]:
            return
        shown["state"] = state
        show(get_row, state == "missing")
        show(bar, state == "downloading")
        show(have_row, state == "ready")
        if state == "ready":
            taken = megabytes(voice_model.size_on_disk(service.model.path))
            size.set_text(f"The voice takes {taken} on disk.")

    def flip(on: bool) -> None:
        service.switch(on)
        saved()
        refresh()

    def begin() -> None:
        service.model.begin()
        refresh()

    def cancel() -> None:
        service.model.cancel()
        refresh()

    def delete() -> None:
        service.delete_voice()
        refresh()

    def try_it(index: int) -> None:
        service.try_it(index)

    def use(index: int) -> None:
        chosen = set(config.read_aloud_voices()) ^ {index}
        if not chosen:
            last_one.set_text(LAST_ONE)
            return
        last_one.set_text("")
        config.save_read_aloud_voices(chosen)
        saved()
        show_ticks()

    def save_volume() -> None:
        if int(volume.value) != config.read_aloud_volume():
            config.save_read_aloud_volume(int(volume.value))
            saved()

    def save_speed() -> None:
        if steps[int(speed.value)] != config.read_aloud_speed():
            config.save_read_aloud_speed(steps[int(speed.value)])
            saved()

    volume.on_value_change(show_sliders)
    speed.on_value_change(show_sliders)
    volume.on("change", save_volume)
    speed.on("change", save_speed)
    show_where()
    show_ticks()
    show_whose()
    show_sliders()
    refresh()
    ui.timer(0.5, refresh)
