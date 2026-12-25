"""Mixtape (#941): your last chat on this map comes up at the same second of this match."""

import time

import pytest

from silly_rig import DUO, ME
from test_silly_lab import words
from yaptracker.silly import mixtape
from yaptracker.silly.mixtape import Line, Tape

DAY = 86400.0


def before(rig, *lines, map_name="Ilios", days=3.0, outcome="victory") -> int:
    """An earlier match with (speaker, seconds in, text)."""
    ago = days * DAY
    match = rig.start(map_name, ago=ago)
    for who, at, text in lines:
        rig.say(who, text, ago=ago - at)
    rig.end(outcome, ago=ago - 600)
    return match


def tape(rig) -> Tape | None:
    lab = rig.lab("mixtape")
    return mixtape.load(lab, lab.status.map_name, lab.status.started_at)


def test_only_your_and_your_crews_lines(rig):
    before(rig, (ME, 60, "why is there a well"), ("tortillaTank", 70, "the well is the best"),
           (DUO, 80, "i fell in"), (ME, 90, "tortillaTank fell in too"))  # fmt: skip
    rig.start("ILIOS")
    found = tape(rig)
    assert [(round(x.at), x.who, x.text) for x in found.lines] == [
        (60, "you", "why is there a well"), (80, "crew", "i fell in")]  # fmt: skip


def test_flagged_lines_and_callouts_stay_off(rig):
    match = rig.start(ago=3 * DAY)
    rig.store.set_flag(rig.say(ME, "hm", ago=3 * DAY - 50), "manual")
    rig.say(ME, "Group up!", hero="Ana", ago=3 * DAY - 60)
    rig.end(ago=3 * DAY - 600)
    assert match != rig.start()
    assert tape(rig) is None


def test_the_newest_match_with_lines_on_this_map(rig):
    before(rig, (ME, 60, "old one"), days=9)
    before(rig, (ME, 60, "newer one"), days=5)
    before(rig, ("tortillaTank", 60, "not yours"), days=2)
    before(rig, (ME, 60, "another map"), map_name="Busan", days=1)
    rig.start()
    assert [x.text for x in tape(rig).lines] == ["newer one"]


SIDE = Tape(0.0, (Line(60, "you", "one"), Line(125, "crew", "two")))


def test_the_same_second():
    assert mixtape.playing(SIDE, 0) == (0, 60)
    assert mixtape.playing(SIDE, 59.5) == (0, 10)
    assert mixtape.playing(SIDE, 60) == (1, 70)
    assert mixtape.playing(SIDE, 125) == (2, None)
    assert mixtape.words(SIDE, 5, 3 * DAY)[1:] == ("...", "next line in 1:00")
    top, big, below = mixtape.words(SIDE, 200, 3 * DAY)
    assert top.startswith("your crew at 2:05, ") and big == "“two”" and below == "end of the tape"
    assert mixtape.words(None, 5, 0) == ("", mixtape.EMPTY, "")


async def test_it_plays_along(rig):
    before(rig, (ME, 100, "why is there a well"), (DUO, 400, "i fell in"))
    rig.start(ago=150)
    async with rig.live("mixtape") as user:
        await user.should_see("“why is there a well”")
        await user.should_see("you at 1:40")
        assert "next line in 4:" in words(user)
        rig.start("Busan", ago=5)
        await user.should_see(mixtape.EMPTY, retries=40)


async def test_no_map_yet(rig):
    async with rig.live("mixtape") as user:
        await user.should_see(mixtape.WAITING)


@pytest.mark.parametrize("then", ["victory", "defeat"])
@pytest.mark.parametrize("now", ["victory", "defeat"])
async def test_same_after_a_win_and_a_loss(rig, then, now):
    before(rig, (ME, 100, "why is there a well"), outcome=then)
    rig.start()
    rig.say(ME, "the well again", ago=100)
    rig.say(DUO, "tortillaTank is in the well", ago=90)
    rig.say("tortillaTank", "hello", ago=80)
    assert tape(rig).lines[0].text == "why is there a well"
    rig.end(now)
    async with rig.live("mixtape") as user:
        (line,) = user.find(marker="mixtape-line").elements
        assert line.text == "1 line from Ilios"
        await user.should_see("“the well again”")  # never the one with a name


async def test_a_line_corrected_after_the_match(rig):
    rig.start()
    line = rig.say(ME, "the wel again", ago=100)
    rig.end()
    async with rig.live("mixtape") as user:
        await user.should_see("“the wel again”")
        rig.store.edit_message(line, "the well again", time.time())
        await user.should_see("“the well again”", retries=40)
        rig.store.add_player("tortillaTank", time.time())
        rig.store.edit_message(line, "tortillaTank again", time.time())
        await user.should_see("blank tape. next side!", retries=40)
