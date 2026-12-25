"""The egg (#914)."""

import time

from yaptracker import days
from yaptracker.silly import _files, egg
from yaptracker.silly.egg import Guy


def test_cracks_follow_the_match_clock():
    assert [egg.cracks(1000, 1000 + s) for s in (0, 59, 60, 605)] == [0, 0, 1, 10]
    assert egg.cracks(None, 1000) == 0
    shapes = [egg.egg_svg(n) for n in range(egg.MOST_CRACKS + 1)]
    assert len(set(shapes)) == len(shapes)


def test_a_guy_is_always_the_same_and_symmetric():
    guy = Guy(1, "Ilios", 7, 12)
    assert egg.pixels(guy) == egg.pixels(Guy(2, "ILIOS", 7, 12))
    assert egg.name(guy) == egg.name(Guy(2, "ILIOS", 7, 12))
    # written down once: a restart or an update never makes another guy of it
    assert (egg.name(guy), egg.pixels(guy)[2]) == NAME_AND_EYES
    looks = {tuple(egg.pixels(Guy(1, "Ilios", m, y))) for m in range(10) for y in range(10)}
    assert len(looks) > 90
    for row in egg.pixels(guy):
        assert len(row) == 7 and row == row[::-1]


NAME_AND_EYES = ("grunk", "##o#o##")


def evening(rig, outcome):
    match = rig.start("Ilios", ago=430)
    rig.say("tortillaTank", "wahoo")
    rig.say("tortillaTank", "Group up!", hero="Ana")
    rig.end(outcome, ago=5)
    return match, days.day_of(time.time() - 430)


def test_the_same_guy_after_a_victory_and_a_defeat(rig):
    guys = []
    for outcome in ("victory", "defeat"):
        match, day = evening(rig, outcome)
        guys.append(egg.nest(rig.lab("egg"), {}, day, None)[-1])
        assert guys[-1].match == match
    assert {(g.place, g.minutes, g.yaps) for g in guys} == {("Ilios", 7, 1)}
    assert egg.pixels(guys[0]) == egg.pixels(guys[1])


def test_the_nest_holds_tonight_only_and_nobody_changes(rig):
    match, day = evening(rig, "victory")
    kept = {"day": day, "guys": [[match, "Ilios", 7, 1]]}
    rig.say("Bapricot", "read later")
    assert egg.nest(rig.lab("egg"), kept, day, None) == [Guy(match, "Ilios", 7, 1)]
    old = {"day": "2020-01-01", "guys": [[match + 50, "Busan", 3, 3]]}
    assert [g.match for g in egg.nest(rig.lab("egg"), old, day, None)] == [match]
    assert egg.nest(rig.lab("egg"), kept, "2020-01-02", None) == []


async def test_the_tile(rig):
    rig.start("Ilios", ago=200)
    async with rig.live("egg") as user:
        await user.should_see("3 cracks", retries=40)
        rig.say("tortillaTank", "wahoo")
        rig.end("defeat", ago=30)  # known late: 2:50, but 3 cracks were there
        await user.should_see("hatched after 3 min and 1 yap", retries=40)
        (guy,) = _files.load("egg")["guys"]
        assert guy == [rig.tracker.match_id, "Ilios", 3, 1]
        await user.should_see(egg.name(Guy(*guy)))
        rig.start("Busan", ago=0)
        await user.should_see("0 cracks", retries=40)


async def test_before_the_first_match(rig):
    async with rig.live("egg") as user:
        await user.should_see(egg.WAITING)
