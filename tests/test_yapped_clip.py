"""YAPPED as a video (#806): the frames. A made-up year only."""

import re
from dataclasses import replace
from functools import lru_cache

import pytest
from PIL import Image, ImageChops

from yaptracker import video_art, yapped_cards, yapped_clip, yapped_share
from yaptracker.clip import FPS, HEIGHT, LOGO_HIGH, LOGO_WIDE, SAFE, WIDTH
from yaptracker.hook import FRAMES, Hooked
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


MAGENTA, GREEN = (255, 0, 255, 255), (0, 255, 0, 255)


def logo(colour=MAGENTA, size=(1200, 623)) -> Image.Image:
    """A coloured rectangle as `video_art.boxed` hands a logo over."""
    return video_art.fitted(Image.new("RGBA", size, colour), LOGO_HIGH, LOGO_WIDE, grow=True)


def found(picture: Image.Image, colour=MAGENTA) -> tuple[int, int, int, int] | None:
    """Where the picture has exactly this colour."""
    wanted = Image.new("RGB", picture.size, colour[:3])
    off = ImageChops.difference(picture, wanted).convert("L")
    return off.point(lambda v: 255 if v == 0 else 0).getbbox()


def parts(**own) -> list[YappedClip]:
    y = yapped_demo.year()
    made = yapped_clip.chapters(yapped_slides.build(y, Extras()), y, yapped_demo._AI)
    return [YappedClip(s, y.year, (n, len(made)), **own) for n, s in enumerate(made, 1)]


def settled(clip: YappedClip, index: int) -> Image.Image:
    return clip.image(clip.starts[index] + clip.scenes[index].beats * BEAT - 1)


def big(box) -> None:
    assert box is not None and box[2] - box[0] >= 400 and box[1] >= SAFE[1]
    assert abs((box[0] + box[2]) / 2 - WIDTH / 2) <= 1  # the picture's middle (Marv, 2026-12-30)


def small(box) -> None:
    """In the footer (#876): at the bottom of the safe zone, never near the story bars."""
    assert box is not None and box[2] - box[0] <= 150 and box[3] - box[1] <= 60
    assert SAFE[0] <= box[0] and box[3] <= SAFE[3] and box[1] >= SAFE[3] - 70


def apart(a, b) -> bool:
    return a[0] >= b[2] or a[2] <= b[0] or a[1] >= b[3] or a[3] <= b[1]


def clear(clip, frames=None) -> None:
    """Every frame: all in the safe zone, and the logo's box on no other drawn box."""
    for frame in frames or range(clip.frames):
        boxes, logos = clip.boxes(frame), clip.logo_boxes(frame)
        for box in boxes:
            assert SAFE[0] <= box[0] < box[2] <= SAFE[2], (frame, box)
            assert SAFE[1] <= box[1] < box[3] <= SAFE[3], (frame, box)
        for mark in logos:
            assert boxes.count(mark) == 1
            for box in boxes:
                assert box == mark or apart(box, mark), (frame, box, mark)


def test_the_logo_is_big_on_the_hook_the_first_cards_and_the_cover():
    best, chapters = video(), parts(logo=logo())
    best = YappedClip(best.scenes, best.year, logo=logo())
    assert len(chapters) == 4
    big(found(Hooked(best, "hello", logo=best.logo).image(0)))
    for clip in (best, *chapters):
        big(found(settled(clip, 0)))
        small(found(settled(clip, 1)))  # and small from then on, in the footer
    for clip in (best, chapters[-1]):  # logo on top, the share picture under it
        big(found(clip.cover()))
        share = clip._items[-1][0]
        assert share.top > clip._marks[-1][1][3] and share.top + share.height <= SAFE[3]
        assert share.picture.width >= 760  # still big: as wide as fits around the middle
        y = yapped_demo.year()  # the picture that is also the PNG has no logo in it
        assert clip.scenes[-1].picture == yapped_share.render(y, None, yapped_demo._AI.tagline)


def test_the_small_logo_stands_left_of_the_footers_words_centred_together():
    best = video()
    clip = YappedClip(best.scenes, best.year, logo=logo())
    (_, words), (_, mark) = clip._feet[1]
    assert mark[2] < words[0] and mark[1] < (words[1] + words[3]) / 2 < mark[3]
    assert abs((mark[0] + words[2]) / 2 - WIDTH / 2) <= 1
    assert found(settled(clip, 1)) == mark  # drawn where its box says
    assert len(clip._feet[0]) == 1 and clip._feet[-1] == []  # the big logo's scenes: no small one
    assert all(len(foot) == 1 for foot in best._feet[:-1])  # no logo: the words alone


@pytest.mark.parametrize("size", [(1200, 623), (1200, 200), (300, 900)],
                         ids=["stacked", "wide", "tall"])  # fmt: skip
def test_the_logo_stands_on_nothing_on_any_slide(size):
    """Every slide of the best-of and of the chapters ("Part 2/4" in the footer), with the hook
    in front: every pop, count-up, rise and shake."""
    best = video()
    for clip in (YappedClip(best.scenes, best.year, logo=logo(size=size)),
                 *parts(logo=logo(size=size))):  # fmt: skip
        assert all(clip.logo_boxes(start + 1) for start in clip.starts)  # a logo on every slide
        clear(clip, [*range(0, clip.frames, 2), clip.frames - 1])
    hooked = Hooked(clip, "my 2026 in Overwatch chat", number=(9731, "chat lines logged in 2026"),
                    logo=clip.logo)  # fmt: skip
    clear_hook(hooked)


def clear_hook(hooked: Hooked) -> None:
    for frame in range(FRAMES):
        boxes = hooked.boxes(frame)
        for box in boxes:
            assert SAFE[0] <= box[0] < box[2] <= SAFE[2], (frame, box)
            assert SAFE[1] <= box[1] < box[3] <= SAFE[3], (frame, box)
            assert box == hooked._logo[1] or apart(box, hooked._logo[1]), (frame, box)


@pytest.mark.parametrize("words", [9, 16], ids=["tall", "taller"])
def test_a_tall_slide_makes_way_for_the_logo(words):
    """No slide of the made-up year is this tall: as a first card and as a later one."""
    tall = Scene(
        kicker="Chat lines I typed in Overwatch in 2026 and more of them",
        big="You yapped {n} times and then some more of it all",
        count=3337,
        line=" ".join(["yapping"] * words),
        small="and nobody asked for any of it",
    )
    clip = YappedClip([tall, tall], logo=logo())
    clear(clip)
    bare = YappedClip([tall, tall])._items
    big(clip._marks[0][1])
    assert clip._items[0][0].top > bare[0][0].top  # the first card moved down, under the logo
    assert clip._items[1][-1].top <= bare[1][-1].top  # a later one up, if at all: off the footer


# a 30-word line under a long kicker and headline: no room under the big logo
WORDY = Scene(kicker="Chat lines I typed in Overwatch in 2026 and more of them",
              big="You yapped {n} times and then some more of it all", count=3337,
              line=" ".join(["yapping"] * 30), small="and nobody asked for any of it")  # fmt: skip


def card_first(headline: str, **more) -> Scene:
    card = yapped_cards.of(yapped_demo.year())
    return Scene(kicker="Your yapper card", big=headline, line="hi", card=card, shake=True,
                 beats=12, **more)  # fmt: skip


@pytest.mark.parametrize("scene", [
    card_first("You are\u2026"),
    card_first("You are the loudest of them all"),  # two rows
    card_first("You are by far the very loudest yapper this lobby has ever had to mute"),
    WORDY,
], ids=["card", "two-rows", "long-headline", "30-words"])  # fmt: skip
def test_a_first_card_never_runs_over_whatever_it_says(scene):
    clip = YappedClip([scene], logo=logo())
    assert clip.logo_boxes(0)
    clear(clip)


def test_a_first_card_with_no_room_under_the_big_logo_takes_the_small_one():
    clip = YappedClip([WORDY], logo=logo())
    assert clip._marks == [None]
    small(clip.logo_boxes(0)[0])


def test_a_slide_too_tall_for_any_logo_stays_as_it_was():
    scenes = [Scene(big="gg", line=" ".join(["yapping"] * 80))] * 2
    clip = YappedClip(scenes, logo=logo())
    assert clip._marks == [None, None] and clip.logo_boxes(0) == clip.logo_boxes(130) == []
    assert clip._items == YappedClip(scenes)._items
    assert clip._feet == YappedClip(scenes)._feet


def test_the_finale_that_opens_on_the_card_has_the_big_logo():
    """The one real first scene with a card: a last part with no chapter slide carried into
    it, or a year with no chapter at all."""
    y = yapped_demo.year()
    ending = yapped_clip._ending(y, yapped_demo._AI, None)
    for clip in (parts(logo=logo())[-1], YappedClip(ending, y.year, logo=logo())):
        assert clip.scenes[0].card is not None
        big(clip._marks[0][1])
        clear(clip)


def numbered(clip: YappedClip) -> list[int]:
    return [n for n, s in enumerate(clip.scenes)
            if s.count is not None and "{n}" in f"{s.kicker}{s.big}{s.line}{s.small}"]  # fmt: skip


def number_big(scene: Scene) -> bool:
    """A headline that is a number: one that counts up, or the "Top 1 %" that doesn't."""
    return "{n}" in scene.big or re.search(r"\d ?%", scene.big) is not None


def alone(clip: YappedClip, frame: int, n: int) -> tuple[Image.Image, Image.Image]:
    """Where item `n` stands in this frame: as drawn, and the same place without anything."""
    index = clip._where(frame)[0]
    at = [shown[0] for shown in clip._shown(frame)].index(n)
    placed = clip._placed(frame)
    sprite, left, top, alpha = placed[at]
    assert alpha > 0
    box = (left, top, left + sprite.width, top + sprite.height)
    for i, (other, x, y, _) in enumerate(placed):  # nothing else there: the ink is the number's
        assert i == at or apart(box, (x, y, x + other.width, y + other.height))
    return clip.image(frame).crop(box), clip._stage(index).convert("RGB").crop(box)


@pytest.mark.parametrize("own", [{}, {"logo": logo()}], ids=["bare", "logo"])
def test_a_number_headline_is_there_from_frame_0(own):
    """#884: a screenshot of any frame of a number slide has its number, the first included."""
    best = video()
    rank_one = video(replace(yapped_demo.year(), my_rank=1))  # "Top 1 %": nothing counts up
    assert any("%" in s.big and "{n}" not in s.big for s in rank_one.scenes)
    seen = 0
    for clip in (YappedClip(best.scenes, best.year, **own), rank_one, *parts(**own)):
        for index, scene in enumerate(clip.scenes):
            if not number_big(scene):
                continue
            (n,) = [n for n, item in enumerate(clip._items[index])
                    if item.how == "pop" and item.picture is None]  # fmt: skip
            assert clip._items[index][n].at == 0
            start = clip.starts[index]
            for frame in range(start, start + scene.beats * BEAT):
                rows = next(rows for item, rows, *_ in clip._shown(frame) if item == n)
                said = " ".join(rows)
                assert re.search(r"\d", said) and "{n}" not in said, (frame, rows)
            # the digits themselves are in frame 0's picture: without them it is another one
            item = clip._items[index][n]
            rows = next(rows for other, rows, *_ in clip._shown(start) if other == n)
            counting = len(rows) > len(item.rows)  # the number counting up stands last
            number = rows[-1] if counting else re.search(r"[\d.]+ ?%", " ".join(rows))[0]
            blank = tuple(row.replace(number, "") for row in (rows[:-1] if counting else rows))
            assert blank != (rows[:-1] if counting else rows)
            without = yapped_clip._draw_text(blank, item.family, item.size, item.fill)
            assert clip._sprite(index, n, rows).tobytes() != without.tobytes()
            drawn, empty = alone(clip, start, n)
            assert drawn.tobytes() != empty.tobytes(), (clip.part, scene.big)
            seen += 1
    assert seen >= 12


def test_a_word_headline_still_comes_after_its_kicker():
    clip = YappedClip([Scene(kicker="Your word of the year", big="uwu")])
    assert [item.at for item in clip._items[0]] == [0, BEAT]


@pytest.mark.parametrize("own", [{}, {"logo": logo()}], ids=["bare", "logo"])
def test_every_number_slide_shows_its_number_by_its_mid_point(own):
    """#876: in the best-of and in every chapter, with the hook in front: the final number
    stands, all in, and it is in the picture the encoder gets for that frame."""
    best = video()
    seen = 0
    for clip in (YappedClip(best.scenes, best.year, **own), *parts(**own)):
        hooked = Hooked(
            clip, "my 2026 in Overwatch chat", number=(9731, "chat lines logged in 2026"), **own
        )
        for index in numbered(clip):
            scene = clip.scenes[index]
            mid = clip.starts[index] + scene.beats * BEAT // 2
            final = f"{scene.count:,}"
            there = [(n, rows) for n, rows, *moving in clip._shown(mid)
                     if rows and rows[-1] == final and moving == [100, 20, 0, 0]]  # fmt: skip
            assert len(there) == 1, (clip.part, index, scene.big, scene.line)
            n, rows = there[0]
            item = clip._items[index][n]
            assert final in " ".join(rows[:-1])
            # the number is in the encoder's picture, in the slide's colour: without it the
            # same rows are another picture
            sprite = clip._sprite(index, n, rows)
            blank = yapped_clip._draw_text(
                tuple(row.replace(final, "") for row in rows[:-1]), item.family, item.size,
                item.fill)  # fmt: skip
            assert sprite.tobytes() != blank.tobytes()
            left = WIDTH // 2 - sprite.width // 2
            box = (left, item.top, left + sprite.width, item.top + sprite.height)
            drawn = hooked.image(FRAMES + mid).crop(box)
            stage = clip._stage(index).convert("RGB").crop(box)
            laid = stage.copy()
            laid.paste(sprite, (0, (item.height - sprite.height) // 2), sprite)
            assert drawn.tobytes() == laid.tobytes() != stage.tobytes()
            seen += 1
    assert seen >= 12


def test_a_light_ground_gets_the_dark_logo(monkeypatch):
    """No mood of today is that light: the ground is made up."""
    both = {"logo": logo(), "logo_dark": logo(GREEN)}
    scenes = video().scenes
    night = YappedClip(scenes, **both)
    assert found(night.cover()) and not found(night.cover(), GREEN)
    white = lru_cache(maxsize=1)(lambda mood: Image.new("RGBA", (WIDTH, HEIGHT), "white"))
    monkeypatch.setattr(yapped_clip, "_ground", white)
    day = YappedClip(scenes, **both)
    for index in (0, 1, len(scenes) - 1):  # big, small, over the share picture
        picture = settled(day, index)
        assert found(picture, GREEN) and not found(picture)


def test_without_a_logo_the_video_is_as_it_was():
    clip = video()
    assert clip._marks == [None] * len(clip.scenes)
    assert (clip._items[0][0].top, clip._items[-1][0].top) == (572, 375)
    assert clip._items[-1][0].picture.size == (800, 1000)  # as wide as fits around the middle
    before = settled(clip, 1)
    assert found(settled(YappedClip(clip.scenes, clip.year, logo=logo()), 1))  # no shared cache
    assert settled(YappedClip(clip.scenes, clip.year), 1) == before
