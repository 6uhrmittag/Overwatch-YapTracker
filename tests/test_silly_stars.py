"""Star map (#944)."""

import re

import pytest

from yaptracker.silly import _lab, stars


def test_a_star_stays_in_the_sky_and_never_moves():
    for match_id in (0, 1, 2, 999, 10**12):
        x, y = stars.place(match_id)
        assert stars.EDGE <= x <= stars.WIDTH - stars.EDGE
        assert stars.EDGE <= y <= stars.HEIGHT - stars.EDGE
        assert stars.place(match_id) == (x, y)


def test_a_map_keeps_its_name_in_any_letter_case():
    assert stars.constellation("KING'S ROW") == stars.constellation("King's Row")
    maps = ("Ilios", "Busan", "Nepal", "King's Row", "Dorado", "Eichenwalde")
    assert len({stars.constellation(m) for m in maps}) > 3


def test_the_lines_reach_every_star_once():
    found = [stars.place(n) for n in range(1, 25)]
    lines = stars.join(found)
    assert len(lines) == len(found) - 1 and {s for line in lines for s in line} == set(found)
    assert stars.join([]) == stars.join(found[:1]) == stars.join([found[0]] * 3) == []


def test_thousands_of_matches_stay_a_small_picture():
    drawn = stars.sky(range(1000), range(1000, stars.NEWEST), 9001)
    assert drawn.count("h0") == stars.NEWEST - stars.BRIGHT  # every match is there
    assert drawn.count("<circle") == 2 * stars.BRIGHT + 1 and len(drawn) < 40_000


async def small(user, text):
    await user.should_see(text, retries=40)


@pytest.mark.parametrize("outcome", ["victory", "defeat"])
async def test_the_same_sky_after_a_victory_and_a_defeat(rig, monkeypatch, outcome):
    reads, real = [], _lab.Lab.read
    monkeypatch.setattr(_lab.Lab, "read", lambda *a: reads.append(1) or real(*a))
    for before in ("King's Row", "Ilios", "KING'S ROW", None):
        rig.start(before)
        rig.end(outcome)
    rig.start("King's Row")  # nobody typed and it has no result: not a match, not a star
    rig.end(None)
    rig.start()
    rig.end(outcome)
    rig.tracker.match_map = None
    async with rig.live("stars") as user:
        await small(user, "5 matches. a map joins its stars.")  # the last one had no map
        rig.start("King's Row")
        await small(user, "King's Row · 3 stars, orange is this match")
        await user.should_see(stars.constellation("King's Row"))
        tile = next(iter(user.find(marker="silly-stars").elements))
        during = [e.content for e in tile.descendants() if hasattr(e, "content")]
        rig.end(outcome)
        rig.say("tortillaTank", "gg", ago=1)
        await small(user, "gg")
        assert during == [e.content for e in tile.descendants() if hasattr(e, "content")]
        assert len(reads) == 2  # once per match
        assert re.search(r'd="M', during[-1])


async def test_an_empty_history_and_the_first_star(rig):
    async with rig.live("stars") as user:
        await small(user, stars.EMPTY)
        rig.start("Ilios")
        await small(user, "Ilios · 1 star, orange is this match")
