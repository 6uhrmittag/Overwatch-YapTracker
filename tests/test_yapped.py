"""YAPPED (#705): every number on a slide comes from a query that is tested here."""

import time
from dataclasses import replace
from types import SimpleNamespace

import pytest

from yaptracker import yapped
from yaptracker.store.repo import Store

EVENING = time.mktime((2026, 10, 1, 21, 0, 0, 0, 0, -1))
DAY = 86400


@pytest.fixture
def db(tmp_path):
    store = Store.open(tmp_path / "yaptracker.db", tmp_path / "backups")
    store.path = tmp_path / "yaptracker.db"
    yield store
    store.close()


def match(store, start, outcome=None, map_name=None, mine=0, ended=True):
    """A match with `mine` typed yaps of mine, one every 10 s."""
    session = store.start_session(start)
    match_id = store.start_match(session, start, "heroselect", None, map_name)
    for n in range(mine):
        say(store, start + 10 * (n + 1), f"yap number {n}", match_id)
    if ended:
        store.end_match(match_id, start + 600, outcome)
    return match_id


def say(store, ts, text, match_id=None, role="me", who="Marv", hero=None, channel="match",
        player=None):  # fmt: skip
    return store.add_message(ts=ts, channel="team" if hero else channel, text=text, hero=hero,
                             speaker_raw=who, role=role, match_id=match_id,
                             player_id=player)  # fmt: skip


def test_an_empty_database_gives_zeros_not_errors(db):
    y = yapped.compute(db.path, 2026)
    assert (y.first_day, y.days_tracked, y.evenings, y.my_typed) == (None, 0, 0, 0)
    assert (y.my_rank, y.my_top_percent, y.top_words, y.latest_clock) == (0, 100.0, (), None)
    assert (y.top_hero, y.cursed_map, y.chatty, y.peak_share, y.night_share) == (
        None, None, (0, 0), 0.0, 0.0)  # fmt: skip


def test_days_end_at_five_and_other_years_stay_out(db):
    say(db, EVENING, "hello there")
    say(db, EVENING + 5 * 3600, "still the same evening at 02:00")  # Oct 2, 02:00
    say(db, EVENING + 2 * DAY, "two days later")
    say(db, EVENING - 300 * DAY, "last year")
    y = yapped.compute(db.path, 2026)
    assert (y.first_day, y.last_day, y.days_tracked, y.evenings) == (
        "2026-10-01", "2026-10-03", 3, 2)  # fmt: skip
    assert y.my_typed == 3
    assert yapped.compute(db.path, 2025).my_typed == 1


def test_typed_yaps_only_count_what_i_wrote_and_is_not_deleted(db):
    played = match(db, EVENING, "victory", mine=2)
    say(db, EVENING + 50, "Hello!", played, hero="Lúcio")  # the wheel: not typed
    say(db, EVENING + 60, "You endorsed PixelPanda!", played, role=None, channel="system")
    say(db, EVENING + 70, "gg wp", played, role="crew", who="Void")
    gone = say(db, EVENING + 80, "oops", played)
    db.delete_message(gone, EVENING + 81)
    match(db, EVENING + 1000)  # no line, no result: never played
    y = yapped.compute(db.path, 2026)
    assert (y.my_typed, y.my_words, y.my_wheel, y.my_typed_matches) == (2, 6, 1, 1)
    assert (y.played_matches, y.decided_matches, y.victories) == (1, 1, 1)


def test_my_rank_among_everybody_who_typed(db):
    played = match(db, EVENING, mine=3)
    panda = db.add_player("PixelPanda", EVENING)
    for n in range(5):  # one player under two readings of the name is one speaker
        who = "PixelPanda" if n else "PixelPonda"
        say(db, EVENING + n, "hi", played, role=None, who=who, player=panda)
    for n in range(8):
        say(db, EVENING + n, "x", played, role=None, who=f"Stranger{n}")
    y = yapped.compute(db.path, 2026)
    assert (y.speakers, y.my_rank, y.my_top_percent) == (10, 2, 20.0)


def test_the_share_word_is_nobodys_name(db):
    """A name typed a lot must not get on the share picture as the top word."""
    friend = db.add_player("Biscuit", 0)
    for n in range(6):
        say(db, EVENING + n, "biscuit biscuit SaltShaker hehe")
    say(db, EVENING + 50, "hi", role=None, who="saltshaker", player=friend)
    y = yapped.compute(db.path, 2026)
    assert [word for word, _ in y.top_words][:2] == ["biscuit", "hehe"]
    assert y.share_word == ("hehe", 6)
    db.add_alias(friend, "Hehe")
    assert yapped.compute(db.path, 2026).share_word is None


def test_top_percent_never_shows_zero():
    assert yapped.Yapped(2026, my_rank=1, speakers=5000).my_top_percent == 0.1


def test_word_of_the_year():
    top = yapped.top_words([
        "uwu the uwuuu and UwU", "gg", "gg you", "GG [icon:thumbs-up] a", "don't", "nice nice",
        "nice",
    ])  # fmt: skip
    # "uwuuu" is "uwu"; "gg" counts though its key is one letter; stop words, "a", icons don't
    assert top == (("gg", 3), ("nice", 3), ("uwu", 3))  # equal: the word in more yaps first
    assert yapped.top_words(["the and you", "a i"]) == ()
    assert yapped.top_words(["hehe hehehe hehehe"]) == (("hehehe", 2), ("hehe", 1))
    assert yapped.top_words(["b c a"], limit=2) == ()  # one letter: no word


def test_equal_words_the_one_in_more_yaps_wins():
    assert yapped.top_words(["lol lol", "kek", "kek"])[0] == ("kek", 2)


def test_the_yap_clock(db):
    at = lambda h, m=0: time.mktime((2026, 10, 1, h, m, 0, 0, 0, -1))  # noqa: E731
    for hour in (20, 21, 21, 22, 22, 23):
        say(db, at(hour, 5), "yap")
    y = yapped.compute(db.path, 2026)
    assert (y.hours[21], y.peak_hour, y.latest_clock) == (2, 22, "23:05")  # a tie: the later
    assert (y.peak_share, y.night_share) == (pytest.approx(2 / 6), pytest.approx(1 / 6))
    say(db, at(23, 59) + 95 * 60, "one more")  # 01:34 beats 23:05: it's later in the night
    assert yapped.compute(db.path, 2026).latest_clock == "01:34"


def test_hello_and_who_said_it_back(db):
    one = match(db, EVENING)
    say(db, EVENING + 10, "Hello! [icon:wave]", one, hero="Lúcio")
    say(db, EVENING + 15, "Hello!", one, role=None, who="TofuTank", hero="Mei")  # answered
    say(db, EVENING + 100, "Hallo!", one, hero="Lúcio")
    say(db, EVENING + 105, "heyyy lucio", one, role=None, who="MoiraLisa")  # typed counts too
    say(db, EVENING + 200, "Hello!", one, hero="Lúcio")
    say(db, EVENING + 230, "Hello!", one, role=None, who="TofuTank", hero="Mei")  # too late
    say(db, EVENING + 300, "Hello!", one, hero="Lúcio")
    say(db, EVENING + 301, "hey you", one)  # my own typed hey is no answer
    say(db, EVENING + 400, "Thanks!", one, hero="Lúcio")  # not a hello
    two = match(db, EVENING + 1000)
    say(db, EVENING + 1010, "Hello!", two, hero="Lúcio")
    say(db, EVENING + 1012, "hi", one, role=None, who="TofuTank")  # another match
    y = yapped.compute(db.path, 2026)
    assert (y.my_hellos, y.hello_answered, y.hello_unanswered) == (5, 2, 3)


def test_my_hero_is_a_known_hero(db):
    for n, hero in enumerate(["Lúcio", "Lucio", "Lúcio", "Mei", "Mei", "ucio wants", "xx"]):
        say(db, EVENING + n, "Thanks!", hero=hero)
    say(db, EVENING + 50, "Thanks!", role="crew", who="Void", hero="Mei")
    y = yapped.compute(db.path, 2026)
    assert (y.top_hero, y.top_hero_lines) == ("Lúcio", 3)
    assert y.hero_lines >= 5  # the misread ones only if the game lists still know them


def test_maps_crowned_cursed_and_lucky(db):
    start = EVENING
    for name, wins, losses, unknown in (("KING'S ROW", 2, 7, 3), ("ILIOS", 7, 1, 0),
                                        ("RIALTO", 4, 4, 0), ("OASIS", 0, 3, 0)):  # fmt: skip
        for outcome in ["victory"] * wins + ["defeat"] * losses + [None] * unknown:
            start += 1000
            say(db, start + 5, "glhf", match(db, start, outcome, name))
    say(db, start + 2000, "no map", match(db, start + 2000, "victory"))
    say(db, start + 3000, "never ended", match(db, start + 3000, None, "HAVANA", ended=False))
    y = yapped.compute(db.path, 2026)
    assert y.matches_with_map == 32
    assert y.top_maps == (("King's Row", 12), ("Ilios", 8), ("Rialto", 8))
    assert y.cursed_map == ("King's Row", 2, 9)  # Oasis is worse, but 3 matches say nothing
    assert y.lucky_map == ("Ilios", 7, 8)


def test_win_rate_chatty_against_quiet(db):
    start = EVENING
    for mine, outcome in ((0, "victory"), (1, "victory"), (2, "defeat"), (5, "defeat"),
                          (9, "victory"), (9, None)):  # fmt: skip
        start += 1000
        match(db, start, outcome, mine=mine)
    y = yapped.compute(db.path, 2026)
    assert y.yap_median == 2  # the match without a result is in no win rate
    assert (y.chatty, y.quiet) == ((2, 1), (3, 2))


def test_a_data_folder_with_odd_letters_in_its_name(tmp_path):
    folder = tmp_path / "Marv #1 100%?"
    store = Store.open(folder / "yaptracker.db", folder / "backups")
    say(store, EVENING, "hello")
    store.close()
    assert yapped.compute(folder / "yaptracker.db", 2026).my_typed == 1


def test_gg_cute_and_capitals():
    for text in ("gg", "GG WP", "ggs all", "ggwp", "nice ggez"):
        assert yapped._GG.search(text), text
    for text in ("egg", "ggplot", "bigger", "g g"):
        assert not yapped._GG.search(text), text
    assert all(yapped.is_cute(t) for t in ("uwu", "UwUuu hi", "ok :3", ">w<", "hehehe"))
    assert not any(yapped.is_cute(t) for t in ("he", "nyan cat", "3:30 left", "lost 2:3"))
    for text in ("PUSH THE CART", "NOOO!!", "SCHEIßE", "NICE [icon:heart]"):
        assert yapped.is_caps(text), text
    for text in ("GG", "Push", "???", "OK 123", "GG [icon:heart]", "你好朋友们"):
        assert not yapped.is_caps(text), text


def test_me_and_the_crew(db):
    played = match(db, EVENING)
    for n, text in enumerate(["first one", "gg", "GG uwu", "WHY ARE WE HERE", "last one :3"]):
        say(db, EVENING + n, text, played)
    say(db, EVENING + 9, "gg outside a match")
    for n in range(4):
        say(db, EVENING + 20 + n, "ggs" if n else "hi", played, role="crew", who="Void")
    say(db, EVENING + 30, "Good game! gg", played, role="crew", who="Void", hero="Ana")  # wheel
    y = yapped.compute(db.path, 2026)
    assert (y.my_gg, y.my_gg_matches, y.crew_typed, y.crew_gg) == (3, 1, 4, 3)
    assert (y.cute_lines, y.caps_lines) == (2, 1)
    ids = [i for (i,) in db._read("SELECT id FROM chat_messages WHERE role = 'me' ORDER BY ts")]
    assert (y.first_yap_id, y.last_yap_id) == (ids[0], ids[-1])


def stranger(db, name, verdict, matches, yaps=1, seen=EVENING):
    """A player with `yaps` typed lines in each of the given matches."""
    player = db.add_player(name, seen)
    db.set_verdict(player, verdict)
    for match_id in matches:
        for n in range(yaps):
            say(db, seen + n, "hi", match_id, role=None, who=name, player=player)
    return player


def test_strangers_reunions_podium_and_the_nope_wall(db):
    m = [match(db, EVENING + 1000 * n) for n in range(4)]
    panda = stranger(db, "PixelPanda", "friend", m[:3])
    tofu = stranger(db, "TofuTank", "friend", m[:3], yaps=2)  # as often, but yaps more
    moira = stranger(db, "MoiraLisa", "fun", m)  # met most, but Besties come first
    stranger(db, "Wallflower", None, m[:1])
    wheel = stranger(db, "WheelOnly", "fun", [])
    say(db, EVENING, "Hello!", m[0], role=None, who="WheelOnly", hero="Mei", player=wheel)
    old = stranger(db, "OldNope", "avoid", m[:1], seen=EVENING - 50)
    new = stranger(db, "NewNope", "avoid", m[:1], seen=EVENING + 50)
    void = stranger(db, "Void", "friend", [])  # the crew is a player too, but no stranger
    say(db, EVENING, "gg", m[0], role="crew", who="Void", player=void)
    stranger(db, "LastYear", "friend", [], seen=EVENING - 400 * DAY)
    lobby = stranger(db, "LobbyOnly", None, [])
    say(db, EVENING, "anyone for a group?", None, role=None, who="LobbyOnly", player=lobby)
    y = yapped.compute(db.path, 2026)
    assert (y.yappers_met, y.returners, y.met_once, y.reunions) == (8, 3, 5, 2 + 2 + 3)
    assert y.verdicts == (("avoid", 2), ("friend", 2), ("fun", 2))
    assert [p.player_id for p in y.podium] == [tofu, panda, moira]  # 2 Besties: Fun fills up
    assert (y.podium[0].name, y.podium[0].together, y.podium[0].yaps) == ("TofuTank", 3, 6)
    assert [p.player_id for p in y.nopes] == [new, old]


def test_three_besties_fill_the_podium_alone(db):
    m = [match(db, EVENING + 1000 * n) for n in range(3)]
    stranger(db, "FunOne", "fun", m)
    for n, name in enumerate(["PixelPanda", "TofuTank", "MoiraLisa"]):
        stranger(db, name, "friend", m[:1], seen=EVENING + n)
    y = yapped.compute(db.path, 2026)
    assert [p.name for p in y.podium] == ["PixelPanda", "TofuTank", "MoiraLisa"]  # met first


def test_the_podium_breaks_ties_by_a_note_then_by_lines_traded(db):
    """#754: nearly everybody is met once. Among equal matches together: a note of yours
    first, then the lines you traded, then the old tie-breaks. More matches still win."""
    m = [match(db, EVENING + 1000 * n, mine=mine) for n, mine in enumerate((1, 2, 0))]
    bob = stranger(db, "BackseatBob", "friend", m[:2])  # 2 matches, no note: still first
    panda = stranger(db, "PixelPanda", "friend", m[2:])  # a note, but nothing traded
    db.set_notes(panda, "\n  healed me through a whole Junkrat ult, then left\r\nsecond line")
    tofu = stranger(db, "TofuTank", "friend", m[1:2], yaps=3)  # 2 traded: I wrote 2 there
    moira = stranger(db, "MoiraLisa", "friend", m[2:], yaps=5)  # most yaps, none traded
    db.set_notes(moira, "  \n\t")  # only blanks: no note
    salt = stranger(db, "SaltShaker", "fun", m, yaps=2)  # a note and 3 matches, but Fun
    db.set_notes(salt, "fun one")
    y = yapped.compute(db.path, 2026)
    assert [p.player_id for p in y.podium] == [bob, panda, tofu]  # before: bob, moira, tofu
    assert [p.note for p in y.podium] == ["", "healed me through a whole\u2026", ""]
    db.set_notes(panda, "")
    y = yapped.compute(db.path, 2026)
    assert [p.player_id for p in y.podium] == [bob, tofu, moira]  # traded, then the most yaps


def test_lines_traded_need_both_sides_in_one_match(db):
    """Per match the smaller of their typed lines and mine, summed: somebody who said one line
    in my loudest match traded 1 line with me there, not all of mine."""
    m = [match(db, EVENING + 1000 * n, mine=mine) for n, mine in enumerate((4, 1, 0))]
    tofu = stranger(db, "TofuTank", "friend", m, yaps=2)
    say(db, EVENING + 30, "Hello!", m[0], role=None, who="TofuTank", hero="Mei", player=tofu)
    say(db, EVENING + 5000, "anyone for a group?", None, role=None, who="TofuTank", player=tofu)
    say(db, EVENING + 5001, "me")  # mine, outside a match too: nothing shared
    quiet = stranger(db, "MoiraLisa", "fun", m[:1])
    conn = yapped.open_read_only(db.path)
    try:
        traded = yapped._traded(yapped._Year(conn, 2026))
    finally:
        conn.close()
    assert traded == {tofu: 2 + 1, quiet: 1}  # min(2, 4) + min(2, 1); I wrote nothing in m[2]


def test_the_first_line_of_a_note():
    assert yapped.note_line(None) == yapped.note_line(" \r\n ") == ""
    assert yapped.note_line("\r\n  met on Ilios \r\nmore") == "met on Ilios"
    long = yapped.note_line("x" * 60)
    assert len(long) == yapped.NOTE_CHARS and long.endswith("\u2026")


def lobby(store, start, people, yaps, outcome=None, map_name=None, ended=True):
    """A match where `people` take turns typing `yaps` lines, one a second."""
    match_id = match(store, start, outcome, map_name, ended=ended)
    for n in range(yaps):
        say(store, start + 1 + n, f"yap {n}", match_id, role=None, who=people[n % len(people)])
    return match_id


def test_the_loudest_match(db):
    assert yapped.compute(db.path, 2026).loudest is None
    played = lobby(db, EVENING, ("PixelPanda", "TofuTank"), 20, "victory", "ILIOS")
    y = yapped.compute(db.path, 2026).loudest
    assert (y.match_id, y.yaps, y.yappers, y.minutes, y.outcome, y.map) == (
        played, 20, 2, 10.0, "victory", "Ilios")  # fmt: skip
    assert len(y.line_ids) == 20 and list(y.line_ids) == sorted(y.line_ids)
    open_one = lobby(db, EVENING + 5000, ("PixelPanda", "TofuTank", "SaltShaker"), 20, ended=False)
    y = yapped.compute(db.path, 2026).loudest
    assert (y.match_id, y.minutes, y.map) == (open_one, None, None)


def test_the_loudest_match_is_where_the_most_people_typed(db):
    """#754: two people with 60 yaps for each other lose to six with 30 between them. You and
    your crew count; the wheel and the game's own rows don't."""
    two = lobby(db, EVENING, ("PixelPanda", "TofuTank"), 60)
    for n, who in enumerate(("SaltShaker", "BackseatBob", "MoiraLisa", "RageQuitRon")):
        say(db, EVENING + 100 + n, "Hello!", two, role=None, who=who, hero="Mei")
        say(db, EVENING + 110 + n, f"You endorsed {who}!", two, role=None, who=who,
            channel="system")  # fmt: skip
    six = lobby(db, EVENING + 1000, ("PixelPanda", "TofuTank", "SaltShaker", "BackseatBob"), 26)
    for n in range(2):
        say(db, EVENING + 1100 + n, "gg", six)  # mine
        say(db, EVENING + 1110 + n, "gg wp", six, role="crew", who="Biscuit")
    y = yapped.compute(db.path, 2026).loudest
    assert (y.match_id, y.yaps, y.yappers) == (six, 30, 6)


def test_as_many_people_goes_by_yaps_then_the_earlier_match(db):
    trio = ("PixelPanda", "TofuTank", "SaltShaker")
    lobby(db, EVENING, trio, 25)
    more = lobby(db, EVENING + 1000, trio, 30)
    assert yapped.compute(db.path, 2026).loudest.match_id == more
    lobby(db, EVENING + 2000, trio, 30)  # as many people and yaps: the earlier one stays
    assert yapped.compute(db.path, 2026).loudest.match_id == more


def test_a_match_under_the_minimum_is_never_the_loudest(db):
    crowd = ("PixelPanda", "TofuTank", "SaltShaker", "BackseatBob", "MoiraLisa", "RageQuitRon")
    lobby(db, EVENING, crowd, yapped.LOUDEST_MIN - 1)  # six people, one yap short
    assert yapped.compute(db.path, 2026).loudest is None
    assert "chattiest_match" not in yapped.slides(full_year(loudest=None))
    two = lobby(db, EVENING + 1000, ("PixelPanda", "TofuTank"), yapped.LOUDEST_MIN)
    assert yapped.compute(db.path, 2026).loudest.match_id == two
    assert "chattiest_match" in yapped.slides(full_year())


def test_spicy_languages_endorsements_and_switches(db):
    played = match(db, EVENING)
    db.add_message(ts=EVENING, channel="match", text="ez", match_id=played, flagged="overwatch")
    heard = [
        ("hola", "ES", "EN"),
        ("salut", "FR", "EN"),
        ("que", "ES", "EN"),
        ("ahlie", "EN", "EN"),
    ]
    for n, (text, source, target) in enumerate(heard):
        line = say(db, EVENING + n, text, played, role=None, who="TofuTank")
        db.set_translation(line, "meaning", source, target)
    for text in ("You endorsed TofuTank!", "You endorsed PixelPanda!", "Endorsement Received!"):
        say(db, EVENING + 9, text, played, role=None, who=None, channel="system")
    for ts, text in ((10, "TofuTank switched to Mei (was Ana)."),
                     (15, "TofuTank switched to Mei (was Ana)."),  # read twice: once
                     (90, "PixelPanda switched to Lúcio (was Ana)."),
                     (95, "TofuTank switched to Ana (was Mei)."),
                     (99, "i switched to tank (was bored)")):  # fmt: skip
        say(db, EVENING + ts, text, played, role=None, who=None, channel="system")
    y = yapped.compute(db.path, 2026)
    assert (y.spicy_lines, y.foreign_lines, y.languages_heard) == (1, 3, 2)
    assert (y.endorsed, y.endorsements_received) == (2, 1)
    assert (y.switches, y.most_left_hero) == (3, "Ana")


def year(**numbers) -> yapped.Yapped:
    """A busy year where nothing stands out; the test says what does."""
    base = dict(played_matches=100, decided_matches=90, my_typed=1000, my_typed_matches=90,
                my_wheel=100, hours=(0,) * 20 + (1000, 0, 0, 0))  # fmt: skip
    return yapped.Yapped(2026, **{**base, **numbers})


def test_nothing_stands_out_is_a_card_too():
    assert yapped.card(year()) == yapped.CERTIFIED
    assert set(yapped.card_scores(year())) == set(yapped.CARDS)


@pytest.mark.parametrize(("numbers", "card", "score"), [
    ({"cute_lines": 172}, "uwu", 1.72),
    ({"my_gg_matches": 45}, "gg", 1.0),
    ({"my_wheel": 3000}, "hello", 1.5),
    ({"hero_lines": 100, "top_hero_lines": 95}, "one_trick", 1.06),
    ({"hours": (500,) + (0,) * 22 + (500,)}, "night", 3.0),
    ({"foreign_lines": 10, "languages_heard": 3}, "translator", 2.0),
    ({"caps_lines": 250}, "caps", 2.5),
    ({"my_typed": 60}, "silent", 1.67),
    ({"my_typed": 0, "hours": (0,) * 24}, "silent", 3.0),
])  # fmt: skip
def test_every_card_can_be_won(numbers, card, score):
    y = year(**numbers)
    assert yapped.card(y) == card
    assert yapped.card_scores(y)[card] == pytest.approx(score, abs=0.005)


def test_guards_and_ties():
    assert yapped.card(year(foreign_lines=50, languages_heard=2)) == yapped.CERTIFIED
    assert yapped.card(year(hero_lines=40, top_hero_lines=40)) == yapped.CERTIFIED
    # a habit is not read off 40 yaps, though all of them are cute
    assert yapped.card(year(my_typed=40, cute_lines=40, played_matches=10)) == yapped.CERTIFIED
    # equal scores: the earlier card
    assert yapped.card(year(cute_lines=200, caps_lines=200)) == "uwu"
    assert yapped.card(year(caps_lines=200, cute_lines=199)) == "caps"


def test_just_under_the_bar_is_under_the_bar():
    assert yapped.card(year(played_matches=200, my_typed=201)) == yapped.CERTIFIED  # 0.995
    assert yapped.card(year(cute_lines=200, caps_lines=201)) == "caps"  # 2.00 against 2.01


def test_a_tiny_database_is_a_fresh_spawn_with_the_short_show():
    for tiny in (yapped.Yapped(2026), year(played_matches=4), year(my_typed=20, my_wheel=9)):
        assert yapped.card(tiny) == yapped.FRESH
        assert yapped.slides(tiny) == ["opener", "personality", "encore", "share_card"]


def full_year(**numbers) -> yapped.Yapped:
    """Every slide of the show has its data: 14 of them, no reserve needed."""
    person = yapped.Person(1, "PixelPanda", "friend", 3, 9)
    return year(**{**dict(
        speakers=50, my_rank=1, top_words=(("uwu", 40),), my_hellos=30, hero_lines=80,
        matches_with_map=30, chatty=(40, 20), quiet=(50, 20), crew_typed=500,
        podium=(person,) * 3, returners=5, nopes=(person,),
        loudest=yapped.Loudest(1, 94, 9, 13.0, "defeat", None, ()), endorsed=99, switches=99,
        languages_heard=5,
    ), **numbers})  # fmt: skip


def test_thin_slides_are_skipped_and_reserves_fill_up():
    assert yapped.slides(year()) == ["opener", "total_yaps", "yap_clock", "first_and_last",
                                     "personality", "encore", "share_card"]  # fmt: skip
    full = full_year()
    assert len(yapped.slides(full)) == 17 and "endorse_ledger" not in yapped.slides(full)
    # three slides too thin: 14 are left, still no reserve
    thinner = replace(full, nopes=(), returners=0, my_hellos=0)
    assert len(yapped.slides(thinner)) == 14
    # five more gone: reserves fill up to 13, in their order, before the card
    thin = replace(thinner, speakers=3, top_words=(), hero_lines=0, matches_with_map=0,
                   crew_typed=0)  # fmt: skip
    assert yapped.slides(thin)[-7:] == [
        "endorse_ledger", "switch_aholics", "languages", "first_and_last",
        "personality", "encore", "share_card",
    ]  # fmt: skip
    assert len(yapped.slides(thin)) == 13


def test_the_translator_always_gets_the_languages_slide():
    """#754: a reserve for everybody else, but The Translator's own slide, among the people."""
    other = full_year()
    assert yapped.card(other) != "translator" and "languages" not in yapped.slides(other)
    translator = full_year(foreign_lines=10)  # 10 a match in 100: the card at 2.0
    assert yapped.card(translator) == "translator"
    show = yapped.slides(translator)
    assert len(show) == len(yapped.slides(other)) + 1 == 18  # 14 others qualify, it's still in
    assert show[show.index("look_whos_back") + 1] == "languages"
    # a thin year: there once, among the people, not again with the reserves
    thin = replace(translator, speakers=3, top_words=(), hero_lines=0, matches_with_map=0,
                   crew_typed=0, nopes=(), returners=0, my_hellos=0)  # fmt: skip
    assert yapped.card(thin) == "translator"
    show = yapped.slides(thin)
    assert show.count("languages") == 1
    assert show[show.index("bestie_podium") + 1] == "languages"
    assert show[-6:] == ["endorse_ledger", "switch_aholics", "first_and_last",
                         "personality", "encore", "share_card"]  # fmt: skip
    # the same thin year without the card: the reserves as before, languages among them
    assert yapped.slides(replace(thin, foreign_lines=0))[-7:-3] == [
        "endorse_ledger", "switch_aholics", "languages", "first_and_last"]  # fmt: skip


def test_win_rate_slide_needs_both_buckets():
    enough = dict(speakers=0, chatty=(15, 5), quiet=(30, 20))
    assert "win_vs_yap" in yapped.slides(year(**enough))
    assert "win_vs_yap" not in yapped.slides(year(**{**enough, "chatty": (14, 5)}))
    assert "win_vs_yap" not in yapped.slides(year(**{**enough, "decided_matches": 39}))


def test_names_only_the_games_rows_hold_are_known_and_heroes_are_not(db):
    """#858: the reader is the snaps' one, so no kind of row is missed here."""
    rows = [
        "LeaderGuy's group wants to stay as a team",
        "CurlyGuy\u2019s group wants to stay as a team.",
        "You endorsed NoBang",
        "SwitchRow switched to Ashe (was Sierra).",
        "[icon:heart] You have joined a group!",
    ]
    for at, row in enumerate(rows):
        say(db, EVENING + at, row, role=None, who=None, channel="system")
    # typed, so not read: it would make "i" a name everywhere
    say(db, EVENING + 20, "lol i switched to Ana (was Mercy)", role=None, who="zappy")
    say(db, EVENING + 21, "Thanks! to Buddy (Ana) and to you (Ana)", role=None, who="zappy",
        hero="Mercy")  # fmt: skip
    say(db, EVENING + 22, "hi", role=None, who="You")  # never a name
    conn = yapped.open_read_only(db.path)
    found = yapped.names(conn)
    conn.close()
    assert {"leaderguy", "curlyguy", "nobang", "switchrow", "buddy", "zappy"} == found


def test_junk_read_after_an_endorsement_is_not_part_of_the_name():
    """ "You endorsed NoodleBonk! 0": the name is known, junk after the "!" is no name (#858)."""
    row = SimpleNamespace(channel="system", speaker_raw=None, hero=None,
                          text="You endorsed NoodleBonk! 0")  # fmt: skip
    assert yapped.row_names(row) == ["NoodleBonk"]
    lost = SimpleNamespace(channel="system", speaker_raw=None, hero=None,
                           text="You endorsed NoodleBonk")  # fmt: skip
    assert yapped.row_names(lost) == ["NoodleBonk"]


@pytest.mark.parametrize("text,names", [
    ("\u25c7 LeaderGuy's group wants to stay as a team", ["LeaderGuy"]),
    ("*LeaderGuy's group wants to stay as a team", ["LeaderGuy"]),
    ("You endorsed NoodleBonk 0", ["NoodleBonk"]),
    ("You endorsed \u25c7 NoodleBonk!", ["NoodleBonk"]),
    ("You endorsed \u25c7", []),
])  # fmt: skip
def test_marks_and_specks_around_a_name_are_not_part_of_it(text, names):
    row = SimpleNamespace(channel="system", speaker_raw=None, hero=None, text=text)  # (#858)
    assert yapped.row_names(row) == names
