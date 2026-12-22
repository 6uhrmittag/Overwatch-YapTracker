"""Big bubbles (#842): one chat line as a bubble with its label and avatar, and the ground."""

from dataclasses import replace

import pytest
from PIL import Image, ImageChops, ImageStat

from yaptracker import bubbles
from yaptracker.bubbles import AVATAR, EDGE, GAP, MIN_WIDE, PAD_X, bubble, ground, pop, punch
from yaptracker.snaps import PRESETS, SnapLine, Style

NIGHT = Style()
WIDTH = 814  # the safe zone's 880 px, less the punchline's pop
SHORT = SnapLine("team", "gremlin.exe", "need heals")
LONG = SnapLine("match", "Player 2", "who keeps taking the big health pack behind us")


def _rgb(colour: str) -> tuple[int, ...]:
    return tuple(int(colour[i : i + 2], 16) for i in (1, 3, 5))


def _hero() -> Image.Image:
    """A made-up square "hero picture": two flat colours."""
    picture = Image.new("RGB", (300, 200), "#2c6e8f")
    picture.paste("#f3c9a0", (100, 60, 200, 200))
    return picture


def _near(picture: Image.Image, colour: str, box: tuple[int, int, int, int], most: int = 60):
    """The box around the pixels close to `colour` inside `box`, in the picture's pixels."""
    part = picture.convert("RGB").crop(box)
    red, green, blue = ImageChops.difference(part, Image.new("RGB", part.size, colour)).split()
    far = ImageChops.lighter(red, ImageChops.lighter(green, blue))  # the channel furthest off
    found = far.point(lambda v: 255 if v < most else 0).getbbox()
    return found and (found[0] + box[0], found[1] + box[1], found[2] + box[0], found[3] + box[1])


def _inside(box: tuple[int, int, int, int], by: int = EDGE + 3) -> tuple[int, int, int, int]:
    return box[0] + by, box[1] + by, box[2] - by, box[3] - by


@pytest.mark.parametrize("line, punchline", [(SHORT, False), (LONG, False), (LONG, True),
                                             (SnapLine("team", "Me", "gg"), True)])  # fmt: skip
@pytest.mark.parametrize("picture", [None, "hero"])
def test_the_avatars_centre_is_the_bubbles_centre(line, punchline, picture):
    made = bubble(line, NIGHT, WIDTH, punchline, avatar=_hero() if picture else None, badge="2")
    assert made.avatar[2] - made.avatar[0] == made.avatar[3] - made.avatar[1] == AVATAR
    assert abs((made.avatar[1] + made.avatar[3]) - (made.bubble[1] + made.bubble[3])) <= 2
    assert made.bubble[0] == made.avatar[2] + GAP
    # and that is where it is drawn: the ring's pixels fill exactly that box
    ring = made.picture.crop(made.avatar).getchannel("A").getbbox()
    assert ring == (0, 0, AVATAR, AVATAR)
    assert made.avatar[1] >= 0 and made.avatar[3] <= made.picture.height


def test_a_wrapped_line_has_four_rows_and_a_taller_bubble():
    one, four = bubble(SHORT, NIGHT, WIDTH), bubble(LONG, NIGHT, WIDTH)
    rows = bubbles._rows(LONG, NIGHT, "#ffffff", WIDTH - AVATAR - GAP - 2 * PAD_X, False)
    assert len(rows) == 4
    high = lambda made: made.bubble[3] - made.bubble[1]  # noqa: E731
    assert high(four) == high(one) + 3 * bubbles._PITCH[bubbles.TEXT]
    assert four.picture.height > one.picture.height


@pytest.mark.parametrize("key", ["night", "pastel"])
@pytest.mark.parametrize(
    "line, punchline",
    [(SHORT, False), (SHORT, True), (LONG, False), (SnapLine("match", "Player 2", "gg"), False)],
)
def test_the_text_stands_in_the_bubbles_middle_by_what_is_seen_of_it(key, line, punchline):
    style = PRESETS[key][1]
    made = bubble(line, style, WIDTH, punchline, badge="2")
    seen = _near(made.picture, style.text, _inside(made.bubble))
    assert seen is not None
    assert abs((seen[1] + seen[3]) - (made.bubble[1] + made.bubble[3])) <= 2  # +-1 px
    assert seen[0] - made.bubble[0] >= PAD_X - 2  # and not against the outline
    assert made.bubble[2] - seen[2] >= PAD_X - 2


@pytest.mark.parametrize("text", [
    "a" * 80,
    "W" * 40 + " ok",
    "who keeps taking the big health pack " * 3,
    "\u2764 " * 30,
])  # fmt: skip
@pytest.mark.parametrize("width", [bubbles.MIN_WIDTH, 500, WIDTH])
@pytest.mark.parametrize("punchline", [False, True])
def test_a_line_is_never_wider_than_it_may_be(text, width, punchline):
    line = SnapLine("match", "a very long made up name indeed", text, translation="x" * 90)
    made = bubble(line, NIGHT, width, punchline, badge="12")
    assert made.picture.width <= width
    assert made.picture.getchannel("A").getbbox()[2] <= width
    for box in (made.bubble, made.avatar, made.label):
        assert box is not None
        assert 0 <= box[0] < box[2] <= made.picture.width
        assert 0 <= box[1] < box[3] <= made.picture.height
    # nothing of the text leaves the bubble on the right
    seen = _near(made.picture, NIGHT.text, (made.bubble[0], made.bubble[1], made.picture.width,
                                            made.bubble[3]))  # fmt: skip
    assert seen is None or seen[2] <= made.bubble[2] - EDGE
    assert seen is not None or "\u2764" in text


ROOM = WIDTH - AVATAR - GAP - 2 * PAD_X  # the text's room in a bubble of that width
RAMBLE = ("who keeps taking the big health pack behind us every single time " * 4)[:200]
ECHO = "wer nimmt immer das grosse Heilpaket hinter uns weg " * 3


def _said(rows) -> list[str]:
    return ["".join(item.what for item in row.items) for row in rows]


@pytest.mark.parametrize("word", ["Entschuldigung", "wahrscheinlich"])
def test_a_long_word_makes_the_punchline_smaller_instead_of_being_cut(word):
    rows = bubbles._rows(SnapLine("team", "Me", word), NIGHT, "#ffffff", ROOM, True)
    assert _said(rows) == [word + " "] and rows[0].px == bubbles.TEXT
    assert rows[0].wide <= ROOM
    short = bubbles._rows(SnapLine("team", "Me", "nein"), NIGHT, "#ffffff", ROOM, True)
    assert short[0].px == bubbles.BIG  # a punchline that fits stays big
    big = bubble(SnapLine("team", "Me", "nein"), NIGHT, WIDTH, True)
    whole = bubble(SnapLine("team", "Me", word), NIGHT, WIDTH, True)
    assert whole.bubble[3] - whole.bubble[1] < big.bubble[3] - big.bubble[1]  # one smaller row


@pytest.mark.parametrize("punchline", [False, True])
@pytest.mark.parametrize("width", [bubbles.MIN_WIDTH, WIDTH])
def test_a_word_too_long_for_any_row_is_cut_with_hyphens(punchline, width):
    word = "Rindfleischetikettierungsueberwachu"  # 35 letters
    room = width - AVATAR - GAP - 2 * PAD_X
    rows = bubbles._rows(SnapLine("team", "Me", f"{word} ok"), NIGHT, "#ffffff", room, punchline)
    said = _said(rows)
    pieces = [piece for piece in said if piece.strip() != "ok"]
    pieces[-1] = pieces[-1].removesuffix("ok ")
    assert len(pieces) > 1 and all(piece.endswith("-") for piece in pieces[:-1])
    assert "".join(piece.rstrip().removesuffix("-") for piece in pieces) == word
    assert all(row.wide <= room and row.px == bubbles.TEXT for row in rows)
    made = bubble(SnapLine("team", "Me", f"{word} ok"), NIGHT, width, punchline, badge="ME")
    assert made.picture.width <= width
    # dots and question marks get no hyphen
    marks = bubbles._rows(SnapLine("team", "Me", "?" * 60), NIGHT, "#ffffff", room, punchline)
    assert len(marks) > 1 and not any("-" in piece for piece in _said(marks))


@pytest.mark.parametrize("punchline", [False, True])
@pytest.mark.parametrize("translation", ["", ECHO])
def test_a_line_too_high_is_cut_and_ends_in_an_ellipsis(punchline, translation):
    line = SnapLine("match", "Player 2", RAMBLE, translation=translation)
    assert bubble(line, NIGHT, WIDTH, punchline, badge="2").picture.height > 1330
    made = bubble(line, NIGHT, WIDTH, punchline, badge="2", max_high=600)
    assert 400 < made.picture.height <= 600 and made.picture.width <= WIDTH
    rows = bubbles._fitted(line, NIGHT, NIGHT.match, ROOM, punchline, bubbles.LABEL_HIGH, 600)
    said = _said(rows)
    assert said[-1].endswith(bubbles.ELLIPSIS) and not said[-1].endswith(" " + bubbles.ELLIPSIS)
    assert all(row.px == bubbles.TEXT and row.wide <= ROOM for row in rows)  # no translation
    assert RAMBLE.startswith(" ".join("".join(said).removesuffix(bubbles.ELLIPSIS).split()))
    assert made.bubble[3] - made.bubble[1] == bubbles._even(rows)
    # the shortened bubble: the avatar's centre is still its centre, the text in its middle
    assert abs((made.avatar[1] + made.avatar[3]) - (made.bubble[1] + made.bubble[3])) <= 2
    assert made.picture.crop(made.avatar).getchannel("A").getbbox() == (0, 0, AVATAR, AVATAR)
    seen = _near(made.picture, NIGHT.text, _inside(made.bubble))
    assert abs((seen[1] + seen[3]) - (made.bubble[1] + made.bubble[3])) <= 2
    assert seen[2] <= made.bubble[2] - PAD_X + 2  # the dots stay inside too


def test_a_height_limit_first_costs_the_big_text_then_the_translation():
    line = SnapLine("match", "Player 2", "was that the gremlin again", translation="made up")
    free = bubble(line, NIGHT, WIDTH, True, badge="2")
    rows = lambda high: bubbles._fitted(  # noqa: E731
        line, NIGHT, NIGHT.match, ROOM, True, bubbles.LABEL_HIGH, high)  # fmt: skip
    assert bubble(line, NIGHT, WIDTH, True, badge="2", max_high=free.picture.height) \
        .picture.tobytes() == free.picture.tobytes()  # enough room: nothing changes  # fmt: skip
    assert [row.px for row in rows(None)] == [bubbles.BIG] * 3 + [bubbles.SMALL]
    smaller = rows(free.picture.height - 1)
    assert [row.px for row in smaller] == [bubbles.TEXT] * 2 + [bubbles.SMALL]
    plain = rows(280)  # two rows and the label: 274
    assert [row.px for row in plain] == [bubbles.TEXT] * 2
    assert not _said(plain)[-1].endswith(bubbles.ELLIPSIS)  # all of the text is there
    assert _said(rows(273))[-1].endswith(bubbles.ELLIPSIS)


def test_too_little_height_is_said_out_loud():
    least = bubble(SHORT, NIGHT, WIDTH).picture.height  # the label and one row
    line = SnapLine("team", SHORT.who, RAMBLE)
    assert bubble(line, NIGHT, WIDTH, max_high=least).picture.height == least
    with pytest.raises(ValueError):
        bubble(line, NIGHT, WIDTH, max_high=least - 1)
    with pytest.raises(ValueError):
        bubble(SHORT, NIGHT, WIDTH, True, max_high=least - 1)


def test_too_little_room_is_said_out_loud():
    with pytest.raises(ValueError):
        bubble(SHORT, NIGHT, bubbles.MIN_WIDTH - 1)


def test_a_bubble_is_as_wide_as_its_text_needs():
    short, tiny, long = (bubble(SnapLine("team", "Me", text), NIGHT, WIDTH)
                         for text in ("need heals", "k", LONG.text))  # fmt: skip
    wide = lambda made: made.bubble[2] - made.bubble[0]  # noqa: E731
    assert MIN_WIDE == wide(tiny) < wide(short) < wide(long) <= WIDTH - AVATAR - GAP
    seen = _near(short.picture, NIGHT.text, _inside(short.bubble))
    assert abs((seen[0] - short.bubble[0]) - (short.bubble[2] - seen[2])) <= 3  # even padding
    seen = _near(tiny.picture, NIGHT.text, _inside(tiny.bubble))
    assert abs((seen[0] + seen[2]) - (tiny.bubble[0] + tiny.bubble[2])) <= 10  # "k": the middle


@pytest.mark.parametrize("channel, colour", [
    ("team", NIGHT.team), ("match", NIGHT.match), ("group", NIGHT.group),
    ("system", NIGHT.system), ("chat", bubbles.channel_colour("chat", NIGHT)),
])  # fmt: skip
def test_outline_ring_and_label_take_the_channels_colour(channel, colour):
    made = bubble(SnapLine(channel, "Player 2", "hello there"), NIGHT, WIDTH, badge="2")
    left, top, right, bottom = made.bubble
    middle = (top + bottom) // 2
    for at in ((left + 2, middle), (right - 3, middle), ((left + right) // 2, top + 2),
               (made.avatar[0] + 2, middle)):  # fmt: skip
        assert made.picture.getpixel(at) == (*_rgb(colour), 255)
    assert made.picture.getpixel((left + EDGE + 2, middle)) == (*_rgb(NIGHT.card), 255)
    assert _near(made.picture, colour, made.label, most=40) is not None
    assert colour not in (NIGHT.text, NIGHT.card)


@pytest.mark.parametrize("channel", ["team", "match", "group", "chat"])
def test_the_crews_lines_take_the_crews_colour_in_every_channel(channel):
    """#876: with a duo nearly every line is match orange; the crew's stand apart."""
    crew = bubble(SnapLine(channel, "Biscuit", "i saw nothing", role="crew"), NIGHT, WIDTH)
    mine = bubble(SnapLine(channel, "Me", "i saw nothing", role="me"), NIGHT, WIDTH)
    left, top, right, bottom = crew.bubble
    at = (left + 2, (top + bottom) // 2)
    assert crew.picture.getpixel(at) == (*_rgb(bubbles.CREW), 255)
    assert mine.picture.getpixel(at) == (*_rgb(bubbles.channel_colour(channel, NIGHT)), 255)
    assert bubbles.CREW not in (NIGHT.team, NIGHT.match, NIGHT.group, NIGHT.system)
    day = PRESETS["light"][1]  # a light card: the darker purple, readable on it
    assert bubbles.line_colour(SnapLine(channel, "Biscuit", "hi", role="crew"), day) == (
        bubbles.CREW_ON_LIGHT)  # fmt: skip
    system = SnapLine("system", "", "Biscuit left the game.", role="crew")
    assert bubbles.line_colour(system, NIGHT) == NIGHT.system
    asked = bubble(SnapLine(channel, "Biscuit", "hi", role="crew"), NIGHT, WIDTH, colour="#ff8fc7")
    assert asked.picture.getpixel((asked.bubble[0] + 2, at[1] - top + asked.bubble[1])) == (
        255, 143, 199, 255)  # fmt: skip


def test_the_label_stands_above_the_bubbles_left_edge_in_capitals():
    made = bubble(SnapLine("team", "gremlin.exe", "hi"), NIGHT, WIDTH, badge="2")
    assert made.label is not None
    assert made.label[3] <= made.bubble[1] and made.label[1] >= 0
    assert made.bubble[0] <= made.label[0] <= made.bubble[0] + 40
    same = bubble(SnapLine("team", "GREMLIN.EXE", "hi"), NIGHT, WIDTH, badge="2")
    assert made.picture.tobytes() == same.picture.tobytes()
    # accents have room, and the bubble stays where the avatar's centre is
    tall = bubble(SnapLine("team", "\u00c9\u0141\u017b", "hi"), NIGHT, WIDTH, badge="2")
    assert tall.label is not None and tall.label[1] >= 0
    assert tall.picture.crop(tall.label).getchannel("A").getbbox() is not None


def test_no_name_no_label_and_nothing_above_the_bubble():
    made = bubble(SnapLine("system", "", "Player 4 left the game."), NIGHT, WIDTH)
    assert made.label is None
    assert made.bubble[1] == 0 and made.picture.height == made.bubble[3]
    # a system line: no picture, no badge, so no avatar either; its text in its own colour
    assert made.picture.crop(made.avatar).getchannel("A").getbbox() is None
    assert _near(made.picture, NIGHT.system, _inside(made.bubble), most=30) is not None
    assert _near(made.picture, NIGHT.text, _inside(made.bubble), most=30) is None


def test_a_low_bubble_never_cuts_the_avatar(monkeypatch):
    monkeypatch.setattr(bubbles, "_PITCH", {**bubbles._PITCH, bubbles.TEXT: 40})
    monkeypatch.setattr(bubbles, "PAD_Y", 10)
    for who in ("", "Player 2"):
        made = bubble(SnapLine("match", who, "ok"), NIGHT, WIDTH, badge="2")
        assert made.bubble[3] - made.bubble[1] < AVATAR
        assert made.avatar[1] >= 0 and made.avatar[3] <= made.picture.height
        assert abs((made.avatar[1] + made.avatar[3]) - (made.bubble[1] + made.bubble[3])) <= 2
        assert made.picture.crop(made.avatar).getchannel("A").getbbox() == (0, 0, AVATAR, AVATAR)
        if made.label:
            assert made.label[1] >= 0 and made.label[3] <= made.bubble[1]


def test_a_picture_avatar_is_round_with_a_ring():
    made = bubble(SHORT, NIGHT, WIDTH, avatar=_hero(), badge="2")
    face = made.picture.crop(made.avatar)
    for corner in ((0, 0), (AVATAR - 1, 0), (0, AVATAR - 1), (AVATAR - 1, AVATAR - 1)):
        assert face.getpixel(corner)[3] == 0
    assert face.getpixel((AVATAR // 2, 2)) == (*_rgb(NIGHT.team), 255)  # the ring
    assert face.getpixel((AVATAR // 2, 20)) == (*_rgb("#2c6e8f"), 255)  # the picture, its middle
    assert face.getpixel((AVATAR // 2, AVATAR - 20)) == (*_rgb("#f3c9a0"), 255)
    # a see-through cut-out stands on the card's colour
    cut = bubble(SHORT, NIGHT, WIDTH, avatar=Image.new("RGBA", (64, 90), (0, 0, 0, 0)))
    assert cut.picture.crop(cut.avatar).getpixel((60, 60)) == (*_rgb(NIGHT.card), 255)


def test_without_a_picture_the_badge_stands_in_the_avatars_middle():
    for badge in ("2", "ME", "12"):
        made = bubble(SHORT, NIGHT, WIDTH, badge=badge)
        seen = _near(made.picture, NIGHT.team, _inside(made.avatar, EDGE + 6), most=40)
        assert seen is not None
        assert abs((seen[0] + seen[2]) - (made.avatar[0] + made.avatar[2])) <= 2
        assert abs((seen[1] + seen[3]) - (made.avatar[1] + made.avatar[3])) <= 2
    assert bubble(SHORT, NIGHT, WIDTH, badge="2").picture.tobytes() != \
        bubble(SHORT, NIGHT, WIDTH, badge="ME").picture.tobytes()  # fmt: skip


def test_a_bundled_emoji_is_drawn_and_a_missing_one_breaks_nothing():
    plain = bubble(SnapLine("team", "Me", "nice"), NIGHT, WIDTH, badge="ME")
    heart = bubble(SnapLine("team", "Me", "nice \u2764\ufe0f"), NIGHT, WIDTH, badge="ME")
    assert heart.bubble[2] - plain.bubble[2] >= bubbles.TEXT  # as big as the text
    assert heart.bubble[3] == plain.bubble[3]  # and the row no taller for it
    red = _near(heart.picture, "#f44336", _inside(heart.bubble), most=70)
    assert red is not None and red[2] - red[0] > 40
    assert _near(plain.picture, "#f44336", _inside(plain.bubble), most=70) is None
    missing = bubble(SnapLine("team", "Me", "nice \U0001f9c0"), NIGHT, WIDTH, badge="ME")
    assert missing.picture.width <= WIDTH and missing.bubble[3] == plain.bubble[3]
    marked = bubble(SnapLine("team", "Me", "nice \u25c7"), NIGHT, WIDTH, badge="ME")  # the diamond
    assert marked.bubble[2] - plain.bubble[2] >= bubbles.TEXT


def test_a_translation_is_a_smaller_row_under_the_text():
    line = SnapLine("match", "Player 2", "fue el gremlin", translation="it was the gremlin")
    plain = bubble(replace(line, translation=""), NIGHT, WIDTH, badge="2")
    with_it = bubble(line, NIGHT, WIDTH, badge="2")
    off = bubble(line, replace(NIGHT, translations=False), WIDTH, badge="2")
    assert off.picture.tobytes() == plain.picture.tobytes()
    grown = with_it.bubble[3] - plain.bubble[3]
    assert bubbles._PITCH[bubbles.SMALL] <= grown < bubbles._PITCH[bubbles.TEXT]
    assert (
        abs((with_it.avatar[1] + with_it.avatar[3]) - (with_it.bubble[1] + with_it.bubble[3])) <= 2
    )


@pytest.mark.parametrize("key", list(PRESETS))
@pytest.mark.parametrize("font", ["nunito", "barlow"])
def test_every_look_renders_and_its_text_can_be_read(key, font):
    style = replace(PRESETS[key][1], font=font, rounded=font == "nunito")
    for punchline in (False, True):
        made = bubble(replace(LONG, translation="made up"), style, WIDTH, punchline, badge="2")
        assert made.picture.mode == "RGBA" and made.picture.width <= WIDTH
        assert _near(made.picture, style.text, _inside(made.bubble), most=30) is not None
    corner = made.picture.getpixel((made.bubble[0], made.bubble[1]))[3]
    assert corner == (0 if style.rounded else 255)  # square corners when the look says so


def test_the_text_is_as_heavy_as_the_font_goes():
    font = bubbles._runs("gg", bubbles.TEXT // bubbles.SCALE, bubbles.WEIGHT)[0][1]
    axis = font.get_variation_axes()[0]
    assert axis["minimum"] <= bubbles.WEIGHT == 900 <= axis["maximum"]
    assert font.size == bubbles.TEXT


def test_the_pops_go_over_their_peak_and_end_at_exactly_one():
    for curve, steps, low, peak in (
        (pop, bubbles.POP, 0.85, 1.04),
        (punch, bubbles.PUNCH, 0.8, 1.08),
    ):
        sizes = [curve(step) for step in range(steps + 1)]
        assert sizes[0] == low and sizes[-1] == 1.0 and curve(steps + 5) == 1.0 and curve(-1) == low
        assert max(sizes) == pytest.approx(peak) and max(sizes) <= peak
        top = sizes.index(max(sizes))
        assert sizes[: top + 1] == sorted(sizes[: top + 1])  # up to the peak
        assert sizes[top:] == sorted(sizes[top:], reverse=True)  # and gently back
    assert bubbles.PEAK == 1.08 >= bubbles.POP_PEAK


@pytest.mark.parametrize("key", list(PRESETS))
def test_the_ground_is_the_looks_background_with_soft_blobs(key):
    style = PRESETS[key][1]
    made = ground(style)
    assert made.mode == "RGB" and made.size == (1080, 1920)
    assert made.tobytes() == ground(style).tobytes()  # the same every time
    assert made.tobytes() != ground(style, seed=7).tobytes()
    assert ground(style, (540, 960), seed=3).size == (540, 960)
    back = _rgb(style.background)
    mean = ImageStat.Stat(made).mean
    assert all(abs(m - b) < 25 for m, b in zip(mean, back, strict=True))  # still that ground
    low, high = zip(*ImageStat.Stat(made.reduce(8)).extrema, strict=True)
    assert max(h - lo for h, lo in zip(high, low, strict=True)) > 12  # but not flat
    # text stays readable everywhere: no spot comes near the text's brightness
    luma = made.reduce(8).convert("L")
    text = sum(c * w for c, w in zip(_rgb(style.text), (0.299, 0.587, 0.114), strict=True))
    assert min(abs(text - v) for v in luma.getextrema()) > 110
