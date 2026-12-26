"""Sticky paw (#907)."""

import pytest

from yaptracker.silly import _files, paw


@pytest.mark.parametrize(
    ("note", "after", "match_id", "in_match", "ended", "what"),
    [
        ("", None, None, False, False, "ask"),  # before the first match
        ("", None, 5, False, True, "ask"),
        ("WATER", 5, 5, False, True, "kept"),  # given in this very queue
        ("WATER", 5, 6, True, False, "match"),
        ("WATER", 5, 6, False, True, "up"),
        ("WATER", None, 1, False, True, "up"),
        ("WATER", 5, None, False, False, "kept"),  # just restarted, no match yet
    ],
)
def test_what_the_paw_does(note, after, match_id, in_match, ended, what):
    assert paw.scene(note, after, match_id, in_match, ended) == what


def test_a_note_that_is_up_stays_up_after_a_restart():
    assert paw.scene("WATER", 5, None, False, False, due=True) == "up"
    assert paw.scene("WATER", 5, 7, True, False, due=True) == "match"


def test_a_note_is_short_and_yours():
    assert paw.tidy("  feed\n the   cat ") == "feed the cat"
    assert len(paw.tidy("x" * 99)) == paw.LONGEST and paw.tidy(None) == ""


def seen(user, marker):
    try:
        return any(e.visible and all(p.visible for p in e.ancestors())
                   for e in user.find(marker=marker).elements)  # fmt: skip
    except AssertionError:
        return False


async def test_a_note_comes_back_after_the_next_match_whatever_the_result(rig):
    rig.start()
    async with rig.live("paw") as user:
        await user.should_see(paw.EMPTY)
        assert not seen(user, "silly-paw-water") and not seen(user, "silly-paw-done")
        for outcome in ("victory", "defeat"):
            rig.end()
            await user.should_see(paw.ASK, retries=40)
            user.find(marker="silly-paw-water").click()
            await user.should_see(paw.KEPT, retries=40)
            rig.start()
            await user.should_see("The paw holds for later:", retries=40)
            assert not seen(user, "silly-paw-water") and not seen(user, "silly-paw-done")
            rig.end(outcome)
            await user.should_see("The paw says:", retries=40)
            await user.should_see("WATER")
            user.find(marker="silly-paw-done").click()
            await user.should_see(paw.ASK, retries=40)
            assert _files.load("paw") == {"note": "", "after": None, "due": False}
            rig.start()
            await user.should_see(paw.EMPTY, retries=40)


async def test_your_own_words_survive_a_restart(rig):
    rig.start()
    _files.save("paw", {"note": "feed the cat", "after": 999})
    rig.end("defeat")
    async with rig.live("paw") as user:
        await user.should_see("feed the cat")
        await user.should_see("The paw says:")
        assert _files.load("paw")["due"]
        user.find(marker="silly-paw-done").click()
        await user.should_see(paw.ASK, retries=40)
        user.find(marker="silly-paw-field").type("call the bus")
        user.find(marker="silly-paw-keep").click()
        await user.should_see(paw.KEPT, retries=40)
    kept = _files.load("paw")
    assert kept == {"note": "call the bus", "after": rig.tracker.match_id, "due": False}
