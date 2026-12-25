"""Old radio (#948): needle on their channel for a minute, pin on yours."""

import pytest

from silly_rig import DUO, ME
from yaptracker.silly import radio


def tuned(rig) -> tuple:
    lab = rig.lab("radio")
    return radio.tune(lab.typed, lab.now, lab.in_match)


def test_the_newest_line_of_others_and_yours(rig):
    rig.start()
    assert tuned(rig) == (None, None)
    rig.say(ME, "omw", channel="team", ago=200)  # the pin stays for the match
    rig.say("tortillaTank", "hello", channel="team", ago=30)
    rig.say("Bapricot", "why is there a well", channel="match", ago=20)
    assert tuned(rig) == ("match", "team")
    rig.say(DUO, "here", channel="group", ago=10)
    assert tuned(rig) == ("group", "team")


def test_off_after_a_minute(rig):
    rig.start()
    rig.say("tortillaTank", "hello", ago=radio.ON_AIR_S + 5)
    assert tuned(rig) == (None, None)


def test_after_the_match_the_last_one_stays(rig):
    rig.start()
    rig.say("tortillaTank", "hello", ago=200)
    assert tuned(rig) == (None, None)
    rig.end()
    assert tuned(rig) == ("match", None)
    assert radio.words("match", None, False) == "last heard: match."


def test_what_does_not_move_it(rig):
    rig.start()
    rig.say("tortillaTank", "hello", channel="match", ago=30)
    rig.say("Bapricot", "Hello!", channel="team", hero="Ana", ago=20)
    rig.say("Bapricot", "[Bapricot] left the game.", channel="system", ago=19)
    rig.say("Bapricot", "hm", channel="unknown", ago=18)
    rig.store.set_flag(rig.say("Bapricot", "hm", channel="team", ago=17), "manual")
    assert tuned(rig) == ("match", None)


def test_in_words_too():
    assert radio.words(None, "team", True) == radio.WAITING
    assert radio.words("team", None, True) == "they write in team."
    assert radio.words("team", "team", True) == "they write in team. you too."
    assert radio.words("match", "team", True) == "they write in match. your last one: team."


async def test_live(rig):
    rig.start()
    async with rig.live("radio") as user:
        await user.should_see(radio.WAITING)
        rig.say("tortillaTank", "hello", channel="match", ago=1)
        await user.should_see("they write in match.", retries=40)
        (box,) = user.find(marker="silly-radio-box").elements
        assert "yt-silly-radio--match" in box.classes and "yt-silly-radio--on" in box.classes


@pytest.mark.parametrize("outcome", ["victory", "defeat"])
async def test_same_after_a_win_and_a_loss(rig, outcome):
    rig.start()
    rig.say(ME, "gg", channel="team", ago=4)
    rig.say("tortillaTank", "gg", channel="match", ago=3)
    rig.end(outcome)
    async with rig.live("radio") as user:
        await user.should_see("last heard: match.")
        (box,) = user.find(marker="silly-radio-box").elements
        assert " ".join(box.classes) == radio.classes("match", "team", False)
        assert "yt-silly-radio--over" in box.classes and "yt-silly-radio--on" not in box.classes
