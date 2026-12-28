"""Settings -> Read chat aloud (#982): the card over a fake voice process, no download."""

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
