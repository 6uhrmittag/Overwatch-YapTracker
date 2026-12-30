"""Settings -> Read chat aloud -> where the voices come from (#1032, #1055): on this PC (the
default) or online, from OpenRouter with the user's own key. Built inside the Read chat aloud
card. Online: the model, its voices to try and to tick, what is sent, what it costs, and a
word when the PC's voice has taken over for a while."""

from collections.abc import Callable

from nicegui import ui

from yaptracker import config, runtime
from yaptracker.ui.ai_settings import spend_words
from yaptracker.ui.components import button
from yaptracker.voice import online

WHERE = {False: "On this PC", True: "Online (OpenRouter)"}
SENT_HINT = (
    "Online: names and lines go to OpenRouter, with your key. If that doesn't work, or the "
    "monthly limit is reached, the PC's voice speaks. A BattleTag goes without its number, "
    "a handle not at all."
)
PRICE_HINT = "About 5 cents per 100 lines. It counts into the AI's monthly limit."
NO_KEY = "Online needs an OpenRouter key. Put it in under Translate chat, AI."
VOICES_HINT = (
    "Every yapper gets one of the ticked online voices for a match. A hero changes nothing. "
    "A voice from their profile stays one on this PC."
)
LAST_ONE = "One online voice has to stay ticked."
AT_LIMIT = "This month's limit is reached. The PC's voice speaks."
NOT_NOW = "Read chat aloud has to be on first. It needs its voice and a key."
PRIVATE_ONLINE = (
    "The voice on your PC sends nothing. Only you hear it."  # the online row says the rest
)


def _spent() -> float | None:
    spend = runtime.ai_spend
    return spend.used() if spend is not None else None


def online_voices(saved: Callable[[], None], changed: Callable[[], None]) -> Callable[[], None]:
    """The rows. saved(): the card's "Saved" chip. changed(): online was switched on or off
    (the card has a line that depends on it). Returns what refreshes them."""
    with ui.element("div").classes("yt-row yt-filters"):
        ui.label("Voices").classes("yt-setting-name")
        where = ui.element("div").classes("yt-seg").mark("voice-where")
    ui.label(SENT_HINT).classes("yt-hint")
    no_key = ui.label(NO_KEY).classes("yt-hint yt-hint--warn").mark("voice-online-no-key")
    block = ui.element("div").classes("yt-online-voices").mark("voice-online")
    with block:
        ui.label(PRICE_HINT).classes("yt-hint")
        spent = ui.label().classes("yt-meta").mark("voice-online-spent")
        note = ui.label().classes("yt-hint yt-hint--warn").mark("voice-online-note")
        with ui.element("div").classes("yt-row yt-filters"):
            ui.label("Online voice by").classes("yt-setting-name")
            models = ui.element("div").classes("yt-seg").mark("voice-online-model")
        ui.label(VOICES_HINT).classes("yt-hint")
        voices = ui.element("div").classes("yt-voices yt-voices--named").mark("voice-online-voices")
        last_one = ui.label().classes("yt-hint").mark("voice-online-last-one")

    def show(element: ui.element, on: bool) -> None:
        element.set_visibility(on)  # also for whoever reads the page without its styles
        element.classes(add="" if on else "yt-hidden", remove="yt-hidden" if on else "")

    def seg(parent: ui.element, items: dict, chosen, pick: Callable, mark: str) -> None:
        parent.clear()
        with parent:
            for key, name in items.items():
                item = ui.element("button").classes("yt-seg-item").props('type="button"')
                item.mark(f"{mark}-{key}")
                if key == chosen:
                    item.classes(add="is-active").props('aria-pressed="true"')
                with item:
                    ui.label(name)
                item.on("click", lambda key=key: pick(key))

    def has_key() -> bool:
        return bool(config.openrouter_key().strip())

    def show_where() -> None:
        on = config.read_aloud_online()
        seg(where, {"pc": WHERE[False], "online": WHERE[True]}, "online" if on else "pc",
            choose_where, "voice-where")  # fmt: skip
        show(block, on)
        show(no_key, on and not has_key())

    def choose_where(key: str) -> None:
        config.save_read_aloud_online(key == "online")
        saved()
        show_where()
        refresh()
        changed()

    def show_model() -> None:
        model = config.read_aloud_online_model()
        seg(models, {m.id: m.name for m in online.MODELS.values()}, model, choose_model,
            "voice-online-model")  # fmt: skip
        ticked = config.read_aloud_online_voices(model)
        voices.clear()
        with voices:
            for voice in online.MODELS[model].voices:
                with ui.element("div").classes("yt-voice-row"):
                    ui.label(voice.name).classes("yt-switch-label")
                    button("Try it", lambda voice=voice: try_it(voice.id), "quiet").mark(
                        f"voice-online-try-{voice.id}")  # fmt: skip
                    tick = ui.element("button").classes("yt-seg-item yt-voice-tick")
                    tick.props('type="button"').mark(f"voice-online-use-{voice.id}")
                    on = voice.id in ticked
                    if on:
                        tick.classes(add="is-active")
                    tick.props(f'aria-pressed="{str(on).lower()}"')
                    with tick:
                        ui.label("Use it")
                    tick.on("click", lambda voice=voice: use(voice.id))

    def choose_model(model: str) -> None:
        config.save_read_aloud_online_model(model)
        last_one.set_text("")
        saved()
        show_model()

    def use(voice: str) -> None:
        model = config.read_aloud_online_model()
        chosen = set(config.read_aloud_online_voices(model)) ^ {voice}
        if not chosen:
            last_one.set_text(LAST_ONE)
            return
        last_one.set_text("")
        config.save_read_aloud_online_voices(model, chosen)
        saved()
        show_model()

    def try_it(voice: str) -> None:
        """One fixed line, no name in it. It costs like a line and counts like one."""
        service = runtime.read_aloud
        used = _spent()
        if service is None or not service.running or not has_key() or used is None:
            last_one.set_text(NOT_NOW)
        elif used >= config.ai_cap():
            last_one.set_text(AT_LIMIT)
        else:
            last_one.set_text("")
            service.try_online(config.read_aloud_online_model(), voice)

    def refresh() -> None:
        if not config.read_aloud_online():
            return
        used = _spent()
        spent.set_text(spend_words(used, config.ai_cap()))
        service = runtime.read_aloud
        paused = service.online_note if service is not None else ""
        if paused and service.online_trouble:
            paused = f"{paused} Last: {service.online_trouble}."
        note.set_text(paused)
        show(note, bool(paused))
        show(no_key, not has_key())

    show_where()
    show_model()
    refresh()
    return refresh
