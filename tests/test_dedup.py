"""Each chat line once (#18): real frames replayed, plus the cases behind each rule."""

import json
from dataclasses import replace
from pathlib import Path

import pytest

from yaptracker.capture.source import Region
from yaptracker.dedup import Dedup
from yaptracker.ocr.engine import OcrLine
from yaptracker.parser import ChatLine, parse

REPLAY = Path(__file__).parent / "fixtures" / "dedup" / "esperanca-match-end.json"


def yap(text, speaker="NoodleBonk", confidence=0.99, kind="message", role=None):
    return ChatLine(kind, "match", text, confidence, Region(0, 0, 100, 20), speaker=speaker,
                    role=role)  # fmt: skip


def texts(yaps):
    return [y.best.text for y in yaps]


def test_four_real_minutes_of_chat_give_each_line_once():
    """116 frames the change detector passed (the end of a match): lines scroll, fade, come back
    when the chat opens, get misread and get background text glued on."""
    frames = json.loads(REPLAY.read_text(encoding="utf-8"))["frames"]
    dedup, stored = Dedup(), []
    for frame in frames:
        ocr = [OcrLine(o["text"], o["confidence"], Region(*o["box"])) for o in frame["ocr"]]
        new, _ = dedup.update(frame["t"], parse(ocr))
        stored += new
    assert [(y.best.kind, y.best.speaker, y.best.text) for y in stored] == [
        ("comms", "NoodleBonk", "Hello!"),
        ("comms", "tortillaTank", "Thanks! ◇"),  # its icon (#259)
        ("comms", "MaybeMaybe", "Enemy Tracer!"),
        ("message", "tortillaTank", "tracer come heereee I have cookies"),
        ("comms", "zappy", "wants to stop the robot!"),
        ("message", "mossyfox", "gg"),
        ("message", "zappy", "gg"),
        ("message", "MaybeMaybe", "gg"),
        ("message", "SirPeelsALot", "gg"),
        ("message", "NoodleBonk", "gg wp"),
        ("message", "tortillaTank", "eehehe :3"),  # also read as "eehehe /3" and "eehehe"
        ("message", "tortillaTank", "gg"),
        ("system", None, "You endorsed NoodleBonk!"),
        ("system", None, "You endorsed MaybeMaybe!"),
    ]
    assert (stored[0].best.hero, stored[0].best.target) == ("Sierra", "you")


def test_a_line_scrolling_up_is_the_same_line():
    dedup = Dedup()
    assert texts(dedup.update(0.0, [yap("hi")])[0]) == ["hi"]
    assert texts(dedup.update(1.0, [yap("hi"), yap("o/")])[0]) == ["o/"]
    assert texts(dedup.update(2.0, [yap("hi"), yap("o/"), yap("hi")])[0]) == ["hi"]  # said twice


def test_a_misread_name_or_a_missing_line_is_still_the_same_chat():
    dedup = Dedup()
    dedup.update(0.0, [yap("hi"), yap("o/", "tortillaTank"), yap("gg", "zappy")])
    new, _ = dedup.update(1.0, [yap("hi", "NoodIeBonk"), yap("gg", "zappy")])
    assert new == []


def test_gg_again_after_the_first_one_faded_counts_again():
    dedup = Dedup()
    dedup.update(0.0, [yap("gg")])
    assert dedup.update(5.0, [yap("gg")])[0] == []  # still on screen
    assert texts(dedup.update(30.0, [yap("gg")])[0]) == ["gg"]  # a new one


def test_opening_the_chat_shows_old_lines_again_but_only_the_bottom_one_is_new():
    dedup = Dedup()
    dedup.update(0.0, [yap("hi"), yap("o/", "tortillaTank")])
    reopened = [yap("from before YapTracker", "zappy"), yap("hi"), yap("o/", "tortillaTank"),
                yap("new!", "zappy")]  # fmt: skip
    assert texts(dedup.update(60.0, reopened)[0]) == ["new!"]


def test_the_reading_seen_most_often_wins_over_one_confident_glitch():
    dedup = Dedup()
    (first,), _ = dedup.update(0.0, [yap("Oops XD", confidence=0.95)])
    _, improved = dedup.update(0.5, [yap("Oops XD EM PORTUGAL", confidence=0.99)])
    assert improved == [first] and first.best.text == "Oops XD EM PORTUGAL"  # 1:1, more confident
    for t in (1.0, 1.5):
        dedup.update(t, [yap("Oops XD", confidence=0.96)])
    assert first.best.text == "Oops XD"


def test_only_a_changed_reading_counts_as_improved():
    dedup = Dedup()
    dedup.update(0.0, [yap("hi", confidence=0.9)])
    assert dedup.update(1.0, [yap("hi", confidence=0.99)]) == ([], [])


def test_the_role_from_me_and_my_crew_stays_with_the_line():
    dedup = Dedup()
    (mine,), _ = dedup.update(0.0, [yap("hi", "tortillaTank", role="me")])
    assert mine.best.role == "me"


def test_input_line_and_unreadable_lines_never_become_yaps():
    dedup = Dedup()
    lines = [yap("Iiuiiuiliu", None, kind="cut"), yap("PORTUGAL", None, kind="unknown"),
             yap("[Match] eehehe", None, kind="input")]  # fmt: skip
    assert dedup.update(0.0, lines) == ([], [])


def test_glued_background_capitals_are_ignored_for_matching_only():
    from yaptracker.dedup import match_key

    assert match_key(yap("gg TOURING EM PORTU", "mossyfox")) == "mossyfox gg"  # real reads (#18)
    assert match_key(yap("Enemy Tracer! MAGIN", "MaybeMaybe")) == "maybemaybe enemy tracer"
    assert match_key(yap("GG WP")) == "noodlebonk gg wp"  # all caps on purpose: kept


def test_readings_that_differ_in_case_or_punctuation_are_one_line():
    """#184: "[Name]: : WW" and "[Name]: ww" were stored as two lines."""
    from yaptracker.dedup import match_key

    assert match_key(yap("WW!", "tortillaTank")) == match_key(yap("ww", "tortillaTank"))
    dedup = Dedup()
    first, _ = dedup.update(10.0, [yap("WW", "tortillaTank")])
    again, better = dedup.update(11.5, [yap("ww", "tortillaTank")])
    assert len(first) == 1 and again == []


def test_said_again_later_and_still_on_screen_is_stored_once_more_not_every_frame():
    """#129: on a tie the alignment took the old "Group up!", which the fade rule then refused."""
    dedup = Dedup()
    dedup.update(300.0, [yap("Group up!", "zappy", kind="comms")])  # long ago
    stored = len(dedup.update(399.0, [yap("Group up!", "zappy", kind="comms")])[0])
    for t in (399.5, 401.25, 402.75, 406.5):  # the same line, still on screen
        stored += len(dedup.update(t, [yap("Group up!", "zappy", kind="comms")])[0])
    assert stored == 1


def test_an_older_line_read_more_exactly_doesnt_steal_the_match():
    """#134: "Group up! ◇" long ago, "Group up!" now: the line on screen is the new one."""
    dedup = Dedup()
    dedup.update(300.0, [yap("Group up! ◇", "zappy", kind="comms")])
    stored = len(dedup.update(399.0, [yap("Group up!", "zappy", kind="comms")])[0])
    for t in (400.5, 402.0):  # the same line, now read with its icon
        stored += len(dedup.update(t, [yap("Group up! ◇", "zappy", kind="comms")])[0])
    assert stored == 1


def test_lines_an_earlier_read_missed_are_stored_between_their_neighbours():
    """#423: "[MoonPebble]: Tracks" and "You endorsed Nibbler!" showed up only in later reads,
    between two stored lines. New were only the rows below the last known one, so they were
    never stored. Now they are, once, right after the line above them."""

    def read(*texts):
        return parse([OcrLine(t, 0.99, Region(64, 10 + 40 * n, 400, 24))
                      for n, t in enumerate(texts)])  # fmt: skip

    dedup = Dedup()
    dedup.update(100.0, read("[Void]: cute Mei skin so yeah"))
    dedup.update(101.0, read("[Void]: cute Mei skin so yeah", "You endorsed Waffelbrot!"))
    later = read("[Void]: cute Mei skin so yeah", "[Void]: Tracks", "You endorsed Nibbler!",
                 "You endorsed Waffelbrot!")  # fmt: skip
    assert dedup.update(102.0, later)[0] == []  # read once: wait for a second reading (#432)
    new, _ = dedup.update(103.0, later)
    assert [(y.best.text, y.after) for y in new] == [("Tracks", 1), ("You endorsed Nibbler!", 1)]
    assert 100.0 < new[0].first_seen < new[1].first_seen < 101.0  # between the lines around
    assert dedup.update(106.0, later)[0] == []  # stored once
    assert [y.best.text for y in dedup.recent] == [
        "cute Mei skin so yeah",
        "Tracks",
        "You endorsed Nibbler!",
        "You endorsed Waffelbrot!",
    ]


def test_a_misreading_between_known_lines_is_no_new_line():
    """Only rows that look like no known line, read well, between lines that follow each other:
    a garbled re-reading or a weak row stays out."""
    dedup = Dedup()
    rows = ["[Pip]: hello there", "[Bo]: hi", "[Pip]: gg all"]
    first = [OcrLine(t, 0.99, Region(64, 10 + 40 * n, 400, 24)) for n, t in enumerate(rows)]
    dedup.update(100.0, parse(first))
    rows = ["[Pip]: hello there", "[Pip]: hello thera", "[Bo]: hi", "[Kim]: weak", "[Pip]: gg all"]
    again = [OcrLine(t, 0.5 if "weak" in t else 0.99, Region(64, 10 + 40 * n, 400, 24))
             for n, t in enumerate(rows)]  # fmt: skip
    assert dedup.update(103.0, parse(again))[0] == []
    rows = ["[Pip]: hello there", "[Kim]: new?", "[Pip]: gg all"]
    skipped = [OcrLine(t, 0.99, Region(64, 10 + 40 * n, 400, 24)) for n, t in enumerate(rows)]
    assert dedup.update(106.0, parse(skipped))[0] == []  # "[Bo]: hi" skipped: could be it


def test_lines_that_differ_only_in_a_name_stay_apart_and_one_word_lines_stay():
    """#423's suspects 2 and 3, checked: not the cause, and they stay that way."""
    rows = ["You endorsed Nibbler!", "You endorsed Waffelbrot!", "[Pip]: gg", "[Bo]: gg",
            "[MoonPebble]: Tracks"]  # fmt: skip
    lines = parse([OcrLine(t, 0.99, Region(64, 10 + 40 * n, 400, 24)) for n, t in enumerate(rows)])
    new, _ = Dedup().update(100.0, lines)
    assert [(y.best.speaker, y.best.text) for y in new] == [
        (None, "You endorsed Nibbler!"),
        (None, "You endorsed Waffelbrot!"),
        ("Pip", "gg"),
        ("Bo", "gg"),
        ("MoonPebble", "Tracks"),
    ]


def test_a_misread_callout_name_is_its_heroes_recent_speaker():
    """#424: "MoanPabble (Doctrine): Good work!" next to MoonPebble's Doctrine callouts made a
    new player and lost the crew mark. One hero is one player: the near-miss name is fixed.
    Void really said "Good work!" twice: both stay lines (no merging by text)."""
    from yaptracker.dedup import hero_speaker

    def callout(text, y):
        return OcrLine(text, 0.98, Region(64, y, 400, 24))

    dedup = Dedup()
    dedup.update(100.0, parse([callout("MoonPebble (Doctrine): Thanks!", 10)]))
    (misread,) = parse([callout("MoanPabble (Doctrine): Good work!", 50)])
    assert hero_speaker(misread, dedup.recent) == "MoonPebble"
    (other,) = parse([callout("Bobsled (Doctrine): Good work!", 50)])  # not a near miss
    assert hero_speaker(other, dedup.recent) is None
    (ana,) = parse([callout("MoanPabble (Ana): Hello!", 50)])  # another hero: nothing to go by
    assert hero_speaker(ana, dedup.recent) is None
    two = parse([callout("MoonPebble (Doctrine): Thanks!", 10),
                 callout("MoonPebble (Doctrine): Good work!", 50),
                 callout("MoonPebble (Doctrine): Good work!", 90)])  # fmt: skip
    new, _ = dedup.update(101.0, two)
    assert [y.best.text for y in new] == ["Good work!", "Good work!"]


def test_a_row_seen_twice_but_never_stored_is_reported_once():
    """#425: an older line above an opened chat box, or one between known lines where another
    was skipped, isn't stored: the second time it's seen it's reported, once."""

    def rows(*texts):
        return parse([OcrLine(t, 0.99, Region(64, 10 + 40 * n, 400, 24))
                      for n, t in enumerate(texts)])  # fmt: skip

    dedup = Dedup()
    dedup.update(100.0, rows("[Pip]: one", "[Bo]: two", "[Kim]: three"))
    seen = rows("[Old]: from before", "[Pip]: one", "[Zed]: sneaky", "[Kim]: three")
    reported = [[line.text for line in (dedup.update(t, seen), dedup.unstored)[1]]
                for t in (102.0, 104.0, 106.0)]  # fmt: skip
    assert reported == [[], ["from before", "sneaky"], []]


def _rows(*texts):
    return parse([OcrLine(t, 1.0, Region(64, 10 + 40 * n, 400, 24)) for n, t in enumerate(texts)])


def test_the_opened_chats_history_is_known_even_without_its_input_row():
    """#432: light OCR didn't read the open box's input row, so three old lines in its history
    counted as faded, the alignment dropped them and the whole frame was stored again."""
    dedup = Dedup()
    dedup.update(100.0, _rows("[Pip]: please not"))
    dedup.update(101.0, _rows("[Pip]: please not", "[Pip]: were in the same team btw"))
    dedup.update(102.0, _rows("[Pip]: please not", "[Pip]: were in the same team btw",
                              "[Pip]: so please no killing"))  # fmt: skip
    history = _rows("[Pip]: please not", "[Pipl: were in the same team btw",
                    "[Pip]: so please no killing")  # fmt: skip
    assert dedup.update(300.0, history)[0] == []  # minutes later, the box opened: no repeats


def test_a_light_reading_of_a_lines_beginning_is_no_new_line():
    """#432: "so please n", "so please" and "were in the" were stored as lines of their own."""
    dedup = Dedup()
    for t in (100.0, 101.0, 102.0):
        dedup.update(t, _rows("[Pip]: were in the same team btw", "[Pip]: so please no killing"))
    for piece in ("[Pip]: so please n", "[Pipl: so please", "[Pip]: were in the"):
        assert dedup.update(103.0, _rows("[Pip]: so please no killing", piece))[0] == [], piece


def test_a_beginning_read_first_becomes_the_whole_line():
    """The beginning came first ("so please n"): the whole reading replaces it, no second line."""
    dedup = Dedup()
    (first,), _ = dedup.update(100.0, _rows("[Pip]: so please n"))
    new, improved = dedup.update(101.0, _rows("[Pip]: so please no killing"))
    assert new == [] and improved == [first] and first.best.text == "so please no killing"


def test_short_lines_that_start_alike_stay_two_lines():
    """ "gg" and then "gg wp" are two lines: too short to be a piece of each other."""
    dedup = Dedup()
    dedup.update(100.0, _rows("[Pip]: gg"))
    new, _ = dedup.update(101.0, _rows("[Pip]: gg", "[Pip]: gg wp"))
    assert [y.best.text for y in new] == ["gg wp"]


def test_a_callout_read_cut_again_and_again_is_completed_not_stored_twice():
    """#587: "My ultimate (EMP) is" read for seconds, then its wrapped "charging! 42%" row: the
    longer reading replaces it. Also cut right after the hero name."""
    for cut in ("Kettle (Sombra): My ultimate (EMP) is", "Kettle (Sombra): My ultimate (EMP)"):
        dedup = Dedup()
        (_, first), _ = dedup.update(100.0, _rows("[Pip]: hello", cut))
        for t in (101.5, 103.0, 104.5, 106.0):
            assert dedup.update(t, _rows("[Pip]: hello", cut)) == ([], [])
        new, improved = dedup.update(108.0, _rows(
            "[Pip]: hello", "Kettle (Sombra): My ultimate (EMP) is charging! 42%"))  # fmt: skip
        assert new == [] and improved == [first]
        assert first.best.text == "My ultimate (EMP) is charging! 42%"
        assert dedup.update(109.5, _rows("[Pip]: hello", cut)) == ([], [])  # cut again: stays


def test_a_longer_line_below_the_short_one_on_screen_is_a_line_of_its_own():
    """Both on screen at once: two lines, even when one starts like the other (#587)."""
    dedup = Dedup()
    for t in (100.0, 101.5, 103.0):
        dedup.update(t, _rows("[Pip]: push the cart"))
    new, _ = dedup.update(104.5, _rows("[Pip]: push the cart", "[Pip]: push the cart pls"))
    assert [y.best.text for y in new] == ["push the cart pls"]


def test_long_after_it_faded_a_longer_line_is_new():
    dedup = Dedup()
    for t in (100.0, 101.5, 103.0):
        dedup.update(t, _rows("[Pip]: push the cart"))
    new, _ = dedup.update(130.0, _rows("[Pip]: push the cart pls"))
    assert [y.best.text for y in new] == ["push the cart pls"]


def test_a_typed_line_and_a_longer_one_soon_after_stay_two_lines():
    """Review of #587: "nice" read often and then "nice shot" with "nice" scrolled away are
    two messages; only callouts, whose texts are fixed, get completed."""
    dedup = Dedup()
    for t in (100.0, 101.5, 103.0):
        dedup.update(t, _rows("[Pip]: nice play"))
    new, improved = dedup.update(105.0, _rows("[Pip]: nice play mate"))
    assert [y.best.text for y in new] == ["nice play mate"] and improved == []


def test_a_weak_completing_reading_doesnt_win_but_a_good_one_does():
    from yaptracker.capture.source import Region
    from yaptracker.parser import parse

    cut = "Kettle (Sombra): My ultimate (EMP) is"
    dedup = Dedup()
    (first,), _ = dedup.update(100.0, _rows(cut))
    for t in (101.5, 103.0, 104.5):
        dedup.update(t, _rows(cut))
    weak = parse([OcrLine("Kettle (Sombra): My ultimate (EMP) is charging! 4~", 0.3,
                          Region(64, 10, 400, 24))])  # fmt: skip
    dedup.update(106.0, weak)
    assert first.best.text == "My ultimate (EMP) is"
    dedup.update(107.5, _rows("Kettle (Sombra): My ultimate (EMP) is charging! 42%"))
    assert first.best.text == "My ultimate (EMP) is charging! 42%"


def test_two_hero_switches_of_one_player_are_two_lines():
    """#571: switching back ("to Sierra (was Ashe)" after "to Ashe (was Sierra)") scores 86 >= 85;
    with the first read once and gone, the second was taken for a better reading of it."""
    dedup = Dedup()
    (first,), _ = dedup.update(100.0, _rows("Bubbles switched to Ashe (was Sierra)."))
    assert first.best.kind == "system"
    new, improved = dedup.update(104.0, _rows("Bubbles switched to Sierra (was Ashe)."))
    assert [y.best.text for y in new] == ["Bubbles switched to Sierra (was Ashe)."]
    assert improved == [] and first.best.text == "Bubbles switched to Ashe (was Sierra)."
    # a misread of the same switch is still the same line
    new, _ = dedup.update(105.0, _rows("Bubbles switched to Ashe (was Sierra).",
                                       "Bubbles switched to Sierra (was Ashe"))  # fmt: skip
    assert new == []


def test_a_reported_row_can_be_adopted_above_the_known_line_below_it():
    """#602: only after an older known line (the box shows lines without holes, so the row was
    said between the two); then it's known, in its place, at a time before the line below."""
    dedup = Dedup()
    dedup.update(100.0, _rows("[Pip]: one", "[Bo]: two"))
    dedup.update(101.0, _rows("[Pip]: one", "[Bo]: two", "[Kim]: three"))
    opened = _rows("[Old]: from before", "[Pip]: one", "[Zed]: sneaky", "[Kim]: three")
    dedup.update(103.0, opened)
    dedup.update(105.0, opened)
    old, sneaky = dedup.unstored
    assert (old.text, sneaky.text) == ("from before", "sneaky")
    assert dedup.adopt(old) is None  # above the oldest line known: history from before (#179)
    yap, below = dedup.adopt(sneaky)
    assert below.best.text == "three" and 100.0 < yap.first_seen < below.first_seen == 101.0
    assert [y.best.text for y in dedup.recent] == ["one", "two", "sneaky", "three"]
    assert dedup.adopt(sneaky) is None  # once
    assert dedup.update(107.0, opened) == ([], []) and dedup.unstored == []


def test_a_piece_of_a_known_line_is_not_a_line_of_its_own():
    dedup = Dedup()
    dedup.update(100.0, _rows("[Pip]: bruh my mei is trolling half the", "[Bo]: gg"))
    longer, wp, other = _rows(
        "[Pip]: bruh my mei is trolling half the game, he walls me",
        "[Bo]: gg wp",
        "[Kim]: bruh my mei is trolling half the game",
    )
    assert dedup.piece_of(longer).best.text == "bruh my mei is trolling half the"
    assert dedup.piece_of(wp) is None  # "gg" and then "gg wp" are two lines
    assert dedup.piece_of(other) is None  # somebody else


def test_a_row_twice_in_one_frame_is_still_one_reading():
    """Review: two rows with the same key in one frame counted as seen twice."""
    dedup = Dedup()
    dedup.update(100.0, _rows("[Pip]: one", "[Bo]: two"))
    dedup.update(101.0, _rows("[Pip]: one", "[Bo]: two", "[Kim]: three"))
    opened = _rows("[Zed]: spam spam", "[Zed]: spam spam", "[Kim]: three")
    dedup.update(103.0, opened)
    assert dedup.unstored == []
    dedup.update(105.0, opened)
    assert [line.text for line in dedup.unstored] == ["spam spam"]


def test_an_adopted_line_never_sorts_above_the_line_it_followed():
    """Review: lines first read in one frame share their time; a millisecond before the line
    below put the adopted one above all of them."""
    dedup = Dedup()
    dedup.update(100.0, _rows("[Pip]: one", "[Bo]: two", "[Kim]: three"))
    opened = _rows("[Zed]: sneaky", "[Kim]: three")
    dedup.update(101.0, opened)
    dedup.update(102.0, opened)
    yap, _ = dedup.adopt(dedup.unstored[0])
    assert yap.first_seen == 100.0  # not before "two"; stored later, it sorts after it
    assert [y.best.text for y in dedup.recent] == ["one", "two", "sneaky", "three"]


def test_a_known_line_misread_above_is_told_from_a_lost_one():
    dedup = Dedup()
    dedup.update(100.0, _rows("[Pip]: gg", "[Bo]: two words here", "[Kim]: three"))
    opened = _rows("[Plp]: gg", "[Zed]: gg", "[Bo]: two words here", "[Kim]: three")
    dedup.update(101.0, opened)
    dedup.update(102.0, opened)
    plp, zed = dedup.unstored
    assert dedup.misread_of(plp).best.speaker == "Pip"
    assert dedup.misread_of(zed) is None  # another name: its own line


def test_completing_a_cut_line_needs_three_words_the_same_name_and_real_text():
    """#609: glued map capitals never make a line longer."""
    dedup = Dedup()
    dedup.update(100.0, _rows("[Pip]: good game everyone", "[Bo]: gg"))
    glued, other, short, whole = _rows(
        "[Pip]: good game everyone TOURING EM", "[Kim]: good game everyone and thanks",
        "[Bo]: gg wp all", "[Pip]: good game everyone and thanks",
    )  # fmt: skip
    assert dedup.whole_of(glued) is None and dedup.whole_of(other) is None
    assert dedup.whole_of(short) is None
    yap = dedup.whole_of(whole)
    assert yap.best.text == "good game everyone"  # finding it changes nothing
    dedup.complete(whole, yap)
    assert yap.best.text == "good game everyone and thanks"


def _wrapped(first: str, second: str, conf: float = 1.0, y: int = 10):
    """One message over two rows: the parser joins the indented second row (#653)."""
    return parse([OcrLine(first, conf, Region(64, y, 400, 24)),
                  OcrLine(second, conf, Region(64, y + 28, 300, 24))])  # fmt: skip


def test_a_wrapped_typed_line_first_read_as_its_first_row_is_completed_not_stored_twice():
    """#653: "they made us not be the best" read for seconds, then the whole message on two
    rows: one line, the whole text. Read twice or five times before, the same."""
    for reads in (1, 2, 5):
        dedup = Dedup()
        (first,), _ = dedup.update(100.0, _rows("[Pip]: they made us not be the best"))
        for n in range(1, reads):
            dedup.update(100.0 + 1.5 * n, _rows("[Pip]: they made us not be the best"))
        new, improved = dedup.update(114.8, _wrapped(  # 14.8 s later, as on the evening
            "[Pip]: they made us not be the best", "version of ourselfs and the team"))  # fmt: skip
        assert new == [] and improved == [first]
        assert first.best.text == "they made us not be the best version of ourselfs and the team"
        dedup.update(116.3, _rows("[Pip]: they made us not be the best"))
        assert first.best.text.endswith("and the team")  # the cut reading again: stays whole


def test_a_one_row_longer_typed_line_and_a_late_wrap_stay_two_lines():
    """#587 stays: "nice play mate" on one row is a line of its own; and a wrapped one long
    after the short one faded too."""
    dedup = Dedup()
    for t in (100.0, 101.5, 103.0):
        dedup.update(t, _rows("[Pip]: we can do this one"))
    new, _ = dedup.update(140.0, _wrapped("[Pip]: we can do this one", "more time guys come on"))
    assert [y.best.text for y in new] == ["we can do this one more time guys come on"]


def test_a_cut_reading_loses_to_whole_ones_that_differ_in_a_letter_before_the_cut():
    """#633: the cut reading "... in ASCIl" read most often at high confidence, the whole one in
    several spellings ("ASCII Herz)", "ASCll Herz)"): the whole line wins together."""
    dedup = Dedup()
    cut = "[Pip]: i drew you a heart in ASCIl"
    (first,), _ = dedup.update(100.0, parse([OcrLine(cut, 0.995, Region(64, 10, 400, 24))]))
    dedup.update(101.0, parse([OcrLine(cut, 0.995, Region(64, 10, 400, 24))]))
    for t, word in ((102.0, "ASCII"), (103.0, "ASCll"), (104.0, "ASCII")):
        dedup.update(t, _wrapped(f"[Pip]: i drew you a heart in {word}", "Herz)", 0.97))
    dedup.update(105.0, parse([OcrLine(cut, 0.995, Region(64, 10, 400, 24))]))
    assert first.best.text == "i drew you a heart in ASCII Herz)"


def test_two_readings_with_map_text_glued_on_dont_win_together():
    """Review of #653: the whole-line family is for readings that differ before the cut, not
    for one-off glued map text ("nice shot mate KINGS ROW")."""
    dedup = Dedup()
    (first,), _ = dedup.update(100.0, _rows("[Pip]: nice shot mate"))
    dedup.update(101.0, _rows("[Pip]: nice shot mate"))
    dedup.update(102.0, _rows("[Pip]: nice shot mate KINGS"))
    dedup.update(103.0, _rows("[Pip]: nice shot mate KINGS ROW"))
    assert first.best.text == "nice shot mate"


def test_a_wrapped_line_read_cut_only_once_before_stays_whole_when_cut_again():
    """Review of #653: one cut reading, the whole wrapped one, then the cut row read again
    and again: the whole text stays (cut is noted before the wrapped reading becomes best)."""
    dedup = Dedup()
    (first,), _ = dedup.update(100.0, _rows("[Pip]: they made us not be the best"))
    dedup.update(
        104.0, _wrapped("[Pip]: they made us not be the best", "version of ourselfs and the team")
    )
    for t in (105.5, 107.0, 108.5):
        dedup.update(t, _rows("[Pip]: they made us not be the best"))
    assert first.best.text.endswith("of ourselfs and the team")


def test_a_wrapped_line_split_in_most_frames_is_stored_whole():
    """#633, the real 2026-09-29 replay with the Chat-trained engine: the second row was read as
    a line of its own in most frames, so the cut reading was read more often (4) than the
    whole one (3). The whole one wins once it was read twice."""
    from yaptracker.capture.source import Region
    from yaptracker.dedup import Yap
    from yaptracker.parser import ChatLine

    readings = [("match", "ASCIl Herz)", 0.99), ("match", "ASCll", 0.98),
                ("unknown", "ASCh", 0.99), ("unknown", "ASCIl", 0.97),
                ("unknown", "ASCIl", 0.98), ("unknown", "ASCIl", 0.98),
                ("match", "ASCIl Herz)", 0.98), ("match", "ASCIl", 0.99)]  # fmt: skip
    yap = Yap(id=1, first_seen=0.0)
    for channel, end, confidence in readings:
        yap.add(ChatLine("message", channel, "(bin zu arm für cooles " + end, confidence,
                         Region(0, 0, 100, 20), speaker="Pip"))  # fmt: skip
    assert yap.best.text == "(bin zu arm für cooles ASCIl Herz)"
    once = Yap(id=2, first_seen=0.0)  # read whole only once: the cut one stays
    for end in ("ASCIl Herz)", "ASCIl", "ASCIl"):
        once.add(ChatLine("message", "match", "(bin zu arm für cooles " + end, 0.98,
                          Region(0, 0, 100, 20), speaker="Pip"))  # fmt: skip
    assert once.best.text == "(bin zu arm für cooles ASCIl"


def typed(text, speaker="NoodleBonk", two=False, confidence=0.99):
    """A typed line as the parser gives it: `two` rows high when it wraps."""
    return ChatLine("message", "match", text, confidence, Region(0, 0, 400, 46 if two else 20),
                    speaker=speaker, head=Region(0, 0, 400, 20))  # fmt: skip


CUT, WHOLE = "hope this roadtri funnn :3", "hope this roadtripp is gonna be funnn :3"


def test_a_wrapped_line_first_read_with_a_hole_is_not_stored_again_when_read_whole():
    """#685, 2026-11-30 19:17: the first row read cut, the second whole; 2 s later the whole
    line, too different to be the same reading, became a second row."""
    dedup = Dedup()
    new, _ = dedup.update(100.0, [typed(CUT, two=True)])
    again, improved = dedup.update(102.0, [typed(WHOLE, two=True)])
    assert len(new) == 1 and again == [] and improved == new
    assert new[0].best.text == WHOLE
    for t in (103.0, 104.0, 105.0, 108.0):  # the cut reading, however often: still that line
        assert dedup.update(t, [typed(CUT, two=True)]) == ([], [])
    assert texts(dedup.recent) == [WHOLE]


def test_the_whole_line_first_and_the_holed_reading_later_is_one_line_too():
    dedup = Dedup()
    new, _ = dedup.update(100.0, [typed(WHOLE, two=True)])
    for t in (106.0, 108.0, 109.0):  # as it fades
        assert dedup.update(t, [typed(CUT, two=True)]) == ([], [])
    assert texts(dedup.recent) == [WHOLE] and dedup.piece_of(typed(CUT, two=True)) is new[0]


def test_a_weak_longer_reading_doesnt_replace_a_good_cut_one():
    dedup = Dedup()
    new, _ = dedup.update(100.0, [typed(CUT, two=True)])
    garbled = typed("hope this roadtrlpp ls gonma be funnn :3", two=True, confidence=0.4)
    assert dedup.update(102.0, [garbled]) == ([], []) and new[0].best.text == CUT


def test_two_lines_that_only_start_and_end_alike_stay_two():
    pairs = [("lol nice", "look at that reaper he is really so bad and not nice"),
             ("nice one team", "nice shot by the way that really was a good one team"),
             ("hey guys gg", "hello everyone that was a good one gg")]  # fmt: skip
    for short, long in pairs:
        for one, two in ((short, long), (long, short)):
            dedup = Dedup()
            first, _ = dedup.update(100.0, [typed(one, two=one is long)])
            second, _ = dedup.update(105.0, [typed(two, two=two is long)])
            assert (len(first), len(second)) == (1, 1), (one, two)
    dedup = Dedup()  # another speaker, and the same one much later
    dedup.update(100.0, [typed(WHOLE, "Pickle", two=True)])
    other, _ = dedup.update(102.0, [typed(CUT, two=True)])
    late, _ = dedup.update(140.0, [typed(WHOLE, two=True)])
    assert (len(other), len(late)) == (1, 1)


def test_a_row_next_to_the_line_it_resembles_in_the_same_read_is_its_own_line():
    dedup = Dedup()
    dedup.update(100.0, [typed(WHOLE, two=True)])
    new, _ = dedup.update(103.0, [typed(WHOLE, two=True), typed(CUT, two=True)])
    assert texts(new) == [CUT]


def test_a_name_nobody_could_read_is_its_own_speaker():
    """#686: "?" alone was punctuation to the key, and a name of marks folds to nothing."""
    from yaptracker.dedup import _same_speaker, text_key

    assert text_key("?", "gg wp") != text_key(None, "gg wp")
    assert _same_speaker("?", "?") and not _same_speaker("?", "°°")


def test_a_short_line_typed_after_a_long_one_is_never_its_holed_reading():
    """Review of #685: one row sharing the beginning and the end of a wrapped line by the same
    player was swallowed, or overwrote it."""
    pairs = [("we need to group up before we push the point ok", "we need to push the point ok"),
             ("gg wp all that was a really fun match thanks", "gg wp all thanks")]  # fmt: skip
    for long, short in pairs:
        for one, two in ((long, short), (short, long)):
            dedup = Dedup()
            first, _ = dedup.update(100.0, [typed(one, two=one is long)])
            second, improved = dedup.update(108.0, [typed(two, two=two is long)])
            assert (len(first), len(second), improved) == (1, 1, []), (one, two)
    dedup = Dedup()  # and a holed reading long after the line has faded is a new row
    dedup.update(100.0, [typed(WHOLE, two=True)])
    assert len(dedup.update(115.0, [typed(CUT, two=True)])[0]) == 1


def test_a_line_stored_with_a_hole_is_completed_also_above_newer_lines():
    dedup = Dedup()
    (holed,), _ = dedup.update(100.0, [typed(CUT, two=True)])
    dedup.update(102.0, [typed("zz top", "Pickle")])
    assert dedup.whole_of(typed(WHOLE, two=True)) is holed
    assert dedup.whole_of(typed(WHOLE, two=True, confidence=0.4)) is None  # a weak reading
    assert dedup.whole_of(typed(WHOLE)) is None  # one row: not the wrapped line


def test_a_name_of_marks_read_with_and_without_them_is_one_line():
    """#686: "[°]: gg wp" in one frame, "[]: gg wp" in the next: stored twice before."""
    for first, second in (("°", "?"), ("?", "°")):
        dedup = Dedup()
        new, _ = dedup.update(100.0, [yap("gg wp", first)])
        for t in range(1, 8):  # the other reading, however often: no new line, no new name
            assert dedup.update(100.0 + t, [yap("gg wp", second)]) == ([], [])
        assert new[0].best.speaker == first  # the name it was stored with
    dedup = Dedup()  # a real name is never the unreadable one
    dedup.update(100.0, [yap("gg", "Bo")])
    assert len(dedup.update(101.0, [yap("gg", "?")])[0]) == 1
    dedup = Dedup()  # nor is a line long gone
    dedup.update(100.0, [yap("gg wp", "°")])
    assert len(dedup.update(120.0, [yap("gg wp", "?")])[0]) == 1


def test_another_short_line_by_an_unreadable_name_is_its_own_line():
    """Punctuation folds away: "?" and "^^", "<3" and ":3" are not the same words."""
    for first, second in (("?", "^^"), ("<3", ":3")):
        dedup = Dedup()
        dedup.update(100.0, [yap(first, "°")])
        assert texts(dedup.update(103.0, [yap(second, "?")])[0]) == [second]
    dedup = Dedup()  # two rows of one frame are two lines: only one is the stored one
    dedup.update(100.0, [yap("gg", "°")])
    assert len(dedup.update(101.0, [yap("gg", "?"), yap("gg", "?")])[0]) == 1


# --- one chat row read differently from read to read is one line (#887) ---------------------
def row(text, n, speaker="uwu", confidence=0.99, kind="message", channel="group"):
    """A reading standing in row n of the chat box."""
    box = Region(170, 700 + 60 * n, 500, 40)
    return ChatLine(kind, channel, text, confidence, box, speaker=speaker, head=box)


@pytest.mark.parametrize("channel", ["team", "match", "group"])
def test_four_readings_of_one_kaomoji_row_are_one_line_with_the_best_read(channel):
    """The table flip was read "(I)", "()l", "TITI"... within seconds, too far apart to be
    one line by their text: stored four times. The row never moved, so it is one line."""
    above = row("nice one", 0, "Pip", channel="match")
    reads = [("(I)", 0.68), ("()l", 0.66), ("TITI", 0.65), ("(°°)~", 0.69), ("()", 0.97)]
    dedup, stored, improved = Dedup(), [], []
    for t, (text, confidence) in enumerate(reads):
        flip = row(text, 1, "uwu", confidence, channel=channel)
        new, better = dedup.update(float(t), [above, flip])
        stored += new
        improved += better
    assert texts(stored) == ["nice one", "()"]  # the good reading is what it says now
    assert stored[1] in improved and stored[1].best.channel == channel
    assert stored[1].total() == 5


def test_hello_twice_by_the_same_player_stays_two_lines():
    """#654: a real repeat arrives in the row below, the first one still above it. Also when
    the second one is read weakly."""
    hello = [row("Hello!", n, "Bo", kind="comms", channel="team") for n in range(3)]
    dedup = Dedup()
    assert len(dedup.update(0.0, hello[:1])[0]) == 1
    assert len(dedup.update(1.0, [hello[0], replace(hello[1], confidence=0.7)])[0]) == 1
    assert len(dedup.update(2.0, hello)[0]) == 1
    assert texts(dedup.recent) == ["Hello!"] * 3


def test_a_new_line_in_the_row_of_a_weak_one_that_moved_up_is_its_own_line():
    """A full box scrolls: the new line stands where the weak one stood a second ago."""
    box = [row(f"line {n}", n, "Bo") for n in range(3)]
    weak = row("hmm (I)", 3, "Cy", 0.7)
    dedup = Dedup()
    dedup.update(0.0, [*box, weak])
    up = [replace(line, box=row("", n).box, head=row("", n).box)
          for n, line in enumerate([*box[1:], weak])]  # fmt: skip
    new, _ = dedup.update(1.0, [*up, row("so true", 3, "Di", 0.8)])
    assert texts(new) == ["so true"]
    # ...and in a frame that reads every line another way nothing shows the box stood still:
    # the new line is never taken for the weak one that stood in its row
    dedup = Dedup()
    dedup.update(0.0, [row("first one here", 2, "Bo", 0.7), weak])
    misread = [row("xx TITI ww", 2, "Gy", 0.7), row("so true", 3, "Di", 0.8)]
    assert "so true" in texts(dedup.update(1.0, misread)[0])


def test_only_a_fresh_weak_row_takes_another_reading():
    dedup = Dedup()
    dedup.update(0.0, [row("(I)", 0, confidence=0.68)])
    assert dedup.update(2.0, [row("()l", 0, confidence=0.7)])[0] == []  # the same row, again
    # alone in the box, nothing shows it stood still: another name's line is another line
    lone = Dedup()
    lone.update(0.0, [row("(I)", 0, "Cy", 0.68)])
    assert texts(lone.update(2.0, [row("gg", 0, "Bo")])[0]) == ["gg"]
    assert [y.best.speaker for y in lone.recent] == ["Cy", "Bo"]
    # faded since: the next line in that spot is somebody else's
    assert texts(dedup.update(9.0, [row("anyone here", 0, "Bo", 0.7)])[0]) == ["anyone here"]
    # two good readings that differ are two lines, wherever they stand
    dedup = Dedup()
    dedup.update(0.0, [row("nice", 0, "Bo")])
    assert texts(dedup.update(1.0, [row("well played all", 0, "Cy")])[0]) == ["well played all"]
    # a callout and a typed line are never one row
    dedup = Dedup()
    dedup.update(0.0, [row("(I)", 0, confidence=0.68)])
    assert len(dedup.update(1.0, [row("Hello!", 0, "Bo", 0.7, kind="comms")])[0]) == 1


def test_in_an_opened_chat_the_row_is_the_same_line_however_old():
    """Nothing fades while the chat is open: the incident's four reads were 19 s apart."""
    prompt = ChatLine("input", "unknown", "[Group]", 0.99, Region(110, 900, 170, 40))
    dedup, stored = Dedup(), []
    for t, text in [(0.0, "(I)"), (5.0, "()l"), (10.0, "TITI"), (15.0, "(°°)~"), (19.0, "(I)")]:
        stored += dedup.update(t, [row(text, 0, confidence=0.68), prompt])[0]
    assert len(stored) == 1 and stored[0].total() == 5
