"""Theories (#751): two yappers who answered each other often in a match get one quiet "Theory"
line in its transcript. Answered: a typed line right after the other's, within ANSWER_S. Not
you, crew, system lines, comms wheel lines or unmatched names; nothing below MIN_ANSWERS."""

import asyncio
import time
from types import SimpleNamespace

import pytest
from nicegui.testing import User, user_simulation

from yaptracker import config, runtime
from yaptracker.store.repo import Store
from yaptracker.theories import ANSWER_S, MIN_ANSWERS, Theory, find, pieces
from yaptracker.ui import shell

EVENING = time.mktime((2026, 10, 1, 20, 5, 0, 0, 0, -1))  # Thursday, 20:05 local time
TOFU, SALT, PANDA, BOB, RON = 1, 2, 3, 4, 5
NAMES = {TOFU: "TofuTank", SALT: "SaltShaker", PANDA: "PixelPanda", BOB: "BackseatBob",
         RON: "RageQuitRon"}  # fmt: skip


def said(*lines) -> list:
    """(player id, seconds) or (player id, seconds, role/channel/hero overrides) -> lines."""
    out = []
    for pid, ts, *more in lines:
        extra = more[0] if more else {}
        out.append(SimpleNamespace(player_id=pid, ts=ts, role=extra.get("role"),
                                   channel=extra.get("channel", "match"),
                                   hero=extra.get("hero")))  # fmt: skip
    return out


def chat(a: int, b: int, answers: int, start: float = 0, gap: float = 5) -> list:
    """a, then b, a, b ...: `answers` answers, `gap` seconds apart."""
    return said(*((a if n % 2 == 0 else b, start + n * gap) for n in range(answers + 1)))


def text(found: Theory) -> str:
    return "".join(t for t, _ in pieces(found, NAMES))


def test_a_pair_that_answered_each_other_often():
    found = find(chat(SALT, TOFU, MIN_ANSWERS))
    assert found == Theory((SALT, TOFU), MIN_ANSWERS)  # who wrote first in the match first
    assert text(found) == (
        f"SaltShaker and TofuTank answered each other {MIN_ANSWERS} times. A duo? Or fate."
    )


def test_below_the_threshold_or_too_slow_nothing():
    assert find(chat(TOFU, SALT, MIN_ANSWERS - 1)) is None
    assert find(chat(TOFU, SALT, MIN_ANSWERS, gap=ANSWER_S + 1)) is None
    assert find(chat(TOFU, SALT, MIN_ANSWERS, gap=ANSWER_S)) is not None  # just in time
    assert find([]) is None


def test_the_same_yapper_twice_is_no_answer():
    lines = said((TOFU, 0), *((SALT, n) for n in range(1, MIN_ANSWERS + 3)))
    assert find(lines) is None  # one answer, then SaltShaker kept writing


def test_you_crew_system_and_unmatched_lines_never_count():
    me, crew = {"role": "me"}, {"role": "crew"}
    for other in (me, crew):  # you or your crew talking with somebody, all evening
        lines = said(*((TOFU, n * 5) if n % 2 else (9, n * 5, other) for n in range(12)))
        assert find(lines) is None
    assert find(chat(None, TOFU, 12)) is None  # a name that matched no player
    system = said(*((TOFU if n % 2 else 12, n * 5, {} if n % 2 else {"channel": "system"})
                    for n in range(12)))  # fmt: skip
    assert find(system) is None


def test_wheel_and_system_lines_in_between_are_skipped_your_lines_are_not():
    wheel = {"hero": "Mercy"}
    lines = []
    for n in range(MIN_ANSWERS + 1):
        lines += said((TOFU if n % 2 == 0 else SALT, n * 6), (PANDA, n * 6 + 1, wheel),
                      (None, n * 6 + 2, {"channel": "system"}))  # fmt: skip
    assert find(lines) == Theory((TOFU, SALT), MIN_ANSWERS)
    lines = []
    for n in range(MIN_ANSWERS + 1):
        lines += said((TOFU if n % 2 == 0 else SALT, n * 6), (9, n * 6 + 1, {"role": "me"}))
    assert find(lines) is None  # each answered me, not each other


def test_most_answers_win_then_who_wrote_first():
    lines = chat(PANDA, BOB, MIN_ANSWERS) + chat(TOFU, SALT, MIN_ANSWERS + 2, start=100)
    assert find(lines) == Theory((TOFU, SALT), MIN_ANSWERS + 2)
    lines = chat(PANDA, BOB, MIN_ANSWERS) + chat(TOFU, SALT, MIN_ANSWERS, start=100)
    assert find(lines) == Theory((PANDA, BOB), MIN_ANSWERS)  # a tie: PixelPanda wrote first
    lines = said((TOFU, 0)) + chat(PANDA, BOB, MIN_ANSWERS, 100)
    lines += chat(SALT, TOFU, MIN_ANSWERS, 200)
    assert find(lines) == Theory((TOFU, SALT), MIN_ANSWERS)  # TofuTank wrote first of all


# --- In Sessions ------------------------------------------------------------------------------


@pytest.fixture
def store(tmp_path, monkeypatch):
    config.save_setup_state("done")
    s = Store.open(tmp_path / "yaptracker.db", tmp_path / "backups")
    s.ids = {name: s.add_player(name, EVENING) for name in
             ("TofuTank", "SaltShaker", "PixelPanda", "MoiraLisa", "BackseatBob")}  # fmt: skip
    monkeypatch.setattr(runtime, "store", s)
    yield s
    s.close()


def play(store, *lines: str) -> int:
    """A match where each name writes one line, 5 s apart. MoiraLisa is me, BackseatBob crew."""
    roles = {"MoiraLisa": "me", "BackseatBob": "crew"}
    match = store.start_match(store.start_session(EVENING), EVENING, "heroselect")
    for n, name in enumerate(lines, start=1):
        store.add_message(ts=EVENING + 5 * n, channel="match", text=f"line {n} from {name}",
                          speaker_raw=name, match_id=match, player_id=store.ids.get(name),
                          role=roles.get(name))  # fmt: skip
    store.end_match(match, EVENING + 600, "victory")
    return match


@pytest.fixture
async def user():
    async with user_simulation(root=shell.root) as user:
        yield user


async def until(check, seconds: float = 10.0) -> None:
    deadline = time.monotonic() + seconds
    while not check():
        assert time.monotonic() < deadline, "timed out"
        await asyncio.sleep(0.05)


async def open_match(user: User, match: int) -> None:
    await user.open("/")
    user.find(marker="nav-sessions").click()
    user.find(marker="day").click()
    user.find(marker=f"match-{match}").click()
    await user.should_see("line 1 from")


def theory(user: User) -> str:
    """The theory line's words after its kicker, '' while it's hidden."""
    el = user.find(marker="theory").elements.pop()
    if "yt-hidden" in el.classes:
        return ""
    return "".join(c.text for c in el.default_slot.children[1:])


async def test_a_transcript_shows_the_theory_and_its_names_open_the_menu(user: User, store):
    tofu = store.ids["TofuTank"]
    store.set_verdict(tofu, "avoid")  # a sticker changes nothing on the line
    match = play(store, "PixelPanda", "SaltShaker", "TofuTank", "SaltShaker", "MoiraLisa",
                 "TofuTank", "SaltShaker", "TofuTank", "Biscuit", "SaltShaker", "TofuTank",
                 "BackseatBob")  # fmt: skip
    await open_match(user, match)
    await until(lambda: theory(user) != "")
    assert theory(user) == "SaltShaker and TofuTank answered each other 5 times. A duo? Or fate."
    el = user.find(marker="theory").elements.pop()
    assert not any(c.startswith("yt-mark") for e in el.descendants() for c in e.classes)
    user.find(marker=f"theory-{tofu}").click()
    await user.should_see("Quick note, Enter saves")  # the same menu as a name in the chat


async def test_no_theory_no_line(user: User, store):
    """Me and my crew answered each other all match, TofuTank and SaltShaker only 4 times."""
    match = play(store, *["MoiraLisa", "BackseatBob"] * 6,
                 *["TofuTank", "SaltShaker"] * 2, "TofuTank")  # fmt: skip
    await open_match(user, match)
    await user.should_see("line 17 from TofuTank")
    assert theory(user) == ""
