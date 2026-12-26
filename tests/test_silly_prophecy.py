"""Prophecy (#913): one scroll per queue, from one of your own or your crew's lines."""

import asyncio
import json

import pytest

from silly_rig import DUO, ME
from yaptracker import ai_translate, config, runtime
from yaptracker.later import Backlog
from yaptracker.silly import _lab, prophecy
from yaptracker.silly._ai import OwnLine


@pytest.fixture
def sent(monkeypatch):
    bodies = []

    def send(req, timeout):
        bodies.append(req.data.decode())
        return {"choices": [{"message": {"content": "and lo,\nthey were upon the way"}}]}

    monkeypatch.setattr(ai_translate, "_open", send)
    config.save_openrouter_key("k")
    return bodies


def test_a_new_line_every_queue_while_there_are_any():
    one, two = OwnLine("you", "omw"), OwnLine("crew", "zero snacks")
    assert prophecy.pick(1, [one, two], ["omw"]) == two
    assert prophecy.pick(1, [one], ["omw"]) == one
    assert prophecy.pick(1, [OwnLine("you", "x" * 200)], []) is None
    assert prophecy.pick(1, [], []) is None


def test_the_house_verse():
    assert prophecy.house(3, "omw {now}").endswith(": omw {now}")
    assert prophecy.house(3, "omw") == prophecy.house(3, "omw")


def test_an_earlier_match_of_tonight_helps_out(rig):
    rig.start(ago=60)
    rig.say(ME, "i am the bus")
    rig.start(ago=30)
    assert prophecy.tonights_lines(rig.lab("prophecy")) == [OwnLine("you", "i am the bus")]


async def test_rolled_up_in_a_match(rig):
    rig.start()
    rig.say(ME, "omw")
    async with rig.live("prophecy") as user:
        await user.should_see(prophecy.WAITING)


async def test_only_your_own_lines_without_a_name(rig):
    rig.start()
    rig.say("tortillaTank", "a strangers words")
    rig.say(ME, "tortillaTank is the door")
    rig.end()
    async with rig.live("prophecy") as user:
        await user.should_see(prophecy.BLANK)


@pytest.mark.parametrize("outcome", ["victory", "defeat"])
async def test_house_verse_without_a_key_whatever_the_result(rig, outcome):
    match = rig.start()
    rig.say(DUO, "omw")
    rig.end(outcome)
    async with rig.live("prophecy") as user:
        await user.should_see(prophecy.house(match, "omw"))
        await user.should_see("once typed as: omw")
        user.find(marker="prophecy-copy").click()


async def test_one_request_with_that_one_line(rig, sent):
    rig.start()
    rig.say(ME, "omw")
    rig.say("tortillaTank", "a strangers words")
    rig.end("defeat")
    async with rig.live("prophecy") as user:
        await user.should_see("and lo, they were upon the way", retries=60)
        _lab.switch("prophecy", False)
        await asyncio.sleep(1.2)
        _lab.switch("prophecy", True)  # built again: the same scroll, nothing is asked again
        await user.should_see("and lo, they were upon the way", retries=60)
    assert len(sent) == 1
    assert json.loads(sent[0])["messages"][1]["content"] == "{}\n\nLines:\nyou: omw"


async def test_a_failed_request_leaves_the_house_verse(rig):
    config.save_openrouter_key("k")  # the tests are offline (conftest)
    match = rig.start()
    rig.say(ME, "omw")
    rig.end()
    async with rig.live("prophecy") as user:
        await user.should_see(prophecy.house(match, "omw"), retries=60)


class Reader:
    """Chat of `match` still waits to be read, until `done`."""

    failing, tidied, tidy_frames, done = 0, None, (), False

    def __init__(self, match):
        self.match = match

    def backlog(self):
        left = {} if self.done else {self.match: (3, 0)}
        return Backlog(left, 1.0, False, self.match)


async def test_it_waits_for_chat_that_is_read_after_the_match(rig, monkeypatch):
    match = rig.start(ago=305)
    rig.end()
    reader = Reader(match)
    monkeypatch.setattr(runtime, "reader", reader)
    async with rig.live("prophecy") as user:
        await user.should_see(prophecy.READING)
        rig.say(ME, "omw", ago=20)
        reader.done = True
        await user.should_see(prophecy.house(match, "omw"), retries=60)


def test_an_answer_that_isnt_fit_leaves_the_house_verse():
    assert prophecy.tidy("and lo,\nthey came") == "and lo, they came"
    assert prophecy.tidy("und siehe, sie kamen her") != ""
    assert prophecy.tidy("and lo, his feet") == "" == prophecy.tidy("and lo " * 40)
