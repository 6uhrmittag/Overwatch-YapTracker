"""Which lines may go to an online voice (#1053): the name check and the shapes that stay on
the PC whoever is known. Made-up names only. Most cases are the review's findings."""

import pytest

from yaptracker.voice import gate
from yaptracker.voice.gate import Names

KNOWN = Names(["Ana", "Kiri", "Marv", "Void", "PixelPanda", "Jäger", "Zoë", "MoonPebbIe",
               "Noodle", "pixel_panda99", "Straße", "K1ng", "Mr_X", "T0m", "A-Z", "x_ana",
               "L33tSn1per", "Bo2"])  # fmt: skip


@pytest.mark.parametrize("line", [
    "thanks ana", "ANA!!", "ana's ult", "@ana99 hi", "anaaa pls",  # a word, however written
    "thx ana/kiri", "marv,pls group", "ty marv+void", "gj (kiri)", "ana:hello", "hi-marv",
    "nice pixelpanda", "PIXEL PANDA!!", "xXpixelpandaXx", "pixel_panda carried",
    "gj jager", "gj jaeger", "gj JÄGER", "hi zoe", "hi zoë",  # accents and umlauts, either way
    "nice moonpebble", "moonpebbie again", "moonpeble is cracked",  # the reader's l for I
    "pixelpamda carried", "moonpebbel is on fire",  # a slip in a longer name
    "strasse was great", "noodles everywhere",
    # a short name with a digit or a sign inside it (#1062), typed as it is or read as letters
    "gj k1ng", "gj king", "gj K1NG!!", "ty mr_x", "ty mrx", "hi t0m", "hi tom", "tom's ult",
    "hi a-z", "x_ana pls", "xana pls", "(k1ng)", "k1ng,pls", "nice leetsniper", "l33tsn1per gg",
    "bo2 on point", "ty noodle2", "p1xelpanda carried",
])  # fmt: skip
def test_a_line_with_a_known_name_is_not_clear(line):
    assert not KNOWN.clear(line), line


@pytest.mark.parametrize("line", [
    "thank you for the heals", "can u help", "good game", "nice shot that was amazing",
    "group up please", "who is on the cart", "das war richtig gut gespielt", "", "!!! ???",
    "banana split", "we need a void... no wait",  # "void" is a name here: see below
])  # fmt: skip
def test_ordinary_lines_are_clear(line):
    assert KNOWN.clear(line) == ("void" not in line), line


def test_you_and_single_letters_are_nobody():
    """A row once read as "You", or one letter: no name, or nearly nothing would go online."""
    names = Names(["You", "YOU", "U", "u", "", "  ", "99", "Ok", "1", "0_0"])
    assert len(names) == 1  # "Ok" is somebody's name; the rest is nobody
    assert names.clear("thank you") and names.clear("can u help")
    assert not names.clear("ok then")  # a name that is an everyday word stays on the PC


def test_names_can_be_added_later():
    names = Names(["Ana"])
    assert names.clear("gj kettle")
    names.add(["Kettle", "Kettle"])
    assert not names.clear("gj kettle") and len(names) == 2
    names.add(["K1ng"])  # two ways to write it: without its digit, and with it as a letter
    assert len(names) == 4 and not names.clear("gj king") and not names.clear("gj k1ng")


@pytest.mark.parametrize(("text", "why"), [
    ("add my main Zephyr#21834 for comp", "a BattleTag in it"),
    ("Zephyr#2183", "a BattleTag in it"),
    ("nice [Kettle]: hi all", "two people's lines in one"),
    ("gg wp Kettle switched to Ana (was Mercy).", "a game row glued on"),
    ("gg wp", ""), ("we are #1", ""), ("rank #3 today", ""), ("nice \u25c7 play", ""),
])  # fmt: skip
def test_shapes_that_never_go_online_whoever_is_known(text, why):
    assert gate.shape(text) == why


def test_fold_writes_a_name_one_way():
    assert gate.key("Jäger") == gate.key("JAEGER") == gate.key("jager") == gate.key("j_a_g_e_r")
    assert gate.key("Pixel Panda") == gate.key("pixel_panda99") == gate.key("PixelPandaaa")
    assert gate.key("MoonPebbIe") == gate.key("moonpebble")
