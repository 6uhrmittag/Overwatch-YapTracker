"""Settings -> Read chat aloud (#982): the card over a fake voice process, no download."""

import asyncio

import pytest
from nicegui.testing import User, user_simulation

from yaptracker import config, runtime
from yaptracker.ui import shell
from yaptracker.ui.voice_card import download_text, state_text
from yaptracker.voice.model import FILES, VoiceModel
from yaptracker.voice.service import ReadAloud


class FakeChild:
    def __init__(self, folder):
        self.said, self.hushed, self.cpu_s, self.pid = [], 0, 0.0, 1

    def start(self):
        pass

    def say(self, *line):
        self.said.append(line)
        return len(self.said)

    def hush(self):
        self.hushed += 1

    def key(self, key):
        self.keys = [*getattr(self, "keys", []), key]

    def stop(self):
        pass


@pytest.fixture
def service(tmp_path, monkeypatch):
    service = ReadAloud(VoiceModel(lambda: tmp_path / "voice"), FakeChild)
    monkeypatch.setattr(runtime, "read_aloud", service)
    return service


@pytest.fixture
async def user():
    async with user_simulation(root=shell.root) as user:
        yield user


def put_voice_on_disk(service):
    service.model.path.mkdir(parents=True)
    for name in FILES:
        (service.model.path / name).write_text("x")


async def test_the_card_says_what_is_downloaded_before_any_click(user: User, service):
    config.save_setup_state("done")
    await user.open("/")
    user.find(marker="nav-settings").click()
    await user.should_see("Download the voice (129 MB)")
    await user.should_see("github.com/k2-fsa/sherpa-onnx")
    await user.should_see("The voice's license: OpenRAIL-M")
    await user.should_see("No voice on this PC yet.")
    assert not config.read_aloud() and not service.running
    user.find(marker="read-aloud-switch").click()
    assert config.read_aloud() and not service.running  # on, but nothing to speak with yet


async def test_try_a_voice_and_tick_the_ones_to_use(user: User, service):
    config.save_setup_state("done")
    put_voice_on_disk(service)
    service.switch(True)
    await user.open("/")
    user.find(marker="nav-settings").click()
    await user.should_see("Delete the voice")
    user.find(marker="voice-try-4").click()
    child = service._child
    assert child.hushed == 1 and child.said[0][2] == 3  # Voice 4 is the model's index 3
    user.find(marker="voice-use-3").click()  # not ticked at first
    assert config.read_aloud_voices() == (0, 1, 2, 3, 5, 6, 8, 9)
    for number in (1, 2, 3, 4, 6, 7, 9):
        user.find(marker=f"voice-use-{number}").click()
    assert config.read_aloud_voices() == (9,)
    user.find(marker="voice-use-10").click()  # the last one stays
    assert config.read_aloud_voices() == (9,)
    await user.should_see("One voice has to stay ticked.")
    user.find(marker="voice-delete").click()
    assert not service.running and service.model.state == "missing"
    await user.should_see("Download the voice (129 MB)")


def test_the_words_for_each_state(service):
    assert download_text(41_000_000, None) == ("41 of 129 MB", pytest.approx(0.318, abs=0.01))
    assert state_text(service) == "No voice on this PC yet."
    put_voice_on_disk(service)
    assert state_text(service) == "The voice is on this PC. It's off, so it uses no memory."
    service.switch(True)
    assert state_text(service) == "The voice is waking up."
    service._child.on_event("ready", 1.0, 300.0, 1.0)
    assert state_text(service) == "The voice is ready."


async def test_whose_lines_and_say_who_is_talking(user: User, service):
    config.save_setup_state("done")
    await user.open("/")
    user.find(marker="nav-settings").click()
    await user.should_see("Read lines from")
    assert config.read_aloud_whose() == "everybody" and not config.read_aloud_names()
    user.find(marker="voice-whose-known").click()
    assert config.read_aloud_whose() == "known"
    user.find(marker="voice-names-switch").click()
    assert config.read_aloud_names()
    await user.should_see("Read my own lines too")  # #1025
    assert not config.read_aloud_own()
    user.find(marker="voice-own-switch").click()
    assert config.read_aloud_own()


class FakeLive:
    muted = False

    def mute(self, on=None):
        self.muted = not self.muted
        return self.muted


async def test_mute_is_in_live_whenever_the_voice_is_on(user: User, service, monkeypatch):
    config.save_setup_state("done")
    live = FakeLive()
    monkeypatch.setattr(runtime, "live_voice", live)
    await user.open("/")
    await user.should_see("Pause")

    def hidden() -> bool:
        return "yt-hidden" in next(iter(user.find(marker="mute-voice").elements)).classes

    assert hidden()  # Read chat aloud is off: no button
    config.save_read_aloud(True)
    user.find(marker="mute-voice").click()  # a click also draws Live's header again
    assert live.muted and not hidden()
    await user.should_see("Unmute voice")
    user.find(marker="mute-voice").click()
    assert not live.muted
    await user.should_see("Mute voice")


async def test_characters_are_ticked_and_tried_like_the_other_voices(user: User, service):
    """#1043: our own characters come after the ten voices; none is ticked at first."""
    from yaptracker.voice import characters

    config.save_setup_state("done")
    put_voice_on_disk(service)
    service.switch(True)
    await user.open("/")
    user.find(marker="nav-settings").click()
    await user.should_see("Characters")
    for character in characters.CHARACTERS:
        await user.should_see(character.name)
    assert not set(config.read_aloud_voices()) & set(characters.IDS)
    knight = characters.CHARACTERS[0].id
    user.find(marker=f"voice-use-{knight + 1}").click()
    assert knight in config.read_aloud_voices()
    user.find(marker=f"voice-try-{knight + 1}").click()
    assert service._child.said[-1][2] == knight  # the character itself, not one of the ten


# Online voices (#1032, #1055) --------------------------------------------------------------


class Spend:
    def __init__(self, usd=0.0):
        self.usd = usd

    def used(self):
        return self.usd


async def open_settings(user: User) -> None:
    config.save_setup_state("done")
    await user.open("/")
    user.find(marker="nav-settings").click()
    await user.should_see("Voices on this PC")


async def test_voices_are_on_this_pc_until_online_is_chosen(user: User, service):
    await open_settings(user)
    await user.should_see("On this PC")
    await user.should_see("Online (OpenRouter)")
    # what is sent
    await user.should_see("Online: names and lines go to OpenRouter, with your key.")
    await user.should_see("No chat text is sent anywhere.")
    await user.should_not_see("About 5 cents per 100 lines.")  # nothing of it while it is off
    assert not config.read_aloud_online()
    user.find(marker="voice-where-online").click()
    assert config.read_aloud_online()
    await user.should_see("About 5 cents per 100 lines.")
    await user.should_see("Online needs an OpenRouter key.")  # and where to put it
    await user.should_see("The voice on your PC sends nothing. Only you hear it.")
    await user.should_not_see("No chat text is sent anywhere.")  # no longer true
    user.find(marker="voice-where-pc").click()
    assert not config.read_aloud_online()
    await user.should_see("No chat text is sent anywhere.")


async def test_the_model_and_its_voices_to_tick(user: User, service):
    config.save_read_aloud_online(True)
    config.save_openrouter_key("sk-mine")
    await open_settings(user)
    await user.should_not_see("Online needs an OpenRouter key.")
    await user.should_see("Hades")
    await user.should_see("Pixie")
    user.find(marker="voice-online-use-Pixie").click()
    assert "Pixie" not in config.read_aloud_online_voices("inworld/inworld-tts-2-flash")
    assert len(config.read_aloud_online_voices("inworld/inworld-tts-2-flash")) == 7
    user.find(marker="voice-online-model-mistralai/voxtral-mini-tts-3-1").click()
    assert config.read_aloud_online_model() == "mistralai/voxtral-mini-tts-3-1"
    await user.should_see("Low 1")
    await user.should_not_see("Hades")
    for voice in config.read_aloud_online_voices("mistralai/voxtral-mini-tts-3-1"):
        user.find(marker=f"voice-online-use-{voice}").click()
    assert len(config.read_aloud_online_voices("mistralai/voxtral-mini-tts-3-1")) == 1
    await user.should_see("One online voice has to stay ticked.")


async def test_try_an_online_voice_counts_like_a_line_and_stops_at_the_limit(
        user: User, service, monkeypatch):  # fmt: skip
    config.save_read_aloud_online(True)
    config.save_openrouter_key("sk-mine")
    spend = Spend(0.25)
    monkeypatch.setattr(runtime, "ai_spend", spend)
    put_voice_on_disk(service)
    service.switch(True)
    await open_settings(user)
    await user.should_see("AI: $0.25 of $1.00 used this month.")
    user.find(marker="voice-online-try-Chip").click()
    child = service._child
    said = child.said[-1]
    assert child.hushed == 1 and said[-2] == ("inworld/inworld-tts-2-flash", "Chip")
    assert said[0] == "Good game, well played! Thanks for the heals."  # the fixed line, no name
    spend.usd = 1.0  # the month's limit
    user.find(marker="voice-online-try-Chip").click()
    assert len(child.said) == 1
    await user.should_see("This month's limit is reached. The PC's voice speaks.")


async def test_the_card_says_when_the_pcs_voice_took_over(user: User, service, monkeypatch):
    config.save_read_aloud_online(True)
    config.save_openrouter_key("sk-mine")
    monkeypatch.setattr(runtime, "ai_spend", Spend())
    put_voice_on_disk(service)
    service.switch(True)
    for job in (1, 2, 3):
        service._event(service._child, "online", job, "failed", "no sound within 1.5 s", True, 9,
                       "inworld/inworld-tts-2-flash", "Chip", 0.0, False)  # fmt: skip
    await open_settings(user)
    await user.should_see("The PC's voice speaks for 5 minutes.")
    await user.should_see("Last: no sound within 1.5 s.")


def hidden(user: User, marker: str) -> bool:
    return all("yt-hidden" in element.classes for element in user.find(marker=marker).elements)


async def test_only_the_voices_in_use_are_shown(user: User, service):
    """#1079: online with a key hides the PC's voices, the characters and "Voice fits the
    hero", at once and without losing a tick. On this PC, or online without a key: as ever."""
    config.save_read_aloud_voices((1, 4))
    config.save_read_aloud_hero(True)
    await open_settings(user)
    pc = ("voices", "voice-characters", "voice-hero")
    assert not any(hidden(user, marker) for marker in pc)
    user.find(marker="voice-where-online").click()  # online, but no key yet
    assert not any(hidden(user, marker) for marker in pc)
    config.save_openrouter_key("sk-mine")  # put in under Translate chat
    await user.should_see("Hades")
    for _ in range(50):  # the card looks twice a second
        if all(hidden(user, marker) for marker in pc):
            break
        await asyncio.sleep(0.1)
    assert all(hidden(user, marker) for marker in pc)
    assert config.read_aloud_voices() == (1, 4) and config.read_aloud_hero()  # all kept
    user.find(marker="voice-where-pc").click()  # back at once, no reopening
    assert not any(hidden(user, marker) for marker in pc)
    user.find(marker="voice-where-online").click()
    assert all(hidden(user, marker) for marker in pc)
