"""Haunted shell (#910)."""

import time

from nicegui import ui

from silly_rig import DUO, ME
from yaptracker.silly import shell


def before(rig, *lines, map_name="King's Row", outcome="victory"):
    rig.start(map_name, ago=3 * 86400)
    ids = [rig.say(who, text, ago=3 * 86400 - 60) for who, text in lines]
    rig.end(outcome, ago=3 * 86400 - 600)
    return ids


def test_only_your_own_lines_from_this_map(rig):
    before(rig, (ME, "why is the payload wet"), (DUO, "no idea"), ("tortillaTank", "water"))
    before(rig, (ME, "wrong map"), map_name="Ilios")
    rig.start("KING'S ROW")  # as another screen writes it
    rig.say(ME, "typed right now")
    found = shell.visit(rig.lab("shell"), "KING'S ROW")
    assert (found.number, found.line) == (2, "why is the payload wet")


def test_no_flagged_line_and_no_known_name(rig):
    (bad, _) = before(rig, (ME, "a spicy line"), (ME, "tortillaTank is wet"))
    rig.say("tortillaTank", "hi", ago=3 * 86400 - 90)
    rig.store.set_flag(bad, "manual")
    rig.start("King's Row")
    found = shell.visit(rig.lab("shell"), "King's Row")
    assert found.number == 2 and found.line == ""


def test_the_same_map_always_has_the_same_shell():
    assert shell.drawing("KING'S ROW") == shell.drawing("King's Row") != shell.drawing("Ilios")
    # fixed forever, across restarts too
    assert "hsl(" in shell.drawing("Ilios") and "Ilios" not in shell.drawing("Ilios")


def test_the_head():
    now = time.time()
    assert shell.head(shell.Visit(1, None), now) == "visit #1"
    assert shell.head(shell.Visit(14, now - 86400), now) == "visit #14 · last: yesterday"


async def test_one_look_per_match_and_a_copy_button(rig, monkeypatch):
    looks, copied = [], []
    real = shell.visit
    monkeypatch.setattr(shell, "visit", lambda lab, m: looks.append(m) or real(lab, m))
    monkeypatch.setattr(ui.clipboard, "write", copied.append)
    before(rig, (ME, "why is the payload wet"))
    rig.start("Busan")
    async with rig.live("shell") as user:
        await user.should_see(shell.NEW, retries=40)
        rig.start("King's Row")
        await user.should_see("“why is the payload wet”", retries=40)
        user.find(marker="silly-shell-copy").click()
        await user.should_see("Copied", retries=40)
        rig.say("tortillaTank", "one more line")
        await user.should_see("one more line", retries=40)
        rig.end()
        assert copied == ["why is the payload wet"]
    assert looks == ["Busan", "King's Row"]


def test_the_same_after_a_victory_and_a_defeat(rig):
    found = []
    for place, outcome in (("Ilios", "victory"), ("Busan", "defeat")):
        before(rig, (ME, "omw with snacks"), map_name=place, outcome=outcome)
        rig.start(place)
        rig.end(outcome)
        found.append(shell.visit(rig.lab("shell"), place))
    assert [(f.number, f.line) for f in found] == [(2, "omw with snacks")] * 2
