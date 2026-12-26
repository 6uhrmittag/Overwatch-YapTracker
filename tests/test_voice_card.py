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
    service._child.on_event("ready", 1.0, 1.0)
    assert state_text(service) == "The voice is ready."
