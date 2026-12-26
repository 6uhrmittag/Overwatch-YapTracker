"""First ever (#957)."""

import asyncio

import pytest

from silly_rig import DUO, ME
from yaptracker.silly import _lab, first


def test_only_whole_plain_words_count():
    assert first.words("the Umbrella, umbrella! a", set()) == ["umbrella"]
    for text in ("couldn't", "couldn’t", "soldier76", "soldier_x", "nooooo", "gg wp", "", "🐸",
                 "abcd" * 7, "[icon:umbrella]"):  # fmt: skip
        assert first.words(text, set()) == [], text
    assert first.words("größe tortillas pickles", {"tortila"}) == ["größe", "pickles"]


@pytest.mark.parametrize("state", [
    {}, {"finds": None}, {"finds": "x"}, {"finds": [1, {}, {"word": 3, "ts": 1}, {"word": "a"}]},
])  # fmt: skip
def test_an_odd_file_is_no_finds(state):
    assert first.finds(state) == []


async def word(user, expected: str) -> None:
    """The big word is this one, soon."""
    for _ in range(100):
        (label,) = user.find(marker="silly-first-word").elements
        if label.text == expected:
            return
        await asyncio.sleep(0.1)
    assert label.text == expected


def history(rig, monkeypatch, enough=5):
    monkeypatch.setattr(first, "ENOUGH", enough)
    rig.start("Ilios")
    for who, text in (("tortillaTank", "where is my umbrella"), (ME, "in the well"),
                      (DUO, "noodles"), ("gremlin.exe", "gg wp all"), (ME, "omw")):  # fmt: skip
        rig.say(who, text, ago=250)
    rig.end()


@pytest.mark.parametrize("outcome", ["victory", "defeat"])
async def test_a_new_word_shows_up_and_stays_the_same_after_the_end(rig, monkeypatch, outcome):
    history(rig, monkeypatch)
    rig.start("Busan")
    async with rig.live("first") as user:
        await user.should_see(first.WAITING)
        rig.say(ME, "UMBRELLA noodles well", ago=9)  # all known, from anybody
        rig.say("tortillaTank", "skrungle", ago=8)  # not yours
        rig.say(DUO, "bonkers", ago=8)
        rig.say(ME, "tortillaTank gremlin", ago=7)  # names
        rig.store.set_flag(rig.say(ME, "flagword", ago=7), "manual")
        rig.say(ME, "skrungle time", ago=5)  # "time" is new, "skrungle" was typed before
        await user.should_see("you typed it first, in 5 yaps", retries=40)
        await word(user, "time")
        rig.end(outcome)
        rig.say("tortillaTank", "gg", ago=1)
        await user.should_see("gg", retries=40)
        await word(user, "time")
        rig.start("Nepal")
        await user.should_see("last find: time (", retries=40)
    assert [f["word"] for f in first.finds(rig.lab("first").state)] == ["time"]


async def test_a_line_read_again_takes_its_find_back(rig, monkeypatch):
    history(rig, monkeypatch)
    rig.start("Busan")
    line = rig.say(ME, "umbrclla")
    async with rig.live("first") as user:
        await word(user, "umbrclla")
        rig.store._write("UPDATE chat_messages SET text = 'umbrella' WHERE id = ?", (line,))
        await user.should_see(first.WAITING, retries=40)
    assert first.finds(rig.lab("first").state) == []


async def test_somebody_you_greeted_is_no_word(rig, monkeypatch):
    history(rig, monkeypatch)
    rig.start("Busan")
    rig.say(ME, "hello zorblax")
    async with rig.live("first") as user:
        await word(user, "zorblax")  # not known yet
        rig.say("Zorblax", "hi", ago=1)
        await word(user, "hello")
    assert [f["word"] for f in first.finds(rig.lab("first").state)] == ["hello"]


async def test_a_small_history_says_how_much_is_missing(rig, monkeypatch):
    history(rig, monkeypatch, enough=6)
    rig.start("Busan")
    async with rig.live("first") as user:
        await user.should_see("1 more yap and i know enough words", retries=40)


async def test_nothing_is_read_while_nothing_is_typed(rig, monkeypatch):
    history(rig, monkeypatch)
    rig.start("Busan")
    rig.say("tortillaTank", "hi")
    rig.say(ME, "zebra")
    reads, real = [], _lab.Lab.read
    monkeypatch.setattr(_lab.Lab, "read", lambda *a: reads.append(1) or real(*a))
    async with rig.live("first") as user:
        await word(user, "zebra")
        before = len(reads)
        rig.say("tortillaTank", "hello again")
        await user.should_see("hello again", retries=40)
        assert len(reads) == before == 3
