"""Barcode snail (#909): one step every 10 s, a stripe per yap, and she waits at the end."""

import pytest

from test_silly_lab import words
from yaptracker.matches import Status
from yaptracker.silly import snail


def test_the_clock():
    match = Status(1, 2, started_at=1000.0)
    assert snail.clock(match, 1009.0) == ("match", 1000.0, 0)
    assert snail.clock(match, 1371.0) == ("match", 1000.0, 370)
    assert snail.clock(match, 990.0) == ("match", 1000.0, 0)
    over = Status(1, 2, started_at=1000.0, ended=True, ended_at=1500.0)
    assert snail.clock(over, 1545.0) == ("queue", 1500.0, 40)
    assert snail.clock(over, 1500.0 + snail.NAP_S + 1) is None
    assert snail.clock(None, 5.0) is None
    assert snail.clock(Status(1, None, None), 5.0) is None
    assert snail.clock(over._replace(ended_at=None), 1545.0) is None


def test_she_waits_at_the_end():
    end = snail.WIDTH - snail.SNAIL
    assert [snail.place(s) for s in (-5, 0, 450, 900, 5000)] == [0, 0, end // 2, end, end]


def test_a_stripe_per_yap_in_its_channels_colour(rig):
    rig.start(ago=460)
    rig.say("tortillaTank", "hello", channel="team", ago=450)
    rig.say("Bapricot", "hi", ago=10)
    rig.say("Bapricot", "Hello!", hero="Ana", ago=9)
    rig.store.set_flag(rig.say("tortillaTank", "hm", ago=100), "manual")
    lab = rig.lab("snail")
    marks = snail.stripes(lab.typed, lab.now - 460, lab.now)
    assert marks == ((3, "team"), (145, "match"))
    svg = snail.drawing(148, marks)
    assert svg.count("var(--yt-team)") == 1 and svg.count("var(--yt-match)") == 1


async def test_she_naps_without_a_match(rig):
    async with rig.live("snail") as user:
        await user.should_see(snail.WAITING)


async def test_a_long_match(rig):
    rig.start(ago=1384)
    rig.say("tortillaTank", "still here", ago=20)
    async with rig.live("snail") as user:
        await user.should_see("in this match")
        assert "23:" in words(user)


@pytest.mark.parametrize("outcome", ["victory", "defeat"])
async def test_same_after_a_win_and_a_loss(rig, outcome):
    rig.start()
    rig.end(outcome, ago=43)
    async with rig.live("snail") as user:
        await user.should_see("since the last match")
        assert "0:40" in words(user) or "0:50" in words(user)
