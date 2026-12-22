"""A yap clip's frames (#787, the bubbles #843): timing on the beat, the stack of bubbles in the
middle of its room, and nothing drawn outside the safe zone."""

from dataclasses import replace

import numpy as np
import pytest
from PIL import Image, ImageColor

from yaptracker import bubbles, game_lists
from yaptracker.clip import FPS, HEIGHT, SAFE, WIDTH, Clip, _badge, plan
from yaptracker.snaps import PRESETS, SnapLine, Style

CHAT = [
    SnapLine("match", "NoodleBonk", "gg ez", "0:41"),
    SnapLine("match", "Player 2", "ez? you were 2 and 11 \u25c7", "0:44"),
    SnapLine("team", "Me", "he is not wrong tho \U0001f602", "0:47"),
    SnapLine("system", "", "Player 2 left the game.", "0:55"),
    SnapLine("team", "Pudding", "we lost to a guy named gremlin dot exe", "1:02"),
]
LONG = "this yap goes on and on and wraps over more than one row for sure"
WALL = [
    SnapLine("match", f"Player {i % 5 + 1}", LONG if i % 2 else "a" * 40 + " \U0001f602 \u25c7",
             "9:59", "\u201c" + LONG + "\u201d (from German)" if i % 3 == 0 else "")
    for i in range(20)
]  # fmt: skip
EVERYTHING_ON = Style(timestamps=True, font="barlow")
MAGENTA, GREEN = (255, 0, 255), (0, 255, 0)
SAID = ["gg ez", "who touched the payload", "nobody. nobody touched it", "push?",
        "i am the payload", "report gremlin.exe \U0001f602", "for what, being right?"]  # fmt: skip
PEOPLE = ["Player 1", "Player 2", "Me", "Pudding"]


def chat(count: int) -> list[SnapLine]:
    """A chat as people type it: short lines, some two rows as bubbles."""
    return [SnapLine(("match", "team")[i % 2], PEOPLE[i % 4], SAID[i % 7]) for i in range(count)]


# a punchline of 120 letters: on its own taller than the room under a logo
RANT = [*chat(2), SnapLine("team", "Me", ("so we lost to a guy named gremlin dot exe " * 3)[:120])]


def outside_is_empty(clip: Clip, picture) -> bool:
    """Every pixel outside the safe zone is the ground, untouched."""
    pixels, ground = np.asarray(picture), np.asarray(clip._ground)
    left, top, right, bottom = SAFE
    around = (np.s_[:top], np.s_[bottom:], np.s_[top:bottom, :left], np.s_[top:bottom, right:])
    return all(np.array_equal(pixels[part], ground[part]) for part in around)


def test_the_ground_is_the_bubbles_ground_drawn_once_for_all_parts():
    one, two = Clip(CHAT, part=(1, 2)), Clip(CHAT[:2], part=(2, 2))
    assert one._ground is two._ground
    assert one._ground.tobytes() == bubbles.ground(Style(), (WIDTH, HEIGHT)).tobytes()
    before = one._ground.tobytes()
    one.cover()
    assert one._ground.tobytes() == before  # a frame is drawn on a copy


def inside(box, zone=SAFE) -> bool:
    return zone[0] <= box[0] < box[2] <= zone[2] and zone[1] <= box[1] < box[3] <= zone[3]


def logo():
    return Image.new("RGBA", (1200, 623), MAGENTA)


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
    "lines,style,with_logo",
    [(CHAT, Style(), False), (chat(6), Style(), False), (chat(6), Style(), True),
     (chat(20), PRESETS["pastel"][1], False), (chat(20), Style(), True), (RANT, Style(), False),
     (RANT, Style(), True), (WALL, EVERYTHING_ON, False), (CHAT[:1], Style(), False)],
    ids=["chat", "six", "six-logo", "twenty-pastel", "twenty-logo", "long-punchline",
         "long-punchline-logo", "wall-everything-on", "one-line"],
)  # fmt: skip
def test_nothing_leaves_the_safe_zone(lines, style, with_logo):
    clip = Clip(lines, style, logo=logo() if with_logo else None)
    widest = 0
    for frame in range(clip.frames):  # the pop, the stack's move and the shake included
        for box in clip.boxes(frame):
            assert inside(box), (frame, box)
            widest = max(widest, box[2] - box[0])
    if lines is RANT:  # the punchline at its biggest was really among them
        assert widest > max(u.picture.width for u in clip._units) * 1.07
    seen = 0
    for picture, _ in clip.runs():  # and the pixels agree with the boxes
        assert picture.size == (WIDTH, HEIGHT)
        assert outside_is_empty(clip, picture)
        seen += 1
    assert seen > len(lines)


def test_the_boxes_are_what_is_drawn():
    clip = Clip(CHAT[:2], Style(wordmark=False))
    ground = np.asarray(clip.image(0))
    for frame in (clip.pops[0], clip.pops[1], clip.pops[1] + 4, clip.pops[1] + 8, clip.frames - 1):
        changed = np.argwhere((np.asarray(clip.image(frame)) != ground).any(axis=2))
        boxes = clip.boxes(frame)
        outer = (min(b[0] for b in boxes), min(b[1] for b in boxes),
                 max(b[2] for b in boxes), max(b[3] for b in boxes))  # fmt: skip
        top, left = changed.min(axis=0)
        bottom, right = changed.max(axis=0) + 1
        assert outer[0] <= left and outer[1] <= top and right <= outer[2] and bottom <= outer[3]
        assert right - left > 0.8 * (outer[2] - outer[0])  # and no bigger than what is there


def test_a_line_is_never_wider_than_the_zone_allows_at_its_biggest():
    wide = SAFE[2] - SAFE[0]
    for clip in (Clip(RANT), Clip(WALL), Clip(CHAT, part=(1, 2))):
        for unit in clip._units:
            assert unit.picture.width * bubbles.PEAK + 2 * 8 <= wide  # the peak and the shake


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


def test_equal_states_are_equal_pictures_and_the_stack_moves_while_the_state_does():
    clip = Clip(CHAT[:2], bpm=140)
    before = clip.image(0).tobytes()
    for frame in range(1, clip.frames):
        now = clip.image(frame).tobytes()
        if clip._state(frame) == clip._state(frame - 1):
            assert now == before, frame  # or `runs()` would hand out a stale picture
        before = now
    second = clip.pops[1]
    tops = [clip._placed(frame)[0][3] for frame in range(second - 1, second + 12)]
    assert tops[0] > tops[-1] and tops == sorted(tops, reverse=True)  # the first line moves up
    moving = [n for n in range(1, len(tops)) if tops[n] != tops[n - 1]]
    assert len(moving) >= 6 and moving[0] == 1  # over several frames, from the pop's frame on
    for n in moving:  # every frame it moves in is a state of its own
        assert clip._state(second - 1 + n) != clip._state(second - 2 + n)
    states = [clip._state(frame) for frame in range(second, second + 12)]
    assert len(set(states)) >= 8  # at least as long as the move takes (the pop: 7)


def test_lines_pop_in_one_by_one_and_the_cover_has_them_all():
    clip = Clip(chat(5))  # they all fit: none has left at the top
    cards = [len(clip.boxes(frame)) - 1 for frame in range(clip.frames)]  # without the footer
    assert cards[0] == 0 and cards[-1] == 5
    assert sorted(set(cards)) == list(range(6)) and cards == sorted(cards)
    assert [cards[pop] for pop in clip.pops] == [1, 2, 3, 4, 5]
    assert clip.cover().tobytes() == clip.image(clip.frames - 1).tobytes()
    assert clip.cover().tobytes() != clip.image(clip.pops[-1] - 1).tobytes()


def width(clip: Clip, frame: int) -> int:
    box = clip.boxes(frame)[-2]  # the newest line; after it the footer
    return box[2] - box[0]


def test_a_line_pops_and_the_punchline_lands_harder():
    clip = Clip(CHAT)
    first, full = clip.pops[0], clip._units[0].picture.width
    assert width(clip, first) == round(full * 0.85)  # the frame it appears in
    assert width(clip, first + 4) == round(full * 1.04)
    assert [width(clip, first + step) for step in (7, 8, 20)] == [full] * 3
    last, full = clip.pops[-1], clip._units[-1].picture.width
    assert width(clip, last) == round(full * 0.8)
    assert width(clip, last + 8) == round(full * bubbles.PEAK)
    assert [width(clip, last + step) for step in (14, 15, 40)] == [full] * 3
    middles = {(clip.boxes(frame)[-2][0] + clip.boxes(frame)[-2][2]) / 2
               for frame in range(last, last + 14)}  # fmt: skip
    assert len(middles) > 3  # and shakes
    assert clip._units[-1].picture.height > 1.15 * clip._units[0].picture.height  # bigger text


@pytest.mark.parametrize("lines", [chat(20), chat(9), CHAT], ids=["twenty", "nine", "chat"])
@pytest.mark.parametrize("with_logo", [False, True], ids=["plain", "logo"])
def test_the_newest_line_is_whole_and_in_view_once_it_has_landed(lines, with_logo):
    clip = Clip(lines, part=(1, 2), logo=logo() if with_logo else None)
    room = clip._area[3] - clip._area[1]
    ends = [*clip.pops[1:], clip.frames]
    for number, (pop, end) in enumerate(zip(clip.pops, ends, strict=True)):
        landed = pop + (14 if number == len(lines) - 1 else 8)
        assert landed < end
        for frame in range(landed, end):
            which, picture, _, y = clip._placed(frame)[-1]
            assert which == number and picture is clip._units[number].picture
            assert y >= 0 and y + picture.height <= room, (number, frame)
            if clip._scrolls[number] > 0:  # the stack is taller than the room: no hole under it
                assert room - (y + picture.height) <= 60


def test_a_stack_that_fits_stands_in_the_middle_of_the_room_after_every_line():
    clip = Clip(chat(4))
    room = clip._area[3] - clip._area[1]
    assert clip._area[1] == SAFE[1]
    for pop in (*clip.pops[1:], clip.frames):
        placed = clip._placed(pop - 1)  # the frame before the next line: all is still
        above = placed[0][3]
        below = room - (placed[-1][3] + placed[-1][1].height)
        assert above > 24 and abs(above - below) <= 2, (pop, above, below)


@pytest.mark.parametrize("with_logo", [False, True], ids=["plain", "logo"])
def test_a_line_too_long_for_the_room_is_cut_short_and_stands_whole(with_logo):
    lines = [*chat(2), SnapLine("team", "Me", "so we lost to a guy named gremlin dot exe " * 9)]
    clip = Clip(lines, logo=logo() if with_logo else None)
    room = clip._area[3] - clip._area[1]
    most = int((room - 2 * (24 + 8)) / bubbles.PEAK)
    unit = clip._units[-1]
    whole = bubbles.bubble(lines[-1], clip.style, 798, punchline=True, badge="ME")
    short = bubbles.bubble(lines[-1], clip.style, 798, punchline=True, badge="ME", max_high=most)
    assert whole.picture.height > room >= most >= unit.picture.height  # too long, so cut
    assert unit.picture.tobytes() == short.picture.tobytes()  # by the bubble: "…" at its end
    # once the stack has moved up (7 frames): whole in every frame, its biggest (step 8) included
    for frame in range(clip.pops[-1] + 7, clip.frames):
        which, picture, _, y = clip._placed(frame)[-1]
        assert which == 2 and y >= 0 and y + picture.height <= room, frame


def test_any_room_a_clip_can_have_holds_any_line():
    tall = Image.new("RGBA", (10, 2000), MAGENTA)  # fitted into the logo's box: 230 px high
    name = "\u00c5ngstr\u00f6m the Very Long Named Player Of Them All"
    lines = [SnapLine("team", name, LONG * 4, "1:00", LONG * 4), SnapLine("system", "", LONG * 4)]
    for clip in (Clip(lines, logo=tall), Clip(lines, EVERYTHING_ON, logo=tall, part=(1, 2))):
        room = clip._area[3] - clip._area[1]
        assert room == SAFE[3] - 60 - (SAFE[1] + 8 + 230 + 16)  # the least there is
        assert all(u.picture.height * bubbles.PEAK + 2 * (24 + 8) <= room for u in clip._units)


def test_the_top_fades_only_where_a_line_is_cut():
    clip = Clip(chat(12), logo=logo())
    left, top, right, bottom = clip._area
    seen = set()
    for pop in (*clip.pops[1:], clip.frames):
        frame = pop - 1  # all is still
        placed = clip._placed(frame)
        ends = [y + p.height for _, p, _, y in placed if y < 0]  # where a cut line ends
        plain = clip._ground.copy()
        for _, picture, x, y in placed:
            if y >= 0:
                plain.paste(picture, (left + x, top + y), picture)
        under = (left, top + max(ends, default=0), right, bottom)  # all that isn't cut
        assert clip.image(frame).crop(under).tobytes() == plain.crop(under).tobytes(), frame
        if ends:  # and the cut line has no hard edge: its top row is the ground again
            row = (left, top, right, top + 1)
            assert clip.image(frame).crop(row).tobytes() == clip._ground.crop(row).tobytes()
        seen.add(bool(ends))
    assert seen == {True, False}


def test_the_avatar_stands_in_the_middle_of_its_bubble():
    lines = [*chat(2), SnapLine("team", "Pudding", "we lost to gremlin.exe again")]  # 1, 2, 3 rows
    clip = Clip(lines, art=[None, Image.new("RGB", (9, 9), GREEN)])
    placed = clip._placed(clip.frames - 1)
    assert len(placed) >= 3 and len({u.picture.height for u in clip._units}) >= 3
    for which, picture, _x, _y in placed:
        made = clip._units[which].made
        assert picture is made.picture
        face, box = made.avatar, made.bubble
        assert abs((face[1] + face[3]) / 2 - (box[1] + box[3]) / 2) <= 1
        assert face[2] <= box[0] and face[3] - face[1] == face[2] - face[0] == 120
    ring = np.asarray(clip._units[1].picture)  # and the drawn circle is where the box says
    ys = np.nonzero(ring[:, 60, 3])[0]
    made = clip._units[1].made
    assert abs((ys.min() + ys.max() + 1) / 2 - (made.bubble[1] + made.bubble[3]) / 2) <= 1


@pytest.mark.parametrize(
    "who,badge",
    [("Player 2", "2"), ("Player 12", "12"), ("Me", "ME"), ("NoodleBonk", "N"),
     ("gremlin.exe", "GE"), ("Captain Pudding the Third", "CP"), ("?", "?"), ("", ""),
     ("Player Two", "PT"), ("\u00e4rger", "\u00c4")],
)  # fmt: skip
def test_who_is_in_the_avatar_without_a_picture(who, badge):
    assert _badge(who) == badge


def test_a_line_says_who_and_a_system_line_has_no_one():
    clip = Clip(CHAT, art=[Image.new("RGB", (112, 112), GREEN)] * 5)
    named, system = clip._units[0], clip._units[3]
    assert named.made.label is not None and system.made.label is None
    face = system.made.avatar
    assert not np.asarray(system.picture.crop(face))[..., 3].any()  # no ring, no face: nobody
    assert not has(system.picture, GREEN) and has(named.picture, GREEN)
    plain = Clip(CHAT)
    assert not has(plain.cover(), GREEN)
    assert plain._units[3].picture.tobytes() == system.picture.tobytes()


def test_looks_like_its_snap_and_the_wordmark_can_go():
    pastel = PRESETS["pastel"][1]
    clip = Clip(CHAT, pastel)
    colours = {colour for _, colour in clip.cover().getcolors(1 << 21)}
    assert {ImageColor.getrgb(c) for c in (pastel.card, pastel.accent, pastel.team)} <= colours
    ground = bubbles.ground(pastel, (WIDTH, HEIGHT))
    assert Clip(CHAT, replace(pastel, wordmark=False)).image(0).tobytes() == ground.tobytes()
    assert clip.image(0).tobytes() != ground.tobytes()  # "made with YAPTRACKER"
    assert len(ground.getcolors(1 << 21)) > 100  # soft colour blobs, not one flat colour
    assert Clip(CHAT, Style(translations=False)).frames == Clip(CHAT).frames


def test_the_footer_lets_the_ground_through():
    clip = Clip(CHAT, part=(1, 3))
    foot, box = clip._foot
    assert foot.mode == "RGBA"
    alpha = np.asarray(foot)[..., 3]
    assert (alpha == 0).mean() > 0.5 and (alpha == 255).any()
    corner = (box[0], box[1])
    assert clip.image(0).getpixel(corner) == clip._ground.getpixel(corner)


def test_twenty_lines_at_most_and_one_at_least():
    many = [*WALL, *WALL, SnapLine("team", "Pudding", "the punchline")]
    assert len(Clip(many).lines) == 20 and Clip(many).lines[-1].text == "the punchline"
    with pytest.raises(ValueError, match="at least one line"):
        Clip([])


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
    assert len(first._units) == len(alone._units) + 1  # "PART 2" and its arrow
    assert len(last._units) == len(alone._units)  # the last part just ends
    card = first._units[-1]
    assert card.made is None and card.picture.width == max(u.picture.width for u in first._units)
    assert has(card.picture, ImageColor.getrgb(first.style.accent))
    assert len(first.pops) == len(alone.pops) + 1
    assert first.pops[-1] >= first.pops[-2] + 14  # after the punchline has landed
    assert first.cover() != last.cover() != alone.cover()  # the label is in the picture
    assert Clip(CHAT, Style(wordmark=False), part=(1, 3)).boxes(0)  # the label stays without it
    assert not Clip(CHAT, Style(wordmark=False)).boxes(0)
    left, top, right, bottom = SAFE
    for clip in (first, Clip(WALL, EVERYTHING_ON, part=(2, 3)), Clip(RANT, part=(1, 2))):
        for frame in range(clip.frames):
            for box in clip.boxes(frame):
                assert left <= box[0] < box[2] <= right and top <= box[1] < box[3] <= bottom
    assert all(outside_is_empty(first, picture) for picture, _ in first.runs())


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
    assert all(outside_is_empty(clip, picture) for picture, _ in clip.runs())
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
        assert plain._state(frame) == none._state(frame)
    for (one, stays), (other, as_long) in zip(plain.runs(), none.runs(), strict=True):
        assert stays == as_long and one.tobytes() == other.tobytes()
    wall = Clip(WALL, logo=Image.new("RGBA", (50, 50), MAGENTA))  # more lines than fit
    assert all(outside_is_empty(wall, p) for p, _ in wall.runs())


def test_a_heros_picture_is_its_own_lines_avatar_only():
    art = [None, Image.new("RGBA", (112, 112), GREEN), None, None, None]
    clip, plain = Clip(chat(5), art=art), Clip(chat(5))
    assert has(clip.cover(), GREEN) and not has(plain.cover(), GREEN)
    units = [u.picture for u in clip._units]
    assert [has(u, GREEN) for u in units] == [False, True, False, False, False]
    for unit, other in zip(units, plain._units, strict=True):
        if not has(unit, GREEN):
            assert unit.tobytes() == other.picture.tobytes()
    face = clip._units[1].made.avatar
    green = np.argwhere((np.asarray(units[1].convert("RGB")) == np.asarray(GREEN)).all(axis=2))
    assert green[:, 1].min() >= face[0] and green[:, 1].max() < face[2]  # inside the circle
    assert green[:, 0].min() >= face[1] and green[:, 0].max() < face[3]
    assert green[:, 0].max() - green[:, 0].min() + 1 >= 100  # and filling it
    empty = Clip(chat(5), art=[None] * 5)
    for frame in (0, plain.pops[1] + 2, plain.frames - 1):
        assert empty.image(frame).tobytes() == plain.image(frame).tobytes()


# The receipt (#845): the punchline's real line picture, just before its bubble. Here a flat
# green one, a colour nothing else in a clip has.


def proof(size=(540, 40)):
    return Image.new("RGB", size, GREEN)


def green(picture) -> int:
    r, g, b = (np.asarray(picture).astype(int)[:, :, i] for i in range(3))
    return int(((g - r > 40) & (g - b > 40)).sum())  # also faded, popping in


def flashed(clip) -> list[int]:
    """The frames with the receipt in them: much of its box is green (an emoji isn't)."""
    if clip.receipt is None:
        return [frame for frame in range(clip.frames) if green(clip.image(frame))]
    box = clip._receipt_card[1]
    much = (box[2] - box[0] - 44) * (box[3] - box[1] - 44) // 2
    return [frame for frame in range(clip.frames) if green(clip.image(frame).crop(box)) > much]


@pytest.mark.parametrize("count", [1, 4, 20])
@pytest.mark.parametrize("bpm", [100, 140])
def test_the_receipt_shows_the_nine_frames_before_the_punchline_pops(count, bpm):
    clip = Clip(chat(count), bpm=bpm, receipt=proof())
    pop = clip.pops[count - 1]
    assert flashed(clip) == list(range(pop - 9, pop))  # gone the moment the bubble pops
    card = clip._receipt_card[1]
    for frame in range(clip.frames):
        assert (card in clip.boxes(frame)) == (pop - 9 <= frame < pop)


@pytest.mark.parametrize("size", [(540, 40), (3000, 90), (200, 400), (60, 20)])
@pytest.mark.parametrize("lines,with_logo", [(chat(1), False), (chat(4), True), (chat(20), True),
                                             (RANT, True), (WALL, False)])  # fmt: skip
def test_the_receipt_stays_inside_the_safe_zone(size, lines, with_logo):
    clip = Clip(lines, logo=logo() if with_logo else None, receipt=proof(size))
    box = clip._receipt_card[1]
    assert inside(box) and box[1] >= clip._area[1] and box[3] <= clip._area[3]
    wide, high = box[2] - box[0] - 44, box[3] - box[1] - 44
    assert wide <= min(3 * size[0], box[2] - box[0]) and high <= min(3 * size[1], 240)
    seen = 0
    for frame in flashed(clip):
        assert all(inside(found) for found in clip.boxes(frame))
        assert outside_is_empty(clip, clip.image(frame))
        seen += 1
    assert seen == 9


@pytest.mark.parametrize("count", [2, 4, 20])
def test_the_bubble_lands_where_the_receipt_was(count):
    clip = Clip(chat(count), receipt=proof())
    pop = clip.pops[count - 1]
    card = clip._receipt_card[1]
    before = clip.boxes(pop - 1)
    lines = [box for box in before[:-2]]  # without the receipt and the footer
    assert lines and all(box[3] <= card[1] for box in lines)  # the lines made room first
    landed = clip.boxes(clip.frames - 1)[-2]
    assert abs((landed[1] + landed[3]) - (card[1] + card[3])) <= 2
    # nothing above it moves any more once the receipt is gone
    assert clip.boxes(pop)[:-2] == clip.boxes(clip.frames - 1)[:-2]
    # and from the pop's end on the clip is the one without a receipt, the card of a part too
    for part in (None, (1, 2)):
        with_it = Clip(chat(count), part=part, receipt=proof())
        plain = Clip(chat(count), part=part)
        assert with_it.pops == plain.pops and with_it.frames == plain.frames
        for frame in range(with_it.pops[count - 1] + 14, plain.frames):
            assert with_it._state(frame) == plain._state(frame)
        assert with_it.cover().tobytes() == plain.cover().tobytes()


def test_equal_states_are_equal_pictures_with_a_receipt():
    clip = Clip(chat(4), receipt=proof())
    pop = clip.pops[3]
    pictures: dict = {}
    for frame in range(pop - 12, pop + 2):
        picture = clip.image(frame).tobytes()
        assert pictures.setdefault(clip._state(frame), picture) == picture
    assert sum(stays for _, stays in clip.runs()) == clip.frames
    assert clip._state(pop - 9) != clip._state(pop - 10)  # its first frame is a new picture


@pytest.mark.parametrize("gap,shown", [(20, 9), (9, 9), (6, 6), (4, 4), (3, 0)])
def test_a_short_gap_shows_the_receipt_for_what_there_is(monkeypatch, gap, shown):
    monkeypatch.setattr("yaptracker.clip.plan", lambda *a, **k: ((30, 30 + gap), 120))
    clip = Clip(chat(2), receipt=proof())
    assert flashed(clip) == list(range(30 + gap - shown, 30 + gap))
    assert (clip.receipt is None) == (shown == 0)


def test_before_the_receipt_the_clip_is_the_one_without():
    with_it, plain = Clip(chat(4), receipt=proof()), Clip(chat(4))
    for frame in range(with_it.pops[3] - 9):
        assert with_it._state(frame) == plain._state(frame)
        assert with_it.image(frame).tobytes() == plain.image(frame).tobytes()


def test_without_a_receipt_nothing_is_different():
    plain, none = Clip(chat(4)), Clip(chat(4), receipt=None)
    assert none.receipt is None
    for frame in range(plain.frames):
        state = plain._state(frame)
        assert state == none._state(frame) and len(state) == 2  # nothing new in it
        assert plain.boxes(frame) == none.boxes(frame)
    for (one, stays), (other, as_long) in zip(plain.runs(), none.runs(), strict=True):
        assert stays == as_long and one.tobytes() == other.tobytes()


# Match cards (#817): a day's video says where each match starts.
CARDS = {0: "Match 3 \u00b7 King's Row \u00b7 Victory", 4: "Match 5 \u00b7 Hanaoka"}


@pytest.mark.parametrize("preset", ["night", "pastel"])
@pytest.mark.parametrize("with_logo", [False, True], ids=["plain", "logo"])
def test_match_cards_stay_inside_and_equal_states_are_equal_pictures(preset, with_logo):
    clip = Clip(chat(7), PRESETS[preset][1], part=(1, 2), cards=CARDS, receipt=proof(),
                logo=logo() if with_logo else None)  # fmt: skip
    pictures: dict = {}
    for frame in range(clip.frames):
        assert all(inside(box) for box in clip.boxes(frame)), frame
        picture = clip.image(frame)
        assert outside_is_empty(clip, picture)
        data = picture.tobytes()
        assert pictures.setdefault(clip._state(frame), data) == data, frame


def test_a_match_card_stands_before_its_matchs_first_line_on_a_beat_of_its_own():
    clip = Clip(chat(7), part=(1, 2), cards=CARDS)
    assert [n for n, unit in enumerate(clip._units) if unit.made is None] == [0, 5, 9]
    assert len(clip.pops) == len(set(clip.pops)) == 10
    card, last = clip._units[5].picture, clip._units[9].picture
    accent = ImageColor.getrgb(clip.style.accent)
    assert card.width == last.width and card.height < last.height  # quieter than "PART 2"
    middle = card.height // 2
    assert card.getpixel((20, middle))[:3] == ImageColor.getrgb(clip.style.card)
    assert card.getpixel((2, middle))[:3] == accent == last.getpixel((20, 75))[:3]


def test_the_punchline_and_its_receipt_stay_the_last_lines_with_cards():
    clip = Clip(chat(5), cards=CARDS, receipt=proof())  # the second match has one line
    pop = clip.pops[6]
    assert flashed(clip) == list(range(pop - 9, pop))
    full = clip._units[6].picture.width
    assert width(clip, pop) == round(full * 0.8) and width(clip, pop + 8) == round(full * 1.08)
    plain = Clip(chat(5))._units[4].picture
    assert clip._units[6].picture.tobytes() == plain.tobytes()  # the big text


def test_a_match_name_too_long_for_its_card_ends_in_dots():
    def card(said):
        return Clip(CHAT[:1], cards={0: said})._units[0].picture

    longest = max(game_lists.lists()["maps"], key=len)
    whole = f"Match 12 \u00b7 {longest} \u00b7 Victory"
    assert card(whole).tobytes() != card(whole[:-1]).tobytes()  # every real one fits
    endless = card("Match 3 \u00b7 " + "a very long place " * 9)
    assert endless.size == card(whole).size
    assert endless.tobytes() == card("Match 3 \u00b7 " + "a very long place " * 12).tobytes()


def test_without_match_cards_nothing_changes():
    for part in (None, (1, 2)):
        plain, none = Clip(chat(4), part=part), Clip(chat(4), part=part, cards={})
        assert (plain.pops, plain.frames) == (none.pops, none.frames)
        assert plain.pops[:4] == plan(4 + plain.more, fast=not part)[0][:4]
        for (one, stays), (other, as_long) in zip(plain.runs(), none.runs(), strict=True):
            assert stays == as_long and one.tobytes() == other.tobytes()
