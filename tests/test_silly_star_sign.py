"""Star sign of the night (#1065)."""

import re
import time

import pytest
from nicegui.testing import user_simulation

from silly_rig import DUO, ME
from yaptracker import config, days
from yaptracker.silly import _lab, _star_sign, stars
from yaptracker.ui import shell

DAY = days.day_of(time.time())


@pytest.mark.parametrize("start", [1, 977, 41_000])
@pytest.mark.parametrize("n", [3, 5, 12, 13, 18, 24, 25, 40, 70])
def test_no_star_and_no_words_on_another_one(n, start):
    ids = [start + i for i in range(n)]
    spots, wide, height = _star_sign.layout(ids)
    assert len(spots) == n and _star_sign.layout(ids) == (spots, wide, height)
    below = _star_sign.BELOW if n <= _star_sign.FULL else _star_sign.BELOW_FULL
    boxes = [(x - wide / 2, y - _star_sign.ABOVE, x + wide / 2, y + below) for x, y in spots]
    for i, a in enumerate(boxes):
        assert a[0] >= 0 and a[2] <= 100 and a[1] >= 0 and a[3] <= height
        for b in boxes[:i]:
            assert a[2] <= b[0] or b[2] <= a[0] or a[3] <= b[1] or b[3] <= a[1]


def test_a_night_keeps_its_name_and_nights_differ():
    names = [_star_sign.night_name(f"2026-12-{d:02d}") for d in range(1, 31)]
    assert names == [_star_sign.night_name(f"2026-12-{d:02d}") for d in range(1, 31)]
    assert len(set(names)) > 20


def test_everything_that_moves_stands_still_with_reduced_motion_and_nothing_loops():
    css = _star_sign.CSS
    assert "infinite" not in css
    assert re.search(r"reduced-motion: reduce\) \{ \.yt-silly-stars-sign \* \{ animation: none "
                     r"!important", css)  # fmt: skip


def night(rig, outcome="victory", matches=3):
    for n in range(matches):
        rig.start(("Ilios", "King's Row", None)[n % 3], ago=60.0)
        if n % 3 == 0:
            rig.say(ME, f"why is there a well {n}")
        rig.end(outcome)


def shown(user, marker):
    return next(iter(user.find(marker=marker).elements))


def words(user) -> list[str]:
    return [e.text for e in shown(user, "star-sign-stage").descendants() if hasattr(e, "text")]


async def open_day(user):
    await user.open("/")
    user.find(marker="nav-sessions").click()
    await user.should_see(marker=f"day-{DAY}")
    user.find(marker=f"day-{DAY}").click()
    await user.should_see(marker="matches-hint")


@pytest.mark.parametrize(("on", "matches", "there"), [(False, 3, False), (True, 2, False),
                                                      (True, 3, True)])  # fmt: skip
async def test_the_button_needs_the_star_map_and_three_matches(rig, on, matches, there):
    night(rig, matches=matches)
    _lab.switch("stars", on)
    async with user_simulation(root=shell.root) as user:
        await open_day(user)
        if there:
            await user.should_see(marker="star-sign")
        else:
            await user.should_not_see(marker="star-sign")


@pytest.mark.parametrize("outcome", ["victory", "defeat"])
async def test_it_plays_skips_starts_again_and_is_gone_once_closed(rig, outcome):
    night(rig, outcome)
    _lab.switch("stars", True)
    async with user_simulation(root=shell.root) as user:
        await open_day(user)
        user.find(marker="star-sign").click()
        await user.should_see(marker="star-sign-stage")
        stage = shown(user, "star-sign-stage")
        assert len(user.find(marker="star-sign-star").elements) == 3
        assert shown(user, "star-sign-lines").content.count("<path") == 2
        said = words(user)
        assert said[:4] == ["Ilios", "why is there a well 0", "King's Row", "Some map"]
        assert _star_sign.night_name(DAY) in said
        assert not re.search("victory|defeat|won|lost", " ".join(said), re.I)
        assert "yt-silly-stars-sign--done" not in stage.classes
        user.find(marker="star-sign-stage").click()
        await user.should_see(marker="star-sign-name")
        assert "yt-silly-stars-sign--done" in stage.classes
        before = shown(user, "star-sign-name").id
        user.find(marker="star-sign-again").click()
        await user.should_see(marker="star-sign-name")
        assert "yt-silly-stars-sign--done" not in stage.classes
        assert shown(user, "star-sign-name").id != before and words(user) == said
        user.find(marker="star-sign-close").click()
        await user.should_not_see(marker="star-sign-stage")
        assert stage.is_deleted and not config.silly_crashed()


def test_only_your_own_harmless_lines(rig):
    match = rig.start()
    rig.say("tortillaTank", "the well is the best player")
    rig.say(DUO, "i brought zero snacks")
    rig.say(ME, "tortillaTank where are you")
    rig.say(ME, "we lost the snacks today")
    rig.say(ME, "group up now please", hero="Ana")
    rig.store.set_flag(rig.say(ME, "this one is flagged"), "manual")
    rig.store.delete_message(rig.say(ME, "this one is deleted"), time.time())
    lab = rig.lab("stars")
    assert _star_sign.own_line(lab, match, lab.name_keys()) == ""
    rig.say(ME, "why is the payload wet")
    assert _star_sign.own_line(lab, match, lab.name_keys()) == "why is the payload wet"


async def test_a_switch_off_after_the_page_was_drawn_opens_nothing(rig):
    night(rig)
    _lab.switch("stars", True)
    async with user_simulation(root=shell.root) as user:
        await open_day(user)
        _lab.switch(stars.FEATURE.id, False)
        user.find(marker="star-sign").click()
        await user.should_not_see(marker="star-sign")
        await user.should_not_see(marker="star-sign-stage")
