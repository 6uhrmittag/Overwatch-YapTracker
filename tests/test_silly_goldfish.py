"""Goldfish (#904): whole words only, the newest sign wins, gone after 30 s."""

import pytest

from silly_rig import ME
from test_silly_lab import words
from yaptracker.silly import goldfish


@pytest.mark.parametrize(
    "text, sign",
    [
        ("can we SWAP pls", "SWAP?"),
        ("bitte wechseln!", "SWAP?"),
        ("group   up at the bus", "GROUP UP"),
        ("push", "PUSH"),
        ("warte mal", "WAIT"),
        ("heal?", "HEAL?"),
        ("GG!!", "GG"),
        ("viel Glück euch", "GLHF"),
        ("wait then push", "WAIT"),
        ("he swapped", None),  # half words are no words
        ("pushing daisies", None),
        ("eggs", None),
        ("anyone wanna group after this?", None),
        ("don't push", None),
        ("nicht pushen", None),
        ("", None),
    ],
)
def test_signs(text, sign):
    assert goldfish.sign_of(text) == sign


def test_newest_wins_for_30_seconds(rig):
    rig.start()
    rig.say("tortillaTank", "push", ago=20)
    rig.say("Bapricot", "wait", ago=12)
    rig.say("Bapricot", "Group up!", hero="Ana", ago=5)  # the wheel isn't the fish's job
    rig.say(ME, "swap", ago=4)  # you know what you typed
    lab = rig.lab("goldfish")
    assert goldfish.newest(lab.typed, lab.now)[1:] == ("WAIT", "Bapricot")
    assert goldfish.newest(lab.typed, lab.now + 25) is None


def test_a_flagged_line_is_no_sign(rig):
    rig.start()
    rig.store.set_flag(rig.say("tortillaTank", "push"), "manual")
    lab = rig.lab("goldfish")
    assert goldfish.newest(lab.typed, lab.now) is None


async def test_the_fish_waits_without_a_match(rig):
    async with rig.live("goldfish") as user:
        await user.should_see(goldfish.WAITING)


@pytest.mark.parametrize("outcome", ["victory", "defeat"])
async def test_same_after_a_win_and_a_loss(rig, outcome):
    rig.start()
    rig.say("tortillaTank", "gg all", ago=3)
    rig.end(outcome)
    async with rig.live("goldfish") as user:
        await user.should_see(marker="silly-goldfish")
        assert "GG" in words(user).split()
        await user.should_not_see(goldfish.WAITING)
