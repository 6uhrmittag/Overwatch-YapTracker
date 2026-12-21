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
        picture, "Marv", "gg pixelgoat", {"pixelgoat"}, None, reader(found, "[Marv]: gg")
    )
    assert out is not None
    assert hot(out) == 0
    labelled = line_cover.cover(picture, "Marv", "gg pixelgoat", {"pixelgoat"}, "Me",
                                reader(found, "gg"))  # fmt: skip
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
                           reader(glued, "gglol"))  # fmt: skip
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
