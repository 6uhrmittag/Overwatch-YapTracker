"""The Antidote (#747), in the variant that can't speak first: after a Nope the Saved bar has one
quiet button, "Anyway…"; only a click on it shows a line from somebody with a Fun or Bestie
sticker. Nothing opens by itself, and the card has no words of its own beyond four."""

import ast
import asyncio
import time
from pathlib import Path

import pytest
from nicegui.testing import User, user_simulation

from yaptracker import antidote, config, days, runtime
from yaptracker.matches import MatchTracker
from yaptracker.pause import Pause
from yaptracker.store.repo import Store
from yaptracker.ui import antidote as card
from yaptracker.ui import quick_verdict, shell
from yaptracker.ui.components import when

NOW = time.time()
OLD = NOW - 9 * 86400  # an evening nine days ago
TODAY = days.day_of(NOW)
# (name, role, verdict): MoiraLisa is you, BackseatBob your crew (with a Fun sticker all the same)
PEOPLE = [("MoiraLisa", "me", None), ("BackseatBob", "crew", "fun"), ("PixelPanda", None, "fun"),
          ("TofuTank", None, "friend"), ("SaltShaker", None, "neutral"), ("Biscuit", None, "fun"),
          ("RageQuitRon", None, None)]  # fmt: skip
# (seconds after OLD, name, text, extra): the old match, on King's Row
OLD_LINES = [
    (5, "PixelPanda", "Group up!", {"hero": "Reinhardt", "channel": "team"}),  # a callout
    (10, "MoiraLisa", "anyone up for a push", {}),
    (15, "PixelPanda", "hello small healer friend", {}),  # 5 s after yours: a reply
    (20, "PixelPanda", "I need healing right now", {"hero": "Reinhardt", "channel": "team"}),
    (21, "PixelPanda", "[PixelPanda] started playing Overwatch.", {"channel": "system"}),
    (100, "TofuTank", "that boop was pure art", {}),  # 90 s after yours: no reply
    (110, "TofuTank", "this line had a report link", {"flagged": "overwatch"}),
    (120, "TofuTank", "this line was deleted later", {}),
    (130, "SaltShaker", "meh is my middle name", {}),
    (140, "Biscuit", "gg wp ez", {}),
    (141, "Biscuit", "nice one", {}),
    (142, "Biscuit", "gg gg all", {}),
    (150, "BackseatBob", "crew lines never show here", {}),
]
# this match: the Nope is given in it, and a line from it may show
NOW_LINES = [(0, "RageQuitRon", "push with me already", {}),
             (5, "TofuTank", "lets keep it friendly here", {})]  # fmt: skip


@pytest.fixture
async def user():
    async with user_simulation(root=shell.root) as user:
        yield user


def _evening(s: Store, people, old_lines, now_lines) -> tuple[dict, dict]:
    config.save_setup_state("done")
    config.save_identity(["MoiraLisa"], ["BackseatBob"])
    ids = {name: s.add_player(name, OLD) for name, _, _ in people}
    roles = {name: role for name, role, _ in people}
    for name, _, verdict in people:
        s.set_verdict(ids[name], verdict)
    lines = {}
    old = s.start_match(s.start_session(OLD), OLD, "heroselect", "QUICK PLAY", "KING'S ROW")
    tracker = MatchTracker(s, Pause())
    tracker.capture_alive(NOW)
    tracker.new_match()
    for start, match, said in ((OLD, old, old_lines), (NOW, tracker.match_id, now_lines)):
        for at, name, text, extra in said:
            lines[text] = s.add_message(
                ts=start + at, text=text, match_id=match, speaker_raw=name, player_id=ids[name],
                role=roles[name], **{"channel": "match", **extra})  # fmt: skip
    if "this line was deleted later" in lines:
        s.delete_message(lines["this line was deleted later"], NOW)
    s.ids, s.lines, s.tracker = ids, lines, tracker
    return ids, lines


@pytest.fixture
def store(tmp_path, monkeypatch):
    s = Store.open(tmp_path / "yaptracker.db", tmp_path / "backups")
    _evening(s, PEOPLE, OLD_LINES, NOW_LINES)
    monkeypatch.setattr(runtime, "store", s)
    monkeypatch.setattr(runtime, "matches", s.tracker)
    monkeypatch.setattr(card, "_turn", [0])
    monkeypatch.setattr(quick_verdict, "UNDO_S", 3600.0)  # the test fires the bar's timer itself
    yield s
    s.close()


@pytest.fixture
def nothing_good(tmp_path, monkeypatch):
    """Biscuit is the only Fun yapper, and never wrote three real words."""
    s = Store.open(tmp_path / "yaptracker.db", tmp_path / "backups")
    people = [p for p in PEOPLE if p[0] in ("MoiraLisa", "Biscuit", "RageQuitRon")]
    _evening(s, people, [line for line in OLD_LINES if line[1] == "Biscuit"], NOW_LINES[:1])
    monkeypatch.setattr(runtime, "store", s)
    monkeypatch.setattr(runtime, "matches", s.tracker)
    yield s
    s.close()


def texts(store: Store, found: list[antidote.Good]) -> list[str]:
    return [line.text for line in found]


# The rule -----------------------------------------------------------------------------------


def test_only_fun_and_bestie_typed_lines_count_replies_first(store):
    found = antidote.lines(store, TODAY)
    assert texts(store, found)[0] == "hello small healer friend"  # a reply to you comes first
    assert found[0].reply and not any(line.reply for line in found[1:])
    assert sorted(texts(store, found)) == ["hello small healer friend",
                                           "lets keep it friendly here",  # the Nope's own match
                                           "that boop was pure art"]  # fmt: skip
    first = found[0]
    assert (first.name, first.verdict, first.map) == ("PixelPanda", "fun", "KING'S ROW")


def test_the_noped_player_and_new_stickers_follow_at_once(store):
    store.set_verdict(store.ids["TofuTank"], "avoid")  # TofuTank gets a Nope: their lines go
    assert texts(store, antidote.lines(store, TODAY)) == ["hello small healer friend"]
    store.set_verdict(store.ids["SaltShaker"], "friend")
    assert "meh is my middle name" in texts(store, antidote.lines(store, TODAY))


@pytest.mark.parametrize(("text", "ok"), [
    ("hello small healer", True), ("thank you all", True), ("gg wp ez", False),
    ("nice one", False), ("gg gg all", False), ("GG WP EVERYONE!", False),
    ("\u25c7 \u25c7 \u25c7", False), ("nice \u25c7 shot", False), ("gl hf everyone :)", False),
])  # fmt: skip
def test_three_words_and_more_than_gg(text, ok):
    assert antidote.usable(text) is ok


def test_the_order_is_fixed_for_a_day_and_another_walks_and_wraps(store):
    found = antidote.lines(store, TODAY)
    assert found == antidote.lines(store, TODAY)  # no randomness
    walked = [antidote.pick(found, n) for n in range(len(found) + 1)]
    assert len({line.id for line in walked[:-1]}) == len(found)  # each once
    assert walked[-1] == walked[0]  # then the first again


def test_nothing_good_means_no_line(nothing_good):
    assert antidote.lines(nothing_good, TODAY) == []
    assert not antidote.any_line(nothing_good)
    assert antidote.pick([], 3) is None


def test_the_cheap_check_and_the_card_agree(nothing_good, monkeypatch):
    monkeypatch.setattr(antidote, "PEEK", 2)  # the first two lines read are "gg"-like
    biscuit = nothing_good.ids["Biscuit"]
    assert not antidote.any_line(nothing_good)
    nothing_good.add_message(ts=NOW + 9, channel="match", text="you healed me so well",
                             player_id=biscuit, speaker_raw="Biscuit")  # fmt: skip
    assert antidote.any_line(nothing_good)  # found behind the first PEEK lines
    assert texts(nothing_good, antidote.lines(nothing_good, TODAY)) == ["you healed me so well"]


def test_the_hero_comes_from_their_callouts_in_that_match(store):
    found = {line.text: line for line in antidote.lines(store, TODAY)}
    panda, tofu = found["hello small healer friend"], found["that boop was pure art"]
    assert antidote.hero(store.player_messages(panda.player_id, callouts=True), panda) == (
        "Reinhardt"
    )
    assert antidote.hero(store.player_messages(tofu.player_id, callouts=True), tofu) is None


# Rule 1: no words of its own ---------------------------------------------------------------


def test_the_card_has_no_words_but_these_four():
    """#747 rule 1: nothing that sums up or rates the evening, the lobby, a player or you, no
    advice. A new string in the module fails here on purpose: read the rule first."""
    assert card.WORDS == ("Anyway\u2026", "Anyway. This also happened:", "Another", "Close")
    tree = ast.parse(Path(card.__file__).read_text(encoding="utf-8"))
    docs = {id(node.body[0].value) for node in ast.walk(tree)
            if isinstance(node, ast.Module | ast.ClassDef | ast.FunctionDef)
            and node.body and isinstance(node.body[0], ast.Expr)}  # fmt: skip
    found = {node.value for node in ast.walk(tree) if isinstance(node, ast.Constant)
             and isinstance(node.value, str) and id(node) not in docs}  # fmt: skip
    hidden = {"div", "quiet", "yt-hidden", "is-open", "remove", "add", "anyway", "anyway-card",
              "anyway-line", "anyway-another", "anyway-close", "yt-anyway", "yt-anyway yt-hidden",
              "yt-anyway-lead", "yt-anyway-quote", "yt-anyway-foot", "yt-anyway-facts",
              "yt-anyway-meta", "yt-sticker--mini", " \u00b7 ", "\u201c", "\u201d"}  # fmt: skip
    assert found - hidden == set(card.WORDS)


# In the app ---------------------------------------------------------------------------------


def classes(user: User, marker: str) -> list[str]:
    return user.find(marker=marker).elements.pop().classes


def shown(user: User, marker: str) -> bool:
    return "yt-hidden" not in classes(user, marker)


def card_texts(user: User) -> list[str]:
    el = user.find(marker="anyway-card").elements.pop()
    return [e.text for e in el.descendants() if getattr(e, "text", "")]


async def until(check, seconds: float = 10.0) -> None:
    deadline = time.monotonic() + seconds
    while not check():
        assert time.monotonic() < deadline, "timed out"
        await asyncio.sleep(0.05)


def fire_timer(user: User) -> None:
    """The bar's newest 'hide in a few seconds' timer goes off now."""
    bar = user.find(marker="undo-bar").elements.pop()
    timers = [e for e in bar.descendants() if hasattr(e, "callback") and hasattr(e, "interval")]
    timers[-1].callback()


async def menu_sticker(user: User, name: str, verdict: str) -> None:
    """A name in Live, then a sticker in its quick menu (#220)."""
    user.find(content=f"{name}:").click()
    await user.should_see("Quick note, Enter saves")
    user.find(marker=f"quick-{verdict}").click()


async def test_a_nope_offers_anyway_and_only_a_click_shows_the_line(user: User, store):
    await user.open("/")
    await user.should_see("push with me already")
    await menu_sticker(user, "RageQuitRon", "avoid")
    assert store.player(store.ids["RageQuitRon"]).verdict == "avoid"
    await user.should_see("RageQuitRon: Nope")  # the Saved bar as before
    assert shown(user, "undo-bar") and shown(user, "anyway")
    assert not shown(user, "anyway-card")  # nothing opens by itself
    user.find(marker="anyway").click()
    assert shown(user, "anyway-card") and not shown(user, "anyway")
    day = when(*days.ago(days.day_of(OLD)))
    assert card_texts(user) == [card.LEAD, "\u201chello small healer friend\u201d",
                                f"PixelPanda \u00b7 Reinhardt \u00b7 King's Row \u00b7 {day}",
                                "Fun", card.ANOTHER, card.CLOSE]  # fmt: skip
    fire_timer(user)  # its few seconds are over: an open card stays, Undo goes
    assert shown(user, "undo-bar") and shown(user, "anyway-card") and not shown(user, "undo")
    user.find(marker="anyway-another").click()
    second = card_texts(user)[1]
    assert second != "\u201chello small healer friend\u201d"
    assert second.strip("\u201c\u201d") in ("that boop was pure art", "lets keep it friendly here")
    user.find(marker="anyway-close").click()
    assert not shown(user, "undo-bar") and not shown(user, "anyway-card")
    assert store.player(store.ids["RageQuitRon"]).verdict == "avoid"
    user.find(marker="quick-avoid").click()  # cleared ...
    user.find(marker="quick-avoid").click()  # ... and a Nope again: Undo is back
    user.find(marker="anyway").click()
    assert shown(user, "undo")
    user.find(marker="undo").click()  # within its seconds Undo works, card and all
    assert store.player(store.ids["RageQuitRon"]).verdict is None
    assert not shown(user, "undo-bar") and not shown(user, "anyway-card")


async def test_close_hides_the_bar_and_the_next_nope_shows_the_next_line(user: User, store):
    await user.open("/")
    await user.should_see("push with me already")
    await menu_sticker(user, "RageQuitRon", "avoid")
    user.find(marker="anyway").click()
    first = card_texts(user)[1]
    user.find(marker="anyway-close").click()
    assert not shown(user, "undo-bar") and not shown(user, "anyway-card")
    assert store.player(store.ids["RageQuitRon"]).verdict == "avoid"  # Close isn't Undo
    user.find(marker="quick-avoid").click()  # cleared ...
    user.find(marker="quick-avoid").click()  # ... and a Nope again
    user.find(marker="anyway").click()
    assert card_texts(user)[1] != first  # not always the same line


async def test_other_stickers_and_a_cleared_nope_get_no_button(user: User, store):
    await user.open("/")
    await user.should_see("push with me already")
    await menu_sticker(user, "RageQuitRon", "fun")
    await user.should_see("RageQuitRon: Fun")
    assert not shown(user, "anyway")
    for verdict, label in (("friend", "Bestie"), ("neutral", "Meh"), ("avoid", "Nope"),
                           ("avoid", "no verdict yet")):  # fmt: skip
        user.find(marker=f"quick-{verdict}").click()
        await user.should_see(f"RageQuitRon: {label}")
        assert shown(user, "anyway") is (label == "Nope"), label
    user.find(marker="quick-avoid").click()
    user.find(marker="anyway").click()
    assert shown(user, "anyway-card")
    user.find(marker="quick-fun").click()  # a new sticker replaces the card
    await user.should_see("RageQuitRon: Fun")
    assert not shown(user, "anyway-card") and not shown(user, "anyway")
    fire_timer(user)
    assert not shown(user, "undo-bar")  # and the bar goes as before


async def test_without_a_good_line_the_bar_is_as_before(user: User, nothing_good):
    await user.open("/")
    await user.should_see("push with me already")
    await menu_sticker(user, "RageQuitRon", "avoid")
    await user.should_see("RageQuitRon: Nope")
    assert not shown(user, "anyway") and not shown(user, "anyway-card")
