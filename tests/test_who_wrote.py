"""Who wrote (#752): the yap count opens everybody who wrote in the match, each once, first
writer first; a click opens the same menu as a name in the chat. Not you, crew or system lines."""

import asyncio
import time

import pytest
from nicegui.testing import User, user_simulation

from yaptracker import config, runtime
from yaptracker.matches import MatchTracker
from yaptracker.pause import Pause
from yaptracker.store.repo import Store
from yaptracker.ui import shell
from yaptracker.ui.who_wrote import EMPTY, writers

NOW = time.time()
# (name, role, hero, text): SaltShaker only uses the comms wheel, RageQuitRon is a system line
LINES = [("MoiraLisa", "me", None, "hi all"), ("TofuTank", None, None, "gl hf"),
         ("BackseatBob", "crew", None, "go go"), ("SaltShaker", None, "Mercy", "I need healing!"),
         ("PixelPanda", None, None, "nice shot"), ("TofuTank", None, None, "gg"),
         ("SaltShaker", None, "Mercy", "I need healing!")]  # fmt: skip


@pytest.fixture
async def user():
    async with user_simulation(root=shell.root) as user:
        yield user


@pytest.fixture
def store(tmp_path, monkeypatch):
    config.save_setup_state("done")
    config.save_identity(["MoiraLisa"], ["BackseatBob"])
    s = Store.open(tmp_path / "yaptracker.db", tmp_path / "backups")
    tracker = MatchTracker(s, Pause())
    tracker.capture_alive(NOW)
    tracker.new_match()
    ids = {name: s.add_player(name, NOW) for name in dict.fromkeys(n for n, *_ in LINES)}
    for n, (name, role, hero, text) in enumerate(LINES):
        s.add_message(ts=NOW + n, channel="match", text=text, match_id=tracker.match_id,
                      speaker_raw=name, player_id=ids[name], role=role, hero=hero)  # fmt: skip
    s.add_message(ts=NOW + 9, channel="system", text="[RageQuitRon] started playing Overwatch.",
                  match_id=tracker.match_id, speaker_raw="RageQuitRon")  # fmt: skip
    s.add_message(ts=NOW + 10, channel="match", text="hello?", match_id=tracker.match_id,
                  speaker_raw="Biscuit")  # not matched to a player: no menu, not here  # fmt: skip
    monkeypatch.setattr(runtime, "store", s)
    monkeypatch.setattr(runtime, "matches", tracker)
    s.ids = ids
    yield s
    s.close()


def test_everybody_else_once_in_first_wrote_order(store):
    found = writers(store.messages(runtime.matches.match_id))
    names = {pid: name for name, pid in store.ids.items()}
    got = [(names[pid], yaps) for pid, yaps in found.items()]
    assert got == [("TofuTank", 2), ("SaltShaker", 0), ("PixelPanda", 1)]  # wheel: not a yap


def entries(user: User) -> list[str]:
    """The names in the strip, in their order on the page."""
    strip = user.find(marker="who-wrote").elements.pop()
    return [e.text for e in strip.descendants() if "yt-wrote-name" in e.classes]


def stuck(user: User, pid: int) -> str:
    """The sticker shown on an entry: its verdict, or '' for none."""
    el = user.find(marker=f"who-wrote-{pid}").elements.pop()
    kinds = [c for e in el.descendants() for c in e.classes if c.startswith("yt-mark--")]
    return kinds[0].removeprefix("yt-mark--") if kinds else ""


async def until(check, seconds: float = 10.0) -> None:
    deadline = time.monotonic() + seconds
    while not check():
        assert time.monotonic() < deadline, "timed out"
        await asyncio.sleep(0.05)


async def test_live_opens_who_wrote_and_a_sticker_shows_on_the_entry(user: User, store):
    store.set_verdict(store.ids["PixelPanda"], "fun")
    await user.open("/")
    await user.should_see("nice shot")
    await user.should_see("7 yaps · 5 yappers")  # the header's count stays as it was (#182)
    strip = user.find(marker="who-wrote").elements.pop()
    assert "yt-hidden" in strip.classes  # closed by default: the layout stays as it is
    user.find(marker="who-wrote-toggle").click()
    assert "yt-hidden" not in strip.classes
    assert entries(user) == ["TofuTank", "SaltShaker", "PixelPanda"]
    assert stuck(user, store.ids["PixelPanda"]) == "fun"
    tofu = store.ids["TofuTank"]
    assert stuck(user, tofu) == ""
    user.find(marker=f"who-wrote-{tofu}").click()
    await user.should_see("Quick note, Enter saves")  # the same menu as a name in the chat
    user.find(marker="quick-friend").click()
    assert store.player(tofu).verdict == "friend"
    await until(lambda: stuck(user, tofu) == "friend")
    user.find(marker="undo").click()
    await until(lambda: stuck(user, tofu) == "")
    assert entries(user) == ["TofuTank", "SaltShaker", "PixelPanda"]  # nobody moved
    user.find(marker="who-wrote-toggle").click()
    assert "yt-hidden" in strip.classes


async def test_a_new_writer_joins_at_the_end_without_redrawing(user: User, store):
    await user.open("/")
    await user.should_see("nice shot")
    first = user.find(marker="who-wrote-entry").elements
    pid = store.add_player("RageQuitRon", NOW)  # only a system line so far: not a writer
    store.add_message(ts=NOW + 20, channel="team", text="late hi", speaker_raw="RageQuitRon",
                      match_id=runtime.matches.match_id, player_id=pid)  # fmt: skip
    await until(lambda: len(user.find(marker="who-wrote-entry").elements) == 4)
    assert entries(user)[-1] == "RageQuitRon"
    assert first <= user.find(marker="who-wrote-entry").elements  # the same elements: menus stay


async def test_only_you_and_crew_wrote_says_who_will_show(user: User, tmp_path, monkeypatch):
    config.save_setup_state("done")
    config.save_identity(["MoiraLisa"], ["BackseatBob"])
    s = Store.open(tmp_path / "yaptracker.db", tmp_path / "backups")
    tracker = MatchTracker(s, Pause())
    tracker.capture_alive(NOW)
    tracker.new_match()
    for name, role in (("MoiraLisa", "me"), ("BackseatBob", "crew")):
        s.add_message(ts=NOW, channel="match", text=f"hi from {name}", match_id=tracker.match_id,
                      speaker_raw=name, player_id=s.add_player(name, NOW), role=role)  # fmt: skip
    monkeypatch.setattr(runtime, "store", s)
    monkeypatch.setattr(runtime, "matches", tracker)
    await user.open("/")
    await user.should_see("hi from BackseatBob")
    user.find(marker="who-wrote-toggle").click()
    await user.should_see(EMPTY)
    await user.should_not_see(marker="who-wrote-entry")
    s.close()


async def test_a_transcript_has_it_too(user: User, store):
    match = runtime.matches.match_id
    await user.open("/")
    user.find(marker="nav-sessions").click()
    user.find(marker="day").click()
    user.find(marker=f"match-{match}").click()
    await user.should_see("nice shot")
    await user.should_see("7 yaps · 5 yappers")
    user.find(marker="who-wrote-toggle").click()
    assert entries(user) == ["TofuTank", "SaltShaker", "PixelPanda"]
    panda = store.ids["PixelPanda"]
    user.find(marker=f"who-wrote-{panda}").click()
    await user.should_see("Quick note, Enter saves")
    user.find(marker="quick-avoid").click()
    assert store.player(panda).verdict == "avoid"
    await until(lambda: stuck(user, panda) == "avoid")
