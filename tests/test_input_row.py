"""The chat's input line is never stored (#254): found by its frame, not by its text."""

import numpy as np
import pytest

from yaptracker.capture.source import Region
from yaptracker.input_row import in_field, input_band
from yaptracker.matches import MatchTracker
from yaptracker.ocr.engine import OcrLine
from yaptracker.parser import parse
from yaptracker.pause import Pause
from yaptracker.reader import ChatReader
from yaptracker.store.repo import Store

H, W = 395, 615  # the 1440p chat box
FRAME = (230, 230, 230)


def open_chat() -> np.ndarray:
    """Dark chat panel with the light-framed typing field at the bottom, as at 1440p."""
    image = np.full((H, W, 3), 20, np.uint8)
    image[338:341, 140:600] = image[383:386, 140:600] = FRAME  # top and bottom edge
    image[338:386, 140:143] = image[338:386, 597:600] = FRAME  # sides
    image[355:368, 160:200] = 255  # typed letters
    return image


def line(text, y):
    return OcrLine(text, 0.99, Region(64, y, 400, 24))


def test_the_open_field_is_found_and_closed_chat_has_none():
    assert input_band(open_chat()) == (338, 385)
    assert input_band(np.full((H, W, 3), 20, np.uint8)) is None


def test_two_edges_of_a_bright_scene_behind_closed_chat_are_not_a_field():
    scene = np.full((H, W, 3), 20, np.uint8)
    scene[338:386] = (255, 255, 180)  # a bright, coloured wall (BGR cyan): not dark inside
    scene[338:341] = scene[383:386] = FRAME
    assert input_band(scene) is None


TALL = (1375, 1180)  # a chat box calibrated generously at 4K: the field is 5 % of its height
FIELD_TOPS = [492, 1132]  # ...and stands at 37 % in a match, at 83 % on other screens (#759)


def frame(image, top, bottom, left, right):
    """A light 4 px frame, as the field has it and a chat line under the mouse."""
    image[top : top + 4, left:right] = image[bottom - 4 : bottom, left:right] = FRAME
    image[top:bottom, left : left + 4] = image[top:bottom, right - 4 : right] = FRAME


def tall_chat(top: int) -> np.ndarray:
    """The open chat over a bright scene: black panels, the framed field in the lower one."""
    image = np.full((*TALL, 3), 235, np.uint8)
    image[max(0, top - 480) : top - 20, 85:980] = 0
    image[top - 8 : top + 80, 85:980] = 0
    frame(image, top, top + 72, 290, 964)
    return image


def tall_line(text, y):
    return OcrLine(text, 0.99, Region(163, y, 500, 42))


@pytest.mark.parametrize("top", FIELD_TOPS)
def test_the_field_is_found_wherever_it_stands_in_a_tall_box(top):
    assert input_band(tall_chat(top)) == (top, top + 71)


def test_two_lines_without_sides_are_not_the_field():
    """Hero select's long thin lines, or a filled button."""
    image = np.full((*TALL, 3), 20, np.uint8)
    image[492:496, 290:964] = image[560:564, 290:964] = FRAME
    image[1274:1360, 35:705] = FRAME
    assert input_band(image) is None


@pytest.mark.parametrize("right", [610, 700, 860])
def test_the_frame_around_a_line_under_the_mouse_is_not_the_field(right):
    """The game frames a chat line the mouse is over: that line was said, it stays."""
    image = np.full((*TALL, 3), 20, np.uint8)
    frame(image, 380, 432, 172, right)
    said = [tall_line("[Pickle]: hi all of you", 385), tall_line("[Dill]: hey", 444)]
    assert not any(in_field(image, said)(line.box) for line in said)


@pytest.mark.parametrize("top", FIELD_TOPS)
@pytest.mark.parametrize("typed", ["[Match]: hi there", "Matsh: hi there", "hi: there"])
def test_what_is_typed_is_the_input_row_and_the_chat_above_stays(top, typed):
    """Kept as an input row, not dropped: Dedup knows by it that the chat is open."""
    image = tall_chat(top)
    lines = [tall_line("[Dill]: hey", top - 120), tall_line("[Pickle]: hi", top - 60),
             tall_line(typed, top + 15)]  # fmt: skip
    parsed = parse(lines, in_field=in_field(image, lines))
    assert [(line.kind, line.speaker) for line in parsed] == [
        ("message", "Dill"), ("message", "Pickle"), ("input", None)]  # fmt: skip


def test_the_typed_line_and_its_prompt_are_input_the_chat_above_is_kept():
    lines = [line("[Pickle]: hi", 290), line("[Mateh] hi: there", 350)]
    parsed = parse(lines, in_field=in_field(open_chat(), lines))
    assert [(kept.kind, kept.text) for kept in parsed] == [
        ("message", "hi"), ("input", "[Mateh] hi: there")]  # fmt: skip


@pytest.mark.parametrize("text", ["[Mateh] hi there", "Match] hi: there", "[Gruop] ok"])
def test_a_misread_prompt_is_the_input_line_too(text):
    (parsed,) = parse([line(text, 350)])
    assert parsed.kind == "input"


@pytest.mark.parametrize("text", ["[Teams] started playing Overwatch.", "[Mateo]: hi"])
def test_names_close_to_a_prompt_still_count(text):
    (parsed,) = parse([line(text, 100)])
    assert parsed.kind != "input"


def test_nothing_from_the_field_is_stored_and_no_player_is_made(tmp_path):
    store = Store.open(tmp_path / "yaptracker.db", tmp_path / "backups")
    try:
        tracker = MatchTracker(store, Pause())
        tracker.capture_alive(1000.0)
        image = open_chat()
        typed = [line("[Pickle]: hi", 290), line("[Mateh] hi: there", 350)]
        reader = ChatReader(lambda _: typed, store, tracker)
        reader.read_frame(1000.0, image)
        assert [m.speaker_raw for m in store.messages(tracker.match_id)] == ["Pickle"]
        sent = np.full((H, W, 3), 20, np.uint8)  # sent: the field closed, the line is chat now
        reader = ChatReader(lambda _: [line("[Pickle]: hi", 266), line("[Marv]: hi: there", 290)],
                            store, tracker)  # fmt: skip
        reader.read_frame(1005.0, sent)
        assert [m.text for m in store.messages(tracker.match_id)][-1] == "hi: there"
        assert not any("Mateh" in (m.speaker_raw or "") for m in store.messages(tracker.match_id))
    finally:
        store.close()
