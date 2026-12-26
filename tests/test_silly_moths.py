"""Lamp moths (#906): a moth per yap for 60 s in its channel's colour, a dark lamp without."""

import pytest

from silly_rig import ME
from yaptracker import runtime
from yaptracker.later import Backlog
from yaptracker.pause import Pause
from yaptracker.silly import moths


def test_who_brings_a_moth(rig):
    rig.start()
    team = rig.say("tortillaTank", "hello", channel="team", ago=20)
    new = rig.say("Bapricot", "hi", ago=1)
    rig.say("Bapricot", "too long ago", ago=70)
    rig.say("Bapricot", "Hello!", hero="Ana", ago=5)
    rig.say(ME, "my own", ago=5)
    rig.store.set_flag(rig.say("tortillaTank", "hm", ago=5), "manual")
    lab = rig.lab("moths")
    assert moths.moths(lab.typed, lab.now) == {team: ("team", False), new: ("match", True)}
    assert moths.moths(lab.typed, lab.now + 61) == {}


def test_a_busy_chat_fills_every_seat_once(rig):
    rig.start()
    for n in range(20):
        rig.say("tortillaTank", f"yap {n}", ago=30 - n)
    lab = rig.lab("moths")
    assert len(moths.moths(lab.typed, lab.now)) == moths.MOST == len(moths.SEATS)
    assert moths.seat({0, 1, 3}) == 2


def test_the_colours_are_your_chat_colours():
    for channel in ("team", "match", "group", "chat"):
        assert f".yt-silly-moths-in-{channel} {{ color: var(--yt-{channel}); }}" in moths.CSS


async def test_dark_without_a_match(rig):
    async with rig.live("moths") as user:
        await user.should_see(moths.WAITING)


@pytest.mark.parametrize("outcome", ["victory", "defeat"])
async def test_a_new_yap_lands_and_a_result_changes_nothing(rig, outcome):
    rig.start()
    rig.say("tortillaTank", "hello", ago=5)
    rig.end(outcome)
    async with rig.live("moths") as user:
        await user.should_not_see(moths.WAITING)
        assert len(user.find(marker="moth").elements) == 1
        rig.say("Bapricot", "gg", ago=0)
        for _ in range(60):
            if len(user.find(marker="moth").elements) == 2:
                break
            await _pause()
        assert len(user.find(marker="moth").elements) == 2


async def _pause() -> None:
    import asyncio

    await asyncio.sleep(0.1)


def test_a_dark_lamp_promises_nothing_while_chat_isnt_read_live(rig, monkeypatch):
    class Reading:
        def chosen(self):
            return "after"

    assert moths.dark_words(1) == moths.WAITING
    monkeypatch.setattr(runtime, "reading", Reading())
    assert moths.dark_words(1) == moths.LATER
    monkeypatch.setattr(runtime, "pause", Pause())
    runtime.pause.toggle()
    assert moths.dark_words(1) == moths.PAUSED


def test_a_dark_lamp_says_so_while_the_last_match_is_still_read(monkeypatch):
    waiting = Backlog({7: (3, 0)}, 1.0, False, 7)
    monkeypatch.setattr(moths.backlog, "now", lambda: waiting)
    assert moths.dark_words(7) == moths.LATER and moths.dark_words(8) == moths.WAITING
