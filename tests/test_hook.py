"""The hook in front of a video (#828), its lines as big bubbles (#844). Made-up chat only."""

import numpy as np
import pytest
from PIL import Image

from yaptracker import bubbles, hook
from yaptracker.clip import FPS, HEIGHT, SAFE, WIDTH, Clip, bubbled
from yaptracker.hook import FRAMES, YAPPED_NIGHT, Hooked, HookLine
from yaptracker.snaps import PRESETS, SnapLine, Style
from yaptracker.yapped_clip import Scene, YappedClip

CHAT = [
    SnapLine("match", "Player 1", "gg ez", "0:41"),
    SnapLine("team", "Me", "he is not wrong tho", "0:47"),
    SnapLine("team", "Pudding", "we lost to a guy named gremlin dot exe", "1:02"),
]
TEXT = "this happened in an Overwatch lobby"
LONG_TEXT = "Overwatch chat, but nobody shares a language and it goes on " * 2
MAGENTA, GREEN = (255, 0, 255), (0, 255, 0)
LINES = [HookLine(line) for line in CHAT]
SHORT = [HookLine(SnapLine("match", f"Player {n}", said)) for n, said in
         enumerate(("gg ez", "push?", "no"), 1)]  # fmt: skip
RANT = HookLine(SnapLine("team", "Me", "so we lost to a guy named gremlin dot exe " * 3))
WORD = HookLine(SnapLine("match", "Player 9", "a" * 90, translation="one long scream"))


def outside_is_ground(hooked: Hooked, picture: Image.Image) -> bool:
    """Every pixel outside the safe zone is the ground, untouched."""
    pixels, ground = np.asarray(picture), np.asarray(hooked._ground)
    left, top, right, bottom = SAFE
    around = (np.s_[:top], np.s_[bottom:], np.s_[top:bottom, :left], np.s_[top:bottom, right:])
    return all(np.array_equal(pixels[part], ground[part]) for part in around)


def inside(box, zone=SAFE) -> bool:
    return zone[0] <= box[0] < box[2] <= zone[2] and zone[1] <= box[1] < box[3] <= zone[3]


def test_the_video_follows_unchanged():
    clip = Clip(CHAT)
    hooked = Hooked(clip, TEXT, LINES, Style())
    assert hooked.frames == FRAMES + clip.frames
    assert round(2.5 * FPS) == FRAMES
    for frame in (0, clip.frames // 2, clip.frames - 1):
        assert hooked.image(FRAMES + frame).tobytes() == clip.image(frame).tobytes()
    assert hooked.cover().tobytes() == clip.cover().tobytes()
    assert sum(count for _, count in hooked.runs()) == hooked.frames
    assert sum(1 for _ in hooked.bgrx()) == hooked.frames


def test_the_hook_stands_on_the_clips_own_ground():
    clip = Clip(CHAT, PRESETS["pastel"][1])
    hooked = Hooked(clip, TEXT, LINES, clip.style)
    assert hooked._ground is clip._ground  # drawn once, one look from the first frame on
    before = hooked._ground.tobytes()
    hooked.image(FRAMES - 1)
    assert hooked._ground.tobytes() == before  # a frame is drawn on a copy


HOOKS = pytest.mark.parametrize(
    "text,lines",
    [
        (TEXT, LINES),
        (TEXT, []),
        ("Overwatch chat today:", LINES[:1]),
        (TEXT, SHORT[:2]),
        (LONG_TEXT, LINES),
        (TEXT, [RANT, RANT, RANT]),
        (LONG_TEXT, [SHORT[0], RANT, WORD]),
        (TEXT, [WORD, *SHORT, *LINES]),  # more than a hook shows
    ],
    ids=["three", "none", "one", "two", "long-text", "rants", "long-everything", "seven"],
)


@pytest.mark.parametrize("logo_size", [None, (1200, 623), (1200, 200)],
                         ids=["no-logo", "stacked", "wide"])  # fmt: skip
@HOOKS
def test_nothing_of_the_hook_leaves_the_safe_zone(text, lines, logo_size):
    logo = Image.new("RGBA", logo_size, MAGENTA) if logo_size else None
    hooked = Hooked(Clip(CHAT, logo=logo), text, lines, Style(), logo=logo)
    assert len(hooked._units) == len(hooked.lines) <= min(3, len(lines))
    assert bool(hooked._units) == bool(lines)  # one line always finds room
    seen, widest = set(), 0
    for frame in range(FRAMES):
        for box in hooked.boxes(frame):
            assert inside(box), (frame, box)
        widest = max([widest, *(box[2] - box[0] for box in hooked.boxes(frame)[1 + bool(logo) :])])
        if (state := hooked._state(frame)) not in seen:  # still frames are one picture
            seen.add(state)
            picture = hooked.image(frame)
            assert picture.size == (WIDTH, HEIGHT) and outside_is_ground(hooked, picture), frame
    if hooked._units:  # a pop at its biggest was really among them
        assert widest > max(unit.picture.width for unit, _, _ in hooked._units) * 1.03
    assert hooked.boxes(FRAMES)  # the video's own boxes from here on


def test_the_boxes_are_what_is_drawn():
    hooked = Hooked(Clip(CHAT), TEXT, LINES, Style())
    ground = np.asarray(hooked._ground)
    for frame in (0, hooked._pops[0], hooked._pops[1] + 4, hooked._pops[2] + 4, FRAMES - 1):
        changed = np.argwhere((np.asarray(hooked.image(frame)) != ground).any(axis=2))
        boxes = hooked.boxes(frame)
        outer = (min(b[0] for b in boxes), min(b[1] for b in boxes),
                 max(b[2] for b in boxes), max(b[3] for b in boxes))  # fmt: skip
        top, left = changed.min(axis=0)
        bottom, right = changed.max(axis=0) + 1
        assert outer[0] <= left and outer[1] <= top and right <= outer[2] and bottom <= outer[3]
        assert bottom - top > 0.85 * (outer[3] - outer[1])  # and no bigger than what is there


def test_the_text_stands_from_the_first_frame_and_the_lines_pop_in_one_by_one():
    hooked = Hooked(Clip(CHAT), TEXT, LINES, Style())
    assert hooked.image(0).tobytes() != hooked._ground.tobytes()  # the text is there at once
    shown = [len(hooked.boxes(frame)) - 1 for frame in range(FRAMES)]
    assert shown[0] == 0 and shown[-1] == 3
    assert shown == sorted(shown)  # nothing goes away again
    assert shown.index(3) + bubbles.POP <= FRAMES - FPS + 8  # all in, then about a second
    beats = [shown.index(count) for count in (1, 2, 3)]
    assert beats[1] - beats[0] == beats[2] - beats[1] > bubbles.POP  # one pop at a time


def test_a_line_pops_from_small_over_its_peak_to_its_place():
    hooked = Hooked(Clip(CHAT), TEXT, LINES[:1], Style())
    (unit, x, y), first = hooked._units[0], hooked._pops[0]
    wide = [hooked.boxes(first + step)[1][2] - hooked.boxes(first + step)[1][0]
            for step in range(bubbles.POP + 1)]  # fmt: skip
    assert wide[0] == round(unit.picture.width * 0.85)
    assert max(wide) == round(unit.picture.width * bubbles.POP_PEAK)
    assert wide[-1] == unit.picture.width
    assert hooked.boxes(FRAMES - 1)[1] == (x, y, x + unit.picture.width, y + unit.picture.height)


def test_equal_states_are_equal_pictures():
    hooked = Hooked(Clip(CHAT), TEXT, LINES, PRESETS["pastel"][1], bpm=140)
    before, states = hooked.image(0).tobytes(), {hooked._state(0)}
    for frame in range(1, FRAMES):
        now = hooked.image(frame).tobytes()
        if hooked._state(frame) == hooked._state(frame - 1):
            assert now == before, frame  # or `runs()` would hand out a stale picture
        else:
            assert now != before, frame  # and no state for nothing
        before = now
        states.add(hooked._state(frame))
    assert len(states) == 1 + 3 * (bubbles.POP + 1)  # the text alone, then every step of a pop
    runs = list(hooked.runs())
    assert sum(count for _, count in runs[: len(states)]) == FRAMES


@pytest.mark.parametrize("logo_size", [None, (1200, 623)], ids=["no-logo", "stacked"])
@HOOKS
def test_the_lines_stand_in_the_middle_of_the_free_room(text, lines, logo_size):
    logo = Image.new("RGBA", logo_size, MAGENTA) if logo_size else None
    hooked = Hooked(Clip(CHAT), text, lines, Style(), logo=logo)
    if not lines:
        return
    title, *rest = hooked.boxes(FRAMES - 1)
    units = rest[bool(logo) :]
    above, below = units[0][1] - title[3], SAFE[3] - units[-1][3]
    assert abs(above - below) <= 2  # not glued under the text, no hole at the bottom
    assert above >= 32
    assert len({box[0] for box in units}) == 1  # one column, as in the clip
    for upper, lower in zip(units, units[1:], strict=False):
        assert lower[1] - upper[3] == 24


def test_the_avatar_stands_in_the_middle_of_its_bubble():
    lines = [SHORT[0], HookLine(CHAT[1], Image.new("RGB", (40, 90), GREEN)),
             HookLine(SnapLine("team", "Pudding", "we lost to gremlin.exe again"))]  # fmt: skip
    hooked = Hooked(Clip(CHAT), TEXT, lines, Style())
    assert len({unit.picture.height for unit, _, _ in hooked._units}) >= 2  # one and more rows
    for unit, _x, _y in hooked._units:
        face, box = unit.avatar, unit.bubble
        assert abs((face[1] + face[3]) / 2 - (box[1] + box[3]) / 2) <= 1
        assert face[2] <= box[0] and face[3] - face[1] == face[2] - face[0] == 120
    # and in the frame itself: the hero's picture is drawn around the bubble's middle
    unit, x, y = hooked._units[1]
    green = np.argwhere((np.asarray(hooked.image(FRAMES - 1)) == np.asarray(GREEN)).all(axis=2))
    middle = y + (unit.bubble[1] + unit.bubble[3]) / 2
    assert abs((green[:, 0].min() + green[:, 0].max() + 1) / 2 - middle) <= 1
    assert green[:, 1].min() >= x and green[:, 1].max() < x + unit.bubble[0]


def test_a_line_is_drawn_as_the_clip_draws_it():
    style = PRESETS["pastel"][1]
    hooked = Hooked(Clip(CHAT, style), TEXT, LINES, style)
    for (unit, _, _), line in zip(hooked._units, CHAT, strict=True):
        assert unit.picture.tobytes() == bubbled(line, style).picture.tobytes()  # no punchline


def test_a_player_under_a_heros_name_keeps_the_number_in_the_avatar():
    mercy = SnapLine("match", "Mercy", "i am the payload now")
    hooked = Hooked(Clip(CHAT), TEXT, [HookLine(mercy, badge="2")])
    numbered = bubbled(SnapLine("match", "Player 2", "i am the payload now"), YAPPED_NIGHT)
    face = hooked._units[0][0].avatar
    drawn = hooked._units[0][0].picture.crop(face).tobytes()
    assert drawn == numbered.picture.crop(numbered.avatar).tobytes()  # "2", not "M"
    assert drawn != bubbled(mercy, YAPPED_NIGHT).picture.crop(face).tobytes()


def test_lines_that_dont_fit_are_cut_short_or_left_out_never_made_smaller():
    logo = Image.new("RGBA", (1200, 623), MAGENTA)
    roomy = Hooked(Clip(CHAT), TEXT, [SHORT[0], RANT, SHORT[1]], Style())
    assert len(roomy._units) == 3
    cut = roomy._units[1][0].picture  # the long one takes what the short ones leave
    assert cut.height < bubbled(RANT.line, Style()).picture.height
    assert cut.height >= 274  # still two rows of text
    assert roomy._units[0][0].picture.tobytes() == bubbled(SHORT[0].line, Style()).picture.tobytes()
    tight = Hooked(Clip(CHAT), LONG_TEXT, [RANT] * 3, Style(), logo=logo)
    assert 1 <= len(tight._units) < 3 and tight.lines == [RANT] * len(tight._units)
    assert all(unit.picture.height >= 274 for unit, _, _ in tight._units)


def test_three_lines_still_fit_under_a_stacked_logo():
    logo = Image.new("RGBA", (1200, 623), MAGENTA)
    lines = [LINES[0], LINES[1], SHORT[1]]  # one, two and one row
    for given in (logo, None):
        hooked = Hooked(Clip(CHAT), TEXT, lines, Style(), logo=given)
        assert len(hooked.boxes(FRAMES - 1)) == 1 + 3 + bool(given)
        uncut = [bubbled(line.line, Style()).picture.size for line in lines]
        assert [unit.picture.size for unit, _, _ in hooked._units] == uncut  # and whole
    # a third line of four rows: whole without the logo, under it cut to two rows
    whole = Hooked(Clip(CHAT), TEXT, LINES, Style())._units[2][0].picture
    assert whole.size == bubbled(CHAT[2], Style()).picture.size
    under = Hooked(Clip(CHAT), TEXT, LINES, Style(), logo=logo)._units
    assert len(under) == 3 and under[2][0].picture.height == 274 < whole.height


def test_yapped_gets_a_hook_in_its_own_colours():
    video = YappedClip([Scene(kicker="2026", big="You yapped 12 times.", mood="orange")], 2026)
    hooked = Hooked(video, "my Overwatch chat, 2026 edition", LINES[:2])
    assert hooked.frames == FRAMES + video.frames
    assert hooked.boxes(FRAMES + 5) == video.boxes(5)
    assert hooked.preview() is not None
    assert hooked.style is YAPPED_NIGHT
    assert hooked._ground.tobytes() == bubbles.ground(YAPPED_NIGHT, (WIDTH, HEIGHT)).tobytes()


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
    hooked = Hooked(Clip(CHAT), TEXT, LINES, logo=Image.new("RGBA", size, MAGENTA))
    found = box_of(MAGENTA, hooked.image(0))
    assert found is not None
    left, top, right, bottom = found
    assert bottom - top <= 230 and right - left <= 440
    assert bottom - top == 230 or right - left == 440  # fitted into the box, small ones too
    if size[0] > size[1] * 1.5:
        assert right - left >= 400
    assert top == SAFE[1] + 8 and abs((left + right) / 2 - WIDTH / 2) <= 1
    assert found in [tuple(b) for b in hooked.boxes(0)] or any(
        b[0] <= left and b[1] <= top and b[2] >= right and b[3] >= bottom for b in hooked.boxes(0)
    )
    title_top = min(b[1] for b in hooked.boxes(0) if b[1] > bottom)
    assert title_top >= bottom  # the headline starts under it
    assert box_of(MAGENTA, hooked.image(FRAMES)) is None  # the video itself has none


def test_the_hook_picks_its_logo_by_its_own_ground():
    light = Image.new("RGBA", (1200, 623), MAGENTA)
    dark = Image.new("RGBA", (1200, 623), GREEN)
    video = Clip(CHAT, logo=light, logo_dark=dark)  # a night clip behind a pink hook
    hooked = Hooked(video, TEXT, LINES, PRESETS["pastel"][1], logo=light, logo_dark=dark)
    assert box_of(GREEN, hooked.image(0)) and not box_of(MAGENTA, hooked.image(0))
    assert box_of(MAGENTA, hooked.cover()) and not box_of(GREEN, hooked.cover())
    only = Hooked(video, TEXT, LINES, logo_dark=dark)  # one file: also on the night ground
    assert box_of(GREEN, only.image(0))


def test_a_logo_keeps_the_hook_inside_the_safe_zone():
    hooked = Hooked(Clip(CHAT), TEXT, LINES, logo=Image.new("RGBA", (400, 100), MAGENTA))
    for frame in range(FRAMES):
        assert outside_is_ground(hooked, hooked.image(frame)), frame
        assert all(inside(box) for box in hooked.boxes(frame))
        assert len(hooked.boxes(frame)) >= 2  # the text and the logo
    plain = Hooked(Clip(CHAT), TEXT, LINES)
    assert len(hooked.boxes(0)) == len(plain.boxes(0)) + 1


@pytest.mark.parametrize("who", ["L\u00facio", "J\u00f6rg", "Lucio"])
def test_a_cut_line_keeps_two_rows_under_a_label_with_an_accent_too(who):
    logo = Image.new("RGBA", (1200, 623), MAGENTA)
    long = HookLine(SnapLine("team", who, RANT.line.text))
    two = HookLine(SnapLine("team", who, "he is not wrong tho"))
    for lines in ([SHORT[0], two, long], [SHORT[0], long, long]):
        hooked = Hooked(Clip(CHAT), TEXT, lines, Style(), logo=logo)  # a two-row hook text
        assert 2 <= len(hooked._units) <= 3
        for unit, _, _ in hooked._units[1:]:  # two rows of text or more, never one and "…"
            assert unit.bubble[3] - unit.bubble[1] >= 2 * 26 + 2 * 88
        assert all(inside(box) for box in hooked.boxes(FRAMES - 1))


PLAY = HookLine(SnapLine("chat", "Play of the year", "Nobody answered. You said hello anyway."),
                badge="26", colour="#ff8fc7")  # fmt: skip


def yapped_hook(lines=(PLAY,), text="I logged every Overwatch chat line for a year", **more):
    video = YappedClip([Scene(kicker="2026", big="You yapped 12 times.")], 2026)
    return Hooked(
        video, text, list(lines), number=(9731, "chat lines logged in 2026"), big=True, **more
    )


def test_the_years_number_counts_up_under_the_text_and_then_stands():
    """YAPPED's hook (#876): no frame says 0, and the number is all there before the line."""
    hooked = yapped_hook()
    counted = [hooked._now(frame) for frame in range(FRAMES)]
    assert counted[0] > 900 and counted == sorted(counted) and counted[-1] == 9731
    full = counted.index(9731)
    assert full < hooked._pops[0] and len(set(counted[:full])) == full  # every frame another
    title, box = hooked.boxes(0)[0], hooked._counted
    assert box in hooked.boxes(0) and box[1] >= title[3] and inside(box)
    assert abs((box[0] + box[2]) / 2 - WIDTH / 2) <= 1
    accent = tuple(int(YAPPED_NIGHT.accent[i : i + 2], 16) for i in (1, 3, 5))
    for frame in (0, FRAMES - 1):  # drawn inside its box, in the accent colour
        ink = np.all(np.asarray(hooked.image(frame)) == accent, axis=-1)
        rows, columns = np.nonzero(ink[box[1] : box[3]])
        assert rows.size > 2000
        assert box[0] <= columns.min() and columns.max() < box[2]
    assert hooked.image(3).tobytes() != hooked.image(4).tobytes()
    assert hooked._state(full) == hooked._state(full + 1)  # it stands: the frames are reused
    assert sum(count for _, count in hooked.runs()) == hooked.frames


def test_the_one_big_bubble_lands_like_a_punchline_under_the_number():
    hooked = yapped_hook([HookLine(SnapLine("team", "Me", "we are so back", role="me"))])
    (unit, _, y), first = hooked._units[0], hooked._pops[0]
    big = bubbled(SnapLine("team", "Me", "we are so back", role="me"), YAPPED_NIGHT,
                  punchline=True)  # fmt: skip
    assert unit.picture.tobytes() == big.picture.tobytes()  # punchline size
    wide = [hooked.boxes(first + step)[-1][2] - hooked.boxes(first + step)[-1][0]
            for step in range(bubbles.PUNCH + 1)]  # fmt: skip
    assert wide[0] == round(unit.picture.width * 0.8)
    assert max(wide) == round(unit.picture.width * bubbles.PEAK) and wide[-1] == unit.picture.width
    assert first + bubbles.PUNCH <= FRAMES - FPS + 8  # landed, then about a second
    assert y >= hooked._counted[3]
    for frame in range(FRAMES):
        assert all(inside(box) for box in hooked.boxes(frame)), frame
        assert outside_is_ground(hooked, hooked.image(frame))


STACKED = (1200, 623)  # a logo as high as a logo may be


@pytest.mark.parametrize("logo_size", [None, STACKED], ids=["bare", "logo"])
def test_the_play_of_the_year_is_punchline_size_also_under_a_logo(logo_size):
    """Big beats a big number: under a stacked logo the number gets smaller, not the line."""
    logo = Image.new("RGBA", logo_size, MAGENTA) if logo_size else None
    line = HookLine(SnapLine("chat", "Play of the year", "You came for the wins, stayed to yap"),
                    badge="26", colour="#ff8fc7")  # fmt: skip
    hooked = yapped_hook([line], logo=logo)
    big = bubbled(line.line, YAPPED_NIGHT, badge="26", punchline=True, colour=line.colour)
    unit = hooked._units[0][0]
    assert unit.picture.tobytes() == big.picture.tobytes() and not unit.cut
    assert hooked._sizes == hook._NUMBERS[1 if logo else 0]
    left, top, right, bottom = unit.bubble
    assert unit.picture.getpixel((left + 2, (top + bottom) // 2)) == (255, 143, 199, 255)
    for frame in range(FRAMES):
        assert all(inside(box) for box in hooked.boxes(frame)), frame


def test_a_long_line_gets_the_usual_size_before_it_loses_its_end():
    """Whole beats big. A kept tagline may have 70 letters."""
    said = "You typed more than you healed and the lobby still loved every word"
    assert 60 < len(said) <= 70
    long = HookLine(SnapLine("chat", "Play of the year", said), badge="26", colour="#ff8fc7")
    usual = bubbled(long.line, YAPPED_NIGHT, badge="26", colour=long.colour)
    for logo in (None, Image.new("RGBA", STACKED, MAGENTA)):
        hooked = yapped_hook([long], logo=logo)
        ((unit, _, _),) = hooked._units
        assert not unit.cut
        if logo is not None:
            assert unit.picture.tobytes() == usual.picture.tobytes()
        for frame in range(FRAMES):
            assert all(inside(box) for box in hooked.boxes(frame)), frame
        assert sum(count for _, count in hooked.runs()) == hooked.frames


def test_a_hook_without_a_line_is_the_text_and_the_number():
    hooked = yapped_hook([])
    assert hooked.lines == [] and len(hooked.boxes(FRAMES - 1)) == 2


@pytest.mark.parametrize(
    "said", ["gg", "i am the payload now", "nobody answered so i said hello " * 4]
)
def test_the_lines_stand_around_the_middle_of_the_picture_and_inside_the_safe_zone(said):
    """Marv, 2026-12-30 (#1122): under a centred headline a line on the left looks pushed
    aside. A short one is centred; a wide one goes as far right as its pop allows."""
    lines = [HookLine(SnapLine("match", "Me", said), badge="ME")]
    hooked = Hooked(Clip(CHAT[:2]), "my 2026 in Overwatch chat", lines, big=True)
    ((unit, left, _top),) = hooked._units
    middle = left + unit.picture.width / 2
    assert abs(middle - WIDTH / 2) <= 1 or unit.picture.width > 700
    assert SAFE[0] <= left and abs(middle - WIDTH / 2) <= 40
    for frame in range(FRAMES):
        assert all(SAFE[0] <= box[0] and box[2] <= SAFE[2] for box in hooked.boxes(frame))
