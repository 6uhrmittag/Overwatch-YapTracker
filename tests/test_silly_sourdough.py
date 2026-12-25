"""Sourdough (#915)."""

import time

from silly_rig import DUO, ME
from yaptracker import days
from yaptracker.silly import _files, sourdough
from yaptracker.silly._ai import OwnLine


def test_one_line_an_evening_and_never_less():
    state = sourdough.fed({}, "2026-12-01")
    assert state == {"evenings": 1, "last": "2026-12-01"}
    assert sourdough.fed(state, "2026-12-01") is state
    assert sourdough.fed(state, "2026-11-30") is state  # a clock set back
    assert sourdough.fed(state, "2027-03-01")["evenings"] == 2  # away for months: just one more


def test_a_loaf_after_ten_evenings_then_a_new_jar():
    assert [sourdough.jar(n) for n in (0, 1, 9, 10, 11, 20, 21)] == [
        (0, 0), (1, 0), (9, 0), (10, 1), (1, 1), (10, 2), (1, 2)
    ]  # fmt: skip


def test_bubbles_are_your_words_of_tonight():
    lines = [
        OwnLine("you", "yesterday stuff"),
        OwnLine("you", "why is the payload wet"),
        OwnLine("crew", "crewword"),
        OwnLine("you", "gg"),
        OwnLine("you", "PAYLOAD :)"),
    ]
    tonight = {line.text for line in lines[1:]}
    assert sourdough.bubbles(lines, tonight) == ["payload"]


def test_no_name_no_flagged_line_no_other_evening(rig):
    rig.start(ago=60)
    rig.say(ME, "snacks", ago=1)
    rig.say(ME, "tortillaTank wahoo", ago=1)
    rig.say("tortillaTank", "maracas", ago=1)
    rig.say(DUO, "bananas", ago=1)
    rig.store.set_flag(rig.say(ME, "spicyword", ago=1), "manual")
    rig.say(ME, "yesterday", ago=30 * 3600)
    lab = rig.lab("sourdough")
    tonight = sourdough.typed_tonight(lab, days.day_of(time.time() - 1))
    assert sourdough.bubbles(lab.own_lines(limit=30), tonight) == ["snacks"]


async def test_the_tile_rises_once_whatever_the_result(rig):
    async with rig.live("sourdough") as user:
        await user.should_see(sourdough.WAITING, retries=40)
        await user.should_see("evening 0 of 10")
        rig.start(ago=0)
        await user.should_see("evening 1 of 10", retries=40)
        rig.say(ME, "why is the payload wet", ago=0)
        for outcome in ("victory", "defeat"):
            await user.should_see("evening 1 of 10", retries=40)
            await user.should_see("payload", retries=40)
            rig.end(outcome, ago=0)
            await user.should_see(f"Last match · {outcome.capitalize()}", retries=40)
            rig.start(ago=0)
            await user.should_see("This match", retries=40)
    assert _files.load("sourdough")["evenings"] == 1


async def test_the_tenth_evening(rig):
    _files.save("sourdough", {"evenings": 9, "last": "2026-01-01"})
    rig.start()
    async with rig.live("sourdough") as user:
        await user.should_see("it's a loaf!", retries=40)
        await user.should_see("1 loaf")
