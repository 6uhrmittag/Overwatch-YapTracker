"""Switchboard (#940): two rules make a call, people keep their jack, and old cables go."""

import re

import pytest

from silly_rig import DUO, ME
from yaptracker import config
from yaptracker.silly import switchboard as sb

A, B, C = "tortillaTank", "Bapricot", "gremlin.exe"


def pairs(rig) -> list[set]:
    lab = rig.lab("switchboard")
    found, names = sb.calls(lab.typed, lab.identity.me)
    return [{names[who] for who in c.pair} for c in found]


def test_right_after_in_the_same_channel(rig):
    rig.start()
    rig.say(A, "why is there a well", ago=200)
    rig.say(C, "omw", channel="team", ago=195)  # another channel
    rig.say(B, "for the frogs", ago=190)
    rig.say(B, "obviously", ago=185)  # nobody talks with themselves
    rig.say(A, "too late", ago=100)
    assert pairs(rig) == [{A, B}]


def test_a_name_in_the_line_counts_at_any_time(rig):
    rig.start()
    rig.say(A, "hello", ago=250)
    rig.say(C, "hi", ago=150)
    rig.say(B, "TORTILLATANK where are you", ago=60)
    rig.say(C, f"{ME}, look up", ago=5)  # you haven't typed yet
    rig.say(B, "tortillaTanks are great", channel="team", ago=4)  # part of a longer word
    assert pairs(rig) == [{A, B}, {C, "you"}]


def test_callouts_system_and_flagged_lines_make_no_call(rig):
    rig.start()
    rig.say(A, "hello", ago=30)
    rig.say(B, "Hello!", hero="Ana", ago=28)
    rig.say(C, f"[{C}] left the game.", channel="system", ago=27)
    rig.store.set_flag(rig.say(C, "hm", ago=26), "manual")
    assert pairs(rig) == []
    rig.say(DUO, "hi", ago=20)
    assert pairs(rig) == [{A, DUO}]


def test_a_name_that_could_not_be_read_is_nobody(rig):
    rig.start()
    rig.say(A, "why is there a well", ago=40)
    rig.say("?", "for the frogs", ago=35)
    rig.say(B, "obviously?", ago=30)
    assert pairs(rig) == []


def test_your_name_is_saved_with_its_number(rig):
    config.save_identity([f"{ME}#2718"], [DUO])
    rig.start()
    rig.say(A, f"{ME}, look up", ago=20)
    assert pairs(rig) == [{A, "you"}]


def call(n: int, *who, ts=0.0) -> sb.Call:
    return sb.Call(frozenset(who), n, ts, "match")


def test_three_cables_for_three_minutes():
    found = [call(1, 1, 2, ts=10), call(2, 3, 4, ts=20), call(3, 1, 2, ts=30), call(4, 5, 6, ts=40),
             call(5, 1, 3, ts=50)]  # fmt: skip
    assert [c.id for c in sb.running(found, 60)] == [3, 4, 5]
    assert [c.id for c in sb.running(found, 40 + sb.STAYS_S)] == [5]
    assert [c.id for c in sb.busiest(found)] == [3, 4, 5]
    assert [c.id for c in sb.busiest([*found, call(6, 3, 4), call(7, 7, 8)])] == [3, 6, 7]


def test_people_keep_their_jack():
    first = sb.seat([None] * 6, [call(1, 1, 2), call(2, 3, 4)])
    assert first == [1, 2, 3, 4, None, None]
    then = sb.seat(first, [call(2, 3, 4), call(3, 5, 6), call(4, 7, 8)])
    assert then == [5, 6, 3, 4, 7, 8]
    svg = sb.drawing([call(2, 3, 4)], then, {2})
    assert svg.count("yt-silly-switchboard-cable--new") == 1 and svg.count("#ffd98a") == 2


def test_your_cable_is_the_thick_one():
    seats = [sb.YOU, 2, 3, None, None, None]
    yours = sb.drawing([call(1, sb.YOU, 2)], seats, set())
    theirs = sb.drawing([call(1, 2, 3)], seats, set())
    assert 'stroke-width="10"/>' in yours and 'stroke-width="10"/>' not in theirs


async def test_the_board_live(rig):
    rig.start()
    async with rig.live("switchboard") as user:
        await user.should_see(sb.WAITING)
        rig.say(A, "why is there a well", ago=12)
        rig.say(ME, "it was here first", ago=2)
        await user.should_see(sb.NOW, retries=40)
        await user.should_see("you")


def shape(user) -> str:
    (tile,) = user.find(marker="silly-switchboard").elements
    return re.sub(r"\s+", " ", " ".join(str(e.props.get("innerHTML", "")) for e in
                                        tile.descendants()))  # fmt: skip


async def test_same_after_a_win_and_a_loss(rig):
    seen = []
    for outcome in ("victory", "defeat"):
        rig.start()
        rig.say(A, "why is there a well", ago=100)
        rig.say(B, "for the frogs", ago=90)
        rig.end(outcome)
        async with rig.live("switchboard") as user:
            await user.should_see(sb.AFTER)
            seen.append(shape(user))
    assert seen[0] == seen[1] and "svg" in seen[0]


@pytest.mark.parametrize("name", ["a.b", "x(", "[]*"])
def test_odd_names(rig, name):
    rig.start()
    rig.say(name, "hello", ago=30)
    rig.say(A, f"{name} hi", ago=20)
    assert pairs(rig) == [{A, name}]
