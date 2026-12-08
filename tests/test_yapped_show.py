"""YAPPED's stage (#705): the turning rules in static/yapped.js run in node, the page in NiceGUI's
simulation. The look is checked on screenshots in the PR."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest
from nicegui import ui
from nicegui.testing import User, user_simulation

from yaptracker import config, demo
from yaptracker.ui import shell, yapped_show
from yaptracker.ui.yapped_show import Slide

SCRIPT = Path(yapped_show.__file__).parent / "static" / "yapped.js"


def node(expression: str):
    if shutil.which("node") is None:
        pytest.skip("node is not installed")
    script = (
        f"const y = require({json.dumps(str(SCRIPT))}); console.log(JSON.stringify({expression}));"
    )
    done = subprocess.run(["node", "-e", script], capture_output=True, text=True, check=True)
    return json.loads(done.stdout)


def steps(events: list[dict], count: int = 3, at: int = 0, auto: bool = False) -> list[dict]:
    return node(
        f"{json.dumps(events)}.reduce((out, e) => out.concat(y.ytYappedStep(out.length ? "
        f"out[out.length - 1] : {json.dumps({'at': at, 'count': count, 'auto': auto})}, e)), [])"
    )


def test_next_and_back_stop_at_the_ends():
    at = [s["at"] for s in steps([{"type": "prev"}] + [{"type": "next"}] * 4 + [{"type": "prev"}])]
    assert at == [0, 1, 2, 2, 2, 1]


def test_a_click_on_the_bar_jumps_there():
    at = [s["at"] for s in steps([{"type": "go", "to": 2}, {"type": "go", "to": 9},
                                  {"type": "go", "to": -1}])]  # fmt: skip
    assert at == [2, 2, 0]


def test_auto_play_turns_the_slides_and_stops_on_the_last():
    states = steps([{"type": "tick"}, {"type": "auto"}, {"type": "tick"}, {"type": "tick"},
                    {"type": "tick"}])  # fmt: skip
    assert [(s["at"], s["auto"]) for s in states] == [
        (0, False), (0, True), (1, True), (2, True), (2, False)]  # fmt: skip


def test_only_escape_closes():
    states = steps([{"type": "next"}, {"type": "close"}])
    assert [s["close"] for s in states] == [False, True]


def test_keys():
    keys = ["ArrowRight", " ", "Enter", "ArrowLeft", "Escape", "a", "x", "Tab"]
    assert node(f"{json.dumps(keys)}.map(y.ytYappedKey)") == [
        "next", "next", "next", "prev", "close", "auto", None, None]  # fmt: skip


def test_count_up_ends_exactly_on_the_number():
    ease = "[0, 1, 7, -1].map(y.ytYappedEase)"
    assert node(ease) == [0, 1, 1, 0]
    assert 0.8 < node("y.ytYappedEase(0.5)") < 1  # fast first, a gentle landing


SLIDES = [
    Slide("one", "You yapped {n} times.", "That's a lot.", count=3499, confetti=True, shake=True),
    Slide(
        "two",
        "<b>UwU</b>",
        kicker="Your word",
        small="small print",
        mood="pink",
        extra=lambda: ui.label("a picture").mark("the-extra"),
    ),  # fmt: skip
    Slide("three", "No number here {n}", mood="not a mood"),
]


@pytest.fixture
async def user():
    closed = []

    def page():
        yapped_show.show(SLIDES, "YAPPED 2026", on_close=lambda: closed.append(True))

    async with user_simulation(root=page) as user:
        user.closed = closed
        yield user


async def test_every_slide_is_on_the_page_with_its_number_as_text(user: User):
    await user.open("/")
    await user.should_see("3,499")  # there without the script: the calm version loses nothing
    await user.should_see("<b>UwU</b>")  # a name or a word is text, never markup
    await user.should_see("That's a lot.")
    await user.should_see("No number here {n}")  # no count: the headline as written
    (count,) = user.find(marker="yapped-count").elements
    assert count.props["data-to"] == "3499"
    one, two, three = (
        user.find(marker=f"yapped-{k}").elements.pop() for k in ("one", "two", "three")
    )
    assert (one.props["data-mood"], one.props["data-confetti"], one.props["data-shake"]) == (
        "orange", "1", "1")  # fmt: skip
    assert two.props["data-mood"] == "pink" and "data-confetti" not in two.props
    assert three.props["data-mood"] == "orange"  # an unknown mood is the app's orange
    assert len(user.find(marker="the-extra").elements) == 1


async def test_close_takes_the_stage_away(user: User):
    await user.open("/")
    user.find(marker="yapped-close").click()
    await user.should_not_see(marker="yapped-stage")
    assert user.closed == [True]


async def test_the_app_only_shows_it_in_dev_for_now(monkeypatch):
    config.save_setup_state("done")
    async with user_simulation(root=shell.root) as user:
        await user.open("/?yapped")
        await user.should_not_see(marker="yapped-stage")
    monkeypatch.setattr(demo, "ENABLED", True)
    async with user_simulation(root=shell.root) as user:
        await user.open("/")
        await user.should_not_see(marker="yapped-stage")
        await user.open("/?yapped")
        await user.should_see(marker="yapped-stage")
