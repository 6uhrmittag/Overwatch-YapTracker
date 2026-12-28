"""A yapper's profile (#25): verdict in one click, notes that save themselves, their yaps."""

import time

import pytest
from nicegui.testing import User, user_simulation

from yaptracker import config, runtime
from yaptracker.store.repo import Store
from yaptracker.ui import shell
from yaptracker.ui.profile import yap_level

NOW = time.time()


@pytest.fixture
async def user():
    async with user_simulation(root=shell.root) as user:
        yield user


@pytest.fixture(autouse=True)
def _set_up():
    config.save_setup_state("done")


@pytest.fixture
def store(tmp_path, monkeypatch):
    s = Store.open(tmp_path / "yaptracker.db", tmp_path / "backups")
    session = s.start_session(NOW - 7200)
    pid = s.add_player("NoodleBonk", NOW - 7200)
    s.add_alias(pid, "NoodleBonkl")
    for n, texts in enumerate([["WAHOOOO", "it is literally the first fight"], ["gg wp"]]):
        match = s.start_match(session, NOW - 7200 + n * 1800, "heroselect")
        for i, text in enumerate(texts):
            s.add_message(ts=NOW - 7200 + n * 1800 + i, channel="match", text=text,
                          match_id=match, speaker_raw="NoodleBonk", player_id=pid)  # fmt: skip
    monkeypatch.setattr(runtime, "store", s)
    yield s
    s.close()


async def open_profile(user: User) -> None:
    await user.open("/")
    user.find(marker="nav-yappers").click()
    user.find(marker="yapper").click()
    await user.should_see("Your verdict")


async def test_a_click_opens_who_they_are(user: User, store):
    await open_profile(user)
    await user.should_see("Also read as NoodleBonkl")
    await user.should_see("matches together")
    await user.should_see("Casual yapper")  # 3 yaps in 2 matches
    await user.should_see("it is literally the first fight")
    await user.should_see("Match 2")  # grouped by match
    user.find(marker="back-to-yappers").click()
    await user.should_see("1 met")


async def test_verdict_in_one_click_and_again_to_take_it_back(user: User, store):
    await open_profile(user)
    user.find(marker="verdict-friend").click()
    assert store.player(1).verdict == "friend"
    user.find(marker="verdict-avoid").click()
    assert store.player(1).verdict == "avoid"
    user.find(marker="verdict-avoid").click()
    assert store.player(1).verdict is None


async def test_notes_save_themselves(user: User, store):
    await open_profile(user)
    user.find(marker="notes").type("Hype Lucio. Greet with a wahoo.")
    await user.should_see("Saved")
    assert store.player(1).notes == "Hype Lucio. Greet with a wahoo."


def test_the_yap_o_meter():
    assert yap_level(0, 3)[0] == "Silent type"
    assert yap_level(4, 2)[0] == "Casual yapper"
    assert yap_level(15, 3)[0] == "Certified yapper"
    assert yap_level(90, 5) == ("Yap lord", 1.0)


async def test_a_match_heading_opens_that_match_at_their_first_line(user: User, store):
    """#388: Marv, 2026-10-26: "very weird that I can't jump to a full match from this view"."""
    await open_profile(user)
    first_match = store._read("SELECT MIN(id) FROM matches")[0][0]
    first_line = store._read("SELECT MIN(id) FROM chat_messages WHERE match_id = ?",
                             (first_match,))[0][0]  # fmt: skip
    user.find(marker=f"match-link-{first_match}").click()
    await user.should_see("All matches")  # the transcript, in Sessions
    await user.should_see("WAHOOOO")
    (line,) = user.find(marker=f"line-{first_line}").elements
    assert "yt-line--found" in line.classes


async def test_matches_together_newest_first_one_click_each(user: User, store):
    """#388 (Void): every match they wrote in, with map, queue, result, how much they wrote."""
    first, second = (row[0] for row in store._read("SELECT id FROM matches ORDER BY id"))
    store.set_match_place(first, "DORADO", "UNRANKED")
    store.end_match(first, NOW - 6000, outcome="victory")
    await open_profile(user)
    rows = user.find(marker="together").elements.pop()
    assert [c._markers for c in rows.default_slot.children] == [
        [f"together-{second}"], [f"together-{first}"]]  # fmt: skip
    await user.should_see("Dorado · Unranked · won · 2 yaps")
    await user.should_see("1 yap")
    user.find(marker=f"together-{first}").click()
    await user.should_see("All matches")
    first_line = store._read("SELECT MIN(id) FROM chat_messages WHERE match_id = ?", (first,))
    (line,) = user.find(marker=f"line-{first_line[0][0]}").elements
    assert "yt-line--found" in line.classes


async def test_no_matches_together_says_so(user: User, store):
    biscuit = store.add_player("Biscuit", NOW)  # added by hand: never wrote a line
    await user.open("/")
    user.find(marker="nav-yappers").click()
    await user.should_see("Biscuit")
    user.find(marker=f"yapper-{biscuit}").click()
    await user.should_see("No matches together yet.")


async def test_a_voice_for_this_yapper_only_with_read_chat_aloud_on(user: User, store):
    """#985: picked here, it wins over the voice that picks itself."""
    await open_profile(user)
    await user.should_not_see("Picks itself")  # Read chat aloud is off: no row
    user.find(marker="back-to-yappers").click()
    config.save_read_aloud(True)
    await open_profile(user)
    await user.should_see("Picks itself")
    assert store.voice_of(1) is None
    user.find(marker="player-voice-4").click()
    assert store.voice_of(1) == 3  # Voice 4 is the model's index 3
    user.find(marker="player-voice-auto").click()
    assert store.voice_of(1) is None
    await user.should_see("Ghost")  # a character (#1045), by its name
    user.find(marker="player-voice-15").click()
    assert store.voice_of(1) == 14
