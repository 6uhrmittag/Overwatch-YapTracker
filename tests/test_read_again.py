"""Read again, best quality (#333): a match's lines or one line, from their saved pictures."""

import time

import numpy as np
import pytest
from nicegui.testing import User, user_simulation

from yaptracker import config, runtime
from yaptracker.capture.source import Region
from yaptracker.lines import LinePictures
from yaptracker.ocr.engine import OcrLine
from yaptracker.read_again import ReadAgain
from yaptracker.store.repo import Store
from yaptracker.ui import shell

T0 = time.mktime((2026, 10, 7, 20, 0, 0, 0, 0, -1))
BOX = Region(0, 4, 400, 24)


@pytest.fixture
def store(tmp_path):
    s = Store.open(tmp_path / "yaptracker.db", tmp_path / "backups")
    yield s
    s.close()


@pytest.fixture
def pictures(tmp_path):
    return LinePictures(tmp_path / "lines")


def saved(store, pictures, match, shade, text, confidence=1.0, **kwargs):
    """A stored light reading with its picture; `shade` tells the fake engine which it is."""
    message = store.add_message(ts=T0 + shade, channel="match", text=text, speaker_raw="Pip",
                                match_id=match, ocr_confidence=confidence, **kwargs)  # fmt: skip
    pictures.save(message, T0 + shade, np.full((32, 400, 3), shade, np.uint8), BOX)
    return message


def engine(readings):
    """The best engine: what it reads from the picture of each shade."""
    return lambda image: [OcrLine(readings[int(image[0, 0, 0])], 0.97, BOX)]


def evening(store, pictures):
    match = store.start_match(store.start_session(T0), T0, "heroselect", "COMPETITIVE")
    words = saved(store, pictures, match, 10, "I have")  # light lost "cookies"
    fine = saved(store, pictures, match, 20, "gg wp")
    edited = saved(store, pictures, match, 30, "tracer")
    store.edit_message(edited, "Tracer!", T0 + 99)  # fixed by hand
    return match, words, fine, edited


def test_only_better_readings_replace_and_hand_fixed_lines_stay(store, pictures):
    match, words, fine, edited = evening(store, pictures)
    reads = {10: "[Pip]: I have cookies", 20: "[Pip]: gg", 30: "[Pip]: tracer come here"}
    again = ReadAgain(store, pictures, engine(reads), idle=lambda: True)
    job = again.match(match)
    assert job.ids == [words, fine]  # the hand-fixed line isn't even read
    while again.run_once():
        pass
    assert job.finished and job.better == [words]
    assert [m.text for m in store.messages(match)] == ["I have cookies", "gg wp", "Tracer!"]
    # "gg" has fewer letters and the light reading's confidence was unknown (1.0): no change


def test_it_waits_while_a_match_runs(store, pictures):
    match, words, *_ = evening(store, pictures)
    running = [True]
    again = ReadAgain(store, pictures, engine({10: "[Pip]: I have cookies"}),
                      idle=lambda: not running[0])  # fmt: skip
    job = again.line(words)
    assert not again.run_once() and job.done == 0
    running[0] = False
    assert again.run_once() and job.better == [words]


def test_a_line_without_picture_or_fixed_by_hand_has_nothing_to_read(store, pictures):
    match, words, fine, edited = evening(store, pictures)
    no_picture = store.add_message(ts=T0 + 50, channel="match", text="x", match_id=match)
    again = ReadAgain(store, pictures, engine({}), idle=lambda: True)
    assert again.line(no_picture).finished and again.line(edited).finished


@pytest.fixture
async def user():
    async with user_simulation(root=shell.root) as user:
        yield user


async def test_the_match_button_says_how_it_went(user: User, store, pictures, monkeypatch):
    config.save_setup_state("done")
    match, words, *_ = evening(store, pictures)
    again = ReadAgain(store, pictures, engine({10: "[Pip]: I have cookies", 20: "[Pip]: gg"}),
                      idle=lambda: True)  # fmt: skip
    monkeypatch.setattr(runtime, "store", store)
    monkeypatch.setattr(runtime, "pictures", pictures)
    monkeypatch.setattr(runtime, "read_again", again)
    await user.open("/")
    user.find(marker="nav-sessions").click()
    user.find(marker="day").click()
    user.find(marker=f"match-{match}").click()
    await user.should_see("I have")
    user.find(marker="read-again").click()
    await user.should_see("Reading 2 lines again")
    while again.run_once():
        pass
    await user.should_see("Read 2 lines again: 1 better.")
    await user.should_see("I have cookies")  # in its row at once
    await user.should_see("Lines I never saw can't be found.")


async def test_one_line_from_its_popup(user: User, store, pictures, monkeypatch):
    config.save_setup_state("done")
    match, words, *_ = evening(store, pictures)
    again = ReadAgain(store, pictures, engine({10: "[Pip]: I have cookies"}), idle=lambda: True)
    monkeypatch.setattr(runtime, "store", store)
    monkeypatch.setattr(runtime, "pictures", pictures)
    monkeypatch.setattr(runtime, "read_again", again)
    await user.open("/")
    user.find(marker="nav-sessions").click()
    user.find(marker="day").click()
    user.find(marker=f"match-{match}").click()
    user.find(marker=f"line-{words}").click()
    user.find(marker="read-line-again").click()
    assert again.run_once()
    await user.should_see("Read again: better now.")
    assert store.message(words).text == "I have cookies"


async def open_match(user, store, match):
    await user.open("/")
    user.find(marker="nav-sessions").click()
    user.find(marker="day").click()
    user.find(marker=f"match-{match}").click()


async def test_pictures_off_disables_it_with_a_reason(user: User, store, pictures, monkeypatch):
    config.save_setup_state("done")
    match, *_ = evening(store, pictures)
    config.save_line_pictures(False)
    for name, value in (
        ("store", store),
        ("pictures", pictures),
        ("read_again", ReadAgain(store, pictures, engine({}), lambda: True)),
    ):
        monkeypatch.setattr(runtime, name, value)  # fmt: skip
    await open_match(user, store, match)
    await user.should_see("Line pictures are off (Settings), so there's nothing to read again")
    assert "disabled" in user.find(marker="read-again").elements.pop().props


async def test_a_match_without_pictures_disables_it_too(user: User, store, pictures, monkeypatch):
    config.save_setup_state("done")
    match = store.start_match(store.start_session(T0), T0, "heroselect")
    store.add_message(ts=T0 + 5, channel="match", text="gg", match_id=match)  # no picture
    for name, value in (
        ("store", store),
        ("pictures", pictures),
        ("read_again", ReadAgain(store, pictures, engine({}), lambda: True)),
    ):
        monkeypatch.setattr(runtime, name, value)  # fmt: skip
    await open_match(user, store, match)
    await user.should_see("No line pictures left for this match")
    assert "disabled" in user.find(marker="read-again").elements.pop().props


def test_marks_the_map_made_are_checked_once_and_dropped(store, pictures):
    """#402: lines stored with a "◇" at the end are checked once against their picture with the
    stricter look; where no icon is there, the mark goes. A real icon stays, and so do system
    lines' text and every picture."""
    from yaptracker.read_again import check_marks_once

    match = store.start_match(store.start_session(T0), T0, "heroselect", "QUICK PLAY")
    false = saved(store, pictures, match, 10, "gg wp ◇", has_glyphs=True)
    real = saved(store, pictures, match, 20, "love u ◇", has_glyphs=True)
    system = store.add_message(ts=T0 + 30, channel="system", text="You endorsed Pip! ◇",
                               match_id=match, has_glyphs=True)  # fmt: skip
    again = ReadAgain(store, pictures, engine({10: "[Pip]: gg wp", 20: "[Pip]: love u ◇"}),
                      idle=lambda: True)  # fmt: skip
    done = []
    check_marks_once(again, store, lambda: bool(done), lambda: done.append(True))
    while again.run_once():
        pass
    texts = {m.id: (m.text, bool(m.has_glyphs)) for m in store.messages(match)}
    assert texts[false] == ("gg wp", False)
    assert texts[real] == ("love u ◇", True)
    assert texts[system] == ("You endorsed Pip!", False)
    assert done == [True] and pictures.path(false, T0 + 10).exists()
    check_marks_once(again, store, lambda: bool(done), lambda: done.append(True))  # never again
    assert done == [True]


def test_the_worker_is_never_lowered_also_not_for_one_read(store, pictures, monkeypatch):
    """#614: a lowest-priority thread asleep with Python's lock stalls capture and the window."""
    import contextlib

    from yaptracker import priority

    lowered = []

    @contextlib.contextmanager
    def for_now():
        lowered.append("for now")
        yield

    monkeypatch.setattr(priority, "lower_this_thread", lambda: lowered.append("thread"))
    monkeypatch.setattr(priority, "lowest_for_now", for_now)
    match, words, fine, edited = evening(store, pictures)
    again = ReadAgain(store, pictures, engine({10: "[Pip]: I have cookies", 20: "[Pip]: gg"}),
                      idle=lambda: True)  # fmt: skip
    job = again.match(match)
    again.start()
    again.stop()
    while again.run_once():
        pass
    assert job.finished and lowered == []


def test_it_says_in_words_why_it_waits_and_naming_icons_only_waits_for_a_match(store, pictures):
    why = {"now": "front"}
    match, words, *_ = evening(store, pictures)
    again = ReadAgain(store, pictures, lambda image: [], idle=lambda: False,
                      waits=lambda: why["now"])  # fmt: skip
    assert again.waiting("it") == (
        "Overwatch is in front: I read it again when you look at another window.")  # fmt: skip
    done = []
    again.name_icons([words], lambda: done.append(1))  # reads nothing: goes on behind the game
    reading = again.match(match)
    assert again.run_once() and done == [1]
    assert not again.run_once() and reading.done == 0  # a read waits
    why["now"] = "match"
    assert again.waiting() == "A match is running: I read them again once it's over."
    why["now"] = None
    assert again.waiting() is None and again.run_once() and reading.done == 1


def test_naming_icons_waits_for_a_match(store, pictures):
    match, words, *_ = evening(store, pictures)
    again = ReadAgain(store, pictures, lambda image: [], idle=lambda: False,
                      waits=lambda: "match")  # fmt: skip
    job = again.name_icons([words], lambda: None)
    assert not again.run_once() and job.done == 0


def test_read_again_waits_for_a_match_overwatch_in_front_and_a_starved_app(monkeypatch):
    from types import SimpleNamespace

    from yaptracker import app, runtime

    front = {"overwatch": False}
    matches, watcher = SimpleNamespace(running=False), SimpleNamespace(starved=lambda: False)
    monkeypatch.setattr(runtime, "matches", matches)
    monkeypatch.setattr(runtime, "watcher", watcher)
    monkeypatch.setattr(app, "_overwatch_in_front", lambda: front["overwatch"])
    assert app._read_again_waits() is None
    watcher.starved = lambda: True
    assert app._read_again_waits() == "busy"
    front["overwatch"] = True  # a match start was missed, or a custom game
    assert app._read_again_waits() == "front"
    matches.running = True
    assert app._read_again_waits() == "match"


def test_overwatch_in_front_goes_by_its_last_captured_window(monkeypatch):
    """Review: between two captures the watcher has no `window`, and the game counted as not in
    front exactly while the capture was restarting."""
    from types import SimpleNamespace

    from yaptracker import app, runtime
    from yaptracker.capture import window

    monkeypatch.setattr(runtime, "watcher", None)
    assert app._overwatch_in_front() is False
    monkeypatch.setattr(app.sys, "platform", "win32")
    monkeypatch.setattr(window, "in_front", lambda hwnd: hwnd == 42)
    monkeypatch.setattr(runtime, "watcher", SimpleNamespace(window=None, game_window=42))
    assert app._overwatch_in_front() is True
    monkeypatch.setattr(runtime, "watcher", SimpleNamespace(window=None, game_window=7))
    assert app._overwatch_in_front() is False
    monkeypatch.setattr(runtime, "watcher", SimpleNamespace(window=None, game_window=None))
    assert app._overwatch_in_front() is False


def test_the_mark_check_leaves_a_line_the_ai_read_alone(store, pictures):
    """#622: the check runs again when the look gets stricter; the AI's "◇" isn't its to drop."""
    from yaptracker.read_again import check_marks_once

    match = store.start_match(store.start_session(T0), T0, "heroselect", "QUICK PLAY")
    line = saved(store, pictures, match, 10, "gg wp", has_glyphs=False)
    store.ai_correct_message(line, text="gg wp ◇", speaker_raw="Pip", has_glyphs=True, ts=T0 + 11)
    again = ReadAgain(store, pictures, engine({10: "[Pip]: gg wp"}), idle=lambda: True)
    check_marks_once(again, store, lambda: False, lambda: None)
    while again.run_once():
        pass
    assert store.message(line).text == "gg wp ◇"
