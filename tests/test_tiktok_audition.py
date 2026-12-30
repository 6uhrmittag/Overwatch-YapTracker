"""The audition (#1072): which line it takes, who steps up, and the film."""

import numpy as np
import pytest
from PIL import ImageChops

import tiktok_rig
from tiktok_rig import DUO, ME, STRANGER
from yaptracker import days
from yaptracker.clip import SAFE
from yaptracker.tiktok_lab import _make, audition
from yaptracker.tiktok_lab._night import Night
from yaptracker.voice import characters

pytestmark = pytest.mark.usefixtures("midday")


def talk(rig, lines, ago=3000.0) -> Night:
    """One match with these (who, text), ten seconds apart."""
    rig.start("Rialto", ago=ago)
    for n, (who, text) in enumerate(lines):
        rig.say(who, text, ago=ago - 10 * n)
    rig.end(ago=ago - 1500)
    return Night(days.day_of(rig.tracker.match_started_at))


def film_of(plan, speak=tiktok_rig.speak):
    return plan.film(_make.takes(plan, "all", speak))


def lines_of(plan):
    return {say.shown for say in plan.says[2:]}


def test_the_shortest_line_of_mine_or_my_duos_gets_the_audition(rig):
    night = talk(rig, [(ME, "i am the bus now"), (STRANGER, "hi"), (DUO, "beep beep"),
                       (ME, "soup"), (ME, "Soup")])  # fmt: skip
    plans = [audition.plan(night, pick) for pick in range(4)]
    assert [lines_of(plan) for plan in plans] == [
        {"soup"}, {"beep beep"}, {"i am the bus now"}, {"soup"}]  # fmt: skip
    assert plans[0].shown[0] == "me:" and plans[1].shown[0] == "my duo:"
    assert plans[0].hook == "Auditions for one Overwatch chat line"


@pytest.mark.parametrize("lines", [
    [(STRANGER, "hi")],  # not ours
    [(ME, "k"), (ME, "x" * 25)],  # too short, too long
    [(ME, "123"), (ME, "?!"), (ME, "(╯°□°)╯︵ ┻━┻"), (ME, "\u043f\u0440\u0438\u0432\u0435\u0442")],
])  # fmt: skip
def test_no_line_to_audition_for_is_no_video(rig, lines):
    assert audition.plan(talk(rig, lines), 0) is None


def test_four_different_characters_of_the_app_and_others_for_another_one():
    ids = [number for number, _ in audition.CAST]
    assert sorted(ids) == sorted(characters.IDS) and len({c for _, c in audition.CAST}) == 7
    for pick in range(8):
        assert len({voice.name for voice, _ in audition.cast(pick)}) == 4
    assert audition.cast(0) != audition.cast(1)


def test_three_say_it_and_the_fourth_is_only_named(rig):
    plan = audition.plan(talk(rig, [(ME, "soup")]), 0)
    cast = [voice for voice, _ in audition.cast(0)]
    assert [say.voice for say in plan.says[2:]] == cast[:3]
    assert [say.shown for say in plan.says[:2]] == ["We'll call you.", "Next."]
    assert list(plan.shown[1:]) == [voice.name for voice in cast]


def test_the_film(rig):
    plan = audition.plan(talk(rig, [(ME, "i want soup now")]), 0)
    film = film_of(plan)
    frames = film.frames
    assert 10 <= frames.seconds <= 20 and film.mix.seconds == pytest.approx(frames.seconds)
    assert len(frames.tries) == 4 and frames.tries[3].speaks is None
    order = [t for turn in frames.tries for t in (turn.start, turn.carded, turn.leaves, turn.ends)]
    assert order == sorted(order) and order[0] >= 2 and order[-1] < frames.seconds - 1

    def at(t):
        return np.asarray(frames.image(round(t * 30)), int)

    for turn in frames.tries[:3]:
        assert turn.start < turn.speaks < turn.carded
        spoken, card = at(turn.speaks + 0.4), at(turn.carded + 0.4)
        assert (card[620, 330] > 200).all() and (spoken[620, 330] < 120).all(), "then the card"
    assert at(0)[560:1100].tobytes() != at(1)[560:1100].tobytes(), "the script moves"
    assert np.abs(at(0) - at(frames.tries[3].ends + 0.02)).mean() < 2, "it ends where it began"
    assert any(film.mix.pcm(("voice",))) and any(film.mix.pcm(("music",)))
    assert any(film.mix.pcm(("effect",)))


def test_the_mouth_moves_without_a_voice_on_this_pc_too(rig):
    plan = audition.plan(talk(rig, [(ME, "soup")]), 0)
    frames = film_of(plan, tiktok_rig.mute).frames
    first = round((frames.tries[0].speaks + 0.4) * 30)
    a, b = (frames.image(n).crop((400, 1000, 600, 1160)).tobytes() for n in (first, first + 3))
    assert a != b


@pytest.mark.parametrize("text", ["mmmmmm wwwwww mmmmmm www", "soup"])
def test_everything_stays_in_the_safe_zone_and_over_the_footer(rig, text):
    frames = film_of(audition.plan(talk(rig, [(DUO, text)]), 1)).frames
    spots = [0.0, frames.seconds - 0.05]
    for turn in frames.tries:
        spots += [turn.start + 0.05, turn.carded - 0.1, turn.carded + 0.27, turn.ends - 0.05]
    for t in spots:
        frame = int(t * 30)
        box = ImageChops.difference(frames.image(frame), frames.behind(frame)).getbbox()
        assert SAFE[0] <= box[0] and box[2] <= SAFE[2], (frame, box)
        assert SAFE[1] <= box[1] and box[3] <= SAFE[3] - 60, (frame, box)


def test_the_hint_and_the_empty_evening_say_it_plainly():
    assert not audition.IDEA.ai and audition.IDEA.hint.endswith("Nothing is sent.")
    assert audition.IDEA.nothing.count(".") == 1 and "short line" in audition.IDEA.nothing


def test_a_player_called_like_a_character_does_not_stop_the_audition(rig):
    from yaptracker.silly import slug

    called = [(character.name, "hello") for character in characters.CHARACTERS]
    night = talk(rig, [(ME, "soup"), *called])  # somebody is called like each of them tonight
    plan = audition.plan(night, 0)
    assert plan is not None and len(plan.house) == 4 and set(plan.house) <= set(plan.shown)
    assert not night.names_nobody_here(plan.house[0])  # read as chat it would be a name
    rest = [text for text in _make._texts(plan) if text not in plan.house]
    assert all(night.names_nobody_here(text) and slug.calm(text) for text in rest)
