"""The hook in front of a video (#828). Made-up chat and made-up line pictures only."""

import numpy as np
import pytest
from PIL import Image, ImageColor, ImageDraw

from yaptracker import hook
from yaptracker.clip import FPS, SAFE, Clip
from yaptracker.hook import FRAMES, Hooked
from yaptracker.snaps import PRESETS, SnapLine
from yaptracker.yapped_clip import Scene, YappedClip
from yaptracker.yapped_share import NIGHT, _font

CHAT = [
    SnapLine("match", "Player 1", "gg ez", "0:41"),
    SnapLine("team", "Me", "he is not wrong tho", "0:47"),
    SnapLine("team", "Pudding", "we lost to a guy named gremlin dot exe", "1:02"),
]
TEXT = "this happened in an Overwatch lobby"


def line(text: str, width: int | None = None, height: int = 44) -> Image.Image:
    """A made-up line picture: light letters on the dark of a chat box."""
    font = _font("bold", 26)
    picture = Image.new("RGB", (width or round(font.getlength(text)) + 16, height), (20, 23, 31))
    ImageDraw.Draw(picture).text((8, 4), text, font=font, fill=(240, 240, 240))
    return picture


LINES = hook.cards([line(": gg ez"), line(": who even plays like that lol"),
                    line(": report the whole lobby honestly")])  # fmt: skip


def outside_is_ground(picture: Image.Image, ground: str = NIGHT) -> bool:
    pixels = np.asarray(picture).copy()
    left, top, right, bottom = SAFE
    pixels[top:bottom, left:right] = ImageColor.getrgb(ground)
    return bool((pixels == ImageColor.getrgb(ground)).all())


def test_the_video_follows_unchanged():
    clip = Clip(CHAT)
    hooked = Hooked(clip, TEXT, LINES)
    assert hooked.frames == FRAMES + clip.frames
    assert round(2.5 * FPS) == FRAMES
    for frame in (0, clip.frames // 2, clip.frames - 1):
        assert hooked.image(FRAMES + frame).tobytes() == clip.image(frame).tobytes()
    assert hooked.cover().tobytes() == clip.cover().tobytes()
    assert sum(count for _, count in hooked.runs()) == hooked.frames
    assert sum(1 for _ in hooked.bgrx()) == hooked.frames


HOOKS = pytest.mark.parametrize(
    "text,lines",
    [
        (TEXT, LINES),
        (TEXT, []),
        ("Overwatch chat today:", LINES[:1]),
        ("Overwatch chat, but nobody shares a language and it goes on " * 2, LINES),
        (TEXT, [hook.framed(line("a very long line " * 12))] * 3),
        (TEXT, [line("x", 1400, 300)] * 3),  # not framed, too wide and too tall for three
        (TEXT, [hook.framed(line("tall", 200, 400))] * 3),
    ],
)


@pytest.mark.parametrize("logo_size", [None, (1200, 623), (1200, 200)],
                         ids=["no-logo", "stacked", "wide"])  # fmt: skip
@HOOKS
def test_nothing_of_the_hook_leaves_the_safe_zone(text, lines, logo_size):
    logo = Image.new("RGBA", logo_size, (255, 0, 255)) if logo_size else None
    hooked = Hooked(Clip(CHAT, logo=logo), text, lines, logo=logo)
    left, top, right, bottom = SAFE
    seen = set()
    for frame in range(FRAMES):
        if (state := hooked._state(frame)) not in seen:  # still frames are one picture
            seen.add(state)
            assert outside_is_ground(hooked.image(frame)), frame
        for box in hooked.boxes(frame):
            assert left <= box[0] and top <= box[1] and box[2] <= right and box[3] <= bottom
    assert hooked.boxes(FRAMES)  # the video's own boxes from here on


def test_the_text_stands_from_the_first_frame_and_the_lines_pop_in_one_by_one():
    hooked = Hooked(Clip(CHAT), TEXT, LINES)
    first = np.asarray(hooked.image(0))
    assert (first != np.asarray(ImageColor.getrgb(NIGHT))).any()  # the text is there at once
    shown = [len(hooked.boxes(frame)) - 1 for frame in range(FRAMES)]
    assert shown[0] == 0 and shown[-1] == 3
    assert shown == sorted(shown)  # nothing goes away again
    assert shown.index(3) <= FRAMES - FPS  # all in, then a second to read them
    beats = [shown.index(count) for count in (1, 2, 3)]
    assert beats[1] - beats[0] == beats[2] - beats[1] > 6


def test_a_line_picture_is_enlarged_but_never_past_the_room_it_has():
    small = hook.framed(line(": gg"))
    assert small.height > 44 * 2  # a phone wants big letters
    wide = hook.framed(line("a very long line " * 12))
    assert wide.width <= SAFE[2] - SAFE[0] - 60


def test_too_many_or_too_tall_lines_are_left_out_not_shrunk():
    tall = hook.framed(line("tall", 200, 400))
    hooked = Hooked(Clip(CHAT), TEXT, [tall] * 5)
    assert 1 <= len(hooked.boxes(FRAMES - 1)) - 1 <= 3


def test_yapped_gets_a_hook_too():
    video = YappedClip([Scene(kicker="2026", big="You yapped 12 times.", mood="orange")], 2026)
    hooked = Hooked(video, "my Overwatch chat, 2026 edition", LINES[:2])
    assert hooked.frames == FRAMES + video.frames
    assert hooked.boxes(FRAMES + 5) == video.boxes(5)
    assert hooked.preview() is not None


def test_lines_of_one_hook_are_enlarged_alike():
    made = hook.cards([line(": gg"), line(": a much longer line than the first one was")])
    assert made[0].width == made[1].width  # one piece of chat
    assert made[0].height == made[1].height  # the same letters, the same size


def test_an_emoji_in_the_text_is_left_out():
    plain = Hooked(Clip(CHAT), "Overwatch chat today:")
    assert Hooked(Clip(CHAT), "Overwatch chat today: \U0001f480").text == plain.text


def box_of(color: tuple[int, int, int], picture: Image.Image) -> tuple[int, int, int, int] | None:
    pixels = (np.asarray(picture.convert("RGB")) == np.asarray(color)).all(axis=2)
    ys, xs = np.nonzero(pixels)
    if not len(xs):
        return None
    return int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1


@pytest.mark.parametrize(
    "size",
    [(1200, 623), (1200, 200), (100, 400), (30, 20)],
    ids=["stacked", "wide", "tall", "tiny"],
)
def test_the_users_logo_stands_at_the_top_from_the_first_frame(size):
    magenta = (255, 0, 255)
    hooked = Hooked(Clip(CHAT), TEXT, LINES, logo=Image.new("RGBA", size, magenta))
    found = box_of(magenta, hooked.image(0))
    assert found is not None
    left, top, right, bottom = found
    assert bottom - top <= 230 and right - left <= 440
    assert bottom - top == 230 or right - left == 440  # fitted into the box, small ones too
    if size[0] > size[1] * 1.5:
        assert right - left >= 400
    assert top == SAFE[1] + 8 and abs((left + right) / 2 - (SAFE[0] + SAFE[2]) / 2) <= 1
    assert found in [tuple(b) for b in hooked.boxes(0)] or any(
        b[0] <= left and b[1] <= top and b[2] >= right and b[3] >= bottom for b in hooked.boxes(0)
    )
    title_top = min(b[1] for b in hooked.boxes(0) if b[1] > bottom)
    assert title_top >= bottom  # the headline starts under it
    assert box_of(magenta, hooked.image(FRAMES)) is None  # the video itself has none


@pytest.mark.parametrize("with_logo", [True, False])
def test_three_lines_still_fit_under_a_stacked_logo(with_logo):
    logo = Image.new("RGBA", (1200, 623), (255, 0, 255)) if with_logo else None
    hooked = Hooked(Clip(CHAT), TEXT, LINES, logo=logo)
    assert len(hooked.boxes(FRAMES - 1)) == 1 + 3 + with_logo


def test_the_hook_picks_its_logo_by_its_own_ground():
    magenta, green = (255, 0, 255), (0, 255, 0)
    light = Image.new("RGBA", (1200, 623), magenta)
    dark = Image.new("RGBA", (1200, 623), green)
    pink = PRESETS["pastel"][1]
    video = Clip(CHAT, logo=light, logo_dark=dark)  # a night clip behind a pink hook
    hooked = Hooked(video, TEXT, LINES, pink.background, pink.text, pink.accent,
                    logo=light, logo_dark=dark)  # fmt: skip
    assert box_of(green, hooked.image(0)) and not box_of(magenta, hooked.image(0))
    assert box_of(magenta, hooked.cover()) and not box_of(green, hooked.cover())
    only = Hooked(video, TEXT, LINES, logo_dark=dark)  # one file: also on the night ground
    assert box_of(green, only.image(0))


def test_a_logo_keeps_the_hook_inside_the_safe_zone():
    hooked = Hooked(Clip(CHAT), TEXT, LINES, logo=Image.new("RGBA", (400, 100), (255, 0, 255)))
    left, top, right, bottom = SAFE
    for frame in range(FRAMES):
        assert outside_is_ground(hooked.image(frame)), frame
        for box in hooked.boxes(frame):
            assert left <= box[0] and top <= box[1] and box[2] <= right and box[3] <= bottom
        assert len(hooked.boxes(frame)) >= 2  # the text and the logo
    plain = Hooked(Clip(CHAT), TEXT, LINES)
    assert len(hooked.boxes(0)) == len(plain.boxes(0)) + 1
