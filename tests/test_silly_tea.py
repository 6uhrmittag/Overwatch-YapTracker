"""Tea timer (#931)."""

import time

import pytest

from yaptracker.silly import tea

QP = "QUICK PLAY"


def rows(*waits, mode=QP, source="heroselect"):
    """Matches of 10 minutes with these waits before each but the first, the newest first."""
    out, at = [(0.0, 600.0, mode, source, 1)], 600.0
    for wait in waits:
        out.append((at + wait, at + wait + 600, mode, source, 1))
        at += wait + 600
    return out[::-1]


def test_gaps_of_the_same_queue_without_breaks():
    assert tea.gaps(rows(100, 901, 900, 5, 200), "Quick Play") == [200, 900, 100]
    mixed = [(3000, 3600, QP, "heroselect", 1), (2000, 2600, "UNRANKED", "heroselect", 1),
             (1000, 1600, QP, "heroselect", 1)]  # fmt: skip
    assert tea.gaps(mixed, QP) == []
    assert tea.gaps(rows(100, source="gap"), QP) == []
    assert tea.gaps([(900, None, QP, "heroselect", 1), (0, None, QP, "heroselect", 1)], QP) == []


def test_chat_in_the_queue_and_a_missed_end_do_not_bend_it():
    first, last = (0, 600, QP, "heroselect", 1), (960, 1500, QP, "heroselect", 1)
    chat = (720, 725, QP, "gap", 0)  # somebody wrote 2 minutes into a 6 minute queue
    assert tea.gaps([last, chat, first], QP) == [360]
    missed = (0, 300, QP, "heroselect", 0)  # its last chat line, not its end
    assert tea.gaps([last, missed], QP) == []


def test_only_the_last_twenty_count():
    assert tea.gaps(rows(*[500] * 9, *[100] * 20), QP) == [100] * 20


@pytest.mark.parametrize(
    ("number", "said", "for_tea"),
    [
        (0.5, "½ min", "enough for one sip"),
        (2.5, "2½ min", "enough for half a tea"),
        (3.0, "3 min", "enough for 1 tea"),
        (6.5, "6½ min", "enough for 2 teas"),
    ],
)
def test_the_words(number, said, for_tea):
    assert tea.minutes(number) == said and tea.teas(number) == for_tea


def test_it_is_in_half_minutes():
    assert [tea.half_minutes(s) for s in (3, 44, 45, 180, 200)] == [0.5, 0.5, 1.0, 3.0, 3.5]


def test_under_five_it_does_not_know():
    assert tea.words([100] * 4, QP) == (tea.IDK, "Quick Play: I know 4 of the 5 gaps I need.")
    assert tea.words([], None)[0] == tea.IDK
    big, small = tea.words([60, 170, 180, 190, 800], QP)
    assert big == "usually about 3 min"
    assert small == "enough for 1 tea · from your last 5 gaps in Quick Play"


def evening(rig, waits: int) -> None:
    session = rig.store.start_session(time.time() - 90000)
    for n in range(waits):
        begun = time.time() - 80000 + n * 780  # 10 minutes each, 3 in between
        match = rig.store.start_match(session, begun, "heroselect", QP, "Ilios")
        rig.store.end_match(match, begun + 600, "victory")


async def test_the_tile_says_the_same_after_a_victory_and_a_defeat(rig):
    evening(rig, 6)
    rig.start()
    async with rig.live("tea") as user:
        await user.should_see(tea.WAITING)
        for outcome in ("victory", "defeat"):
            rig.end(outcome, ago=0)
            await user.should_see("usually about 3 min", retries=40)
            await user.should_see("from your last 5 gaps in Quick Play")
            rig.start(ago=0)  # at once after the end: no gap of its own
            await user.should_see(tea.WAITING, retries=40)


async def test_the_tile_without_enough_gaps(rig):
    evening(rig, 3)
    rig.start()
    rig.end("defeat")
    async with rig.live("tea") as user:
        await user.should_see(tea.IDK, retries=40)
        await user.should_see("I know 2 of the 5 gaps I need")
