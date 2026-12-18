"""Reporting a player (#755): the game answers "Your report was successfully received." in the
chat box, and a player card opened over the chat box covers its input field. The answer was
glued onto the line above as its wrap and stored again as a new line, and the prompt read with
a colon ("[Match]: NAME") became a line from a player "Match". Geometry from real frames of
that match; names and text are made up (the repo is public)."""

import pytest

from yaptracker.capture.source import Region
from yaptracker.dedup import Dedup
from yaptracker.ocr.engine import OcrLine
from yaptracker.parser import REPORT_ANSWER, parse

ANSWER = "Your report was successfully received."
MISREAD = "Vour renort was successfully received"  # read so in a real frame


def row(text, y, h=44, x=172):
    return OcrLine(text, 0.99, Region(x, y, 12 * len(text), h))


def said(lines):
    return [(line.kind, line.channel, line.speaker, line.text) for line in lines]


@pytest.mark.parametrize("answer", [ANSWER, MISREAD])
@pytest.mark.parametrize("icon", [False, True])
def test_the_answer_is_a_system_line_of_its_own_never_the_wrap_of_the_line_above(answer, icon):
    one_row = [
        row("[TofuTank]: gg", 384, 46, 113),
        row("[PixelPanda]: nice shot everyone", 444, 46, 113),
        row(answer, 507, 41, 122),  # 1.3 rows under it
    ]
    wrapped = [
        row("[TofuTank]: who wants to grab the big", 148, 40, 176),
        row("health pack", 189, 42, 171),
        row(answer, 236, 42, 175),  # 1.1 rows under the wrap: as close as a wrap row
    ]
    has_icon = lambda box: icon  # noqa: E731
    assert said(parse(one_row, has_icon=has_icon))[1:] == [
        ("message", "unknown", "PixelPanda", "nice shot everyone"),
        ("system", "system", None, REPORT_ANSWER),
    ]
    assert said(parse(wrapped, has_icon=has_icon)) == [
        ("message", "unknown", "TofuTank", "who wants to grab the big health pack"),
        ("system", "system", None, REPORT_ANSWER),
    ]


def test_the_answer_read_onto_a_line_by_ocr_is_cut_off():
    lines = parse([
        row(f"[PixelPanda]: nice shot everyone {ANSWER}", 10),
        row(f"[TofuTank]: rude [Report] {MISREAD}", 70),
        row(f"PixelPanda (Lucio): Hello! {ANSWER}", 130),
        row(f"[TofuTank]: {ANSWER}", 190),
    ])  # fmt: skip
    assert [(ln.kind, ln.speaker, ln.text, ln.flagged) for ln in lines] == [
        ("message", "PixelPanda", "nice shot everyone", False),
        ("message", "TofuTank", "rude", True),  # the [Report] link still counts
        ("comms", "PixelPanda", "Hello!", False),
        ("message", "TofuTank", ANSWER, False),  # typed by a player: their line
    ]


def test_a_reported_line_is_stored_once_and_the_answer_once():
    """The line was stored, then the answer showed up under it and the line was stored again
    with the answer on its end. Reopening the chat shows both again: nothing new."""
    prompt = row("[Match]  PRESS TAB TO CYCLE CHANNELS", 510, x=163)
    chat = [
        row("[PixelPanda]: nice shot everyone", 148),
        row("[TofuTank]: who wants to grab the big", 208),
        row("health pack", 249),
    ]
    opened = [*chat, row(ANSWER, 296), prompt]  # the answer as close as a wrap row
    dedup, stored = Dedup(), []
    for ts, rows in ((100.0, chat), (101.5, chat), (126.0, opened), (128.0, opened),
                     (160.0, opened)):  # fmt: skip
        new, _ = dedup.update(ts, parse(rows))
        stored += new
    assert [(y.best.kind, y.best.speaker, y.best.text) for y in stored] == [
        ("message", "PixelPanda", "nice shot everyone"),
        ("message", "TofuTank", "who wants to grab the big health pack"),
        ("system", None, REPORT_ANSWER),
    ]


HISTORY = [row("[PixelPanda]: nice shot everyone", 352), row("PixelPanda (Lucio): Hello!", 414)]


@pytest.mark.parametrize(
    "prompt", ["[Match]  :3", "[Match]: TOFUTANK", "[Team]: TOFUTANK", "[Group]; hi there"]
)
def test_the_prompt_read_with_a_colon_under_the_chat_is_the_input_row(prompt):
    """The chat box's input field stands apart: 1.9-2.9 rows under the last line in 255 real
    frames, where lines are 1.2-1.7 apart. A colon after its prompt is a typed ":3" or a player
    card's border; the card's name in capitals can be read as the prompt's wrap."""
    lines = parse([*HISTORY, row(prompt, 508)])  # 2.2 rows under the last line
    assert lines[-1].kind == "input"
    card = parse([*HISTORY, row("[Match]:", 508), row("TOFUTANK", 562, 45, 308)])
    assert [ln.kind for ln in card][2:] == ["input"]


def test_a_player_called_like_the_prompt_still_speaks():
    at_chat_distance = parse([*HISTORY, row("[Match]: hi", 476)])  # 1.4 rows under the last
    assert said(at_chat_distance)[-1] == ("message", "unknown", "Match", "hi")
    alone = parse([row("[Team]: hi", 500)])  # nothing above to measure against
    assert said(alone) == [("message", "unknown", "Team", "hi")]
    under_scenery = parse([row("^*", 189, 89, 177), row("[Group]: hi", 500)])  # no chat above
    assert said(under_scenery)[-1] == ("message", "unknown", "Group", "hi")
    for name in ("Patch", "Teams", "Matchy"):  # only the prompt's very words
        *_, line = parse([*HISTORY, row(f"[{name}]: hi", 508)])
        assert (line.kind, line.speaker) == ("message", name)
