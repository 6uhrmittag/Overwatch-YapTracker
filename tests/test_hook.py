"""The hook in front of a video (#828). Made-up chat and made-up line pictures only."""

import numpy as np
import pytest
from PIL import Image, ImageColor, ImageDraw

from yaptracker import hook
from yaptracker.clip import FPS, SAFE, Clip
from yaptracker.hook import FRAMES, Hooked
from yaptracker.snaps import SnapLine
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


@pytest.mark.parametrize(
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
def test_nothing_of_the_hook_leaves_the_safe_zone(text, lines):
    hooked = Hooked(Clip(CHAT), text, lines)
    left, top, right, bottom = SAFE
    for frame in range(FRAMES):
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
