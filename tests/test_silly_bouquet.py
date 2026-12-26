"""Goodbye bouquet (#911)."""

import json

import pytest
from nicegui import ui

from silly_rig import DUO, ME
from yaptracker import ai_translate, config
from yaptracker.silly import bouquet
from yaptracker.silly._ai import OwnLine


def test_names_go_in_here():
    assert bouquet.bye([]) == ""
    assert bouquet.bye(["tortillaTank"]) == "bye tortillaTank <3"
    assert bouquet.bye(["a", "b", "c"]) == "bye a, b and c <3"


def test_only_a_line_that_fits_a_chat_is_used():
    assert bouquet.usable(" gg all ") == "gg all"
    assert bouquet.usable("gg\nall") == bouquet.usable("g" * 91) == bouquet.usable(None) == ""


def test_only_your_own_goodbyes_teach_the_ai():
    lines = [OwnLine("you", "omw"), OwnLine("you", "GG see you"), OwnLine("crew", "gg")]
    assert bouquet.old_ggs(lines) == [OwnLine("you", "GG see you")]


def evening(rig):
    rig.start("King's Row")
    rig.say("tortillaTank", "wahoo", verdict="friend")
    rig.say("Bapricot", "Group up!", hero="Ana", verdict="fun")  # typed nothing
    rig.say("gremlin.exe", "hi")
    rig.say("xX_Sn4ck_Xx", "bad words", verdict="avoid")
    rig.say(DUO, "hello")
    rig.say(ME, "gg tortillaTank")
    rig.say(ME, "gg see you at the bus stop")


def test_only_bestie_and_fun_who_wrote(rig):
    evening(rig)
    lab = rig.lab("bouquet")
    everyone = [m.player_id for m in lab.typed]
    assert bouquet.friends(lab, everyone) == ["tortillaTank"]
    assert bouquet.friends(lab, []) == []


@pytest.mark.parametrize("outcome", ["victory", "defeat"])
async def test_the_house_line_is_the_same_after_a_victory_and_a_defeat(rig, monkeypatch, outcome):
    copied = []
    monkeypatch.setattr(ui.clipboard, "write", copied.append)
    evening(rig)
    async with rig.live("bouquet") as user:
        await user.should_see(bouquet.WAITING)
        rig.end(outcome)
        words = bouquet.house(rig.tracker.match_id)
        await user.should_see(words, retries=40)
        await user.should_see("bye tortillaTank <3")
        user.find(marker="silly-bouquet-copy").click()
        await user.should_see("Copied", retries=40)
        assert copied == [f"{words}. bye tortillaTank <3"]
        rig.start()
        await user.should_see(bouquet.WAITING, retries=40)


async def test_the_ai_never_gets_a_name_or_the_result(rig, monkeypatch):
    sent = []

    def send(req, timeout):
        sent.append(req.data.decode())
        return {"choices": [{"message": {"content": "gg wet payload"}}], "usage": {"cost": 0.001}}

    monkeypatch.setattr(ai_translate, "_open", send)
    config.save_openrouter_key("k")
    evening(rig)
    rig.end("defeat")
    async with rig.live("bouquet") as user:
        await user.should_see("gg wet payload", retries=60)
        await user.should_see("bye tortillaTank <3")
    assert len(sent) == 1
    asked = json.loads(sent[0])["messages"][1]["content"]
    assert "King's Row" in asked and "you: gg see you at the bus stop" in asked
    for never in ("tortillaTank", "Bapricot", "gremlin", ME, DUO, "defeat", "wahoo"):
        assert never.lower() not in sent[0].lower()
