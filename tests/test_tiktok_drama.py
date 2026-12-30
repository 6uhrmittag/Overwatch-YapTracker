"""Chat drama (#1064): which exchange it finds, its cards, who speaks, what a voice never
tries to say, and the last card (the house's, or the AI's when it may be shown)."""

from datetime import datetime

import pytest

import tiktok_rig
from yaptracker import days
from yaptracker.tiktok_lab import _make, drama
from yaptracker.tiktok_lab._night import Night

FLIP = "(╯°□°)╯︵ ┻━┻"

pytestmark = pytest.mark.usefixtures("midday")


def talk(rig, lines, place="Rialto", ago=900.0) -> Night:
    """One match with these (who, text, seconds after the first line)."""
    rig.start(place, ago=ago + 60)
    for who, text, after in lines:
        rig.say(who, text, ago=ago - after)
    rig.end(ago=ago - 400)
    return Night(days.day_of(rig.tracker.match_started_at))


SOUP = [(tiktok_rig.DUO, "winner buys soup", 0), (tiktok_rig.ME, "i want soup now", 8),
        (tiktok_rig.STRANGER, "soup is a drink", 20), (tiktok_rig.ME, FLIP, 31)]  # fmt: skip


@pytest.mark.parametrize(("hour", "minute", "said"), [
    (19, 16, "Sixteen minutes past seven."), (19, 0, "Seven o'clock sharp."),
    (0, 30, "Half past twelve."), (23, 45, "A quarter to twelve."), (13, 1, "One minute past one."),
    (9, 15, "A quarter past nine."), (21, 59, "One minute to ten."),
    (8, 21, "Twenty-one minutes past eight."),
])  # fmt: skip
def test_the_narrator_says_the_time_in_words(hour, minute, said):
    assert drama.clock(datetime(2026, 3, 4, hour, minute).timestamp()) == said


def test_it_finds_a_short_exchange_and_plays_it(rig):
    night = talk(rig, SOUP)
    plan = drama.plan(night, 0)
    said = [say.shown for say in plan.says]
    assert said[0].startswith("Rialto. ") and said[1:4] == [line[1] for line in SOUP[:3]]
    assert said[4] == "", "a table flip is drawn, never said or spelled"
    assert plan.says[4].voice is None and plan.says[0].voice == drama.NARRATOR
    voices = [say.voice.name for say in plan.says[1:4]]
    assert voices[1] != voices[0] != voices[2] and len(set(voices)) == 3, "a voice per speaker"
    assert said[-1] == drama.house_ending(drama.exchanges(night)[0], 0)
    assert "soup incident" in plan.shown[0]
    assert "Overwatch" in plan.hook


def test_too_little_too_far_apart_or_only_strangers_is_no_drama(rig):
    assert drama.plan(talk(rig, SOUP[:2]), 0) is None
    apart = [(who, text, n * 80) for n, (who, text, _) in enumerate(SOUP)]
    assert drama.plan(talk(rig, apart, ago=5000), 0) is None
    strangers = [(tiktok_rig.STRANGER, text, n * 5) for n, (_, text, _) in enumerate(SOUP[:3])]
    assert drama.plan(talk(rig, strangers, ago=9000), 0) is None
    assert "3 lines" in drama.IDEA.nothing


def test_a_long_exchange_is_cut_to_six_lines_and_a_pause_gets_a_card(rig):
    many = [(tiktok_rig.ME if n % 2 else tiktok_rig.DUO, f"soup fact number {n}", n * 4)
            for n in range(9)]  # fmt: skip
    plan = drama.plan(talk(rig, many), 0)
    assert sum(say.voice is not None and say.voice != drama.NARRATOR for say in plan.says) == 6
    paused = [SOUP[0], SOUP[1], (tiktok_rig.DUO, "still no soup", 60)]
    plan = drama.plan(talk(rig, paused, ago=6000), 1)
    cards = [say.shown for say in plan.says if say.voice == drama.NARRATOR]
    assert drama.LATER in cards or any("soup fact" in s.shown for s in plan.says)


def test_the_house_ending_is_about_the_talk_and_the_same_every_time(rig):
    night = talk(rig, SOUP)
    lines = drama.exchanges(night)[0]
    assert drama.thing(lines) == "soup"
    assert drama.house_ending(lines, 0) == drama.house_ending(lines, 0)
    endings = {drama.house_ending(lines, pick) for pick in range(len(drama.ENDINGS))}
    assert len(endings) > 2 and all(end.endswith(".") for end in endings)
    for ending in drama.ENDINGS:
        low = ending.lower()
        assert not any(word in low for word in ("won", "lost", "win", "lose", "bad", "worst"))


def test_the_ais_card_is_asked_only_when_the_video_is_made_with_own_lines_only(rig):
    night = talk(rig, SOUP)
    asked = []

    class Door:
        def ask(self, job, task, facts, lines, demo=""):
            asked.append((job, task, facts, lines))
            return True

        def answer(self, job):
            return "The soup was a metaphor"

    night.ai = Door()
    plan = drama.plan(night, 0)
    assert not asked, "comparing the evening's ideas costs no request"
    done = plan.finish()
    assert done.says[-1].shown == "The soup was a metaphor."
    job, task, facts, lines = asked[0]
    assert job.startswith("tiktok.drama:") and task == drama.TASK and facts == {"map": "Rialto"}
    texts = [line.text for line in lines]
    assert texts == ["winner buys soup", "i want soup now", FLIP]
    assert all(type(line).__name__ == "OwnLine" for line in lines), "never a stranger's line"


@pytest.mark.parametrize("answer", [
    "", None, "He was the worst player in the lobby.", f"{tiktok_rig.STRANGER} never got soup.",
    "They lost the match after that.", "a " * 30, "Line one.\nLine two.",
])  # fmt: skip
def test_an_answer_that_may_not_be_shown_gives_the_house_ending(rig, answer):
    night = talk(rig, SOUP)

    class Door:
        def ask(self, *a, **k):
            return True

        def answer(self, job):
            return answer or ""

    night.ai = Door()
    done = drama.plan(night, 0).finish()
    assert done.says[-1].shown == drama.house_ending(drama.exchanges(night)[0], 0)


def test_no_key_means_the_house_ending_at_once(rig):
    night = talk(rig, SOUP)

    class Door:
        def ask(self, *a, **k):
            return False

        def answer(self, job):
            raise AssertionError("nothing was asked")

    night.ai = Door()
    assert drama.plan(night, 0).finish().says[-1].shown in {
        e.format(thing="soup") for e in drama.ENDINGS}  # fmt: skip


def test_the_film_cards_bubbles_flip_and_sound(rig):
    night = talk(rig, SOUP)
    plan = drama.plan(night, 0)
    film = plan.film(_make.takes(plan, "all", tiktok_rig.speak))
    frames = film.frames
    assert 8 <= frames.seconds <= 25
    kinds = [beat.kind for beat in frames.beats]
    assert kinds == ["card", "line", "line", "line", "flip", "card"]
    assert frames.starts == sorted(frames.starts) and frames.starts[0] >= 1.0

    def at(n, plus=0.5):
        return frames.image(round((frames.starts[n] + plus) * 30)).convert("RGB")

    assert at(0).getpixel((540, 20)) == (0, 0, 0), "film bars on a narrator's card"
    assert at(5).getpixel((540, 1900)) == (0, 0, 0)
    assert at(1).getpixel((540, 20)) != (0, 0, 0)
    assert at(4, 0.2).tobytes() != at(4, 0.6).tobytes(), "the table flies"
    assert frames.image(0).tobytes() != frames.image(60).tobytes()
    assert any(film.mix.pcm(("voice",))) and any(film.mix.pcm())


def test_a_kaomoji_gets_a_little_face_and_no_voice(rig):
    lines = [SOUP[0], SOUP[1], (tiktok_rig.DUO, "(づ｡◕‿‿◕｡)づ", 15)]
    plan = drama.plan(talk(rig, lines), 0)
    film = plan.film(_make.takes(plan, "all", tiktok_rig.speak))
    assert [beat.kind for beat in film.frames.beats][-2] == "face"
    assert plan.says[-2].voice is None


def test_the_hint_says_what_is_sent():
    assert drama.IDEA.ai and "own and your duo's lines" in drama.IDEA.hint


def test_a_question_mark_is_shown_as_typed_in_a_bubble_nobody_reads_out(rig):
    lines = [SOUP[0], (tiktok_rig.ME, "???", 6), (tiktok_rig.DUO, "soup. the soup.", 12)]
    plan = drama.plan(talk(rig, lines), 0)
    film = plan.film(_make.takes(plan, "all", tiktok_rig.speak))
    assert [beat.kind for beat in film.frames.beats] == ["card", "line", "line", "line", "card"]
    assert plan.says[2].shown == "???" and plan.says[2].voice is None
    assert not drama.drawn("?") and not drama.drawn("...") and drama.drawn(FLIP)
