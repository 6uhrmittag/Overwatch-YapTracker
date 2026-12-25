"""PSST plate (#903)."""

import pytest

from silly_rig import DUO, ME
from yaptracker.silly import psst


@pytest.mark.parametrize(
    ("text", "called"),
    [
        ("NoodleBonk where are you", True),
        ("hey @noodlebonk!", True),
        ("NoodleBonkl come here", True),  # a small typo
        ("that was NoodleBonk's idea", True),
        ("supernoodlebonkified", False),
        ("i want noodles", False),
        ("", False),
    ],
)
def test_my_name_is_found_as_a_word(text, called):
    assert psst.names_me(text, [ME]) is called


def test_a_short_name_must_be_exact():
    assert psst.names_me("bo come here", ["Bo"]) and not psst.names_me("bob come here", ["Bo"])


def test_the_line_leaves_your_name_out():
    assert psst.without_me("NoodleBonk, where are you", [ME]) == "where are you"
    assert psst.without_me("where are you @NoodleBonk?", [ME]) == "where are you"
    assert psst.without_me("is NoodleBonk here", [ME]) == "is NoodleBonk here"
    assert psst.without_me("NoodleBonk!!", [ME]) == "NoodleBonk!!"


def seen(rig):
    lab = rig.lab("psst")
    found = psst.find(lab.typed, lab.identity.me, lab.now)
    return found and (found.kind, found.who, found.text)


def test_you_until_you_type(rig):
    rig.start()
    assert seen(rig) is None
    rig.say("tortillaTank", "NoodleBonk behind you", ago=30)
    rig.say("Bapricot", "anyone got snacks?", ago=20)
    assert seen(rig) == ("you", "tortillaTank", "behind you")
    rig.say(ME, "eek", ago=2)
    assert seen(rig) is None


def test_you_ends_after_a_minute(rig):
    rig.start()
    rig.say("tortillaTank", "NoodleBonk behind you", ago=61)
    assert seen(rig) is None


def test_not_from_crew_callouts_system_or_flagged_lines(rig):
    rig.start()
    rig.say(DUO, "NoodleBonk snacks?")
    rig.say("tortillaTank", "NoodleBonk, group up?", hero="Ana")
    rig.say("tortillaTank", "NoodleBonk joined the game?", channel="system")
    bad = rig.say("Bapricot", "NoodleBonk you what?")
    rig.store.set_flag(bad, "manual")
    assert seen(rig) is None


def test_an_open_question_goes_with_an_answer_or_with_time(rig):
    rig.start()
    rig.say("Bapricot", "too old?", ago=95)
    assert seen(rig) is None
    rig.say("Bapricot", "who is the bus?", ago=40)
    rig.say("Bapricot", "asking for a friend", ago=35)  # no answer: the same person
    assert seen(rig) == ("ask", "Bapricot", "who is the bus?")
    rig.say(DUO, "me", ago=30)
    assert seen(rig) is None


async def test_the_tile(rig):
    rig.start()
    async with rig.live("psst") as user:
        await user.should_see(psst.WAITING)
        rig.say("tortillaTank", "NoodleBonk look up", ago=1)
        await user.should_see("tortillaTank said your name", retries=40)
        await user.should_see("YOU!")


def test_the_same_after_a_victory_and_a_defeat(rig):
    found = []
    for outcome in ("victory", "defeat"):
        rig.start()
        rig.say("Bapricot", "one more?", ago=5)
        rig.end(outcome)
        found.append(seen(rig))
    assert found[0] == found[1] == ("ask", "Bapricot", "one more?")


def test_the_words_are_kind():
    assert psst.WAITING == "psst... all quiet here."
    assert "somebody writes your name" in psst.FEATURE.hint
