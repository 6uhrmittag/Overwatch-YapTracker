"""A verdict mark next to known players' names (#519): in Live and transcripts, system lines too;
not for strangers, me or my crew. A click opens the familiar-face card (#518)."""

import asyncio
import time
from pathlib import Path

import pytest
from nicegui.testing import User, user_simulation

from yaptracker import config, runtime
from yaptracker.identity import Identity
from yaptracker.matches import MatchTracker
from yaptracker.pause import Pause
from yaptracker.store.repo import Store
from yaptracker.ui import quick_verdict, shell
from yaptracker.ui.name_marks import MET, NameMarks, system_name


@pytest.fixture
def store(tmp_path):
    s = Store.open(tmp_path / "yaptracker.db", tmp_path / "backups")
    yield s
    s.close()


@pytest.fixture
async def user():
    async with user_simulation(root=shell.root) as user:
        yield user


def evening(store):
    """An earlier match with NoodleBonk (Bestie), Pebble and Void (crew); now a new one."""
    session = store.start_session(1.0)
    old = store.start_match(session, 10.0, "heroselect")
    ids = {}
    for name in ("NoodleBonk", "Pebble", "Void", "Kettle"):
        ids[name] = store.add_player(name, 10.0)
        if name != "Kettle":  # Kettle is new tonight
            store.add_message(ts=11.0, channel="match", text="hi", match_id=old,
                              speaker_raw=name, player_id=ids[name])  # fmt: skip
    store.set_verdict(ids["NoodleBonk"], "friend")
    tracker = MatchTracker(store, Pause())
    tracker.new_match(100.0, "heroselect")
    now = tracker.match_id
    lines = [("match", "NoodleBonk", "gg", None), ("team", "Pebble", "hello", None),
             ("team", "Kettle", "who dis", None), ("team", "Void", "on my way", "crew"),
             ("system", "NoodleBonk", "[NoodleBonk] started playing Overwatch.", None),
             ("system", None, "You endorsed Pebble!", None),
             ("system", None, "You have joined a group!", None)]  # fmt: skip
    for n, (channel, name, text, role) in enumerate(lines):
        pid = ids.get(name) if channel != "system" else None
        store.add_message(ts=101.0 + n, channel=channel, text=text, match_id=now, role=role,
                          speaker_raw=name, player_id=pid)  # fmt: skip
    return tracker, now, ids


MARKED = ["gg", "hello", "[NoodleBonk] started playing Overwatch.", "You endorsed Pebble!"]


def test_who_gets_which_mark(store, monkeypatch):
    monkeypatch.setattr(runtime, "store", store)
    _, now, ids = evening(store)
    messages = store.messages(now)
    marks = NameMarks(now, messages, Identity(crew=("Void",)))
    got = [marks.kind(marks.player(m)) for m in messages]
    assert got == ["friend", MET, None, None, "friend", MET, None]
    assert system_name(messages[5]) == ("Pebble", True)  # at the end of its line


def marked(user: User) -> list[str]:
    """The texts of the lines that show a mark, sorted."""
    lines = []
    for line in user.find(marker="chat-line").elements:
        marks = [e for e in line.descendants() if "name-mark" in e._markers and e.visible]
        if marks:
            lines.append(next(e.content for e in line.descendants() if "yt-line-text" in e.classes))
    return sorted(lines)


async def test_live_marks_known_names_and_a_click_shows_the_card(user: User, store, monkeypatch):
    config.save_setup_state("done")
    config.save_identity([], ["Void"])
    tracker, _, _ = evening(store)
    monkeypatch.setattr(runtime, "store", store)
    monkeypatch.setattr(runtime, "matches", tracker)
    await user.open("/")
    await user.should_see("who dis")
    assert marked(user) == sorted(MARKED)
    first = store.messages(tracker.match_id)[0].id  # NoodleBonk's "gg"
    user.find(marker=f"name-mark-{first}").click()
    await user.should_see("Open profile")
    await user.should_see("1 match together")


async def test_a_transcript_marks_them_too(user: User, store, monkeypatch):
    config.save_setup_state("done")
    config.save_identity([], ["Void"])
    _, now, _ = evening(store)
    monkeypatch.setattr(runtime, "store", store)
    await user.open("/")
    user.find(marker="nav-sessions").click()
    user.find(marker="day").click()
    user.find(marker=f"match-{now}").click()
    await user.should_see("who dis")
    assert marked(user) == sorted(MARKED)


async def until(check, seconds: float = 10.0) -> None:
    deadline = time.monotonic() + seconds
    while not check():
        assert time.monotonic() < deadline, "timed out"
        await asyncio.sleep(0.05)


def stickers(user: User) -> dict[str, str]:
    """Line text -> what its visible mark shows ("fun", "met", ...)."""
    found = {}
    for line in user.find(marker="chat-line").elements:
        inside = list(line.descendants())
        text = next(e.content for e in inside if "yt-line-text" in e.classes)
        for mark in (e for e in inside if "name-mark" in e._markers and e.visible):
            found[text] = next(c for c in mark.classes if c.startswith("yt-mark--"))[9:]
    return found


def coloured(user: User) -> dict[str, str]:
    """Line text -> the verdict its underline and tint are in (transcripts)."""
    found = {}
    for line in user.find(marker="chat-line").elements:
        for c in line.classes:
            if c.startswith("yt-known--"):
                text = next(e for e in line.descendants() if "yt-line-text" in e.classes)
                found[text.content] = c[10:]
    return found


ENDORSED = "You endorsed Pebble!"
BEFORE = {"gg": "friend", "[NoodleBonk] started playing Overwatch.": "friend",
          "hello": MET, ENDORSED: MET}  # fmt: skip


async def open_transcript(user: User, match_id: int) -> None:
    user.find(marker="nav-sessions").click()
    user.find(marker="day").click()
    user.find(marker=f"match-{match_id}").click()


@pytest.mark.parametrize("where", ["live", "transcript"])
async def test_a_sticker_from_the_name_menu_marks_the_lines_shown(
    user: User, store, monkeypatch, where
):
    config.save_setup_state("done")
    config.save_identity([], ["Void"])
    tracker, now, _ = evening(store)
    kettle = "You endorsed Kettle!"  # no mark when drawn: made later, at the line's end
    store.add_message(ts=120.0, channel="system", text=kettle, match_id=now)
    monkeypatch.setattr(runtime, "store", store)
    monkeypatch.setattr(runtime, "matches", tracker)
    await user.open("/")
    if where == "transcript":
        await open_transcript(user, now)
    await user.should_see("who dis")
    assert stickers(user) == BEFORE  # Kettle is new tonight: nothing
    colours = coloured(user)
    shown = set(user.find(marker="chat-line").elements)
    cases = (("Kettle", ["who dis", kettle], None), ("Pebble", ["hello", ENDORSED], MET))
    for name, lines, was in cases:
        user.find(content=f"{name}:").click()
        await user.should_see("Quick note, Enter saves")
        user.find(marker="quick-fun").click()
        fun = dict.fromkeys(lines, "fun")
        await until(lambda fun=fun: stickers(user) == BEFORE | fun)
        if where == "transcript":  # the underline and tint too, not on system lines
            line = {lines[0]: "fun"}
            await until(lambda line=line: coloured(user) == colours | line)
        for line in user.find(marker="chat-line").elements:  # where a fresh line has it
            inside = list(line.descendants())
            text = next(e for e in inside if "yt-line-text" in e.classes)
            if text.content in lines:
                parts = text.parent_slot.children
                at = next(n for n, e in enumerate(parts) if "name-mark" in e._markers)
                assert at == (parts.index(text) + 1 if "endorsed" in text.content else 0)
        user.find(marker="undo").click()
        back = BEFORE if was else {k: v for k, v in BEFORE.items() if k not in lines}
        await until(lambda back=back: stickers(user) == back)
        await until(lambda: coloured(user) == colours)
        user.find(marker="who-menu").elements.pop().delete()  # one menu at a time
    assert set(user.find(marker="chat-line").elements) == shown  # nothing drawn again


@pytest.mark.parametrize("where", ["live", "transcript"])
async def test_a_line_linked_after_it_was_drawn_gets_the_sticker_too(
    user: User, store, monkeypatch, where
):
    """The AI correction or a better reading changes who said a line that is already shown."""
    config.save_setup_state("done")
    config.save_identity([], ["Void"])
    tracker, now, ids = evening(store)
    nobody = store.add_message(ts=120.0, channel="team", text="me too", match_id=now,
                               speaker_raw="Kett1e")  # fmt: skip
    wrong = store.add_message(ts=121.0, channel="team", text="same", match_id=now,
                              speaker_raw="Kett1e", player_id=ids["Pebble"])  # fmt: skip
    monkeypatch.setattr(runtime, "store", store)
    monkeypatch.setattr(runtime, "matches", tracker)
    await user.open("/")
    if where == "transcript":
        await open_transcript(user, now)
    await user.should_see("me too")
    assert stickers(user) == BEFORE | {"same": MET}
    colours = coloured(user)
    for message_id in (nobody, wrong):
        store.set_message_player(message_id, ids["Kettle"])
    user.find(content="Kettle:").click()
    await user.should_see("Quick note, Enter saves")
    user.find(marker="quick-fun").click()
    fun = dict.fromkeys(["who dis", "me too", "same"], "fun")
    await until(lambda: stickers(user) == BEFORE | fun)
    if where == "transcript":
        await until(lambda: coloured(user) == colours | fun)
    user.find(marker="undo").click()
    await until(lambda: stickers(user) == BEFORE)
    await until(lambda: coloured(user) == colours)


@pytest.mark.parametrize("where", ["live", "transcript"])
async def test_a_relinked_name_opens_the_menu_of_who_it_is_now(
    user: User, store, monkeypatch, where
):
    """#855: nothing else happens between the relink and the click, no new line, no sticker."""
    config.save_setup_state("done")
    config.save_identity([], ["Void"])
    tracker, now, ids = evening(store)
    wrong = store.add_message(ts=120.0, channel="team", text="same", match_id=now,
                              speaker_raw="Kett1e", player_id=ids["Pebble"])  # fmt: skip
    mine = store.add_message(ts=121.0, channel="team", text="brb", match_id=now,
                             speaker_raw="Vo1d", player_id=ids["Pebble"])  # fmt: skip
    monkeypatch.setattr(runtime, "store", store)
    monkeypatch.setattr(runtime, "matches", tracker)
    await user.open("/")
    if where == "transcript":
        await open_transcript(user, now)
    await user.should_see("brb")
    store.set_message_player(wrong, ids["Kettle"])
    store.set_message_player(mine, None)
    user.find(content="Vo1d:").click()  # nobody's now
    await user.should_not_see(marker="who-menu")
    user.find(content="Kett1e:").click()
    await user.should_see("Quick note, Enter saves")
    user.find(marker="quick-fun").click()
    assert store.player(ids["Kettle"]).verdict == "fun"
    assert store.player(ids["Pebble"]).verdict is None


@pytest.mark.parametrize("where", ["live", "transcript"])
async def test_a_name_linked_later_gets_its_menu(user: User, store, monkeypatch, where):
    """#855: drawn for nobody, so its click was the line's (the picture)."""
    config.save_setup_state("done")
    tracker, now, ids = evening(store)
    nobody = store.add_message(ts=120.0, channel="team", text="me too", match_id=now,
                               speaker_raw="Kett1e")  # fmt: skip
    monkeypatch.setattr(runtime, "store", store)
    monkeypatch.setattr(runtime, "matches", tracker)
    await user.open("/")
    if where == "transcript":
        await open_transcript(user, now)
    await user.should_see("me too")

    def has_menu() -> bool:
        (name,) = user.find(content="Kett1e:").elements
        return "yt-line-name--who" in name.classes

    assert not has_menu()
    store.set_message_player(nobody, ids["Kettle"])
    if where == "transcript":  # it looks again after a sticker or a merge
        quick_verdict.changed()
    await until(has_menu)
    user.find(content="Kett1e:").click()
    await user.should_see("Quick note, Enter saves")
    user.find(marker="quick-fun").click()
    assert store.player(ids["Kettle"]).verdict == "fun"


NOPED = {"hello": "avoid", ENDORSED: "avoid"}  # Pebble's lines, once they're a Nope


@pytest.mark.parametrize("where", ["live", "transcript"])
async def test_a_sticker_from_the_card_marks_the_lines_shown(user: User, store, monkeypatch, where):
    """ "Set verdict: Nope?" on the familiar-face card (#854)."""
    config.save_setup_state("done")
    config.save_identity([], ["Void"])
    tracker, now, ids = evening(store)
    spicy = store.player_messages(ids["Pebble"])[-1].id  # their line of the earlier match
    store.set_flag(spicy, "manual")
    monkeypatch.setattr(runtime, "store", store)
    monkeypatch.setattr(runtime, "matches", tracker)
    await user.open("/")
    if where == "transcript":
        await open_transcript(user, now)
    await user.should_see("who dis")
    assert stickers(user) == BEFORE
    colours = coloured(user)
    hello = next(m.id for m in store.messages(now) if m.text == "hello")
    user.find(marker=f"name-mark-{hello}").click()
    await user.should_see("Set verdict: Nope?")
    user.find(marker="face-nope").click()
    await until(lambda: stickers(user) == BEFORE | NOPED)
    await user.should_see("Open profile")  # the card stays open
    if where == "transcript":  # the underline and tint too
        await until(lambda: coloured(user) == colours | {"hello": "avoid"})


async def open_profile_of(user: User, name: str) -> None:
    """From their name in Live."""
    await user.should_see("who dis")
    user.find(content=f"{name}:").click()
    await user.should_see("Quick note, Enter saves")
    user.find(marker="who-profile").click()
    await user.should_see("Your verdict")


@pytest.mark.parametrize("where", ["live", "transcript"])
async def test_a_sticker_from_the_profile_marks_the_lines_shown(
    user: User, store, monkeypatch, where
):
    """The profile is open in a second window: in one window it would replace the lines (#854)."""
    config.save_setup_state("done")
    config.save_identity([], ["Void"])
    tracker, now, _ = evening(store)
    monkeypatch.setattr(runtime, "store", store)
    monkeypatch.setattr(runtime, "matches", tracker)
    await user.open("/")
    if where == "transcript":
        await open_transcript(user, now)
    await user.should_see("who dis")
    assert stickers(user) == BEFORE
    other = User(user.http_client)
    await other.open("/")
    await open_profile_of(other, "Pebble")
    other.find(marker="verdict-avoid").click()
    await until(lambda: stickers(user) == BEFORE | NOPED)
    other.find(marker="verdict-avoid").click()  # taken back
    await until(lambda: stickers(user) == BEFORE)


async def test_a_merge_marks_the_lines_shown(user: User, store, monkeypatch):
    """Merged in a second window: the lines shown are the kept player's now (#854)."""
    config.save_setup_state("done")
    config.save_identity([], ["Void"])
    tracker, now, _ = evening(store)
    monkeypatch.setattr(runtime, "store", store)
    monkeypatch.setattr(runtime, "matches", tracker)
    await user.open("/")
    await user.should_see("who dis")
    assert stickers(user) == BEFORE
    other = User(user.http_client)
    await other.open("/")
    await open_profile_of(other, "Pebble")
    other.find(marker="merge").click()
    other.find(marker="merge-search").type("NoodleBonk")
    other.find(marker="merge-pick").click()
    await other.should_see("Pebble \u2192 NoodleBonk?")
    other.find(marker="merge-ok").click()
    await until(lambda: stickers(user) == BEFORE | {"hello": "friend", ENDORSED: "friend"})


def test_the_ui_gives_stickers_in_one_place():
    """A store.set_verdict of its own leaves the lines shown as they were (#854)."""
    ui = Path(shell.__file__).parent
    calls = [f.name for f in ui.rglob("*.py") for line in f.read_text(encoding="utf-8").splitlines()
             if "store.set_verdict(" in line and not line.lstrip().startswith("#")]  # fmt: skip
    assert calls == ["quick_verdict.py"]
