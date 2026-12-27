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


def joins(drawn: str) -> int:
    return re.search(r'yt-silly-stars-lines" d="([^"]*)"', drawn)[1].count("L")


def test_the_big_sky_has_the_same_stars_with_room():
    for match_id in (1, 2, 77, 4096):
        x, y = stars.place(match_id, *stars.BIG)
        assert stars.EDGE <= x <= stars.BIG[0] - stars.EDGE
        assert stars.EDGE <= y <= stars.BIG[1] - stars.EDGE
    drawn = stars.sky([1, 2], [3, 4], 5, stars.BIG, stars.BIG_BRIGHT)
    assert 'viewBox="0 0 640 356"' in drawn and joins(stars.sky([1, 2], [3, 4], 5)) == 2
    alone = stars.sky([1, 2], [3, 4], 5, stars.BIG, joined=False)
    assert joins(alone) == 1 and "yt-silly-stars-now" in alone  # there, but not in the picture


def shown(user, marker):
    return next(iter(user.find(marker=marker).elements))


@pytest.mark.parametrize("outcome", ["victory", "defeat"])
async def test_a_click_opens_the_big_sky_with_every_map_to_pick(rig, monkeypatch, outcome):
    for before in ("King's Row", "Ilios", "KING'S ROW", "<b>Odd</b>", None):
        rig.start(before)
        rig.end(outcome)
    rig.start("King's Row")
    reads, real = [], _lab.Lab.read
    async with rig.live("stars") as user:
        await small(user, "King's Row · 3 stars, orange is this match")
        monkeypatch.setattr(_lab.Lab, "read", lambda *a: reads.append(1) or real(*a))
        user.find(marker="silly-stars-open").click()
        await small(user, "pick")  # nothing: the popup opens on this match's map
        await user.should_see(marker="silly-stars-big")
        assert shown(user, "silly-stars-big-name").text == stars.constellation("King's Row")
        assert shown(user, "silly-stars-big-small").text == (
            "King's Row · 3 stars, orange is this match")  # fmt: skip
        first = shown(user, "silly-stars-big").content
        assert 'viewBox="0 0 640 356"' in first and joins(first) == 2
        user.find(marker="silly-stars-pick-ilios").click()
        await small(user, "Ilios · 1 star, orange is this match")
        assert shown(user, "silly-stars-big-name").text == stars.constellation("Ilios")
        second = shown(user, "silly-stars-big").content
        pressed = {m: shown(user, f"silly-stars-pick-{m}").props["aria-pressed"]
                   for m in ("all", "ilios", "king's-row")}  # fmt: skip
        assert pressed == {"all": "false", "ilios": "true", "king's-row": "false"}
        assert joins(second) == 0 and "yt-silly-stars-now" in second
        user.find(marker="silly-stars-pick-all").click()
        await small(user, "6 matches, orange is this match. pick a map to join its stars.")
        await user.should_see("<b>Odd</b>")  # a map's name is words, never markup
        assert "Odd" not in shown(user, "silly-stars-big").content
        assert len(reads) == 1  # read once, when it opens
        everything = " ".join(str(getattr(e, "text", "")) + str(getattr(e, "content", ""))
                              for e in user.find(marker="silly-stars-big").elements)  # fmt: skip
        assert not re.search("victory|defeat|won|lost", everything, re.I)
        user.find(marker="silly-stars-close").click()
        await user.should_not_see(marker="silly-stars-big")


async def test_the_big_sky_in_a_queue_and_with_no_star(rig):
    async with rig.live("stars") as user:
        await small(user, stars.EMPTY)
        user.find(marker="silly-stars-open").click()
        await user.should_see(marker="silly-stars-big")
        assert shown(user, "silly-stars-big-name").text == stars.EMPTY
        await user.should_not_see(stars.WHOLE)
