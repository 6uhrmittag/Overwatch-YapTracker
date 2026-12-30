"""No answer (#1070): which wait it takes, what the timer and the bells say, and the film."""

import pytest
from PIL import ImageChops

import tiktok_rig
from tiktok_rig import DUO, ME, STRANGER
from yaptracker import days
from yaptracker.clip import SAFE
from yaptracker.tiktok_lab import _make, noanswer
from yaptracker.tiktok_lab._night import Night

FLIP = "(╯°□°)╯︵ ┻━┻"

pytestmark = pytest.mark.usefixtures("midday")


def talk(rig, lines, ago=3000.0) -> Night:
    """One match with these (who, text, seconds after its start)."""
    rig.start("Rialto", ago=ago)
    for who, text, after in lines:
        rig.say(who, text, ago=ago - after)
    rig.end(ago=ago - 1500)
    return Night(days.day_of(rig.tracker.match_started_at))


def film_of(plan, speak=tiktok_rig.speak):
    return plan.film(_make.takes(plan, "all", speak))


def test_the_longest_wait_of_mine_comes_first_then_the_others_then_my_duos(rig):
    night = talk(rig, [
        (ME, "is this a duck", 0), (STRANGER, "yes", 60),
        (ME, "who owns the duck", 100), (DUO, "me", 353),
        (DUO, "anybody want soup", 400), (STRANGER, "always", 1000),
    ])  # fmt: skip
    plans = [noanswer.plan(night, pick) for pick in range(4)]
    assert [say.shown for say in plans[0].says] == ["who owns the duck", "me"]
    assert plans[0].hook == "I typed this in Overwatch. The answer took over 4 minutes."
    assert [say.shown for say in plans[1].says] == ["is this a duck", "yes"]
    assert plans[2].hook == "My duo typed this in Overwatch. The answer took 10 minutes."
    assert plans[3].hook == plans[0].hook, "round again"
    assert plans[0].says[0].voice != plans[0].says[1].voice


@pytest.mark.parametrize("lines", [
    [(ME, "hello", 0), (STRANGER, "hi", 44)],  # too quick
    [(ME, "hello", 0)],  # never answered
    [(ME, "hello", 0), (ME, "hello again", 90)],  # only myself
    [(STRANGER, "hello", 0), (ME, "hi", 90)],  # somebody else waited
    [(ME, FLIP, 0), (STRANGER, "hi", 90)],  # nothing a voice or a font could do
    [(ME, "hello", 0), (STRANGER, FLIP, 90)],
    [(ME, "hello", 0), (STRANGER, "a" * 80, 90)],
])  # fmt: skip
def test_no_such_wait_is_no_video(rig, lines):
    assert noanswer.plan(talk(rig, lines), 0) is None


def test_a_wait_never_goes_over_into_the_next_match(rig):
    talk(rig, [(ME, "hello", 0)], ago=9000)
    night = talk(rig, [(STRANGER, "hi", 0)], ago=5000)
    assert len(night.matches) == 2 and noanswer.plan(night, 0) is None


def test_when_i_type_twice_the_wait_counts_from_the_second_line(rig):
    night = talk(rig, [(ME, "hello", 0), (ME, "anybody", 60), (STRANGER, "hi", 120)])
    plan = noanswer.plan(night, 0)
    assert plan.says[0].shown == "anybody" and "1 minute." in plan.hook


def test_times_are_never_more_than_really_passed():
    said = [noanswer.length(s) for s in (45, 59, 60, 119, 120, 299)]
    assert said == ["45 seconds", "59 seconds", "1 minute", "over 1 minute", "2 minutes",
                    "over 4 minutes"]  # fmt: skip
    assert noanswer.clock(253.9) == "4:13"


def test_a_bell_per_minute_or_per_ten_seconds_of_a_short_wait():
    assert noanswer.bells(47) == [10, 20, 30, 40]
    assert noanswer.bells(253) == [60, 120, 180, 240]
    assert len(noanswer.bells(3600)) <= 20


@pytest.mark.parametrize("wait", [50, 253, 1400])
def test_the_film(rig, wait):
    plan = noanswer.plan(talk(rig, [(ME, "who owns the duck", 0), (STRANGER, "me", wait)]), 0)
    film = film_of(plan)
    frames = film.frames
    assert 10 <= frames.seconds <= 20 and film.mix.seconds == pytest.approx(frames.seconds)
    assert frames.shows(0) == "" and frames.shows(frames.runs_at) == "0:00"
    counted = [frames.shows(n / 30) for n in range(frames.frames)]
    before = counted[round(frames.answered * 30) - 1]
    assert wait - wait / 60 - 2 <= int(before[:-3]) * 60 + int(before[-2:]) <= wait
    assert frames.shows(frames.answered) == "0:00" and counted[-1] in ("0:02", "0:03")
    middle = round((frames.runs_at + frames.answered) / 2 * 30)
    assert frames.image(middle).tobytes() != frames.image(middle + 1).tobytes()
    assert any(film.mix.pcm(("voice",))) and any(film.mix.pcm(("music",)))
    assert any(film.mix.pcm(("effect",)))


def test_everything_stays_in_the_safe_zone_and_over_the_footer(rig):
    long = "will anybody here explain the duck or do i guess"
    plan = noanswer.plan(talk(rig, [(DUO, long, 0), (STRANGER, long[::-1], 1399)]), 0)
    frames = film_of(plan, tiktok_rig.mute).frames
    spots = [0, 40, *range(60, frames.frames, 40), frames.frames - 1]
    for frame in spots:
        box = ImageChops.difference(frames.image(frame), frames.behind(frame)).getbbox()
        assert SAFE[0] <= box[0] and box[2] <= SAFE[2], (frame, box)
        assert SAFE[1] <= box[1] and box[3] <= SAFE[3] - 60, (frame, box)


def test_the_hint_and_the_empty_evening_say_it_plainly():
    assert not noanswer.IDEA.ai and noanswer.IDEA.hint.endswith("Nothing is sent.")
    assert noanswer.IDEA.nothing.count(".") == 1 and "45 seconds" in noanswer.IDEA.nothing


def test_a_line_the_videos_never_show_was_an_answer_too(rig):
    lines = [(ME, "does anyone hear a duck", 10), (STRANGER, tiktok_rig.WITH_NAME, 40),
             (DUO, "quack", 130)]  # fmt: skip
    assert noanswer.waits(talk(rig, lines)) == [], "somebody did answer after 30 s"


def test_a_hole_in_the_recording_is_not_a_wait(rig):
    night = talk(rig, [(ME, "does anyone hear a duck", 10), (DUO, "quack", 130)])
    assert len(noanswer.waits(night)) == 1
    first = night.lines()[0]
    rig.store.close_gap(rig.store.open_gap(first.ts + 20, "paused"), first.ts + 60)
    assert noanswer.waits(night) == []
