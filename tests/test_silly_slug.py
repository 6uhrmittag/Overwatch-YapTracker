"""Slug diary (#912): one page per match, one request at most, never the result. Since #972
with some lines of other players, never their names."""

import asyncio
import json

import pytest

from silly_rig import DUO, ME
from test_silly_lab import words
from yaptracker import ai_translate, config, runtime
from yaptracker.later import Backlog
from yaptracker.silly import _lab, slug
from yaptracker.silly._ai import OtherLine, OwnLine


@pytest.fixture
def sent(monkeypatch):
    bodies = []

    def send(req, timeout):
        bodies.append(req.data.decode())
        return {"choices": [{"message": {"content": "dear diary.\n i met a bus. "}}]}

    monkeypatch.setattr(ai_translate, "_open", send)
    config.save_openrouter_key("k")
    return bodies


def test_the_slugs_own_page():
    page = slug.house(7, "Ilios", 9, ["omw with snacks"])
    assert page.startswith("dear diary.") and "ilios" in page and "omw with snacks" in page
    assert page == slug.house(7, "Ilios", 9, ["omw with snacks"])
    assert "a place" in slug.house(7, None, 0, [])


def test_only_tonights_pages_count(rig):
    now = rig.lab("slug").now
    today = {"match": 1, "day": slug.days.day_of(now), "at": now, "text": "x"}
    old = {"match": 0, "day": "2020-01-01", "at": 0, "text": "x"}
    assert slug.tonight([old, today, "junk"], now) == [today]
    assert slug.tonight(None, now) == []
    assert slug.diary([today, {"match": 2}, old, "junk"]) == [old, today]


async def test_older_evenings_stay_in_the_diary(rig):
    """#969: the evening's first page used to erase every older one."""
    old = {"match": 900, "day": "2020-01-01", "at": 5.0, "text": "dear diary. an old leaf.",
           "asked": False}  # fmt: skip
    rig.lab("slug").save({"pages": [old]})
    match = rig.start(ago=305)
    rig.end()
    async with rig.live("slug") as user:
        await user.should_see("page 1 of 1 tonight", retries=60)
        assert "an old leaf" not in words(user)
        elsewhere = {**old, "match": 901, "at": 6.0}  # another window wrote one meanwhile
        saved = rig.lab("slug").state["pages"]
        rig.lab("slug").save({"pages": [*saved, elsewhere]})
        rig.start(ago=125)
        rig.end()
        await user.should_see("page 2 of 2 tonight", retries=60)
    saved = rig.lab("slug").state["pages"]
    assert [p["match"] for p in saved] == [900, 901, match, match + 1]


def test_an_answer_that_isnt_fit_leaves_the_house_page():
    assert slug.tidy(" a\n\nb ") == "a b" and slug.tidy("") == ""
    assert slug.tidy("leaf " * 200) == "" and slug.tidy("his snack was mine.") == ""
    assert slug.tidy("the theme was here. they typed.") != ""  # whole words only


def test_the_last_sentence_gets_the_big_finish():
    assert slug.ending("dear diary. a bus! i ate it.") == ("dear diary. a bus!", "i ate it.")
    assert slug.ending("") == ("", "")


async def sees(user, page: str) -> None:
    for part in slug.ending(page):
        await user.should_see(part, retries=60)


async def test_she_sleeps_in_a_match(rig):
    rig.start()
    async with rig.live("slug") as user:
        await user.should_see(slug.WAITING)


@pytest.mark.parametrize("outcome", ["victory", "defeat"])
async def test_house_page_without_a_key_whatever_the_result(rig, outcome):
    match = rig.start(ago=305)
    rig.say(ME, "omw with snacks")
    rig.end(outcome)
    async with rig.live("slug") as user:
        await sees(user, slug.house(match, "Ilios", 5, ["omw with snacks"]))
        await user.should_see("page 1 of 1 tonight")
        user.find(marker="slug-copy").click()


async def test_one_request_per_match_without_the_result(rig, sent):
    rig.start()
    rig.say(ME, "omw with snacks", ago=60)
    rig.say(DUO, "zero snacks here", ago=50)
    rig.say("tortillaTank", "a strangers words", ago=40)
    rig.say("gremlin.exe", "gg ez tank diff", ago=30)  # about the result and somebody's play
    rig.say("gremlin.exe", "tortillaTank where are you", ago=20)  # a name in it
    rig.say("gremlin.exe", "Group up!", hero="Ana", ago=15)  # a callout, nobody typed it
    rude = rig.say("gremlin.exe", "a marked line", ago=10)
    rig.store.set_flag(rude, "manual")
    rig.end("defeat")
    async with rig.live("slug") as user:
        await sees(user, "dear diary. i met a bus.")
        _lab.switch("slug", False)
        await asyncio.sleep(1.2)
        _lab.switch("slug", True)  # built again: the page is there, nothing is asked again
        await sees(user, "dear diary. i met a bus.")
    assert len(sent) == 1
    asked = json.loads(sent[0])["messages"][1]["content"]
    assert "the big one: omw with snacks" in asked  # as the page says it (#979)
    assert "the other big one: zero snacks here" in asked
    nickname = slug.named(1, [OtherLine("other 1", "x")])[0].who  # the match is the first
    assert nickname in slug.STRANGERS and f"{nickname}: a strangers words" in asked  # #972
    assert "Ilios" in asked and "other 1" not in asked and "stranger" not in asked.replace(
        "a strangers words", "").replace("strangers.", "")  # fmt: skip
    for bad in ("defeat", "tortillaTank", "gremlin", ME, DUO, "diff", "where are you",
                "Group up", "a marked line"):  # fmt: skip
        assert bad not in asked


async def test_a_failed_request_leaves_the_house_page(rig):
    config.save_openrouter_key("k")  # the tests are offline (conftest)
    match = rig.start(ago=305)
    rig.say(ME, "omw")
    rig.end()
    async with rig.live("slug") as user:
        await sees(user, slug.house(match, "Ilios", 5, ["omw"]))


async def test_flip_back_through_tonight(rig):
    first = rig.start("Busan", ago=905)
    rig.end(ago=305)
    async with rig.live("slug") as user:
        await sees(user, slug.house(first, "Busan", 10, []))
        rig.start("Ilios", ago=125)
        rig.end(ago=5)
        await user.should_see("page 2 of 2 tonight", retries=60)
        assert "ilios" in words(user)
        user.find(marker="slug-older").click()
        await sees(user, slug.house(first, "Busan", 10, []))
        user.find(marker="slug-newer").click()
        await user.should_see("page 2 of 2 tonight")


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
    async with rig.live("slug") as user:
        await user.should_see(slug.READING)
        rig.say(ME, "omw", ago=20)
        reader.done = True
        await sees(user, slug.house(match, "Ilios", 5, ["omw"]))


def test_a_missed_map_gets_a_moment(rig):
    rig.start(map_name=None)
    rig.end(ago=5)
    assert not slug.settled(rig.lab("slug"))
    rig.end(ago=25)
    assert slug.settled(rig.lab("slug"))


def test_last_nights_match_gets_no_page_today(rig):
    rig.start(ago=2 * 86400)
    rig.end(ago=2 * 86400 - 600)
    assert not slug.settled(rig.lab("slug"))


async def test_without_a_typed_line_the_ai_isnt_asked(rig, sent):
    match = rig.start(ago=305)
    rig.say("tortillaTank", "Hello!", hero="Ana")
    rig.say("tortillaTank", "gg ez")
    rig.end()
    async with rig.live("slug") as user:
        await sees(user, slug.house(match, "Ilios", 5, []))
    assert sent == []


async def test_the_house_page_may_quote_a_stranger_and_nothing_leaves(rig):
    """#972, without a key."""
    match = rig.start(ago=305)
    rig.say("tortillaTank", "who put a boat here")
    rig.say("tortillaTank", "boat diff")
    rig.end()
    page = slug.house(match, "Ilios", 5, [], ["who put a boat here"])
    assert '"who put a boat here"' in page and "tortillaTank" not in page
    async with rig.live("slug") as user:
        await sees(user, page)


def test_lines_about_the_result_or_somebodys_play_are_no_diary_material():
    for touchy in ("gg ez", "tank diff", "we lost because of dps", "nice win", "EZZZ",
                   "wir haben verloren", "report mercy"):  # fmt: skip
        assert not slug.calm(touchy), touchy
    for fine in ("WAHOOOO", "ich bin die t\u00fcr", "the boat is the best player", "gg wp"):
        assert slug.calm(fine), fine


def test_a_page_with_the_result_or_a_label_in_it_isnt_shown():
    assert slug.tidy("dear diary. we won. i ate a leaf.") == ""
    assert slug.tidy("dear diary. other 1 typed hi. i ate a leaf.") == ""
    assert slug.tidy("dear diary. the wind was nice. i ate a leaf.") != ""
    quoted = 'dear diary. a loud one typed "he is behind the bus". i ate a leaf.'
    assert slug.tidy(quoted) == quoted  # a quoted line may say he
    assert not slug.calm("who wins this") and slug.calm("he is behind the bus")


def test_the_lines_of_a_long_match_are_spread_and_strangers_get_numbers(rig):
    match = rig.start()
    for n in range(9):
        rig.say("tortillaTank" if n % 2 else "gremlin.exe", f"stranger line {n}", ago=100 - n)
        rig.say(ME if n % 2 else DUO, f"own line {n}", ago=99.5 - n)
    lines = rig.lab("slug").chat_lines(match)
    assert [(line.who, line.text) for line in lines] == [
        ("other 1", "stranger line 0"), ("crew", "own line 0"), ("other 1", "stranger line 4"),
        ("crew", "own line 4"), ("other 1", "stranger line 8"), ("crew", "own line 8"),
    ]  # fmt: skip
    assert all(line.who != "other 2" for line in lines)  # tortillaTank wrote, but wasn't picked


def test_every_quoted_line_gets_its_real_writer():
    """#979: the AI gave your second line to a stranger it made up."""
    said = [["the big one", "haaaappy pewpew :3"], ["the big one", "ouch"],
            ["the other big one", "moin"], ["a loud one", "WAHOOOO"]]  # fmt: skip
    page = (
        'dear diary. a loud one typed "haaaappy pewpew :3" and somebody far away typed "ouch". '
        'a tall one typed "moin". the big one typed "WAHOOOO". i ate a leaf.'
    )
    assert slug.credit(page, said) == (
        'dear diary. the big one typed "haaaappy pewpew :3" and then "ouch". the other big one '
        'typed "moin". a loud one typed "WAHOOOO". i ate a leaf.')  # fmt: skip
    fine = 'dear diary. i ate a leaf and a loud one typed "wahoooo". the big one typed "ouch".'
    assert slug.credit(fine, said) == fine
    assert slug.credit('a tall one typed "made up".', said) == 'a tall one typed "made up".'
    assert slug.credit("", said) == "" and slug.credit(fine, []) == fine
    place = 'dear diary. we went to a bridge where somebody typed "ouch". i ate a leaf.'
    assert slug.credit(place, said) == place  # no writer at the start of a part: left alone
    short = [["the big one", "gg all"], ["a tall one", "gg"]]
    assert slug.credit('a tall one typed "gg".', short) == 'a tall one typed "gg".'
    assert slug.credit('a tall one typed "gg all".', short) == 'the big one typed "gg all".'
    part = [["the big one", "lolol what"], ["a quiet one", "lol nice lamp"]]
    assert slug.credit('a quiet one typed "lol".', part) == 'a quiet one typed "lol".'
    for nickname in slug.STRANGERS:  # every nickname is seen as a writer, the long ones too
        wrong = f'dear diary. {nickname} typed "ouch". i ate a leaf.'
        assert slug.credit(wrong, said) == 'dear diary. the big one typed "ouch". i ate a leaf.'


def test_your_misread_name_is_still_you(rig):
    """As Live decides who is "you": not a stranger because one letter was read wrong."""
    match = rig.start()
    rig.store.add_message(ts=rig.lab("slug").now - 5, channel="match", text="ouch",
                          speaker_raw="NoodleB0nk", match_id=match)  # fmt: skip
    rig.say("tortillaTank", "hi", ago=1)
    lines = rig.lab("slug").chat_lines(match)
    assert [(line.who, line.text) for line in lines] == [("you", "ouch"), ("other 1", "hi")]


def test_every_stranger_keeps_one_nickname_for_the_match():
    """#988: given by the app, so the AI has no label to leak."""
    lines = [OtherLine("other 1", "a"), OwnLine("you", "b"), OtherLine("other 2", "c"),
             OtherLine("other 1", "d"), OwnLine("crew", "e")]  # fmt: skip
    who = [line.who for line in slug.named(7, lines)]
    assert who[1] == "the big one" and who[4] == "the other big one"
    assert who[0] == who[3] != who[2] and {who[0], who[2]} <= set(slug.STRANGERS)
    assert who == [line.who for line in slug.named(7, lines)]
    many = [OtherLine(f"other {n}", "x") for n in range(1, 15)]
    assert len(slug.named(7, many)) == 14  # more strangers than nicknames: some share one


def test_a_long_last_sentence_gets_no_big_finish():
    long = "dear diary. a slug could never say a word that long without running out of wet at all."
    assert slug.ending(long) == (long, "")


def test_a_line_without_a_speaker_is_nobodys(rig):
    config.save_identity([ME, " "], [DUO])  # a name that cleans to nothing
    match = rig.start()
    rig.store.add_message(ts=rig.lab("slug").now - 5, channel="match", text="whose line is this",
                          speaker_raw="", match_id=match)  # fmt: skip
    assert rig.lab("slug").chat_lines(match) == [] and rig.lab("slug").own_lines(match) == []


def test_a_page_is_never_long():
    sentence = "the big one typed omw and i moved a bit. "
    page = slug.tidy(sentence * 7)
    assert len(page) <= slug.LONGEST and page.endswith("bit.")
    words = slug.tidy("leaf " * 60)
    assert len(words) <= slug.LONGEST and words.endswith("leaf...")
    assert slug.tidy(sentence * 20) == ""  # no page at all: the house page
    for match in range(60):
        house = slug.house(match, "Watchpoint: Gibraltar", 14, ["x" * 60])
        assert len(house) <= slug.LONGEST


def _page(match: int, day: str, at: float, text: str) -> dict:
    return {"match": match, "day": day, "at": at, "text": text, "asked": False}


async def test_the_diary_tab_shows_every_evening_newest_first(rig):
    """#970"""
    first = rig.start("Busan", ago=905)
    rig.end(ago=305)
    now = rig.lab("slug").now
    today = slug.days.day_of(now)
    rig.lab("slug").save({"pages": [
        _page(900, "2026-11-03", 1793700000.0, "dear diary. an old bridge. i ate a leaf."),
        _page(first, today, now - 300, "dear diary. busan was wet. i ate moss."),
    ]})  # fmt: skip
    async with rig.live("slug") as user:
        user.find(marker="nav-lab-slug").click()
        await user.should_see("2 pages from 2 evenings")
        (book,) = user.find(marker="slug-book").elements
        order = [" ".join(child._markers) for child in book.default_slot.children]
        assert order == [f"slug-day-{today}", f"slug-leaf-{first}", "slug-day-2026-11-03",
                         "slug-leaf-900"]  # fmt: skip
        said = words(user)
        assert "Tuesday, Nov 3 2026" in said and "an old bridge." in said
        assert "Busan \u00b7" in said  # the map of a match the database knows
        user.find(marker="slug-copy-900").click()


async def test_an_empty_diary_says_what_will_come(rig):
    async with rig.live("slug") as user:
        user.find(marker="nav-lab-slug").click()
        await user.should_see(slug.NO_PAGES)
        assert not config.silly_crashed()


async def test_a_long_diary_comes_in_steps(rig):
    pages = [_page(n, "2026-11-03", 1793700000.0 + n, f"dear diary. leaf number {n}.")
             for n in range(slug.STEP + 5)]  # fmt: skip
    rig.lab("slug").save({"pages": pages})
    async with rig.live("slug") as user:
        user.find(marker="nav-lab-slug").click()
        await user.should_see(f"leaf number {slug.STEP + 4}.")
        await user.should_not_see("leaf number 4.")
        await user.should_see("Show 5 more")
        user.find(marker="slug-more").click()
        await user.should_see("leaf number 4.")
        await user.should_not_see("Show 5 more")


# A quoted line follows the line as it is stored now (#1139).


async def test_a_new_page_keeps_the_ids_of_the_lines_it_may_quote_and_sends_none(rig, sent):
    rig.start()
    rig.say("tortillaTank", "filler", ago=90)  # ids that are no page numbers or minutes
    mine = rig.say(ME, "omw with snaks", ago=60)
    theirs = rig.say("gremlin.exe", "a strangers words", ago=40)
    rig.end()
    async with rig.live("slug") as user:
        await sees(user, "dear diary. i met a bus.")  # the answer is in: the ids stay
    (page,) = rig.lab("slug").state["pages"]
    assert [q for q in page["quoted"] if q[0] in (mine, theirs)] == [
        [mine, "omw with snaks"], [theirs, "a strangers words"]]  # fmt: skip
    (body,) = sent
    lines = json.loads(body)["messages"][1]["content"].split("Lines:\n")[1].splitlines()
    assert lines[1] == "the big one: omw with snaks" and len(lines) == 3
    assert all(":" in line and not any(c.isdigit() for c in line) for line in lines)
    assert "quoted" not in body


def quoting(match: int, line: str, ids: list | None = None) -> dict:
    page = _page(match, "2026-12-30", 5.0, f'dear diary. the big one typed "{line}". i hid.')
    return page if ids is None else {**page, "quoted": ids}


def test_a_quote_shows_the_line_as_it_is_stored_now(rig):
    match = rig.start()
    line = rig.say(ME, "omw with snaks")
    other = rig.say(DUO, "zero snacks here")
    read = rig.lab("slug").read
    ids = [[line, "omw with snaks"], [other, "zero snacks here"]]
    page = quoting(match, "Omw with snaks.", ids)
    assert slug.quoted_now(page, read) == page["text"]
    rig.store.edit_message(line, "omw with snacks", 9.0)
    assert slug.quoted_now(page, read) == 'dear diary. the big one typed "omw with snacks". i hid.'
    assert page["text"].count("snaks") == 1, "the page itself is kept as she wrote it"
    rig.store.set_flag(line, "manual")  # a flagged or a deleted line: the quote stays as it was,
    assert slug.quoted_now(page, read) == page["text"]  # and so stays out of a video
    rig.store.set_flag(line, None)
    rig.store.delete_message(line, 10.0)
    assert slug.quoted_now(page, read) == page["text"]


def test_a_quote_is_left_alone_when_it_isnt_sure_which_line_it_is(rig):
    match = rig.start()
    one, two = rig.say(ME, "beep"), rig.say(DUO, "beep")
    rig.store.edit_message(one, "boop", 9.0)
    read = rig.lab("slug").read
    twice = quoting(match, "beep", [[one, "beep"], [two, "beep"]])
    assert slug.quoted_now(twice, read) == twice["text"]
    rig.store.edit_message(two, 'she said "hi"', 9.0)  # a quote mark would cut the quote
    alone = quoting(match, "beep", [[two, "beep"]])
    assert slug.quoted_now(alone, read) == alone["text"]
    assert slug.quoted_now(quoting(match, "never typed", [[two, "beep"]]), read).count("never")


def test_an_old_page_without_ids_finds_its_line_by_the_first_reading(rig):
    match = rig.start()
    line = rig.say(ME, "omw with snaks")
    read = rig.lab("slug").read
    page = quoting(match, "omw with snaks")
    assert slug.quoted_now(page, read) == page["text"]  # the line still says it
    rig.store.edit_message(line, "omw with snacks", 9.0)
    assert '"omw with snacks"' in slug.quoted_now(page, read)
    elsewhere = quoting(match + 1, "omw with snaks")  # only lines of her own match
    assert slug.quoted_now(elsewhere, read) == elsewhere["text"]
    rig.store.edit_message(rig.say(DUO, "omw with snaks"), "something else", 9.0)
    assert slug.quoted_now(page, read) == page["text"], "two lines fit: not sure, left alone"


def test_a_quote_never_becomes_another_lines_or_one_about_the_result(rig):
    match = rig.start()
    gone = rig.say(ME, "beep")
    rig.store.delete_message(gone, 9.0)  # the line she quoted is deleted,
    rig.store.edit_message(rig.say(DUO, "beep"), "boop", 9.0)  # another one read the same
    read = rig.lab("slug").read
    page = quoting(match, "beep")
    assert slug.quoted_now(page, read) == page["text"]
    line = rig.say(ME, "we iost the snacks")
    rig.store.edit_message(line, "we lost the snacks", 9.0)
    was = "we iost the snacks"
    for about in (quoting(match, was), quoting(match, was, [[line, was]])):
        assert slug.quoted_now(about, read) == about["text"]


async def test_the_diary_shows_a_fixed_line_in_its_quote(rig, monkeypatch):
    match = rig.start(ago=905)
    line = rig.say(ME, "omw with snaks")
    rig.end(ago=305)
    lab = rig.lab("slug")
    page = quoting(match, "omw with snaks", [[line, "omw with snaks"]])
    lab.save({"pages": [{**page, "day": slug.days.day_of(lab.now), "at": lab.now - 300}]})
    rig.store.edit_message(line, "omw with snacks", 9.0)
    copied = []
    async with rig.live("slug") as user:
        await user.should_see('dear diary. the big one typed "omw with snacks".', retries=60)
        user.find(marker="nav-lab-slug").click()
        await user.should_see("1 page from 1 evening")
        assert '"omw with snacks"' in words(user) and "snaks" not in words(user)
        monkeypatch.setattr(slug.ui.clipboard, "write", copied.append)
        user.find(marker=f"slug-copy-{match}").click()
        await user.should_see("Page copied.")
    assert copied and '"omw with snacks"' in copied[0]
