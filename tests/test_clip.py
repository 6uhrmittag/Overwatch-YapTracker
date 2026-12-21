"""A yap clip's frames (#787): timing on the beat, and nothing drawn outside the safe zone."""

import numpy as np
import pytest
from PIL import Image, ImageColor

from yaptracker.clip import FPS, HEIGHT, SAFE, WIDTH, Clip, _card, plan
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


@pytest.mark.parametrize("bpm", [100, 120, 140])
@pytest.mark.parametrize("seconds", [None, 15, 30])
@pytest.mark.parametrize("count", [2, 3, 20])
def test_two_seconds_a_line_at_most(bpm, seconds, count):
    pops, _ = plan(count, bpm, seconds)
    assert max(b - a for a, b in zip(pops, pops[1:], strict=False)) <= 2 * FPS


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
    many = [*WALL, *WALL, SnapLine("team", "Pudding", "the punchline")]
    assert len(Clip(many).lines) == 20 and Clip(many).lines[-1].text == "the punchline"
    with pytest.raises(ValueError, match="at least one line"):
        Clip([])


def test_the_channel_label_sits_on_the_names_line():
    plain, labelled = Style(channel_labels=False), Style()
    line = [SnapLine("match", "NoodleBonk", "gg ez")]
    box = Clip(line, labelled).boxes(999)[0]
    name_row = (box[0], box[1], box[2], box[1] + 44)  # above the name's letters: only card
    with_label = Clip(line, labelled).cover().crop(name_row)
    without = Clip(line, plain).cover().crop(name_row)
    assert with_label.tobytes() == without.tobytes()  # the label doesn't float above the name
    assert Clip(line, labelled).cover().tobytes() != Clip(line, plain).cover().tobytes()


def test_the_preview_is_the_clip_small_and_stops_when_stale():
    import io

    from PIL import Image

    clip = Clip(CHAT)
    with Image.open(io.BytesIO(clip.preview())) as small:
        assert small.size == (360, 640) and small.n_frames > len(CHAT)
        assert getattr(small, "is_animated", False)
    asked = []
    assert clip.preview(stale=lambda: asked.append(1) or len(asked) > 3) is None
    assert len(asked) == 4  # gave up at once, not after drawing everything


def test_a_part_says_which_one_it_is_and_ends_on_the_next_parts_card():
    alone, first, last = Clip(CHAT), Clip(CHAT, part=(1, 3)), Clip(CHAT, part=(3, 3))
    assert len(first._cards) == len(alone._cards) + 1  # "PART 2" and its arrow
    assert len(last._cards) == len(alone._cards)  # the last part just ends
    assert len(first.pops) == len(alone.pops) + 1
    assert first.pops[-1] >= first.pops[-2] + 14  # after the punchline has landed
    assert first.cover() != last.cover() != alone.cover()  # the label is in the picture
    assert Clip(CHAT, Style(wordmark=False), part=(1, 3)).boxes(0)  # the label stays without it
    assert not Clip(CHAT, Style(wordmark=False)).boxes(0)
    left, top, right, bottom = SAFE
    for clip in (first, Clip(WALL, EVERYTHING_ON, part=(2, 3))):
        for frame in range(clip.frames):
            for box in clip.boxes(frame):
                assert left <= box[0] < box[2] <= right and top <= box[1] < box[3] <= bottom
        assert all(outside_is_empty(clip, picture) for picture, _ in clip.runs())


MAGENTA, GREEN = (255, 0, 255), (0, 255, 0)


def has(picture, colour) -> bool:
    return bool((np.asarray(picture.convert("RGB")) == np.asarray(colour)).all(axis=2).any())


def test_the_users_logo_comes_with_the_hold_and_no_card_sits_under_it():
    logo = Image.new("RGBA", (400, 100), MAGENTA)
    clip = Clip(CHAT, logo=logo)
    left, top, right, bottom = SAFE
    on = clip.frames - FPS
    for frame in range(clip.frames):
        found = clip.boxes(frame)
        for box in found:
            assert left <= box[0] < box[2] <= right and top <= box[1] < box[3] <= bottom
        shown = [b for b in found if b == clip._logo[1]]
        assert bool(shown) == (frame >= on)
        for mark in shown:
            for box in found:
                if box is not mark:
                    assert box[1] >= mark[3] or box[3] <= mark[1] or box[0] >= mark[2] or (
                        box[2] <= mark[0]), (frame, box)  # fmt: skip
        assert outside_is_empty(clip, clip.image(frame))
    assert not has(clip.image(0), MAGENTA)
    assert not has(clip.image(on - 1), MAGENTA)
    assert has(clip.cover(), MAGENTA)
    assert clip._state(on - 1) != clip._state(on)
    assert any(has(picture, MAGENTA) for picture, _ in clip.runs())  # runs() draws it


def drawn_box(picture, colour) -> tuple[int, int, int, int]:
    ys, xs = np.nonzero((np.asarray(picture.convert("RGB")) == np.asarray(colour)).all(axis=2))
    return int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1


@pytest.mark.parametrize("size", [(1200, 623), (1200, 200), (30, 20)],
                         ids=["stacked", "wide", "tiny"])  # fmt: skip
def test_the_logo_is_sized_by_its_box_not_its_height(size):
    for lines in (CHAT, WALL):
        clip = Clip(lines, logo=Image.new("RGBA", size, MAGENTA))
        left, top, right, bottom = drawn_box(clip.cover(), MAGENTA)
        wide, high = right - left, bottom - top
        assert wide <= 440 and high <= 230 and (wide == 440 or high == 230)
        assert wide >= 340 and (size == (30, 20) or wide >= 400)
        assert abs(wide / high - size[0] / size[1]) < 0.05  # only resized
        assert top == SAFE[1] + 8 and abs((left + right) / 2 - (SAFE[0] + SAFE[2]) / 2) <= 1
        for frame in range(clip.frames):
            for box in clip.boxes(frame):
                assert SAFE[0] <= box[0] and SAFE[1] <= box[1]
                assert box[2] <= SAFE[2] and box[3] <= SAFE[3]
                if box != clip._logo[1]:
                    assert box[1] >= bottom  # no card under the logo
        assert all(outside_is_empty(clip, picture) for picture, _ in clip.runs())


LIGHT_GROUNDS = ["light", "pastel"]
DARK_GROUNDS = ["night", "contrast"]


@pytest.mark.parametrize("preset", LIGHT_GROUNDS + DARK_GROUNDS)
def test_a_light_ground_gets_the_dark_logo(preset):
    light = Image.new("RGBA", (1200, 623), MAGENTA)
    dark = Image.new("RGBA", (1200, 623), GREEN)
    cover = Clip(CHAT, PRESETS[preset][1], logo=light, logo_dark=dark).cover()
    wanted, other = (GREEN, MAGENTA) if preset in LIGHT_GROUNDS else (MAGENTA, GREEN)
    assert has(cover, wanted) and not has(cover, other)


@pytest.mark.parametrize("preset", ["night", "pastel"])
@pytest.mark.parametrize("which", ["logo", "logo_dark"])
def test_only_one_logo_file_is_used_on_every_ground(preset, which):
    clip = Clip(WALL, PRESETS[preset][1], **{which: Image.new("RGBA", (1200, 623), GREEN)})
    left, top, right, bottom = drawn_box(clip.cover(), GREEN)
    assert right - left >= 400
    assert all(box[1] >= bottom for box in clip.boxes(clip.frames - 1) if box != clip._logo[1])


def test_without_a_logo_nothing_changes():
    plain, none = Clip(CHAT), Clip(CHAT, logo=None, art=None)
    assert plain.frames == none.frames
    for frame in range(plain.frames):
        assert plain.image(frame).tobytes() == none.image(frame).tobytes()
        assert plain._state(frame) == none._state(frame)
    wall = Clip(WALL, logo=Image.new("RGBA", (50, 50), MAGENTA))  # more lines than fit
    assert all(outside_is_empty(wall, p) for p, _ in wall.runs())


def test_a_heros_picture_stands_on_its_own_card_only():
    art = [None, Image.new("RGBA", (60, 60), GREEN), None, None, None]
    clip = Clip(CHAT, art=art)
    plain = Clip(CHAT)
    assert has(clip.cover(), GREEN) and not has(plain.cover(), GREEN)
    cards = [c.picture for c in clip._cards]
    assert [has(c, GREEN) for c in cards] == [False, True, False, False, False]
    for card, other in zip(cards, plain._cards, strict=True):
        if not has(card, GREEN):
            assert card.tobytes() == other.picture.tobytes()
    green = np.argwhere((np.asarray(cards[1].convert("RGB")) == np.asarray(GREEN)).all(axis=2))
    assert green[:, 0].max() - green[:, 0].min() + 1 == 44  # 44 px high, top right
    assert green[:, 1].max() == 820 - 28 - 1
    empty = Clip(CHAT, art=[None] * 5)
    for frame in range(plain.frames):
        assert empty.image(frame).tobytes() == plain.image(frame).tobytes()


def test_a_long_name_doesnt_run_under_the_heros_picture():
    line = SnapLine("team", "w" * 40, "gg")
    card = _card(line, Style(), art=Image.new("RGBA", (60, 60), GREEN))
    pixels = np.asarray(card.convert("RGB")).astype(int)
    green = np.argwhere((pixels == np.asarray(GREEN)).all(axis=2))
    left, (top, bottom) = green[:, 1].min(), (green[:, 0].min(), green[:, 0].max() + 1)
    band = pixels[top:bottom, left - 8 : left]  # just left of the picture: card ground only
    assert (band == band[0, 0]).all()
    names = pixels[top:bottom, 28 : left - 8]
    assert (names != band[0, 0]).any()  # and the name is there, to its left
