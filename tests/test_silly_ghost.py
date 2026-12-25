"""Your ghost (#939)."""

import json
from random import Random

import pytest

from silly_rig import DUO, ME
from yaptracker import ai_translate, config
from yaptracker.silly import ghost

LINES = [
    "why is the payload wet",
    "the bus is late again",
    "i fear the bus",
    "my snacks fear the payload",
]


def test_it_says_only_new_things_in_your_words():
    said = {ghost.babble(LINES, Random(n)) for n in range(40)}
    assert len(said) > 5 and "" not in said
    known = set(" ".join(LINES).split())
    for sentence in said:
        assert set(sentence.split()) <= known and ghost.is_new(sentence, LINES)
        assert ghost.SHORTEST <= len(sentence.split()) <= ghost.LONGEST
    assert ghost.babble(LINES, Random(1)) == ghost.babble(LINES, Random(1))


@pytest.mark.parametrize("lines", [
    [], [""], ["gg"], ["gg", "gg", "omw"], ["oops oops oops oops"], ["i am the door"] * 50,
    ["x" * 5000], ["x" * 5000 + " a b", "a c " + "y" * 5000], ["   ", "\t"],
])  # fmt: skip
def test_odd_lines_give_nothing_or_something_short(lines):
    said = ghost.babble(lines, Random(3))
    assert len(said) <= ghost.CHARS and (not said or ghost.is_new(said, lines))


def test_an_answer_must_be_one_short_line_you_never_typed():
    assert ghost.usable(" the bus is wet ", LINES) == "the bus is wet"
    for bad in (None, "", "a\nb", "x" * 81, "I fear  the bus", "the bus"):
        assert ghost.usable(bad, LINES) == "", bad


def evening(rig):
    rig.start("King's Row")
    for text in LINES:
        rig.say(ME, text)
    rig.say(ME, "tortillaTank is the bus")  # a name in it
    rig.say(DUO, "crewword is the bus")
    rig.say("tortillaTank", "strangerword is the bus")
    rig.store.set_flag(rig.say(ME, "flagword is the bus"), "manual")


@pytest.mark.parametrize("outcome", ["victory", "defeat"])
async def test_the_same_words_after_a_victory_and_a_defeat(rig, outcome):
    evening(rig)
    expected = ghost.babble(LINES, Random(f"ghost {rig.tracker.match_id}"))
    async with rig.live("ghost") as user:
        await user.should_see(expected, retries=40)
        await user.should_see("made of 4 of your yaps")  # yours only: no name, crew, stranger or flag
        rig.end(outcome)
        await user.should_see(expected)


async def test_a_young_ghost_says_so(rig):
    async with rig.live("ghost") as user:
        await user.should_see(ghost.ASLEEP)
        rig.start()
        await user.should_see(ghost.YOUNG, retries=40)


async def test_it_reads_once_per_match(rig, monkeypatch):
    from yaptracker.silly import _lab

    reads, real = [], _lab.Lab.own_lines
    monkeypatch.setattr(_lab.Lab, "own_lines", lambda *a, **k: reads.append(1) or real(*a, **k))
    evening(rig)
    async with rig.live("ghost") as user:
        await user.should_see("made of 4 of your yaps", retries=40)
        rig.say(ME, "one more yap")
        await user.should_see("one more yap", retries=40)
        assert len(reads) == 1


@pytest.mark.parametrize("answer", ["the bus ate my payload", "i fear the bus"])
async def test_the_ai_gets_only_your_lines_and_its_echo_is_not_shown(rig, monkeypatch, answer):
    sent = []

    def send(req, timeout):
        sent.append(req.data.decode())
        return {"choices": [{"message": {"content": answer}}], "usage": {"cost": 0.001}}

    monkeypatch.setattr(ai_translate, "_open", send)
    config.save_openrouter_key("k")
    evening(rig)
    rig.end("defeat")
    house = ghost.babble(LINES, Random(f"ghost {rig.tracker.match_id}"))
    async with rig.live("ghost") as user:
        await user.should_see(house if answer in LINES else answer, retries=60)
    assert len(sent) == 1
    asked = json.loads(sent[0])["messages"][1]["content"]
    assert "King's Row" in asked and all(f"you: {line}" in asked for line in LINES)
    for never in ("tortilla", "crewword", "strangerword", "flagword", ME, DUO, "defeat"):
        assert never.lower() not in sent[0].lower()


async def test_live_drawn_again_says_the_same_and_asks_nobody(rig, monkeypatch):
    sent = []
    monkeypatch.setattr(ai_translate, "_open", lambda *a: sent.append(1) or {})
    evening(rig)
    config.save_openrouter_key("k")
    lab = rig.lab("ghost")
    lab.save({"match": lab.match_id, "said": "the wet bus fears me", "yaps": 7})
    rig.say(ME, "the wet bus fears me")  # typed after it was said
    async with rig.live("ghost") as user:
        await user.should_see("made of 7 of your yaps", retries=40)
        await user.should_see("the wet bus fears me")
    assert sent == []


async def test_what_it_said_is_kept_for_the_match(rig):
    evening(rig)
    async with rig.live("ghost") as user:
        await user.should_see("made of 4 of your yaps", retries=40)
    kept = rig.lab("ghost").state
    assert kept["match"] == rig.tracker.match_id and ghost.is_new(kept["said"], LINES)
