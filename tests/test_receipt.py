"""The Yap Receipt (#750): a day in Sessions as a shop receipt picture, no names on it."""

import io
import time

import pytest
from nicegui.testing import User, user_simulation

from yaptracker import config, paths, receipt, runtime, yapped
from yaptracker.store.repo import Store
from yaptracker.ui import shell
from yaptracker.ui.receipt_dialog import HINT

EVENING = time.mktime((2026, 10, 1, 20, 5, 0, 0, 0, -1))  # Thursday, 20:05 local time
KEY = "2026-10-01"
NAMES = ("PixelPanda", "TofuTank", "SaltShaker", "BackseatBob", "MoiraLisa", "RageQuitRon",
         "Biscuit", "Marv")  # fmt: skip


def at(minutes: float) -> float:
    return EVENING + minutes * 60


@pytest.fixture
def store(tmp_path):
    s = Store.open(tmp_path / "yaptracker.db", tmp_path / "backups")
    yield s
    s.close()


def evening(store) -> None:
    """3 matches: won, lost, no result. Hellos, ggs, a Nope, a Report link, an endorsement."""
    session = store.start_session(at(0))
    nope = store.add_player("RageQuitRon", at(0))
    store.set_verdict(nope, "avoid")
    won = store.start_match(session, at(1), "heroselect", "push", "esperanca")
    say = store.add_message
    say(ts=at(2), channel="team", text="Hello!", hero="Lucio", speaker_raw="Marv", match_id=won,
        role="me")  # fmt: skip
    say(ts=at(2.1), channel="team", text="Hello!", hero="Ana", speaker_raw="Biscuit",
        match_id=won, role="crew")  # the crew's Hello! isn't mine  # fmt: skip
    say(ts=at(2.2), channel="team", text="Hello!", hero="Mercy", speaker_raw="PixelPanda",
        match_id=won)  # fmt: skip
    say(ts=at(3), channel="team", text="Group up!", hero="Lucio", speaker_raw="Marv",
        match_id=won, role="me")  # the wheel, but no Hello!  # fmt: skip
    say(ts=at(4), channel="match", text="gl hf", speaker_raw="TofuTank", match_id=won)
    say(ts=at(5), channel="match", text="you all suck", speaker_raw="RageQuitRon", match_id=won,
        flagged="overwatch")  # fmt: skip
    say(ts=at(12), channel="match", text="gg", speaker_raw="Marv", match_id=won, role="me")
    say(ts=at(12.1), channel="match", text="gg", speaker_raw="TofuTank", match_id=won)
    say(ts=at(13), channel="system", text="You endorsed SaltShaker!", match_id=won)
    store.end_match(won, at(13), "victory")
    lost = store.start_match(session, at(16), "heroselect", "control", "ilios")
    say(ts=at(17), channel="team", text="Hallo!", hero="Lucio", speaker_raw="Marv",
        match_id=lost, role="me")  # the German wheel  # fmt: skip
    say(ts=at(18), channel="system", text="[MoiraLisa] started playing Overwatch.", match_id=lost)
    say(ts=at(20), channel="team", text="egg time", speaker_raw="Marv", match_id=lost, role="me")
    say(ts=at(27), channel="match", text="GGWP BackseatBob", speaker_raw="Marv", match_id=lost,
        role="me")  # fmt: skip
    say(ts=at(27.5), channel="team", text="gg", speaker_raw="Biscuit", match_id=lost, role="crew")
    store.end_match(lost, at(28), "defeat")
    open_end = store.start_match(session, at(31), "heroselect")
    say(ts=at(32), channel="match", text="hi BackseatBob", speaker_raw="SaltShaker",
        match_id=open_end)  # fmt: skip
    store.end_session(session, at(40))


def printed(store, key: str = KEY) -> list[receipt.Row]:
    matches = store.played_matches(key)
    return receipt.rows(key, matches, receipt.tally(matches, receipt.lines(store, matches)))


def body(rows: list[receipt.Row]) -> list[tuple]:
    """The rows between the date and the footer, as (left, right, indent)."""
    return [(r.left, r.right, r.indent) for r in rows[4:-3] if r.kind != "rule"]


def test_an_evening_prints_its_rows(store):
    evening(store)
    rows = printed(store)
    assert [r.left for r in rows[:3]] == ["YAPTRACKER", "open late, every late", "Thu 1 Oct"]
    assert rows[2].right == "20:06\u201320:37"  # first match to the last line, like Sessions
    assert body(rows) == [
        ("3", "match", False),
        ("1", "VICTORY", True),
        ("1", "DEFEAT", True),
        ("2", "Hello!", False),  # mine only: Hello! and Hallo!, not the crew's or theirs
        ("2", "gg", False),  # my typed gg and GGWP; "egg" is no gg, the crew's isn't mine
        ("TOTAL", "8 yaps", False),  # every typed line: no wheel, no system line
        ("of which yours", "3", False),
    ]
    assert [r.left for r in rows[-2:]] == ["THANK YOU FOR YAPPING", "no returns after hero select"]


def test_a_row_with_nothing_to_count_is_not_printed(store):
    session = store.start_session(at(0))
    match = store.start_match(session, at(1), "heroselect")
    store.add_message(ts=at(2), channel="match", text="hi", speaker_raw="TofuTank", match_id=match)
    assert body(printed(store)) == [("1", "match", False), ("TOTAL", "1 yap", False)]


def test_the_evening_runs_until_5_am_like_sessions(store):
    session = store.start_session(at(0))
    for minutes in (0, 5 * 60, 8 * 60 + 25, 9 * 60 + 5):  # 20:05, 01:05, 04:30, 05:10
        match = store.start_match(session, at(minutes), "gap")
        store.add_message(ts=at(minutes + 1), channel="match", text="o/", speaker_raw="TofuTank",
                          match_id=match)  # fmt: skip
    rows = printed(store)
    assert rows[2].right == "20:05\u201304:31"
    assert body(rows)[0] == ("3", "match", False)  # 05:10 is the next day's
    assert body(printed(store, "2026-10-02"))[0] == ("1", "match", False)


def test_hello_and_gg_count_like_yapped(store, tmp_path):
    """The receipt restates YAPPED's Hello! rule (yapped.py is YAPPED's): they must agree."""
    evening(store)
    matches = store.played_matches(KEY)
    counted = receipt.tally(matches, receipt.lines(store, matches))
    year = yapped.compute(tmp_path / "yaptracker.db", 2026)
    assert (counted.hellos, counted.gg) == (year.my_hellos, year.my_gg) == (2, 2)


def test_no_name_and_nothing_bad_is_printed(store):
    evening(store)
    texts = [part.casefold() for row in printed(store) for part in (row.left, row.right)]
    for name in NAMES:
        assert not any(name.casefold() in text for text in texts), name
    for bad in ("nope", "report", "avoid", "flag"):
        assert not any(bad in text for text in texts), bad


def test_the_same_evening_gives_the_same_picture(store, monkeypatch):
    evening(store)
    pictures = []
    for now in (at(60), at(60 * 24 * 30)):  # later, even a month later: nothing of "now" on it
        monkeypatch.setattr(time, "time", lambda now=now: now)
        image, out = receipt.render(printed(store)), io.BytesIO()
        image.save(out, format="PNG", optimize=True)
        pictures.append(out.getvalue())
    assert pictures[0] == pictures[1]
    assert image.width < image.height  # a long thin receipt


@pytest.fixture
async def user():
    async with user_simulation(root=shell.root) as user:
        yield user


async def test_print_the_receipt_from_a_day(user: User, store, monkeypatch, tmp_path):
    config.save_setup_state("done")
    evening(store)
    monkeypatch.setattr(runtime, "store", store)
    monkeypatch.setattr(paths, "pictures_dir", lambda: tmp_path / "Pictures")
    await user.open("/")
    user.find(marker="nav-sessions").click()
    user.find(marker="day").click()
    await user.should_see("Print the receipt")
    user.find(marker="print-receipt").click()
    await user.should_see(marker="receipt-preview")
    await user.should_see(HINT)
    user.find(marker="receipt-save").click()
    await user.should_see("Saved to")
    assert (tmp_path / "Pictures" / f"yap-receipt-{KEY}.png").is_file()
    user.find(marker="receipt-copy").trigger("click", "ok")  # what the browser reports back
    await user.should_see("Copied: paste it into Discord or WhatsApp.")


async def test_a_day_without_yaps_has_no_receipt(user: User, store, monkeypatch):
    config.save_setup_state("done")
    session = store.start_session(at(0))
    store.end_match(store.start_match(session, at(1), "heroselect"), at(10), "victory")
    monkeypatch.setattr(runtime, "store", store)
    await user.open("/")
    user.find(marker="nav-sessions").click()
    user.find(marker="day").click()
    await user.should_see("Match 1")
    await user.should_not_see("Print the receipt")


async def test_every_count_of_an_evening_is_the_same(user: User, store, monkeypatch):
    """#765: the day row, the match rows, the transcript's header and the receipt."""
    config.save_setup_state("done")
    evening(store)
    monkeypatch.setattr(runtime, "store", store)
    matches = store.played_matches(KEY)
    assert [m.yaps for m in matches] == [4, 3, 1]
    assert receipt.tally(matches, receipt.lines(store, matches)).yaps == 8
    assert store.sessions()[0].yaps == 8
    await user.open("/")
    user.find(marker="nav-sessions").click()
    await user.should_see("3 matches \u00b7 8 yaps")
    user.find(marker="day").click()
    await user.should_see("4 yaps")
    user.find(marker=f"match-{matches[0].id}").click()
    await user.should_see("4 yaps \u00b7 3 yappers")


async def test_a_day_of_callouts_and_system_lines_has_no_receipt(user: User, store, monkeypatch):
    """#765: no yap, no total to print. The match and its end stay as they were."""
    config.save_setup_state("done")
    config.save_show_callouts(True)
    match = store.start_match(store.start_session(at(0)), at(1), "heroselect")
    store.add_message(ts=at(2), channel="team", text="Hello!", hero="Ana", speaker_raw="Biscuit",
                      match_id=match)  # fmt: skip
    store.add_message(ts=at(9), channel="system", text="You endorsed Biscuit!", match_id=match)
    store.set_loved(match, at(10))
    (row,) = store.played_matches(KEY)
    assert (row.yaps, row.last_yap) == (0, at(9))
    monkeypatch.setattr(runtime, "store", store)
    await user.open("/")
    user.find(marker="nav-sessions").click()
    user.find(marker="day").click()
    await user.should_see("0 yaps")
    await user.should_not_see("Print the receipt")
    await user.should_see("Make a video")  # callouts are shown, so they can be in a video
