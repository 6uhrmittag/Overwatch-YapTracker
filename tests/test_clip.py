"""A yap clip's frames (#787): timing on the beat, and nothing drawn outside the safe zone."""

import numpy as np
import pytest
from PIL import ImageColor

from yaptracker.clip import FPS, HEIGHT, SAFE, WIDTH, Clip, plan
from yaptracker.snaps import PRESETS, SnapLine, Style

CHAT = [
    SnapLine("match", "NoodleBonk", "gg ez", "0:41"),
    SnapLine("match", "Player 2", "ez? you were 2 and 11 \u25c7", "0:44"),
    SnapLine("team", "Me", "he is not wrong tho \U0001f602", "0:47"),
    SnapLine("system", "", "Player 2 left the game.", "0:55"),
    SnapLine("team", "Pudding", "we lost to a guy named gremlin dot exe", "1:02"),
]
LONG = "this yap goes on and on and wraps over more than one row for sure, " * 3
WALL = [
    SnapLine("match", f"Player {i % 5 + 1}", LONG if i % 2 else "a" * 90 + " \U0001f602 \u25c7",
             "9:59", "\u201c" + LONG + "\u201d (from German)" if i % 3 == 0 else "")
    for i in range(20)
]  # fmt: skip
EVERYTHING_ON = Style(timestamps=True, font="barlow")


def outside_is_empty(clip: Clip, picture) -> bool:
    """Every pixel outside the safe zone is plain background."""
    pixels = np.asarray(picture).copy()
    left, top, right, bottom = SAFE
    ground = ImageColor.getrgb(clip.style.background)
    pixels[top:bottom, left:right] = ground
    return bool((pixels == ground).all())


@pytest.mark.parametrize("count", [1, 2, 3, 6, 12, 20])
@pytest.mark.parametrize("bpm", [100, 120, 140])
def test_as_long_as_the_lines_need(count, bpm):
    pops, frames = plan(count, bpm)
    assert 3 * FPS <= frames <= 20 * FPS
    if count >= 4:
        assert frames >= 7 * FPS  # the aim; one to three lines may be shorter, never rushed
    assert list(pops) == sorted(set(pops)) and pops[0] > 0
    assert frames - pops[-1] >= FPS + 14  # the punchline lands, then a second of hold
    beat = FPS * 60 / bpm
    assert all(abs(pop / beat - round(pop / beat)) < 0.04 for pop in pops), "on the beat"


@pytest.mark.parametrize("count", [1, 5, 20])
@pytest.mark.parametrize("seconds", [15, 30])
@pytest.mark.parametrize("bpm", [100, 120, 140])
def test_fifteen_and_thirty_seconds_are_exact(count, seconds, bpm):
    pops, frames = plan(count, bpm, seconds)
    assert frames == seconds * FPS
    assert frames - pops[-1] >= FPS + 14


def test_two_seconds_a_line_at_most():
    pops, _ = plan(2, 120, 30)
    assert pops[1] - pops[0] <= 4 * FPS  # not one line a quarter of a minute


@pytest.mark.parametrize(
    "lines,style",
    [(CHAT, Style()), (WALL, EVERYTHING_ON), (WALL, PRESETS["pastel"][1]), (CHAT[:1], Style())],
    ids=["chat", "wall-everything-on", "wall-pastel", "one-line"],
)
def test_nothing_leaves_the_safe_zone(lines, style):
    clip = Clip(lines, style)
    left, top, right, bottom = SAFE
    for frame in range(clip.frames):  # the pop, the scroll and the punchline's shake included
        for box in clip.boxes(frame):
            assert left <= box[0] < box[2] <= right and top <= box[1] < box[3] <= bottom, (
                frame, box)  # fmt: skip
    seen = 0
    for picture, _ in clip.runs():  # and the pixels agree with the boxes
        assert picture.size == (WIDTH, HEIGHT)
        assert outside_is_empty(clip, picture)
        seen += 1
    assert seen > len(lines)


def test_fixed_length_wall_stays_inside_too():
    clip = Clip(WALL, EVERYTHING_ON, bpm=140, seconds=15)
    assert all(outside_is_empty(clip, picture) for picture, _ in clip.runs())


def test_every_frame_once_and_still_ones_are_reused():
    clip = Clip(CHAT)
    runs = list(clip.runs())
    assert sum(count for _, count in runs) == clip.frames
    assert len(runs) < clip.frames / 3  # between pops the picture stands still
    assert runs[-1][1] >= FPS  # the hold at the end
    frames = list(clip.bgrx())
    assert len(frames) == clip.frames and all(len(f) == WIDTH * HEIGHT * 4 for f in frames[:2])


def test_lines_pop_in_one_by_one_and_the_cover_has_them_all():
    clip = Clip(CHAT)
    cards = [len(clip.boxes(frame)) - 1 for frame in range(clip.frames)]  # without the footer
    assert cards[0] == 0 and cards[-1] == len(CHAT)
    assert sorted(set(cards)) == list(range(len(CHAT) + 1)) and cards == sorted(cards)
    assert [cards[pop] for pop in clip.pops] == [1, 2, 3, 4, 5]
    assert clip.cover().tobytes() == clip.image(clip.frames - 1).tobytes()
    assert clip.cover().tobytes() != clip.image(clip.pops[-1] - 1).tobytes()


def test_the_punchline_lands_harder():
    clip = Clip(CHAT)
    width = {frame: clip.boxes(frame)[-2][2] - clip.boxes(frame)[-2][0] for frame in
             range(clip.pops[-1], clip.pops[-1] + 14)}  # fmt: skip
    assert min(width.values()) < 0.8 * max(width.values())  # zooms in from small
    lefts = {clip.boxes(frame)[-2][0] + (clip.boxes(frame)[-2][2] - clip.boxes(frame)[-2][0]) / 2
             for frame in range(clip.pops[-1], clip.pops[-1] + 14)}  # fmt: skip
    assert len(lefts) > 3  # and shakes
    accent = ImageColor.getrgb(clip.style.accent)
    box = clip.boxes(clip.frames - 1)[-2]
    assert clip.cover().getpixel((box[0] + 200, box[1] + 1)) == accent  # its edge is the accent


def test_a_long_chat_scrolls_so_the_newest_line_is_in_view():
    clip = Clip(WALL)
    for pop in clip.pops:
        newest = clip.boxes(pop + 14)[-2]
        assert newest[3] <= SAFE[3] - 60 and newest[3] - newest[1] > 100  # whole, above the footer


def test_looks_like_its_snap_and_the_wordmark_can_go():
    pastel = PRESETS["pastel"][1]
    clip = Clip(CHAT, pastel)
    colours = {colour for _, colour in clip.cover().getcolors(1 << 20)}
    assert {
        ImageColor.getrgb(c) for c in (pastel.background, pastel.card, pastel.accent)
    } <= colours
    with_mark = Clip(CHAT).image(0)
    without = Clip(CHAT, Style(wordmark=False)).image(0)
    assert len(without.getcolors(1 << 20)) == 1 and len(with_mark.getcolors(1 << 20)) > 1
    assert Clip(CHAT, Style(translations=False)).frames == Clip(CHAT).frames


def test_twenty_lines_at_most_and_one_at_least():
    assert len(Clip(WALL + WALL).lines) == 20
    with pytest.raises(ValueError, match="at least one line"):
        Clip([])
