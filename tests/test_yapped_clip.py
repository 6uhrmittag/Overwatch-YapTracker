"""YAPPED as a video (#806): the frames. A made-up year only."""

from dataclasses import replace

import pytest
from PIL import ImageChops

from yaptracker import yapped_clip
from yaptracker.clip import FPS, HEIGHT, SAFE, WIDTH
from yaptracker.ui import yapped_demo, yapped_slides
from yaptracker.ui.yapped_people import Extras
from yaptracker.yapped_clip import BEAT, Scene, YappedClip, best_of, plain


def video(y=None, **more) -> YappedClip:
    y = y or yapped_demo.year()
    return YappedClip(best_of(yapped_slides.build(y, Extras()), y, yapped_demo._AI, **more), y.year)


def words(scenes) -> str:
    return " ".join(f"{s.kicker} {s.big} {s.line} {s.small}" for s in scenes)


def test_about_a_minute_and_it_ends_on_the_share_picture():
    clip = video()
    assert 40 <= clip.seconds <= 60
    assert clip.scenes[-1].picture is not None and clip.scenes[-3].card is not None
    assert clip.cover().size == (WIDTH, HEIGHT)
    assert clip.cover() == clip.image(clip.frames - 1)


def test_a_thin_year_is_short_and_still_a_video():
    y = replace(yapped_demo.year(), played_matches=3, my_typed=4)  # a fresh spawn
    clip = video(y)
    assert len(clip.scenes) == 4 and clip.seconds < 25


def test_nothing_leaves_the_safe_zone():
    clip = video()
    left, top, right, bottom = SAFE
    for frame in range(clip.frames):  # every pop, count-up and shake
        for box in clip.boxes(frame):
            assert left <= box[0] < box[2] <= right and top <= box[1] < box[3] <= bottom, (
                frame, box)  # fmt: skip


def test_no_name_no_note_no_chat_line_gets_in():
    """The show may name people, a public video may not."""
    y = yapped_demo.year()
    named = replace(y, top_words=(("PixelPanda", 900), *y.top_words), share_word=("uwu", 401))
    scenes = best_of(yapped_slides.build(named, Extras()), named, yapped_demo._AI)
    said = words(scenes).casefold()
    people = [p.name for p in (*y.podium, *y.nopes)] + [p.note for p in y.podium if p.note]
    for secret in (*people, yapped_demo.CREW, "hello is this thing on"):
        assert secret.casefold() not in said, secret
    assert "UWU" in words(scenes).upper() and "podium" in said  # the slides themselves stay
    assert all(s.picture is None for s in scenes[:-1])  # only the share picture is a picture


def test_without_a_nameless_word_there_is_no_word_of_the_year():
    y = replace(yapped_demo.year(), share_word=None)
    assert "word of the year" not in words(best_of(yapped_slides.build(y, Extras()), y,
                                                    yapped_demo._AI)).casefold()  # fmt: skip


def test_the_crews_name_only_when_asked_for():
    y = yapped_demo.year()
    slides = yapped_slides.build(y, Extras(crew=yapped_demo.CREW))
    assert yapped_demo.CREW in words(best_of(slides, y, yapped_demo._AI, crew=yapped_demo.CREW))


def test_the_number_counts_up_and_then_the_frames_stand_still():
    clip = YappedClip([Scene(big="You yapped {n} times.", line="13 of them twice.", count=13)])
    early, late = clip._shown(4 + 1), clip._shown(4 + 20)
    assert early[0][1] != late[0][1] and late[0][1][-1] == "13"
    assert "13 of them twice." in " ".join(clip._shown(119)[1][1])  # the other 13 stays
    runs = list(clip.runs())
    assert sum(count for _, count in runs) == clip.frames == 8 * BEAT
    assert len(runs) < clip.frames / 2 and runs[-1][1] > FPS  # most of it is drawn once


def test_emoji_without_a_picture_are_left_out_not_drawn_as_boxes():
    assert plain("Rank {n}. \U0001f948") == "Rank {n}."
    assert plain("Your podium \U0001f947\U0001f948\U0001f949") == "Your podium"
    assert plain("Savages.\U0001f480\ufe0f") == "Savages. \U0001f480"
    assert (
        plain("King\u2019s Row \u00b7 L\u00facio \u2026")
        == "King\u2019s Row \u00b7 L\u00facio \u2026"
    )


def test_a_video_needs_a_scene():
    with pytest.raises(ValueError):
        YappedClip([])


def test_the_preview_is_the_video_small():
    clip = YappedClip([Scene(big="gg", kicker="Your word of the year", beats=4)])
    assert clip.preview()[:4] == b"RIFF"
    assert yapped_clip.SECONDS == 60


def test_a_bundled_emoji_is_drawn_and_a_missing_one_is_dropped():
    said = plain("Nobody here says gg. Savages. \U0001f480\U0001f948")
    assert "\U0001f480" in said and "\U0001f948" not in said
    scene = dict(kicker="You vs your crew", big="Who yaps more?", mood="orange")
    with_it = YappedClip([Scene(line=said, **scene)])
    without = YappedClip([Scene(line=plain("Nobody here says gg. Savages."), **scene)])
    last = with_it.frames - 1
    a, b = with_it.image(last), without.image(last)
    assert ImageChops.difference(a, b).getbbox() is not None  # the picture was drawn
    for frame in range(with_it.frames):
        for left, top, right, bottom in with_it.boxes(frame):
            assert SAFE[0] <= left < right <= SAFE[2] and SAFE[1] <= top < bottom <= SAFE[3]


def test_an_emoji_never_stands_on_a_row_by_itself():
    rows = yapped_clip._wrapped("Nobody here says gg. Savages. \U0001f480", "bold", 52, 780)
    assert rows == ["Nobody here says gg.", "Savages. \U0001f480"]


def test_the_first_number_says_what_it_counts():
    kickers = {s.kicker: s for s in video().scenes}
    scene = kickers["Chat lines I typed in Overwatch in 2026"]
    assert "yapped" in scene.big.casefold()
