"""A snap and a video use the picked lines as they are stored when they are made (#1139): a
line fixed or deleted after the page was drawn, before or after it was picked. Made-up chat."""

import time

import pytest
from nicegui.testing import User, user_simulation

from yaptracker import config, runtime
from yaptracker.matches import MatchTracker
from yaptracker.pause import Pause
from yaptracker.store.repo import Store
from yaptracker.ui import clip_dialog, picker, shell, snap_dialog

SAID = ["gl hf", "rein pis", "nice rein"]  # "rein pis": a misread the user fixes
FIXED = "rein pls"


@pytest.fixture
async def user():
    async with user_simulation(root=shell.root) as user:
        yield user


@pytest.fixture
def store(tmp_path, monkeypatch):
    config.save_setup_state("done")
    s = Store.open(tmp_path / "yaptracker.db", tmp_path / "backups")
    monkeypatch.setattr(runtime, "store", s)
    yield s
    s.close()


@pytest.fixture
def drawn(monkeypatch) -> dict:
    """The texts each dialog last drew its lines from."""
    seen: dict = {}
    for name, module in (("snap", snap_dialog), ("clip", clip_dialog)):
        real = module.snap_lines

        def spy(messages, *args, _real=real, _name=name, **kwargs):
            seen[_name] = [m.text for m in messages]
            return _real(messages, *args, **kwargs)

        monkeypatch.setattr(module, "snap_lines", spy)
    return seen


def evening(store, loved=True):
    now = time.time()
    session = store.start_session(now - 900)
    match = store.start_match(session, now - 900, "heroselect", "UNRANKED", "OASIS")
    ids = [store.add_message(ts=now - 800 + n, channel="match", text=text, speaker_raw="Pickle",
                             match_id=match) for n, text in enumerate(SAID)]  # fmt: skip
    if loved:
        store.set_loved(match, now)
    return match, ids


async def open_transcript(user, match):
    await user.open("/")
    user.find(marker="nav-sessions").click()
    user.find(marker="day").click()
    user.find(marker=f"match-{match}").click()


def fix(store, line: int) -> None:
    store.edit_message(line, FIXED, time.time())


def pick(user, ids, marker="line") -> None:
    for line in ids:
        user.find(marker=f"{marker}-{line}").click()


@pytest.mark.parametrize("when", ["before picking", "after picking"])
@pytest.mark.parametrize("what", ["snap", "video"])
async def test_sessions_uses_the_fixed_line(user: User, store, drawn, when, what):
    match, ids = evening(store)
    await open_transcript(user, match)  # the page is drawn with the misread
    if when == "before picking":
        fix(store, ids[1])
    user.find(marker=f"{what}-start").click()
    pick(user, ids)
    if when == "after picking":
        fix(store, ids[1])
    user.find(marker="snap-make").click()
    await user.should_see(marker="snap-preview" if what == "snap" else "clip-preview")
    assert drawn["snap" if what == "snap" else "clip"] == ["gl hf", FIXED, "nice rein"]


@pytest.mark.parametrize("when", ["before picking", "after picking"])
async def test_a_snap_from_search_uses_the_fixed_line(user: User, store, drawn, when):
    _, ids = evening(store)
    await user.open("/")
    user.find(marker="nav-search").click()
    user.find(marker="search-box").type("rein")
    await user.should_see("2 yaps")
    if when == "before picking":
        fix(store, ids[1])
    user.find(marker="snap-start").click()
    pick(user, ids[1:], "hit")
    if when == "after picking":
        fix(store, ids[1])
    user.find(marker="snap-make").click()
    await user.should_see(marker="snap-preview")
    assert drawn["snap"] == [FIXED, "nice rein"]


@pytest.fixture
def live(tmp_path, monkeypatch):
    """A running match with three lines."""
    config.save_setup_state("done")
    store = Store.open(tmp_path / "yaptracker.db", tmp_path / "backups")
    tracker = MatchTracker(store, Pause())
    tracker.capture_alive()
    tracker.new_match(source="heroselect", mode="UNRANKED", map_name="BUSAN")
    ids = [store.add_message(ts=tracker.match_started_at + n, channel="match", text=text,
                             speaker_raw="Pickle", match_id=tracker.match_id)
           for n, text in enumerate(SAID)]  # fmt: skip
    monkeypatch.setattr(runtime, "store", store)
    monkeypatch.setattr(runtime, "matches", tracker)
    yield store, ids
    store.close()


@pytest.mark.parametrize("when", ["before picking", "after picking"])
async def test_a_snap_from_live_uses_the_fixed_line(user: User, live, drawn, when):
    store, ids = live
    await user.open("/")
    await user.should_see("nice rein")
    if when == "before picking":
        fix(store, ids[1])
    user.find(marker="snap-start").click()
    pick(user, ids)
    if when == "after picking":
        fix(store, ids[1])
    user.find(marker="snap-make").click()
    await user.should_see(marker="snap-preview")
    assert drawn["snap"] == ["gl hf", FIXED, "nice rein"]


async def test_snap_these_in_live_uses_the_fixed_line_and_leaves_a_deleted_one_out(
    user: User, live, drawn
):
    store, ids = live
    await user.open("/")
    await user.should_see("nice rein")
    dom = [f"c{user.find(marker=f'line-{i}').elements.pop().id}" for i in ids]
    user.find(marker="feed").trigger("ytselected", {"detail": dom})
    fix(store, ids[1])
    store.delete_message(ids[2], time.time())
    user.find(marker="snap-these").click()
    await user.should_see(marker="snap-preview")
    assert drawn["snap"] == ["gl hf", FIXED]


async def test_the_video_of_a_snap_reads_the_lines_again(user: User, store, drawn):
    """A line can get better while the snap is open (AI correction, #637)."""
    match, ids = evening(store)
    await open_transcript(user, match)
    user.find(marker="snap-start").click()
    pick(user, ids)
    user.find(marker="snap-make").click()
    await user.should_see(marker="snap-video")
    assert drawn["snap"] == SAID
    fix(store, ids[1])
    user.find(marker="snap-video").click()
    await user.should_see(marker="clip-preview")
    assert drawn["clip"] == ["gl hf", FIXED, "nice rein"]


@pytest.mark.parametrize("what", ["snap", "video"])
async def test_a_line_deleted_after_it_was_picked_is_left_out(user: User, store, drawn, what):
    match, ids = evening(store)
    await open_transcript(user, match)
    user.find(marker=f"{what}-start").click()
    pick(user, ids)
    store.delete_message(ids[0], time.time())
    user.find(marker="snap-make").click()
    await user.should_see(marker="snap-preview" if what == "snap" else "clip-preview")
    assert drawn["snap" if what == "snap" else "clip"] == SAID[1:]


@pytest.mark.parametrize("what", ["snap", "video"])
async def test_with_every_picked_line_deleted_it_says_so_and_opens_nothing(
    user: User, store, drawn, what
):
    match, ids = evening(store)
    await open_transcript(user, match)
    user.find(marker=f"{what}-start").click()
    pick(user, ids[:2])
    for line in ids[:2]:
        store.delete_message(line, time.time())
    user.find(marker="snap-make").click()
    await user.should_see(picker.ALL_GONE)
    await user.should_not_see(marker="snap-preview")
    await user.should_not_see(marker="clip-preview")
    assert drawn == {}


def test_lines_as_stored_keep_their_order_and_what_the_store_never_had(store):
    """Search lists newest first; a line without an id (a test's, the demo's) stays as it is."""
    _, ids = evening(store)
    newest_first = [store.message(i) for i in reversed(ids)]
    fix(store, ids[1])
    store.delete_message(ids[0], time.time())
    loose = type("Loose", (), {"text": "hand-made"})()
    now = picker.as_stored([*newest_first, loose])
    assert [m and m.text for m in now] == ["nice rein", FIXED, None, "hand-made"]
