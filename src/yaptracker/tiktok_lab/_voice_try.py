"""A voice chooser for an idea's More (#1064): the voices to pick, the pick remembered, and
"Try it", which makes one short line with the PC's voice and plays it in the window. Never
while Overwatch runs."""

import base64

from yaptracker.tiktok_lab import Voice, _state, _voice
from yaptracker.tiktok_lab._worker import game_runs
from yaptracker.voice import engine

NO_VOICE = "The voice isn't downloaded yet (Settings, Read chat aloud)."
IN_GAME = "After the game: no voice is made while Overwatch runs."
FAILED = "The voice didn't answer. The log says more."


def sample(voice: Voice, text: str) -> str | None:
    """The line in this voice as a data address a page can play; None when it can't be made."""
    made = _voice.make([(text, voice, "en")])
    if not made or made[0] is None:
        return None
    return "data:audio/wav;base64," + base64.b64encode(engine.wav(made[0], 44_100)).decode()


def chooser(ui, voices: dict[str, Voice], key: str, default: str, line: str, label: str) -> None:
    from nicegui import run

    from yaptracker.ui.components import button

    picked = {"name": _state.choice(key, default) if _state.choice(key, default) in voices
              else default}  # fmt: skip
    items: dict[str, object] = {}

    def pick(name: str) -> None:
        picked["name"] = name
        _state.save_choice(key, name)
        for other, item in items.items():
            item.classes(**{"add" if other == name else "remove": "is-active"})
            item.props(f'aria-pressed="{str(other == name).lower()}"')

    async def try_it() -> None:
        if game_runs():
            note.set_text(IN_GAME)
            return
        if not _voice.available():
            note.set_text(NO_VOICE)
            return
        note.set_text("One moment\u2026")
        address = await run.io_bound(sample, voices[picked["name"]], line)
        note.set_text("" if address else FAILED)
        if address:
            player.set_source(address)
            player.run_method("play")

    ui.label(label).classes("yt-meta")
    with ui.element("div").classes("yt-seg yt-seg--wrap").mark(f"tiktok-voice-{key}"):
        for name in voices:
            item = ui.element("button").classes("yt-seg-item").props('type="button"')
            with item:
                ui.label(name)
            item.on("click", lambda name=name: pick(name)).mark(f"tiktok-voice-{key}-{name}")
            items[name] = item
    pick(picked["name"])
    button("Try it", try_it, "quiet").mark(f"tiktok-try-{key}")
    note = ui.label().classes("yt-hint")
    player = ui.audio("").classes("yt-hidden")
