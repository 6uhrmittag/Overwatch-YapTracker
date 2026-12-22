"""The chat's input line is never stored (#254): told by its text, never by where it stands or
what is drawn around it (#759)."""

import numpy as np
import pytest

from yaptracker.capture.source import Region
from yaptracker.matches import MatchTracker
from yaptracker.ocr.engine import OcrLine, _Word, group_lines
from yaptracker.parser import parse
from yaptracker.pause import Pause
from yaptracker.reader import ChatReader
from yaptracker.store.repo import Store

FRAME = (230, 230, 230)
# (picture height, width, text x, row height, the field's top, its height): the 1440p chat box,
# and a tall one at 4K, where the field stands at 37 % in a match and at 83 % on other screens
BOXES = [
    (395, 615, 64, 24, 338, 48),
    (1375, 1180, 163, 42, 492, 72),
    (1375, 1180, 163, 42, 1132, 72),
]


def line(text, y, x=64, height=24):
    return OcrLine(text, 0.99, Region(x, y, 400, height))


def framed(image, top, tall, left, right):
    """A light frame, as the field has it and a chat line under the mouse."""
    image[top : top + 3, left:right] = image[top + tall - 3 : top + tall, left:right] = FRAME
    image[top : top + tall, left : left + 3] = image[top : top + tall, right - 3 : right] = FRAME


def stored(tmp_path, *reads):
    """Who said what after these (picture, OCR lines), read 5 s apart by the real reader."""
    store = Store.open(tmp_path / "yaptracker.db", tmp_path / "backups")
    try:
        tracker = MatchTracker(store, Pause())
        tracker.capture_alive(1000.0)
        rows: list[OcrLine] = []
        reader = ChatReader(lambda _: rows, store, tracker)
        for n, (image, lines) in enumerate(reads):
            rows[:] = lines
            reader.read_frame(1000.0 + 5 * n, image)
        return [(m.speaker_raw, m.text) for m in store.messages(tracker.match_id)]
    finally:
        store.close()


@pytest.mark.parametrize("text", ["[Mateh] hi there", "Match] hi: there", "[Gruop] ok"])
def test_a_misread_prompt_is_the_input_line_too(text):
    (parsed,) = parse([line(text, 350)])
    assert parsed.kind == "input"


@pytest.mark.parametrize("text", ["[Teams] started playing Overwatch.", "[Mateo]: hi"])
def test_names_close_to_a_prompt_still_count(text):
    (parsed,) = parse([line(text, 100)])
    assert parsed.kind != "input"


@pytest.mark.parametrize("box", BOXES)
@pytest.mark.parametrize("typed", ["[Match] hi there", "[Mateh] hi: there",
                                   "[Team] PRESS TAB TO CYCLE CHANNELS"])  # fmt: skip
def test_what_you_type_is_not_stored_wherever_the_field_stands(tmp_path, box, typed):
    height, width, x, row, top, tall = box
    image = np.full((height, width, 3), 20, np.uint8)
    framed(image, top, tall, x + 125, width - 15)
    said = line("[Pickle]: hi", top - 2 * row, x, row)
    prompt = line(typed, top + (tall - row) // 2, x, row)
    assert stored(tmp_path, (image, [said, prompt])) == [("Pickle", "hi")]


@pytest.mark.parametrize("box", BOXES)
@pytest.mark.parametrize("prompt", ["[Match]", "[Mateh]", "Match]"])
@pytest.mark.parametrize("typed", ["hi: there", "[hi]: there", "[hi: there"])
@pytest.mark.parametrize("off", [-0.7, -0.4, -0.1, 0, 0.1, 0.4, 0.55, 0.7])
def test_typed_text_read_as_a_box_beside_its_prompt_is_no_message(box, prompt, typed, off):
    """OCR's boxes of one row: joined when they stand level (0.12 rows apart at most in real
    frames), and told by the prompt beside it when they don't."""
    _, _, x, row, top, _ = box
    words = [_Word("[Pickle]: hi", 0.99, x, top - 2 * row, 200, row),
             _Word(prompt, 0.99, x, top + 10, 80, row),
             _Word(typed, 0.99, x + 125, top + 10 + off * row, 150, row)]  # fmt: skip
    first, *field = parse(group_lines(words))
    assert (first.kind, first.speaker) == ("message", "Pickle")
    assert field and all(line.kind == "input" and line.speaker is None for line in field)


def test_a_chat_row_right_above_the_prompt_is_still_said():
    """One row up is another line, also when it starts further right than the prompt."""
    said, prompt = parse([line("[Pickle]: hi", 326, x=70), line("[Match]", 350)])
    assert (said.kind, said.speaker, prompt.kind) == ("message", "Pickle", "input")


@pytest.mark.parametrize("box", BOXES)
def test_a_sent_line_is_stored_where_the_field_was_also_in_a_light_frame(tmp_path, box):
    """A chat line high or low in the box is never dropped by its place, nor by a frame around
    it: the game draws one around the line under the mouse."""
    height, width, x, row, top, tall = box
    image = np.full((height, width, 3), 20, np.uint8)
    framed(image, top, tall, x - 5, width - 15)
    lines = [line("[Dill]: up here", 5, x, row), line("[Pickle]: hi: there", top + 10, x, row)]
    assert stored(tmp_path, (image, lines)) == [("Dill", "up here"), ("Pickle", "hi: there")]


def test_the_history_fading_after_the_chat_closed_is_not_stored_again(tmp_path):
    """The input row tells Dedup the chat was open. While the field's frame got it dropped, Dedup
    never knew, and an old line still fading was stored a second time (#759)."""
    dark = np.full((395, 615, 3), 20, np.uint8)
    opened = dark.copy()
    framed(opened, 338, 48, 140, 600)
    said = [line("[Pickle]: see you at the bridge", 250), line("[Dill]: on my way", 290)]
    fading = [line("[Pickle]: see you at the bridge", 250)]
    reads = [(dark, said)] + [(dark, [])] * 5
    reads += [(opened, [*said, line("[Match] ok", 350)]), (dark, fading)]
    assert stored(tmp_path, *reads) == [
        ("Pickle", "see you at the bridge"), ("Dill", "on my way")]  # fmt: skip
