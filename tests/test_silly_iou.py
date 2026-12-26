"""IOU goblin (#930): only your own whole-line promises, back with the people who were there."""

import pytest

from silly_rig import DUO, ME
from test_silly_lab import words
from yaptracker import config
from yaptracker.silly import iou


@pytest.mark.parametrize(
    "text",
    [
        "swap next round i promise",
        "Sorry, I'll swap next round!",
        "next time i play mercy",
        "next round I'll go D.Va",
        "next time i go rein lol",
        "i owe you one",
        "i owe u a pizza",
        "nächste Runde wechsel ich",
        "nächstes mal spiel ich Lúcio",
        "ich schulde dir was",
    ],
)
def test_promises(text):
    assert iou.is_promise(text)


@pytest.mark.parametrize(
    "text",
    [
        "next time i uninstall",
        "next time i go home",
        "next time i play mercy i throw",
        "i owe you a beating",
        "can you swap next round",
        "swap next round or i report you",
        "i wont swap next round",
        "you owe me one",
        "nächstes mal spiel ich nicht",
        "",
    ],
)
def test_no_promises(text):
    assert not iou.is_promise(text)


def test_only_your_own_and_never_a_flagged_line(rig):
    rig.start()
    rig.say(DUO, "i owe you one")
    rig.say("tortillaTank", "i owe you one")
    rig.store.set_flag(rig.say(ME, "i owe you one"), "manual")
    assert iou.held(rig.lab("iou").typed, [], set()) is None
    line = rig.say(ME, "i owe you one")
    assert iou.held(rig.lab("iou").typed, [], set())[0] == line
    assert iou.held(rig.lab("iou").typed, [], {line}) is None


async def test_not_a_promise_goes_for_good(rig):
    rig.start()
    line = rig.say(ME, "next time i play mercy")
    async with rig.live("iou") as user:
        await user.should_see("next time i play mercy", marker="iou-note")
        user.find(marker="iou-no").click()
        await user.should_see(iou.WAITING)
    assert rig.lab("iou").state == {"gone": [line]}
    async with rig.live("iou") as user:  # a new start reads what was saved
        await user.should_see(iou.WAITING)


@pytest.mark.parametrize("outcome", ["victory", "defeat"])
async def test_it_is_back_with_somebody_who_was_there(rig, outcome):
    rig.start(ago=900)
    rig.say("tortillaTank", "heal pls", ago=850)
    rig.say(ME, "next time i play mercy", ago=800)
    rig.end(outcome, ago=400)
    async with rig.live("iou") as user:
        await user.should_see(iou.WAITING)  # the match is over
        rig.start(ago=60)
        rig.say("Bapricot", "hello", ago=30)
        await user.should_see(iou.WAITING)
        rig.say("tortillaTank", "hi again", ago=1)
        await user.should_see("tortillaTank was there when you typed it", retries=60)
        assert "next time i play mercy" in words(user)
        user.find(marker="iou-done").click()
        await user.should_see(iou.WAITING)
    assert not config.silly_crashed()


def test_who_was_there_is_one_query_for_all_promises(rig, monkeypatch):
    for who in ("tortillaTank", "Bapricot"):
        rig.start()
        rig.say(ME, "swap next round")
        rig.say(who, "ok")
        rig.end()
    rig.start()
    lab, asked = rig.lab("iou"), []
    read = lab.read
    monkeypatch.setattr(lab, "read", lambda *args: asked.append(1) or read(*args))
    assert [list(p.there.values()) for p in iou.earlier(lab)] == [["Bapricot"], ["tortillaTank"]]
    assert len(asked) == 2
