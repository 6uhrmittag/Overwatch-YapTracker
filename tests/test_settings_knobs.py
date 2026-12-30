"""Settings (#152): OCR engine, how often chat is read, open data folder, back up now."""

import time
from datetime import date

import pytest
from nicegui.testing import User, user_simulation

from yaptracker import config, paths, runtime
from yaptracker.store.backups import DailyBackup, daily_backups
from yaptracker.store.repo import Store
from yaptracker.ui import shell


def test_read_gap_persists_and_only_known_values_count():
    assert config.read_every_s() == 1.5
    config.save_read_every_s(3.0)
    assert config.read_every_s() == 3.0
    config.save_read_every_s(0.0)  # as fast as it can (#588), per PC
    assert config.read_every_s() == 0.0
    config.save_read_every_s(0.1)  # a hand-edited config.json can't make it hammer the CPU
    assert config.read_every_s() == 1.5
    config.save_read_every_s(False)  # false == 0 in Python: still not "as fast as it can"
    assert config.read_every_s() == 1.5


def test_back_up_now_even_during_a_match_and_again_the_same_day(tmp_path):
    store = Store.open(tmp_path / "yaptracker.db", tmp_path / "backups")
    try:
        backups = DailyBackup(store.backup_to, tmp_path / "out", busy=lambda: True,
                              today=lambda: date(2026, 10, 1))  # fmt: skip
        assert backups.run_once() is None  # the automatic one waits for a quiet moment
        first = backups.now()
        assert first.name == "yaptracker-2026-10-01.db"
        store.add_message(ts=1.0, channel="match", text="gg")
        backups.now()  # replaces today's copy
        assert [p.name for _, p in daily_backups(tmp_path / "out")] == [first.name]
    finally:
        store.close()


@pytest.fixture
async def user():
    async with user_simulation(root=shell.root) as user:
        yield user


class NothingKept(tuple):
    def restored(self) -> int:  # none from the last session either (#474)
        return 0


class FakeReader:
    min_gap_s = 1.5
    later = tidy_frames = NothingKept()  # no chat frames waiting to be read (#335, #336)
    tidied = None


async def test_reading_card_changes_apply_at_once(user: User, monkeypatch):
    config.save_setup_state("done")
    reader = FakeReader()
    monkeypatch.setattr(runtime, "reader", reader)
    await user.open("/")
    user.find(marker="nav-settings").click()
    await user.should_see("Read the chat")
    user.find(marker="gap-3.0").click()
    assert reader.min_gap_s == 3.0 and config.read_every_s() == 3.0
    await user.should_see("As fast as it can (strong PCs)")
    user.find(marker="gap-0.0").click()
    assert reader.min_gap_s == 0.0 and config.read_every_s() == 0.0
    await user.should_see("Other matches")
    user.find(marker="competitive-best").click()
    assert config.reading("competitive") == "best"
    user.find(marker="other-light").click()
    assert config.reading("other") == "light"
    user.find(marker="competitive-after").click()  # (#335)
    assert config.reading("competitive") == "after"


async def test_the_best_reader_is_chosen_in_the_reading_card(user: User, monkeypatch):
    """#640: the reading engine was only in Calibrate's preview; now also in Reading."""
    from yaptracker.ocr import engine as ocr

    config.save_setup_state("done")
    warmed = []
    monkeypatch.setattr(ocr, "warm_up", warmed.append)
    monkeypatch.setattr(runtime, "ocr_child", None)
    await user.open("/")
    user.find(marker="nav-settings").click()
    await user.should_see("Reading engine")
    await user.should_see("Chat-trained")
    user.find(marker="engine-chat").click()
    assert config.ocr_engine() == "chat" and warmed == ["chat"]
    user.find(marker="engine-rapidocr").click()
    assert config.ocr_engine() == "rapidocr"


async def test_ai_correction_lives_in_the_reading_card_and_points_to_the_key(user: User):
    """#637/#640: one place for how chat is read; the key stays under Translate chat."""
    config.save_setup_state("done")
    await user.open("/")
    user.find(marker="nav-settings").click()
    await user.should_see("AI correction")
    await user.should_see("Needs an OpenRouter key")
    await user.should_see(marker="ai-correct-key-link")
    await user.should_not_see(marker="ai-correct-key")  # no second key field
    user.find(marker="ai-correct-switch").click()
    assert config.ai_correct() is False
    await user.should_see("Off: lines stay as I first read them.")


async def test_back_up_now_button(user: User, monkeypatch, tmp_path):
    config.save_setup_state("done")
    store = Store.open(tmp_path / "yaptracker.db", tmp_path / "backups")
    try:
        monkeypatch.setattr(runtime, "store", store)
        backups = DailyBackup(store.backup_to, paths.backup_dir(), busy=lambda: True)
        monkeypatch.setattr(runtime, "backups", backups)
        await user.open("/")
        user.find(marker="nav-settings").click()
        await user.should_see("No daily backup yet")
        before = time.strftime("%H:%M")
        user.find(marker="backup-now").click()
        await user.should_see("Last backup:", retries=100)  # a busy CI runner (#659)
        after = time.strftime("%H:%M")
        # the minute (or the day) may tick over between the backup and here (#659)
        shown = {
            f"Last backup: {day} {hm}" for day in ("today", "yesterday") for hm in (before, after)
        }
        texts = [getattr(e, "text", "") for e in user.find("Last backup:").elements]
        assert any(t.startswith(tuple(shown)) for t in texts), texts
        assert daily_backups(paths.backup_dir())
        await user.should_see("Open data folder")
    finally:
        store.close()


async def test_your_data_counts_yaps_as_sessions_does(user: User, monkeypatch, tmp_path):
    """A callout and a game row are lines, not yaps (#967, the one rule: Message.is_yap)."""
    config.save_setup_state("done")
    store = Store.open(tmp_path / "yaptracker.db", tmp_path / "backups")
    try:
        match = store.start_match(store.start_session(1000.0), 1001.0, "heroselect")
        store.add_message(ts=1002.0, channel="match", speaker_raw="Noodle", text="hello all",
                          match_id=match)  # fmt: skip
        store.add_message(ts=1003.0, channel="team", speaker_raw="Biscuit", text="gg",
                          match_id=match)  # fmt: skip
        store.add_message(ts=1004.0, channel="team", speaker_raw="Biscuit", hero="Ana",
                          text="Group up!", match_id=match)  # fmt: skip
        store.add_message(ts=1005.0, channel="system", speaker_raw=None, match_id=match,
                          text="You have joined a group!")  # fmt: skip
        monkeypatch.setattr(runtime, "store", store)
        await user.open("/")
        user.find(marker="nav-settings").click()
        await user.should_see("2 yaps, 1 match, ")
        assert store.stats().messages == 4  # every line is still there, and exported
    finally:
        store.close()
