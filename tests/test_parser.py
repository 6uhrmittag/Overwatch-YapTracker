"""Parser on anonymised OCR output of real screenshots (tests/fixtures/chat, names are fake)."""

import json
from pathlib import Path

import pytest

from yaptracker.capture.source import Region
from yaptracker.ocr.engine import OcrLine
from yaptracker.parser import ChatLine, parse

FIXTURES = sorted((Path(__file__).parent / "fixtures" / "chat").glob("*.json"))


def as_dict(line: ChatLine) -> dict:
    d = {"kind": line.kind, "channel": line.channel, "text": line.text}
    d.update({k: v for k in ("speaker", "hero", "target") if (v := getattr(line, k))})
    if line.flagged:
        d["flagged"] = True
    return d


def ocr_lines(fixture: dict) -> list[OcrLine]:
    return [OcrLine(o["text"], o["confidence"], Region(*o["box"])) for o in fixture["ocr"]]


@pytest.mark.parametrize("path", FIXTURES, ids=lambda p: p.stem)
def test_real_screenshots_parse_as_expected(path):
    fixture = json.loads(path.read_text(encoding="utf-8"))
    assert [as_dict(line) for line in parse(ocr_lines(fixture))] == fixture["expected"]


def _line(text, y, confidence=0.99, x=64, h=24):
    return OcrLine(text, confidence, Region(x, y, 400, h))


def test_every_ocr_line_lands_somewhere():
    lines = [_line("GAL", 10), _line("[A]: hi", 50), _line("LEVEL35", 90)]
    assert [p.kind for p in parse(lines)] == ["unknown", "message", "unknown"]


def test_wrapped_line_is_joined_but_a_new_message_is_not():
    lines = [_line("[A]: this is long", 10), _line("and wraps", 39), _line("next line", 80)]
    parsed = parse(lines)
    assert [p.text for p in parsed] == ["this is long and wraps", "next line"]
    assert parsed[0].box == Region(64, 10, 400, 53)


def test_comms_wheel_lines_are_team_with_hero_and_target():
    (line,) = parse([_line("Ana (Ana) to Bo (Reinhardt): Thanks!", 10)])
    assert (line.channel, line.speaker, line.hero, line.target, line.text) == (
        "team", "Ana", "Ana", "Bo", "Thanks! ◇",  # its icon is always there (#259)
    )  # fmt: skip


def test_missing_space_after_colon_and_fullwidth_colon():
    assert [p.text for p in parse([_line("[A]:Heyy", 10), _line("[B]：hi", 50)])] == ["Heyy", "hi"]


def test_report_link_is_stripped_and_flagged():
    (line,) = parse([_line("[A]: rude [Report]", 10)])
    assert (line.text, line.flagged) == ("rude", True)


def test_input_line_of_the_open_chat_is_marked():
    (line,) = parse([_line("[Team] PRESS TAB TO CYCLE CHANNELS", 10)])
    assert line.kind == "input"


def test_a_player_called_match_is_still_a_message():
    (line,) = parse([_line("[Match]: hi", 10)])
    assert (line.kind, line.speaker) == ("message", "Match")


def test_comms_line_with_nothing_after_the_colon_is_read_but_no_line_yet():
    # Real shape (#88): the message text sat on the next visual line and wasn't joined. No
    # crash; and no line with empty text either until a read has it (#424).
    (line,) = parse([_line("Ana (Ana) to Bo (Zarya):", 10)])
    assert (line.kind, line.speaker, line.target, line.text) == ("cut", "Ana", "Bo", "")


def test_friends_online_is_a_system_line_without_a_name():
    lines = [_line("1 friend playing Overwatch.", 10), _line("12 friends playing Overwatch.", 50),
             _line("[1friend]: playing Overwatch.", 90)]  # fmt: skip
    assert [(p.kind, p.channel, p.speaker) for p in parse(lines)] == [
        ("system", "system", None),
        ("system", "system", None),
        ("message", "unknown", "1friend"),
    ]


def test_a_lost_colon_is_chat_not_a_system_line():
    """#184: "[Name] WW" was taken as a system line; only a few phrases really are."""
    from yaptracker.parser import _classify

    for said in ("WW", "fun game :3", "luv u"):
        line = _classify(f"[Pickle] {said}", 0.9, Region(0, 0, 10, 10))
        assert (line.kind, line.speaker, line.text) == ("message", "Pickle", said)
    for system in ("started playing Overwatch.", "joined the game.", "left the game.",
                   "invited you to a group!", "stopped playing Overwatch.",  # (#306)
                   "started spectating."):  # fmt: skip
        assert _classify(f"[Pickle] {system}", 0.9, Region(0, 0, 10, 10)).kind == "system"
    assert _classify("[Pickle]: : WW", 0.9, Region(0, 0, 10, 10)).text == "WW"
    assert _classify("[Pickle]: :3", 0.9, Region(0, 0, 10, 10)).text == ":3"  # an emoticon


def test_real_readings_of_one_line_are_stored_once():
    """#184 replay: "[Me]: : WW", "[Me] WW" and "[Me]: ww" across frames are one line."""
    import json

    from yaptracker.dedup import Dedup
    from yaptracker.identity import Identity

    fixture = json.loads((Path(__file__).parent / "fixtures" / "dedup" /
                          "184-two-readings.json").read_text(encoding="utf-8"))  # fmt: skip
    me = Identity(me=("tortillaTank#1234",))
    for name, frames in fixture["sequences"].items():
        dedup, stored = Dedup(), []
        for frame in frames:
            ocr = [OcrLine(o["text"], o["confidence"], Region(*o["box"])) for o in frame["ocr"]]
            new, _ = dedup.update(frame["t"], me.apply(parse(ocr)))
            stored += [y.best for y in new]
        mine = [(y.kind, y.text.lower()) for y in stored if y.speaker == "tortillaTank"]
        assert all(kind != "system" for kind, _ in mine), name
        if name == "ww":
            # typed before the sample starts: in the reopened history, so not new here (#179)
            assert [t for _, t in mine].count("ww") <= 1
        else:
            assert any(t.startswith("fun game :3") for _, t in mine)  # chat, not system


def test_the_icon_read_as_a_word_is_taken_off():
    """#403: OCR reads the channel icon as an empty word, a mark or a digit in front. Lines like
    that were filed as unknown (and comms lines lost their team channel)."""
    readings = [" Bo (Doctrine): Hello!", "* Bo (Doctrine): Group up!",
                "0 [Pickle] left the game.", ": Bo (Mei) to you: Thanks!", "  [Pickle]: gg wp",
                '"2 Bo (Mei): Hello!', "[Pickle] eft the game."]  # fmt: skip
    parsed = parse([_line(text, 10 + 40 * n) for n, text in enumerate(readings)])
    assert [(p.kind, p.channel, p.speaker) for p in parsed] == [
        ("comms", "team", "Bo"), ("comms", "team", "Bo"), ("system", "system", "Pickle"),
        ("comms", "team", "Bo"), ("message", "unknown", "Pickle"), ("comms", "team", "Bo"),
        ("system", "system", "Pickle"),  # the l of "left" lost
    ]  # fmt: skip
    assert parsed[2].text == "[Pickle] left the game."
    # what isn't an icon stays: a count, a word
    kept = parse([_line("1 friend playing Overwatch.", 10), _line("ok [Pickle]: gg", 50)])
    assert [p.text for p in kept] == ["1 friend playing Overwatch.", "ok [Pickle]: gg"]


def test_the_box_starts_at_the_first_real_word():
    """The icon's own word is left out of the box, so the icon is found left of the text."""
    parts = (("*", Region(20, 10, 16, 24)), ("[Pickle]:", Region(64, 10, 90, 24)),
             ("gg", Region(160, 10, 20, 24)))  # fmt: skip
    (line,) = parse([OcrLine("* [Pickle]: gg", 0.99, Region(20, 10, 160, 24), parts)])
    assert line.text == "gg" and line.box == line.head == Region(64, 10, 116, 24)


def test_a_line_that_said_nothing_yet_is_no_line():
    """#424: "MoonPebble (Doctrine) to Kim (Mei):" before its next row was read, or "[Pip]:",
    were stored with empty text. Not a line until a read has its text; with it, it is one."""
    alone = parse([_line("Bo (Doctrine) to Pip (Mei):", 10), _line("[Pip]:", 50)])
    assert [p.kind for p in alone] == ["cut", "cut"]
    (joined,) = parse([_line("Bo (Doctrine) to Pip (Mei):", 10), _line("Good work!", 38)])
    assert (joined.kind, joined.text) == ("comms", "Good work!")


@pytest.mark.parametrize("reading", ["[Match]: PRESS TAB TO CYCLE CHANNELS",
                                     "[Team] PRESS TAB TO CYCLE CHANNELS",
                                     " [Team] PRESS TAB TO CYCLE CHANNELS",
                                     "[Match] RRESS TAB TO CYCLE CHANNELS",
                                     "PRESS TAB TO CYCLE CHANNELS"])  # fmt: skip
def test_the_chat_fields_hint_is_input_whatever_comes_before_it(reading):
    """#422: "[Match]: PRESS TAB TO CYCLE CHANNELS" (a misread colon) was stored as a line from
    a player "Match". The hint is the empty chat field, never a line."""
    (line,) = parse([_line(reading, 10)])
    assert line.kind == "input"


def test_a_line_about_tabs_is_still_chat():
    (line,) = parse([_line("[Pip]: *opening a million tabs to check all sites*", 10)])
    assert line.kind == "message"


def test_a_row_with_empty_brackets_is_a_message_of_its_own_never_a_wrap():
    """#686: a name of two tiny marks is read as "[]:"; its rows were glued onto the line above
    (they sit as close as a wrap) and another player's words went with it."""
    rows = [("[NoodleBonk]: wildest name", 45), ("[]: she looks like a cartoon", 100),
            ("[NoodleBonk]: +1 original", 155), ("[ ]: <3", 210)]  # fmt: skip
    lines = parse([_line(text, y, h=42) for text, y in rows])
    assert [(ln.kind, ln.speaker, ln.text) for ln in lines] == [
        ("message", "NoodleBonk", "wildest name"),
        ("message", "?", "she looks like a cartoon"),
        ("message", "NoodleBonk", "+1 original"),
        ("message", "?", "<3"),
    ]
    one_mark = parse([_line("[NoodleBonk]: hi", 45, h=42), _line("[°]: hello", 100, h=42)])
    assert [(ln.speaker, ln.text) for ln in one_mark] == [("NoodleBonk", "hi"), ("°", "hello")]


def test_a_weak_top_row_with_empty_brackets_is_a_cut_row_and_a_lost_colon_is_still_a_line():
    rows = [_line("[]: half a row of text", 10, confidence=0.7), _line("[Bo]: hi", 60),
            _line("[] she looks like a cartoon", 110), _line("[ ] <3", 160)]  # fmt: skip
    assert [(ln.kind, ln.speaker) for ln in parse(rows)] == [
        ("cut", "?"), ("message", "Bo"), ("message", "?"), ("message", "?")]  # fmt: skip


def test_a_wrap_row_is_joined_by_its_distance_also_when_the_background_looks_like_an_icon():
    """#676, real 1440p frames: orange match chat over an orange wall made every row "have an
    icon", and the box of "Herz)" starts higher than a plain row's (0.92 heights under)."""
    rows = [_line("[Pip]: (too poor for a cool ASCII", 26, h=24), _line("heart)", 50, h=32),
            _line("[Bo] will be avoided as a teammate", 135, h=26),
            _line("on your team for 7 days.", 164, h=26),
            _line("[Bo]: wawawawa", 248, h=24)]  # fmt: skip
    for has_icon in (lambda box: False, lambda box: True):
        lines = parse(rows, has_icon=has_icon)
        assert [ln.text for ln in lines] == [
            "(too poor for a cool ASCII heart)",
            "will be avoided as a teammate on your team for 7 days.", "wawawawa"]  # fmt: skip


def test_a_row_with_an_icon_at_a_doubtful_distance_is_still_a_new_line():
    rows = [_line("[Pip]: hello there", 26, h=26), _line("lBo1 hi", 26 + 34, h=26)]  # 1.3 heights
    assert len(parse(rows, has_icon=lambda box: True)) == 2  # (#329)
    assert len(parse(rows, has_icon=lambda box: False)) == 1


def test_a_badge_under_the_end_of_a_line_is_not_its_wrap():
    """A round game badge behind the chat, below and right of the end of a line, was read as
    "◇ 2" and joined onto the line (#848). A wrap row starts where its line starts."""
    line = OcrLine("[Noodle]: that was close", 0.97, Region(60, 600, 420, 34))
    badge = OcrLine("\u25c7 2", 0.6, Region(430, 640, 60, 40))
    lines = parse([line, badge])
    assert [(parsed.kind, parsed.text) for parsed in lines] == [
        ("message", "that was close"), ("unknown", "\u25c7 2")]  # fmt: skip
    assert lines[0].box == line.box  # the line's picture is its own row, not two rows high
    # a real wrap row, under the line's start, is still joined
    wrap = OcrLine("see you all next time", 0.95, Region(64, 640, 300, 34))
    (joined,) = parse([line, wrap])
    assert joined.text == "that was close see you all next time"
    # also a short one, and one a little to the right of the start
    (joined,) = parse([line, OcrLine("gg", 0.95, Region(120, 640, 40, 34))])
    assert joined.text == "that was close gg"


def test_no_sure_wrap_where_tall_scenery_rows_blew_the_row_height_up():
    """#676: with a frame's row height at 37 (scenery read as tall rows), two messages 34 px
    apart looked as close as a wrap; there the icon decides again."""
    scenery = [_line("SCENERY", 0, h=48), _line("MORE OF IT", 60, h=40), _line("MORE", 120, h=37)]
    rows = [*scenery, _line("[Pip]: how is that my fault", 200, h=27), _line("lBo1 omg", 240, h=26)]
    assert parse(rows, has_icon=lambda box: True)[-1].text == "lBo1 omg"  # its own line


def test_a_friend_notice_about_an_unreadable_name_is_a_system_line():
    (line,) = parse([_line("[] started playing Overwatch.", 10)])  # (#686)
    assert (line.kind, line.channel, line.speaker) == ("system", "system", "?")
    for row in (
        "[]: started playing with fire",
        "[]; started playing with fire",
        "[]： left the game lol",
    ):  # with a colon, however OCR reads it, it is said
        (said,) = parse([_line(row, 10)])
        assert (said.kind, said.speaker) == ("message", "?")
    (weak,) = parse([_line("[] started playing Overwatch.", 10, confidence=0.85)])
    assert weak.kind == "system"  # the only row in the menu, read weakly: still the notice


# --- "(...)" after a name is a hero only when the game has one (#887) -----------------------
FLIP = "(╯°□°)╯︵ ┻━┻"


@pytest.mark.parametrize("read", ["Tl(l) :[Wuoowqeppl]", "T( l) :[Wuoowqepl]",
                                  "Bo (lol) to Cy (xD): we go", "Bo (o_o): nice"])  # fmt: skip
def test_brackets_that_are_no_hero_make_no_callout(read):
    """A typed row read upside down came out as "Tl(l) :[...]": stored as a team callout by
    "Tl" playing "l". Nobody said that on the wheel; it is no line at all."""
    (line,) = parse([_line(read, 10)])
    assert (line.kind, line.channel, line.speaker, line.hero) == ("unknown", "unknown", None, None)
    assert line.text == read  # nothing of it is lost


@pytest.mark.parametrize(("read", "hero", "said"), [
    ("Bo (Ana): Hello!", "Ana", "Hello!"),
    ("Bo (Zenyata): Hello!", "Zenyatta", "Hello!"),  # a letter short (#276)
    ("Bo (Soldier: 76) to Cy (D.Va): Thanks!", "Soldier: 76", "Thanks! ◇"),
    ("Bo (Reinhardt) wants to stop the robot!", "Reinhardt", "wants to stop the robot!"),
    ("Bo (Ana): we go left now", "Ana", "we go left now"),  # a phrase the list lacks
    ("Bo (Newhero): Hello!", "Newhero", "Hello!"),  # a hero newer than the bundled list
    ("Bo (Newhero) to Cy (Orisa): on it now", "Newhero", "on it now"),  # ...next to a known one
    ("Bo (Mel): on it now", "Mel", "on it now"),  # Mei, a letter misread: kept as read
])  # fmt: skip
def test_a_real_hero_in_brackets_is_still_a_callout(read, hero, said):
    (line,) = parse([_line(read, 10)])
    assert (line.kind, line.channel, line.speaker, line.hero, line.text) == (
        "comms", "team", "Bo", hero, said)  # fmt: skip


@pytest.mark.parametrize("said", [FLIP, "(I)", "(*", "*__*", "ʕ•ᴥ•ʔ (hi)", "(Ana) is that you"])
def test_a_kaomoji_stays_in_the_typed_text(said):
    (line,) = parse([_line(f"[Bo]: {said}", 10)])
    assert (line.kind, line.speaker, line.hero, line.text) == ("message", "Bo", None, said)


def test_a_new_heros_callout_still_starts_its_own_line():
    """Two heroes the bundled list doesn't know, the text on the next row: still a line of its
    own, not a wrap of the yap above."""
    above, line = parse([_line("[A]: hi there", 10), _line("Bo (Newhero) to Cy (Alsonew):", 39),
                         _line("Thanks!", 68)])  # fmt: skip
    assert (above.speaker, above.text) == ("A", "hi there")
    assert (line.kind, line.speaker, line.hero, line.target, line.text) == (
        "comms", "Bo", "Newhero", "Cy", "Thanks! ◇")  # fmt: skip
    (alone,) = parse([_line("Bo (Newhero) to you:", 10)])
    assert alone.kind == "cut"  # said nothing yet (#424), as for a known hero


def test_a_wrap_row_with_brackets_in_it_stays_a_wrap():
    """Before, "lol (jk): sure" started a callout by "lol" and the line above lost its end."""
    (line,) = parse([_line("[A]: this is long", 10), _line("lol (jk): sure", 39)])
    assert (line.speaker, line.text) == ("A", "this is long lol (jk): sure")


@pytest.mark.parametrize("row", ["[02:47", "[1:08", "[01]: 08", "[16;225", "I165l: 225"])
def test_the_match_clock_is_never_a_chat_line(row):
    """#1108: the clock behind the chat was stored as a line by "02" saying "47"."""
    (line,) = parse([OcrLine(row, 0.9, Region(60, 100, 90, 24))])
    assert line.kind == "cut"


@pytest.mark.parametrize(
    ("row", "speaker", "text"),
    [
        ("[Noodle]: 47", "Noodle", "47"),  # a number somebody typed
        ("[Biscuit77]: 2", "Biscuit77", "2"),
        ("[12]: gg", "12", "gg"),  # a name misread as digits still speaks
        ("[07]: 12:30 at mine", "07", "12:30 at mine"),
    ],
)
def test_a_typed_number_is_still_a_chat_line(row, speaker, text):
    (line,) = parse([OcrLine(row, 0.9, Region(60, 100, 300, 24))])
    assert (line.kind, line.speaker, line.text) == ("message", speaker, text)
