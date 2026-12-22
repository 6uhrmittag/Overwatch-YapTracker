"""Names covered in a line picture (#827). Made-up pictures only: every name is drawn in a
colour nothing else has, so one surviving pixel of it fails the test."""

import numpy as np
import pytest
from PIL import Image, ImageDraw

from yaptracker import line_cover
from yaptracker.capture.source import Region
from yaptracker.ocr import engine as ocr
from yaptracker.ocr.engine import CharLine
from yaptracker.yapped_share import _font

NAME, WHITE, GROUND = (255, 0, 255), (240, 240, 240), (34, 36, 44)
ROW = 40


def hot(image: Image.Image) -> int:
    """How many pixels still have the names' colour (also where a letter fades out)."""
    r, g, b = (np.asarray(image.convert("RGB")).astype(int)[:, :, i] for i in range(3))
    return int(((r - g > 60) & (b - g > 60)).sum())


def drawn(rows: list[list[tuple[str, bool]]], shift: int = 0):
    """A line picture and its reading. rows: pieces of text, True = a name. `shift`: every
    box stands this many pixels beside its letter, as a real reading's may."""
    font = _font("bold", 26)
    image = Image.new("RGB", (900, ROW * len(rows) + 12), GROUND)
    draw = ImageDraw.Draw(image)
    draw.ellipse((6, 12, 26, 32), fill=NAME)  # the channel icon: not ours to show
    draw.text((720, 6), "Nameplate", font=font, fill=NAME)  # the game behind the chat
    found = []
    for number, row in enumerate(rows):
        x, top, chars = 40, 6 + ROW * number, []
        for piece, is_name in row:
            for ch in piece:
                wide = 8 if ch == " " else round(font.getlength(ch)) + 1
                if ch != " ":
                    draw.text((x, top), ch, font=font, fill=NAME if is_name else WHITE)
                chars.append((ch, Region(x + shift, top, wide, ROW - 8)))
                x += wide
        found.append(CharLine("".join(piece for piece, _ in row), tuple(chars)))
    return np.ascontiguousarray(np.asarray(image)[:, :, ::-1]), found


def reader(found, after: str | None):
    """Reads the picture as `found`, and the covered one as the text `after` (None: nothing)."""
    answers = [list(found), [] if after is None else [CharLine(after, ())]]
    return lambda _picture: answers.pop(0) if answers else []


LINE = [[("[", False), ("NoodleBonk", True), ("]: gg ", False), ("pixelgoat", True),
         (" you carried", False)]]  # fmt: skip
NAMES = {"noodlebonk", "pixelgoat"}


def test_the_speaker_and_a_name_in_the_text_are_gone():
    picture, found = drawn(LINE)
    assert hot(Image.fromarray(picture[:, :, ::-1])) > 500  # the test's own eyes work
    out = line_cover.cover(picture, "NoodleBonk", "gg pixelgoat you carried", NAMES, "Player 1",
                           reader(found, "gg you carried"))  # fmt: skip
    assert out is not None
    assert hot(out) == 0
    assert out.height == ROW - 8 + 2 * ((ROW - 8) // 8)  # the line only, not the whole picture
    assert out.width < 500  # the icon and the game behind it are cut off
    accent = np.asarray(out)[:, :120]
    assert ((accent[:, :, 0] > 200) & (accent[:, :, 2] < 120)).sum() > 50  # the label is drawn


@pytest.mark.parametrize("shift", [-10, -6, -3, 3, 6, 10])
def test_boxes_a_little_beside_the_letters_still_cover_everything(shift):
    picture, found = drawn(LINE, shift)
    out = line_cover.cover(picture, "NoodleBonk", "gg pixelgoat you carried", NAMES, "Player 1",
                           reader(found, "gg you carried"))  # fmt: skip
    assert out is not None
    assert hot(out) == 0


def test_a_name_is_found_in_any_case_and_on_a_wrapped_row():
    rows = [[("[", False), ("NoodleBonk", True), ("]: who even is", False)],
            [("PIXELGOAT", True), (" lol", False)]]  # fmt: skip
    picture, found = drawn(rows)
    out = line_cover.cover(picture, "NoodleBonk", "who even is PIXELGOAT lol", NAMES, "Mercy",
                           reader(found, "who even is lol"))  # fmt: skip
    assert out is not None
    assert hot(out) == 0
    assert out.height > ROW  # both rows


def test_my_own_name_stays_when_no_label_is_given():
    rows = [[("[Marv]: gg ", False), ("pixelgoat", True)]]
    picture, found = drawn(rows)
    out = line_cover.cover(
        picture, "Marv", "gg pixelgoat", {"pixelgoat"}, None, reader(found, "[Marv]: g")
    )
    assert out is not None
    assert hot(out) == 0
    labelled = line_cover.cover(picture, "Marv", "gg pixelgoat", {"pixelgoat"}, "Me",
                                reader(found, "g"))  # fmt: skip
    assert labelled is not None
    assert not np.array_equal(np.asarray(out), np.asarray(labelled))


@pytest.mark.parametrize(
    "speaker,text,label,why",
    [
        ("NoodleBonk", "gg pixelgoat you carried me", "Player 1", "the stored line was edited"),
        ("Noodle", "gg pixelgoat you carried", "Player 1", "another speaker"),
        ("NoodleBonk", "gg pixelgoat you carried", None, "a hidden speaker without a label"),
        ("?", "gg pixelgoat you carried", "Player 1", "a name nobody could read"),
    ],
)
def test_not_sure_means_no_picture(speaker, text, label, why):
    picture, found = drawn(LINE)
    again = reader(found, "gg you carried")
    assert line_cover.cover(picture, speaker, text, NAMES, label, again) is None, why


def test_no_picture_when_nothing_or_too_little_is_read():
    picture, found = drawn(LINE)
    assert line_cover.cover(picture, "NoodleBonk", "gg pixelgoat you carried", NAMES, "Player 1",
                            reader([], None)) is None  # fmt: skip
    cut = [CharLine(found[0].text, found[0].chars[:-1])]  # a letter without a box
    assert line_cover.cover(picture, "NoodleBonk", "gg pixelgoat you carried", NAMES, "Player 1",
                            reader(cut, "gg you carried")) is None  # fmt: skip
    unboxed = [*found, CharLine("NoodleBonk", ())]  # read, but where?
    assert line_cover.cover(picture, "NoodleBonk", "gg pixelgoat you carried", NAMES, "Player 1",
                            reader(unboxed, "gg you carried")) is None  # fmt: skip


@pytest.mark.parametrize(
    "still",
    ["gg PixelGoat you carried", "gg xXpixelgoatXx you carried", "NoodleBonk]: gg you carried",
     None, "gg", "something else entirely"],
)  # fmt: skip
def test_a_name_that_still_reads_in_the_covered_picture_drops_it(still):
    picture, found = drawn(LINE)
    assert line_cover.cover(picture, "NoodleBonk", "gg pixelgoat you carried", NAMES, "Player 1",
                            reader(found, still)) is None  # fmt: skip


def test_a_speaker_nobody_knew_must_be_gone_too():
    picture, found = drawn(LINE)
    known, text = {"pixelgoat"}, "gg pixelgoat you carried"
    still = reader(found, "oodleBonk]: gg you carried")
    assert line_cover.cover(picture, "NoodleBonk", text, known, "Player 1", still) is None
    gone = reader(found, "gg you carried")
    assert line_cover.cover(picture, "NoodleBonk", text, known, "Player 1", gone) is not None


def test_a_row_of_nothing_but_spaces_is_no_row():
    picture, found = drawn(LINE)
    blank = CharLine(" ", ((" ", Region(40, 60, 8, 20)),))
    out = line_cover.cover(picture, "NoodleBonk", "gg pixelgoat you carried", NAMES, "Player 1",
                           reader([*found, blank], "gg you carried"))  # fmt: skip
    assert out is not None
    assert hot(out) == 0


def test_an_emoji_after_the_last_word_stays_in_the_picture():
    rows = [[("[", False), ("NoodleBonk", True), ("]: love this team", False)]]
    picture, found = drawn(rows)
    end = found[0].chars[-1][1]
    picture[10:30, end.x + end.width + 14 : end.x + end.width + 34] = (60, 220, 60)  # a heart
    out = line_cover.cover(picture, "NoodleBonk", "love this team \u25c7", NAMES, "Player 1",
                           reader(found, "love this team"))  # fmt: skip
    assert out is not None
    green = np.asarray(out).astype(int)
    assert ((green[:, :, 1] - green[:, :, 0] > 100) & (green[:, :, 1] > 200)).sum() >= 300
    assert hot(out) == 0


@pytest.mark.parametrize("name", ["chat", "rapidocr"])
def test_the_real_reader_gives_a_box_for_every_letter_and_never_lets_a_name_through(name):
    try:
        engine = ocr.get(name)
    except ocr.OcrUnavailable:
        pytest.skip("no OCR engine here")
    picture, _ = drawn([[("[", False), ("NoodleBonk", False), ("]: gg ", False),
                         ("pixelgoat", False), (" you carried", False)]])  # fmt: skip
    found = engine.read_chars(picture)
    assert found
    assert all(len(line.chars) == len(line.text) for line in found)
    hot_picture, _ = drawn(LINE)
    out = line_cover.cover(hot_picture, "NoodleBonk", "gg pixelgoat you carried", NAMES,
                           "Player 1", engine.read_chars)  # fmt: skip
    assert out is None or hot(out) == 0


def test_a_reading_that_lost_its_spaces_still_covers_a_short_name():
    rows = [[("[", False), ("NoodleBonk", True), ("]: gg ", False), ("Bo", True),
             (" lol", False)]]  # fmt: skip
    picture, found = drawn(rows)
    glued = [CharLine(found[0].text.replace(" ", ""),
                      tuple(c for c in found[0].chars if c[0] != " "))]  # fmt: skip
    out = line_cover.cover(picture, "NoodleBonk", "gg Bo lol", {"noodlebonk", "bo"}, "Player 1",
                           reader(glued, "gol"))  # fmt: skip
    assert out is not None
    assert hot(out) == 0


def test_windows_own_ocr_gives_no_reader(monkeypatch):
    monkeypatch.setattr(ocr, "get", lambda name: object())
    assert line_cover.reader("windows") is None


def test_a_hero_badge_sits_in_the_chip_and_the_second_reading_never_sees_it():
    picture, found = drawn(LINE)
    green = (0, 255, 0)
    seen = []
    answers = [list(found), [CharLine("gg you carried", ())]]

    def read(shown):
        seen.append(shown)
        return answers.pop(0) if answers else []

    args = (picture, "NoodleBonk", "gg pixelgoat you carried", NAMES, "Mercy")
    plain = line_cover.cover(*args, reader(found, "gg you carried"))
    out = line_cover.cover(*args, read, badge=Image.new("RGBA", (50, 50), green))
    assert plain is not None and out is not None
    assert out.width > plain.width and out.height == plain.height
    pixels = np.asarray(out).astype(int)
    assert ((pixels[:, :, 1] > 200) & (pixels[:, :, 0] < 50) & (pixels[:, :, 2] < 50)).sum() > 100
    assert hot(out) == 0
    assert len(seen) == 2
    again = seen[1].astype(int)  # the covered picture the reader was given: BGR
    assert not ((again[:, :, 1] > 200) & (again[:, :, 0] < 50) & (again[:, :, 2] < 50)).any()


def test_a_badge_without_a_label_is_not_drawn():
    picture, found = drawn([[("[Marv]: gg ", False), ("pixelgoat", True)]])
    badge = Image.new("RGBA", (50, 50), (0, 255, 0))
    args = (picture, "Marv", "gg pixelgoat", {"pixelgoat"}, None)
    out = line_cover.cover(*args, reader(found, "[Marv]: gg"), badge=badge)
    plain = line_cover.cover(*args, reader(found, "[Marv]: gg"))
    assert out is not None and plain is not None
    assert np.array_equal(np.asarray(out), np.asarray(plain))


TEAL = (0, 128, 128)
SUCKS = [[("[", False), ("gremlin.exe", True), ("]: Sucks to suck", False)]]


def teal(image: Image.Image) -> int:
    """How many pixels have the game tile's colour (also a blend with the ground)."""
    r, g, b = (np.asarray(image.convert("RGB")).astype(int)[:, :, i] for i in range(3))
    return int(((g - r > 40) & (b - r > 40)).sum())


def moved(found: list[CharLine], by: int) -> list[CharLine]:
    """The reading with only the colon's box beside its letter."""
    chars = tuple(
        (ch, Region(r.x + by, r.y, r.width, r.height) if ch == ":" else r)
        for ch, r in found[0].chars
    )
    return [CharLine(found[0].text, chars), *found[1:]]


def sucks(picture, found, text="Sucks to suck", after="Sucks to suck"):
    return line_cover.cover(picture, "gremlin.exe", text, {"gremlin.exe"}, "Player 2",
                            reader(found, after))  # fmt: skip


def white_columns(image: np.ndarray) -> list[int]:
    return np.flatnonzero((image.astype(int).min(axis=2) > 150).any(axis=0)).tolist()


@pytest.mark.parametrize("by", [-16, -14, -10, -6, -3, 0, 3, 6, 10, 14])
@pytest.mark.parametrize("all_boxes", [False, True])
def test_the_games_colon_is_never_kept_and_the_first_letter_is_whole(by, all_boxes):
    picture, found = drawn(SUCKS, by if all_boxes else 0)
    out = sucks(picture, found if all_boxes else moved(found, by))
    assert out is not None
    assert hot(out) == 0
    plain, exact = drawn(SUCKS)
    first = next(region for ch, region in exact[0].chars if ch == "S")
    top = 6 - (ROW - 8) // 8  # the band starts a little above the boxes
    letter = plain[top : top + out.height, first.x : first.x + first.width - 2, ::-1]
    shown = np.asarray(out)
    at = [
        x
        for x in range(shown.shape[1] - letter.shape[1])
        if np.array_equal(shown[:, x : x + letter.shape[1]], letter)
    ]
    assert len(at) == 1  # the whole "S", pixel for pixel
    ink = min(white_columns(letter))
    assert min(white_columns(shown)) == at[0] + ink  # nothing of the game's colon before it


@pytest.mark.parametrize("by", [-60, -40, 40, 80])
def test_a_colon_box_far_from_the_colon_gives_no_picture(by):
    picture, found = drawn(SUCKS)
    assert sucks(picture, moved(found, by)) is None


def test_no_clear_space_after_the_colon_gives_no_picture():
    picture, found = drawn(SUCKS)
    colon = next(region for ch, region in found[0].chars if ch == ":")
    picture[20:22, colon.x + 4 : colon.x + 24] = WHITE  # something bright across the space
    assert sucks(picture, found) is None


@pytest.mark.parametrize("still", [": Sucks to suck", " ] Sucks to suck", "]:Sucks to suck"])
def test_a_colon_read_again_in_the_covered_picture_drops_it(still):
    picture, found = drawn(SUCKS)
    assert sucks(picture, found, after=still) is None


def test_a_text_that_starts_with_a_colon_may_read_so():
    picture, found = drawn([[("[", False), ("gremlin.exe", True), ("]: :) nice one", False)]])
    assert sucks(picture, found, ":) nice one", ":) nice one") is not None


def test_no_cut_into_the_colon_of_a_smiley():
    picture, found = drawn([[("[", False), ("gremlin.exe", True), ("]: :) nice one", False)]])
    plain = sucks(picture, found, ":) nice one", ":) nice one")
    assert plain is not None
    shifted = sucks(picture, moved(found, 14), ":) nice one", ":) nice one")
    assert shifted is not None and np.array_equal(np.asarray(plain), np.asarray(shifted))


def test_a_text_that_is_nothing_but_an_icon_keeps_it():
    picture, found = drawn([[("[", False), ("gremlin.exe", True), ("]: ", False)]])
    colon = next(region for ch, region in found[0].chars if ch == ":")
    heart = colon.x + 18
    picture[10:30, heart : heart + 20] = (60, 220, 60)
    out = sucks(picture, found, "\u25c7", "")
    assert out is not None
    pixels = np.asarray(out).astype(int)
    assert ((pixels[:, :, 1] - pixels[:, :, 0] > 100) & (pixels[:, :, 1] > 200)).sum() >= 300


def under(x: int, size: int = 32, ground: tuple = GROUND, ink: tuple = WHITE, badge=None):
    """SUCKS with a "2" read as a row of its own under it. `badge`: a round game badge of
    that colour behind it, reaching up to the right end of the line."""
    picture, found = drawn(SUCKS)
    picture = np.vstack([picture, np.full((60, picture.shape[1], 3), GROUND[::-1], np.uint8)])
    image = Image.fromarray(picture[:, :, ::-1])
    draw = ImageDraw.Draw(image)
    if badge is not None:
        end = found[0].chars[-1][1]
        draw.ellipse((end.x + end.width + 1, 22, end.x + end.width + 71, 108), fill=badge)
    draw.text((x, 48), "2", font=_font("bold", size - 6), fill=ink)
    two = CharLine("2", (("2", Region(x, 44, 15, size)),))
    return np.ascontiguousarray(np.asarray(image)[:, :, ::-1]), [*found, two]


def line_end() -> int:
    last = drawn(SUCKS)[1][0].chars[-1][1]
    return last.x + last.width


@pytest.mark.parametrize(
    "x,size,ground,ink,fine",
    [
        (40, 32, GROUND, WHITE, True),  # a wrapped row as it should be
        (90, 32, GROUND, WHITE, True),  # ... or indented
        (12, 32, GROUND, WHITE, False),  # left of where the line starts
        (None, 32, GROUND, WHITE, False),  # past the end of the row above
        (60, 46, GROUND, WHITE, False),  # bigger letters
        (60, 32, TEAL, WHITE, False),  # not on the chat's ground
        (60, 32, GROUND, (0, 0, 0), False),  # dark letters where the line's are light
    ],
)
def test_a_row_that_doesnt_look_wrapped_gives_no_picture(x, size, ground, ink, fine):
    x = line_end() + 30 if x is None else x
    picture, found = under(x, size)
    if ground != GROUND:
        picture[44:100, x - 9 : x + 24] = ground[::-1]
    if ground != GROUND or ink != WHITE:
        image = Image.fromarray(picture[:, :, ::-1])
        ImageDraw.Draw(image).text((x, 48), "2", font=_font("bold", size - 6), fill=ink)
        picture = np.ascontiguousarray(np.asarray(image)[:, :, ::-1])
    out = sucks(picture, found, "Sucks to suck 2", "Sucks to suck 2")
    assert (out is not None) == fine


def test_a_picture_with_the_shifted_colon_and_a_game_badge_is_not_used():
    picture, found = under(line_end() + 25, ink=(10, 40, 40), badge=TEAL)
    text = "Sucks to suck \u25c7 2"
    assert teal(Image.fromarray(picture[:, :, ::-1])) > 500
    assert sucks(picture, moved(found, -14), text, "Sucks to suck 2") is None
    assert sucks(picture, found, text, "Sucks to suck 2") is None


@pytest.mark.parametrize("shift", [-6, 0, 6, 10])
def test_a_tiles_corner_behind_the_last_letter_is_cut_off(shift):
    picture, found = drawn(SUCKS, shift)
    end = drawn(SUCKS)[1][0].chars[-1][1]  # where the last letter really is
    clean = sucks(picture, found)
    picture[26:36, end.x + end.width + 5 : end.x + end.width + 23] = TEAL[::-1]
    out = sucks(picture, found)
    assert clean is not None and out is not None
    assert teal(Image.fromarray(picture[:, :, ::-1])) > 50
    assert teal(out) == 0
    # only margin went: the last letter is still whole
    assert max(white_columns(np.asarray(out))) == max(white_columns(np.asarray(clean)))


OUTLINE = (255, 150, 210)


def outlined(rows: list[list[tuple[str, bool]]]):
    """`drawn` with a coloured outline round the letters, as the game draws them."""
    picture, found = drawn(rows)
    image = Image.fromarray(picture[:, :, ::-1])
    draw, font = ImageDraw.Draw(image), _font("bold", 26)
    for ch, box in found[0].chars:
        if ch != " ":
            draw.text((box.x, box.y), ch, font=font, fill=WHITE, stroke_width=1,
                      stroke_fill=OUTLINE)  # fmt: skip
    return np.ascontiguousarray(np.asarray(image)[:, :, ::-1]), found


@pytest.mark.parametrize("by", [-17, -10, 0, 8])
def test_a_last_box_beside_its_letter_never_halves_it(by):
    picture, found = outlined([[("[gremlin.exe]: funnnn", False)]])
    *head, (ch, box) = found[0].chars
    moved_last = (ch, Region(box.x + by, box.y, box.width, box.height))
    shifted = [CharLine(found[0].text, (*head, moved_last))]
    out = sucks(picture, shifted, "funnnn", "funnnn")
    assert out is not None
    white = lambda a: (a.astype(int).min(axis=2) > 200).sum(axis=0)  # noqa: E731
    letter = white(picture[:, box.x : box.x + box.width])
    letter = letter[letter > 0]
    shown = white(np.asarray(out))
    shown = shown[shown > 0]
    assert np.array_equal(shown[-len(letter) :], letter)  # the whole last "n"


def test_something_of_the_letters_colour_running_on_from_the_last_letter_drops_it():
    picture, found = outlined([[("[gremlin.exe]: funnnn", False)]])
    end = found[0].chars[-1][1]
    picture[20:26, end.x + end.width - 6 : end.x + end.width + 60] = WHITE
    assert sucks(picture, found, "funnnn", "funnnn") is None


@pytest.mark.parametrize("speaker_kept", [False, True])
def test_nothing_left_but_covered_names_is_no_picture(speaker_kept):
    picture, found = drawn([[("[", False), ("NoodleBonk", True), ("]: ", False),
                             ("pixelgoat", True)]])  # fmt: skip
    label, names = (None, {"pixelgoat"}) if speaker_kept else ("Player 1", NAMES)
    again = "[NoodleBonk]:" if speaker_kept else ""
    out = line_cover.cover(picture, "NoodleBonk", "pixelgoat", names, label, reader(found, again))
    assert out is None


def test_on_a_light_ground_the_dark_outline_is_not_taken_for_the_letters():
    picture, found = drawn(SUCKS)
    image = Image.new("RGB", (picture.shape[1], picture.shape[0]), (150, 180, 255))
    draw, font = ImageDraw.Draw(image), _font("bold", 26)
    for ch, box in found[0].chars:
        if ch != " ":
            draw.text((box.x, box.y), ch, font=font, fill=(255, 255, 255), stroke_width=1,
                      stroke_fill=(60, 50, 90))  # fmt: skip
    light = np.ascontiguousarray(np.asarray(image)[:, :, ::-1])
    out = sucks(light, found)
    assert out is not None
    first = next(box for ch, box in found[0].chars if ch == "S")
    colon = next(box for ch, box in found[0].chars if ch == ":")
    cut = line_cover._text_start(
        line_cover._letters(light, (2, 42, 33, 900), [b for _, b in found[0].chars[12:]]),
        colon, 15, False, False,
    )  # fmt: skip
    assert cut is not None and colon.x + 5 <= cut <= first.x + 1


@pytest.mark.parametrize("before,after", [("wmwm", "mwmw"), ("illi", "lili"), ("ww", "ww")])
def test_no_letter_beside_a_covered_name_shows_in_part(before, after, monkeypatch):
    monkeypatch.setattr(line_cover, "SAME", 0)  # the second reading is made up
    rows = [[(f"[Marv]: {before} ", False), ("pixelgoat", True), (f" {after} ok", False)]]
    picture, found = drawn(rows)
    out = line_cover.cover(picture, "Marv", f"{before} pixelgoat {after} ok", {"pixelgoat"},
                           None, reader(found, "[Marv]: ok"))  # fmt: skip
    assert out is not None
    assert hot(out) == 0
    widths = sorted(box.width for ch, box in found[0].chars if ch != " ")
    left = found[0].chars[0][1].x - widths[len(widths) // 2] // 2  # where the picture starts
    light = picture.astype(int).min(axis=2) > 150
    kept = np.asarray(out).astype(int).min(axis=2) > 150
    top = 6 - (ROW - 8) // 8
    for ch, box in found[0].chars:
        source = light[top : top + out.height, box.x : box.x + box.width].sum()
        there = kept[:, box.x - left : box.x - left + box.width].sum()
        if ch != " " and source and box.x - left + box.width <= out.width:
            assert there in (0, source), ch


def test_a_covered_box_with_no_gap_to_stop_at_gives_no_picture():
    ink = np.ones(400, bool)
    assert line_cover._to_gap(ink, 200, -1, 100) is None
    ink[150] = False
    assert line_cover._to_gap(ink, 200, -1, 100) == 150
    assert line_cover._to_gap(ink, 200, 1, 100) is None


def in_text_colour(words: list[str], name: str, shift: int, kept: bool):
    """A line whose name in the text has the text's colour, with every box `shift` beside
    its letter; and the same picture with the name not drawn, to count its pixels by."""
    head = "[Marv]: " if kept else "[NoodleBonk]: "
    rows = [[(head + " ".join(words), False)]]
    picture, found = drawn(rows, shift)
    bare = picture.copy()
    at = drawn(rows)[1][0].chars  # where the letters really are
    start = (head + " ".join(words)).index(name, len(head))
    own = [box for _, box in at[start : start + len(name)]]
    bare[6 : 6 + ROW, own[0].x : own[-1].x + own[-1].width] = GROUND[::-1]
    return picture, bare, found


def shown_of_the_name(words, name, shift, kept) -> int | None:
    """How many pixels of the name the covered picture shows, or None without a picture."""
    speaker, label = ("Marv", None) if kept else ("NoodleBonk", "Player 1")
    text = " ".join(words)
    rest = " ".join(w for w in words if w != name)
    again = f"[Marv]: {rest}" if kept else rest
    picture, bare, found = in_text_colour(words, name, shift, kept)
    made = [line_cover.cover(picture, speaker, text, {name}, label, reader(found, again))]
    if made[0] is None:
        return None
    real = line_cover._letters
    with pytest.MonkeyPatch.context() as patch:  # where the letters are: as with the name
        patch.setattr(line_cover, "_letters", lambda _, *rest: real(picture, *rest))
        made.append(line_cover.cover(bare, speaker, text, {name}, label, reader(found, again)))
    assert made[1] is not None and made[0].size == made[1].size
    return int((np.asarray(made[0]) != np.asarray(made[1])).any(axis=2).sum())


DRIFTING = [
    (["ilexi", "you", "carried"], "ilexi"),  # the text's first word
    (["gg", "lili", "you", "carried"], "lili"),
    (["gg", "kiril"], "kiril"),  # the row's end
]


@pytest.fixture
def any_second_reading(monkeypatch):
    monkeypatch.setattr(line_cover, "SAME", 0)  # it can't catch one letter anyway


@pytest.mark.parametrize("kept", [False, True])
@pytest.mark.parametrize("words,name", DRIFTING)
def test_a_name_in_the_texts_colour_is_covered_with_good_boxes(
    words, name, kept, any_second_reading
):
    assert shown_of_the_name(words, name, 0, kept) == 0


@pytest.mark.parametrize(
    "shift", [-30, -25, -23, -21, -20, -15, -10, -5, 5, 10, 15, 20, 21, 25, 29, 30]
)
@pytest.mark.parametrize("kept", [False, True])
@pytest.mark.parametrize("words,name", DRIFTING)
def test_drifting_boxes_never_show_a_pixel_of_a_name(words, name, kept, shift, any_second_reading):
    assert shown_of_the_name(words, name, shift, kept) in (0, None)


@pytest.mark.parametrize("apart", [ROW - 8, ROW - 10, ROW - 12, ROW])
def test_a_wrapped_row_never_brings_the_speakers_pixels_along(apart):
    font = _font("bold", 26)
    image = Image.new("RGB", (900, 120), GROUND)
    draw = ImageDraw.Draw(image)
    found = []
    for number, row in enumerate([[("[", False), ("gypsyjoe", True), ("]: who even is", False)],
                                  [("this guy lol", False)]]):  # fmt: skip
        x, top, chars = 40, 6 + apart * number, []
        for piece, is_name in row:
            for ch in piece:
                wide = 8 if ch == " " else round(font.getlength(ch)) + 1
                if ch != " ":
                    draw.text((x, top), ch, font=font, fill=NAME if is_name else WHITE)
                chars.append((ch, Region(x, top, wide, ROW - 8)))
                x += wide
        found.append(CharLine("".join(piece for piece, _ in row), tuple(chars)))
    picture = np.ascontiguousarray(np.asarray(image)[:, :, ::-1])
    out = line_cover.cover(picture, "gypsyjoe", "who even is this guy lol", {"gypsyjoe"},
                           "Player 1", reader(found, "who even is this guy lol"))  # fmt: skip
    if apart >= ROW - 8:
        assert out is not None
    assert out is None or hot(out) == 0


@pytest.mark.parametrize(
    "again,shown",
    [
        ("[Marvin_the_Second]: gg all", True),  # "marvin" is only a piece of my own name
        ("[Marvin_the_Second]:gg all", True),
        ("[Marvin_the_Second]: gg marvin", False),  # ... but behind it, it is a name
        ("marvin: gg all", False),  # not my name in its brackets
    ],
)
def test_a_known_name_inside_the_kept_speakers_own_is_no_hidden_name(again, shown):
    picture, found = drawn([[("[Marvin_the_Second]: gg all", False)]])
    out = line_cover.cover(picture, "Marvin_the_Second", "gg all", {"marvin", "second"}, None,
                           reader(found, again))  # fmt: skip
    assert (out is not None) == shown


def test_a_white_stroke_is_not_cut_where_the_letters_edges_are_tinted():
    picture = np.full((40, 200, 3), (120, 165, 220), np.uint8)  # a light orange ground (BGR)
    own = []
    for x in (40, 60, 80, 100):  # mostly tinted edge, little white fill
        picture[8:32, x : x + 7] = (255, 170, 255)
        picture[8:32, x + 3] = (255, 255, 255)
        own.append(Region(x, 6, 12, 28))
    picture[8:32, 112:115] = (255, 255, 255)  # the last letter's right leg: white only
    end = line_cover._row_end(picture, (0, 40, 30, 130), own, 15)
    assert end is not None and end >= 115
