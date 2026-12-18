"""YAPPED's way in (#705): which year, the day's result worked out off the UI's thread and
never in a match, the banner on Live and the link in Settings."""

import threading
import time
from datetime import date

import pytest
from nicegui.testing import user_simulation

from yaptracker import config, demo, runtime, yapped
from yaptracker.store.repo import Store
from yaptracker.ui import yapped_entry
from yaptracker.yapped import Quotes, Yapped
from yaptracker.yapped_ready import Ready, banner_days, year_of

DEC = date(2026, 12, 20)
EVENING = time.mktime((2026, 10, 1, 21, 0, 0, 0, 0, -1))


def wait_for(done, timeout=10.0):
    end = time.monotonic() + timeout
    while not done():
        assert time.monotonic() < end, "waited too long"
        time.sleep(0.01)


def test_december_is_this_year_and_january_still_the_last_one():
    assert year_of(date(2026, 12, 1)) == 2026 and year_of(date(2026, 11, 30)) == 2025
    assert year_of(date(2026, 12, 31)) == 2026 and year_of(date(2027, 1, 1)) == 2026
    assert year_of(date(2027, 1, 15)) == 2026 and year_of(date(2027, 7, 1)) == 2026
    assert year_of(date(2027, 12, 1)) == 2027


def test_the_banner_runs_from_december_to_the_15th_of_january():
    assert [banner_days(d) for d in (date(2026, 11, 30), date(2026, 12, 1), date(2026, 12, 31),
                                     date(2027, 1, 1), date(2027, 1, 15), date(2027, 1, 16))
            ] == [False, True, True, True, True, False]  # fmt: skip


def test_one_thread_works_never_in_a_match_and_once_a_day(tmp_path):
    calls, go = [], threading.Event()

    def work(db, year):
        calls.append(year)
        assert go.wait(10)
        return Yapped(year=year, my_typed=len(calls)), Quotes()

    ready = Ready(work)
    assert not ready.poke(tmp_path, DEC, in_match=True) and ready.get(DEC) is None
    assert ready.poke(tmp_path, DEC, in_match=False)
    assert not ready.poke(tmp_path, DEC, in_match=False) and ready.working  # one at a time
    go.set()
    wait_for(lambda: not ready.working)
    assert ready.get(DEC).year.my_typed == 1 and calls == [2026]
    assert not ready.poke(tmp_path, DEC, in_match=False)  # today's is there
    next_day = date(2026, 12, 21)
    assert ready.get(next_day).year.my_typed == 1  # yesterday's shows until today's is there
    assert not ready.poke(tmp_path, next_day, in_match=True)
    assert ready.poke(tmp_path, next_day, in_match=False)
    wait_for(lambda: not ready.working)
    assert ready.get(next_day).year.my_typed == 2
    assert ready.get(date(2027, 12, 1)) is None  # another year's show: not this result


def test_an_empty_year_is_looked_at_again_after_a_while(tmp_path):
    now, years = [0.0], [Yapped(year=2026), Yapped(year=2026, my_typed=5, played_matches=1)]
    ready = Ready(lambda db, year: (years.pop(0), Quotes()), clock=lambda: now[0])
    assert ready.poke(tmp_path, DEC, False)
    wait_for(lambda: ready.get(DEC) is not None)
    assert ready.get(DEC).empty and not ready.poke(tmp_path, DEC, False)
    now[0] = 601.0
    assert not ready.poke(tmp_path, DEC, True) and ready.poke(tmp_path, DEC, False)
    wait_for(lambda: not ready.working)
    now[0] = 5000.0
    assert not ready.get(DEC).empty and not ready.poke(tmp_path, DEC, False)  # today's stays


def test_a_failed_try_waits_before_the_next(tmp_path):
    now, calls = [0.0], []

    def work(db, year):
        calls.append(year)
        raise OSError("busy")

    ready = Ready(work, clock=lambda: now[0])
    assert ready.poke(tmp_path, DEC, False)
    wait_for(lambda: not ready.working)
    assert ready.get(DEC) is None and not ready.poke(tmp_path, DEC, False)
    now[0] = 601.0
    assert ready.poke(tmp_path, DEC, False)
    wait_for(lambda: len(calls) == 2 and not ready.working)


@pytest.fixture
def db(tmp_path):
    store = Store.open(tmp_path / "yaptracker.db", tmp_path / "backups")
    yield store, tmp_path / "yaptracker.db"
    store.close()


def test_quotes_are_the_loudest_match_and_my_first_and_last_yap(db):
    store, path = db
    session = store.start_session(EVENING)
    match = store.start_match(session, EVENING, "heroselect", None, None)

    def say(ts, text, role="me", who="Marv", hero=None, match_id=match):
        return store.add_message(ts=ts, channel="team" if hero else "match", text=text, hero=hero,
                                 speaker_raw=who, role=role, match_id=match_id)  # fmt: skip

    say(EVENING - 400 * 86400, "last year", match_id=None)
    first = say(EVENING + 1, "hello there")
    other = say(EVENING + 2, "tank diff", role=None, who="SaltShaker")
    say(EVENING + 3, "Hello!", hero="Mercy")  # the wheel: no yap
    rest = [say(EVENING + 10 + n, "ok") for n in range(yapped.LOUDEST_MIN - 2)]  # enough yaps
    last = say(EVENING + 500, "gn", match_id=None)
    y = yapped.compute(path, 2026)
    q = yapped.quotes(path, y)
    assert [s.id for s in q.loudest] == [first, other, *rest]
    assert (q.loudest[1].who, q.loudest[1].text, q.loudest[1].channel) == (
        "SaltShaker", "tank diff", "match")  # fmt: skip
    assert (q.first.id, q.last.id) == (first, last)
    assert yapped.quotes(path, yapped.compute(path, 2024)) == Quotes()


def test_one_crew_name_is_named_several_are_your_crew(monkeypatch):
    monkeypatch.setattr(runtime, "pictures", None)
    said = yapped.Said(7, EVENING, "Marv", "hi", "match")
    config.save_identity(["Marv"], ["Biscuit"])
    x = yapped_entry.extras(Quotes(loudest=(said,), first=said))
    assert (x.crew, x.loudest[0].text, x.first.who, x.last) == ("Biscuit", "hi", "Marv", None)
    config.save_identity(["Marv"], ["Biscuit", "Waffle"])
    assert yapped_entry.extras(Quotes()).crew == "your crew"


# The banner and the Settings link -----------------------------------------------------------


@pytest.fixture
def entry(monkeypatch, tmp_path):
    """A year that is ready, a day in December, no real thread."""
    ready = Ready(lambda db, year: (Yapped(year=year, my_typed=3, played_matches=1), Quotes()))
    monkeypatch.setattr(yapped_entry, "ready", ready)
    monkeypatch.setattr(yapped_entry, "today", lambda: DEC)
    monkeypatch.setattr(runtime, "store", object())
    monkeypatch.setattr(runtime, "matches", None)
    monkeypatch.setattr(demo, "ENABLED", False)
    return ready


def hidden(user, marker) -> bool:
    (box,) = user.find(marker=marker).elements
    return "yt-hidden" in box.classes


async def test_the_banner_shows_once_the_year_is_ready_and_goes_after_watching(entry):
    refresh = []

    async with user_simulation(root=lambda: refresh.append(yapped_entry.banner())) as user:
        await user.open("/")
        refresh[0]()  # starts the work; nothing to show yet
        wait_for(lambda: entry.get(DEC) is not None)
        refresh[0]()
        assert not hidden(user, "yapped")
        await user.should_see("Your YAPPED 2026 is ready!")
        user.find(marker="yapped-watch").click()
        await user.should_see(marker="yapped-stage")
        assert hidden(user, "yapped") and config.yapped_seen() == 2026
        (stage,) = user.find(marker="yapped-stage").elements
        (box,) = user.find(marker="yapped").elements
        assert box not in stage.ancestors()  # the hidden banner doesn't take the show with it
        refresh[0]()
        assert hidden(user, "yapped")  # watched: Settings keeps the link


async def test_the_banner_is_gone_after_the_15th_and_for_an_empty_year(entry, monkeypatch):
    refresh = []

    async with user_simulation(root=lambda: refresh.append(yapped_entry.banner())) as user:
        await user.open("/")
        refresh[0]()
        wait_for(lambda: entry.get(DEC) is not None)
        monkeypatch.setattr(yapped_entry, "today", lambda: date(2027, 1, 15))
        refresh[0]()
        assert not hidden(user, "yapped")
        await user.should_see("Your YAPPED 2026 is ready!")  # in January still 2026
        monkeypatch.setattr(yapped_entry, "today", lambda: date(2027, 1, 16))
        refresh[0]()
        assert hidden(user, "yapped")
        empty = Ready(lambda db, year: (Yapped(year=year), Quotes()))
        monkeypatch.setattr(yapped_entry, "ready", empty)
        monkeypatch.setattr(yapped_entry, "today", lambda: DEC)
        refresh[0]()
        wait_for(lambda: empty.get(DEC) is not None)
        refresh[0]()
        assert hidden(user, "yapped")


async def test_later_hides_the_banner_without_marking_it_watched(entry):
    refresh = []

    async with user_simulation(root=lambda: refresh.append(yapped_entry.banner())) as user:
        await user.open("/")
        refresh[0]()
        wait_for(lambda: entry.get(DEC) is not None)
        refresh[0]()
        user.find(marker="yapped-later").click()
        refresh[0]()
        assert hidden(user, "yapped") and config.yapped_seen() is None


async def test_settings_says_why_there_is_no_show_yet(entry, monkeypatch, tmp_path):
    class Running:
        running = True

    monkeypatch.setattr(runtime, "matches", Running())
    async with user_simulation(root=yapped_entry.settings_row) as user:
        await user.open("/")
        await user.should_see("Watch YAPPED 2026")
        await user.should_see("It gets ready right after this match.")
        (open_it,) = user.find(marker="yapped-open").elements
        assert "disabled" in open_it.props and entry.get(DEC) is None  # no work in a match
        monkeypatch.setattr(runtime, "matches", None)
        entry.poke(tmp_path, DEC, False)
        wait_for(lambda: entry.get(DEC) is not None)
        await user.should_see("Worked out on this PC", retries=100)  # its timer picked it up
        assert "disabled" not in open_it.props
        user.find(marker="yapped-open").click()
        await user.should_see(marker="yapped-stage")


async def test_later_holds_when_live_is_built_again(entry):
    refresh = []

    async with user_simulation(root=lambda: refresh.append(yapped_entry.banner())) as user:
        await user.open("/")
        refresh[0]()
        wait_for(lambda: entry.get(DEC) is not None)
        refresh[0]()
        user.find(marker="yapped-later").click()
        with user.client.layout:  # coming back to Live builds the banner again
            again = yapped_entry.banner()
        again()
        assert all("yt-hidden" in box.classes for box in user.find(marker="yapped").elements)
        assert len(user.find(marker="yapped").elements) == 2


async def test_settings_says_when_reading_failed(entry, monkeypatch):
    def broken(db, year):
        raise OSError("busy")

    failing = Ready(broken)
    monkeypatch.setattr(yapped_entry, "ready", failing)
    async with user_simulation(root=yapped_entry.settings_row) as user:
        await user.open("/")
        wait_for(lambda: failing.failed)
        await user.should_see("Couldn't read the database just now.", retries=100)


async def test_settings_keeps_the_link_all_year(entry, monkeypatch):
    monkeypatch.setattr(yapped_entry, "today", lambda: date(2027, 7, 1))
    async with user_simulation(root=yapped_entry.settings_row) as user:
        await user.open("/")
        await user.should_see("Watch YAPPED 2026")


async def test_dev_shows_the_made_up_year(entry, monkeypatch):
    monkeypatch.setattr(demo, "ENABLED", True)
    refresh = []

    async with user_simulation(root=lambda: refresh.append(yapped_entry.banner())) as user:
        await user.open("/")
        refresh[0]()
        assert not hidden(user, "yapped") and entry.get(DEC) is None  # no database touched
        user.find(marker="yapped-watch").click()
        await user.should_see(marker="yapped-stage")
        assert config.yapped_seen() is None
