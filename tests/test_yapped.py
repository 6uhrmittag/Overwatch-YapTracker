"""YAPPED (#705): every number on a slide comes from a query that is tested here."""

import time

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
