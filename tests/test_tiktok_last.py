"""The last thing typed (#1064): which two lines, whose, and the film. Made-up chat."""

import pytest

import tiktok_rig
from tiktok_rig import DUO, ME, STRANGER
from yaptracker import days
from yaptracker.tiktok_lab import _make, last
from yaptracker.tiktok_lab._night import Night

pytestmark = pytest.mark.usefixtures("midday")


def evening(rig, lines, ago=3000.0) -> Night:
    rig.start("Rialto", ago=ago)
    for who, text, after in lines:
        rig.say(who, text, ago=ago - after)
    rig.end(ago=ago - 1500)
    return Night(days.day_of(rig.tracker.match_started_at))


CHAT = [(ME, "hi friends", 10), (DUO, "beep", 20), (STRANGER, "soup", 30),
        (ME, "who took my hat", 60), (DUO, "ok bedtime", 90), (ME, "goodnight bridge", 120),
        (STRANGER, "bye", 130)]  # fmt: skip


def test_my_last_line_then_my_first_and_another_one_is_my_duos(rig):
    night = evening(rig, CHAT)
    plan = last.plan(night, 0)
    assert [say.shown for say in plan.says] == ["goodnight bridge", "hi friends"]
    assert plan.hook == "the last thing I typed in Overwatch tonight" and last.FIRST in plan.shown
    other = last.plan(night, 1)
    assert [say.shown for say in other.says] == ["ok bedtime", "beep"]
    assert other.hook.startswith("the last thing my duo typed in Overwatch")
    assert plan.says[0].voice != other.says[0].voice


@pytest.mark.parametrize("lines", [
    [(ME, "hi", 10)],
    [(ME, "gg", 10), (ME, "GG", 50)],
    [(STRANGER, "hi", 10), (STRANGER, "bye", 50)],
    [(ME, "x" * 37, 10), (ME, "(╯°□°)╯︵ ┻━┻", 50)],
])  # fmt: skip
def test_no_two_different_lines_of_mine_is_no_video(rig, lines):
    assert last.plan(evening(rig, lines), 0) is None
    assert "two typed lines" in last.IDEA.nothing


def test_a_line_that_may_not_be_shown_is_not_the_last_one(rig):
    night = evening(
        rig, [*CHAT, (ME, tiktok_rig.WITH_NAME, 140), (ME, tiktok_rig.ABOUT_RESULT, 150)]
    )
    assert last.plan(night, 0).says[0].shown == "goodnight bridge"


def test_the_film_the_clock_runs_then_both_lines_pop_in(rig):
    plan = last.plan(evening(rig, CHAT), 0)
    film = plan.film(_make.takes(plan, "all", tiktok_rig.speak))
    frames = film.frames
    assert 8 <= frames.seconds <= 20
    assert frames.pop_last < frames.label_at < frames.pop_first < frames.seconds

    def at(seconds):
        return frames.image(round(seconds * 30)).convert("RGB").tobytes()

    assert at(0.2) != at(0.9), "the clock runs"
    assert at(frames.pop_last - 0.1) != at(frames.pop_last + 0.5)
    assert at(frames.pop_first - 0.1) != at(frames.pop_first + 0.5)
    assert at(frames.seconds - 1.0) != at(frames.seconds - 0.5), "never frozen"
    assert any(film.mix.pcm(("voice",))) and any(film.mix.pcm())


def test_an_older_evening_says_that_night(rig, monkeypatch):
    night = evening(rig, CHAT)
    monkeypatch.setattr(last._night, "today", lambda now: "2001-01-01")
    assert last.plan(night, 0).hook.endswith("that night")


def test_the_hint_says_nothing_is_sent():
    assert not last.IDEA.ai and "Nothing is sent" in last.IDEA.hint
