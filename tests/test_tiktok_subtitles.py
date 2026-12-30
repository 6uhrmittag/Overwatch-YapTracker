"""Subtitles for nobody (#1099): which lines make a film, and the film. Made-up chat."""

import pytest
from PIL import ImageChops

import tiktok_rig
from tiktok_rig import DUO, ME, STRANGER
from yaptracker import days
from yaptracker.clip import SAFE
from yaptracker.tiktok_lab import _make, subtitles
from yaptracker.tiktok_lab._night import Night

pytestmark = pytest.mark.usefixtures("midday")


def evening(rig, lines, ago=3000.0) -> Night:
    rig.start("Rialto", ago=ago)
    for who, text, after in lines:
        rig.say(who, text, ago=ago - after)
    rig.end(ago=ago - 1500)
    return Night(days.day_of(rig.tracker.match_started_at))


CHAT = [(STRANGER, "is anyone else hungry", 10), (ME, "always", 20),
        (STRANGER, "the payload is my friend now", 300), (STRANGER, "we talk", 310),
        (DUO, "ok", 500), (STRANGER, "ok", 520), (DUO, "ok then", 530)]  # fmt: skip


def shown(plan):
    return [say.shown for say in plan.says]


def test_an_exchange_with_an_own_line_comes_first_the_shortest_before_the_longer(rig):
    night = evening(rig, CHAT)
    plans = [subtitles.plan(night, pick) for pick in range(3)]
    assert shown(plans[0]) == ["ok", "ok", "ok then"]
    assert shown(plans[1]) == ["is anyone else hungry", "always"]
    assert shown(plans[2]) == shown(plans[0]), "one speaker alone is no exchange: round again"
    assert plans[0].hook == "Overwatch chat, subtitled like a serious foreign film"
    assert {"my duo: ok", "somebody: ok", "(wind)", "The end", "part 2 tomorrow"} <= set(
        plans[0].shown
    )
    assert len({say.voice for say in plans[0].says}) == 1, "one voice reads the subtitles"


@pytest.mark.parametrize("lines", [
    [(ME, "hi", 10)],
    [(ME, "hi", 10), (ME, "anybody", 20)],
    [(ME, "hi", 10), (STRANGER, "hello", 200)],
    [(ME, "x" * 41, 10), (STRANGER, "hello", 20)],
    [(ME, "(╯°□°)╯︵ ┻━┻", 10), (STRANGER, "hello", 20)],
])  # fmt: skip
def test_no_two_short_lines_close_to_each_other_is_no_film(rig, lines):
    assert subtitles.plan(evening(rig, lines), 0) is None
    assert "two short lines" in subtitles.IDEA.nothing


def test_lines_that_may_not_be_shown_are_not_in_a_film(rig):
    night = evening(rig, [(STRANGER, tiktok_rig.WITH_NAME, 10), (ME, tiktok_rig.ABOUT_RESULT, 20),
                          (ME, "soup", 30), (DUO, "soup", 40)])  # fmt: skip
    assert shown(subtitles.plan(night, 0)) == ["soup", "soup"]


def test_the_film_subtitles_wind_between_them_and_the_end(rig):
    plan = subtitles.plan(evening(rig, CHAT), 0)
    film = plan.film(_make.takes(plan, "all", tiktok_rig.speak))
    frames = film.frames
    assert 8 <= frames.seconds <= 25
    assert len(frames.cues) == 2 * len(plan.says), "wind after every line"
    assert all(a[1] <= b[0] for a, b in zip(frames.cues, frames.cues[1:], strict=False))
    assert frames.cues[-1][1] <= frames.ends < frames.more < frames.seconds

    def at(seconds):
        return frames.image(round(seconds * 30)).convert("RGB").tobytes()

    first = frames.cues[0]
    assert at(first[0] - 0.2) != at(first[0] + 0.2)
    assert at(0.2) != at(0.7), "the dot walks from the first frame on"
    assert at(frames.seconds - 0.6) != at(frames.seconds - 0.2), "never frozen"
    assert any(film.mix.pcm(("voice",))) and any(film.mix.pcm(("music",)))


def test_everything_stays_in_the_safe_zone_and_over_the_footer(rig):
    long = [(ME, "mmmmmmmm wwwwwwww mmmmmmmm wwwwwwww mmmm", 10),
            (STRANGER, "wwwwwwww mmmmmmmm wwwwwwww mmmmmmmm wwww", 20)]  # fmt: skip
    plan = subtitles.plan(evening(rig, long), 0)
    frames = plan.film(_make.takes(plan, "all", tiktok_rig.speak)).frames
    for frame in range(0, round(frames.ends * 30), 7):  # then the whole picture goes dark
        box = ImageChops.difference(frames.image(frame).convert("RGB"),
                                    frames.behind(frame).convert("RGB")).getbbox()  # fmt: skip
        assert box is not None, frame
        assert SAFE[0] <= box[0] and box[2] <= SAFE[2], (frame, box)
        assert SAFE[1] <= box[1] and box[3] <= SAFE[3] - 60, (frame, box)


def test_a_third_line_that_cant_be_shown_does_not_cost_the_two_before_it(rig):
    night = evening(rig, [(ME, "soup", 10), (STRANGER, "spoon", 20), (DUO, "x" * 41, 30)])
    assert shown(subtitles.plan(night, 0)) == ["soup", "spoon"]


def test_somebody_called_like_one_of_its_own_words_does_not_stop_the_film(rig):
    night = evening(rig, [(ME, "soup", 10), ("Wind", "spoon", 20), ("Cinema", "fork", 400)])
    plan = subtitles.plan(night, 0)
    assert not night.names_nobody_here(subtitles.WIND) and subtitles.WIND in plan.house
    assert all(text in plan.house or night.names_nobody_here(text) for text in _make._texts(plan))


def test_the_hint_says_nothing_is_sent():
    assert not subtitles.IDEA.ai and "Nothing is sent" in subtitles.IDEA.hint
