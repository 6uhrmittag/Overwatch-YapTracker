"""Which chat lines a hook shows, and under which name (#830, as bubbles #844). Made-up chat
only."""

import threading
import time

import pytest
from PIL import Image

from tests.test_line_cover import LINE as PICTURED
from tests.test_line_cover import drawn, hot, reader
from yaptracker import hook_lines, line_cover, yapped
from yaptracker.snaps import snap_lines
from yaptracker.store.repo import Store
from yaptracker.yapped import Yapped
from yaptracker.yapped_ai import Encore

NOW = time.mktime((2026, 11, 20, 21, 0, 0, 0, 0, -1))
OWN = frozenset({"marv", "biscuit"})  # me and my crew, as Settings has them


@pytest.fixture
def db(tmp_path, monkeypatch):
    store = Store.open(tmp_path / "yaptracker.db", tmp_path / "backups")
    monkeypatch.setattr(hook_lines, "own_names", lambda: OWN)
    yield store, tmp_path / "yaptracker.db"
    store.close()


@pytest.fixture
def no_ocr(monkeypatch):
    """The hook's lines are redrawn text: nothing may load the OCR engine or read a picture."""
    asked: list = []
    monkeypatch.setattr(line_cover, "reader", lambda name: asked.append(("reader", name)))
    monkeypatch.setattr(line_cover, "cover", lambda *a, **k: asked.append(("cover", a)))
    monkeypatch.setattr(hook_lines.images, "read", lambda path: asked.append(("read", path)))
    yield asked
    assert asked == []


@pytest.fixture
def art(monkeypatch, tmp_path):
    """The user's video-art folder, with their own picture of Mercy."""
    folder = tmp_path / "art"
    (folder / "heroes").mkdir(parents=True)
    Image.new("RGB", (20, 20), (0, 255, 0)).save(folder / "heroes" / "mercy.png")
    monkeypatch.setattr(hook_lines.video_art, "folder", lambda data_dir=None: folder)
    hook_lines.video_art.forget()
    yield folder
    hook_lines.video_art.forget()


@pytest.fixture
def covers(monkeypatch, tmp_path):
    """Every line has a picture, and the cover says what it was asked: no OCR in this test."""
    asked: list[dict] = []

    def cover(picture, speaker, text, names, label, read, badge=None):
        asked.append({"speaker": speaker, "text": text, "names": set(names), "label": label,
                      "badge": badge})  # fmt: skip
        return None if "unsure" in text else Image.new("RGB", (300, 40), (20, 23, 31))

    monkeypatch.setattr(line_cover, "cover", cover)
    monkeypatch.setattr(hook_lines.images, "read", lambda path: object())
    return asked


def source(path, names=("noodlebonk", "pixelgoat", "marv", "biscuit")):
    return hook_lines.Sources(path, lambda picture: [], lambda message_id, ts: path,
                              frozenset(names), OWN)  # fmt: skip


def chat(store):
    session = store.start_session(NOW - 600)
    match = store.start_match(session, NOW - 600, "heroselect", "push", "esperanca")
    said = [
        ("NoodleBonk", "gg ez", None, None),
        ("Marv", "he is not wrong tho", "me", None),
        ("Biscuit", "pixelgoat carried", "crew", None),
        ("PixelGoat", "ty ty", None, None),
    ]
    ids = [store.add_message(ts=NOW + i, channel="match", text=text, speaker_raw=who,
                             match_id=match, role=role, hero=hero)
           for i, (who, text, role, hero) in enumerate(said)]  # fmt: skip
    store.add_message(ts=NOW - 30, channel="team", text="Hello!", speaker_raw="NoodleBonk",
                      match_id=match, hero="Mercy")  # fmt: skip
    return match, [store.message(i) for i in ids]


def shown(lines) -> list[tuple[str, str]]:
    return [(made.line.who, made.line.text) for made in lines]


def test_a_clip_shows_its_first_lines_named_as_the_clip_names_them(db, no_ocr):
    store, _ = db
    _, messages = chat(store)
    lines = hook_lines.for_clip(messages, True, True, NOW)
    assert shown(lines) == [("Player 1", "gg ez"), ("Marv", "he is not wrong tho"),
                            ("Biscuit", "Player 2 carried")]  # fmt: skip
    clip = snap_lines(messages, True, True, NOW)  # what the clip's own bubbles say
    assert [made.line for made in lines] == clip[:3]
    assert all(made.avatar is None and made.badge is None for made in lines)


def test_the_clips_switches_are_the_hooks_switches(db, no_ocr):
    store, _ = db
    _, messages = chat(store)
    hidden = hook_lines.for_clip(messages, True, False, NOW)  # Hide names, crew not kept
    assert [who for who, _ in shown(hidden)] == ["Player 1", "Me", "Player 2"]
    assert hidden[2].line.text == "Player 3 carried"
    named = hook_lines.for_clip(messages, False, False, NOW)  # names shown, as in the clip
    assert [who for who, _ in shown(named)] == ["NoodleBonk", "Marv", "Biscuit"]


def test_a_clips_hook_skips_system_lines_and_has_three_at_most(db, no_ocr):
    store, _ = db
    match, messages = chat(store)
    joined = store.add_message(ts=NOW - 5, channel="system", match_id=match,
                               text="[PixelGoat] started playing Overwatch.")  # fmt: skip
    messages = [store.message(joined), *messages]
    lines = hook_lines.for_clip(messages, True, True, NOW)
    assert shown(lines) == [("Player 2", "gg ez"), ("Marv", "he is not wrong tho"),
                            ("Biscuit", "Player 1 carried")]  # fmt: skip
    assert hook_lines.for_clip(messages[:1], True, True, NOW) == []


def test_a_heros_picture_is_the_avatar_of_its_own_line(db, no_ocr):
    store, _ = db
    _, messages = chat(store)
    face = Image.new("RGB", (9, 9), (0, 255, 0))
    lines = hook_lines.for_clip(messages, True, True, NOW, [None, face, None, None])
    assert [made.avatar for made in lines] == [None, face, None]
    assert hook_lines.for_clip(messages, True, True, NOW, [face])[0].avatar is face  # short list


def year(store, **more) -> Yapped:
    return Yapped(year=2026, **more)


HOUSE = Encore("roast", (("Award", "for yapping"),), ("a", "b", "c"), "Certified loud.")
KEPT = Encore("roast", (("Award", "for yapping"),), ("a", "b", "c"),
              "Nobody answered. You said hello anyway.", by_ai=True)  # fmt: skip


def said(store, who="Marv", text="who gave the tank a keyboard", role="me", at=0.0,
         loved=False, laughs=0, hero=None, channel="match"):  # fmt: skip
    """A typed line in a match of its own, and how many others laughed right after."""
    session = store.start_session(NOW + at)
    match = store.start_match(session, NOW + at, "heroselect", "push", "esperanca")
    store.add_message(ts=NOW + at + 1, channel=channel, text=text, speaker_raw=who,
                      match_id=match, role=role)  # fmt: skip
    for n in range(laughs):
        store.add_message(ts=NOW + at + 3 + n, channel="match", text="LOL",
                          speaker_raw=f"Laugher{n}", match_id=match)  # fmt: skip
    if hero:  # their wheel line in this match says who they played
        store.add_message(ts=NOW + at - 20, channel="team", text="Hello!", speaker_raw=who,
                          match_id=match, hero=hero, role=role)  # fmt: skip
    if loved:
        store.set_loved(match, NOW)


def test_yapped_shows_the_kept_encores_line_and_counts_every_typed_line(db, no_ocr):
    store, path = db
    said(store, laughs=2)  # 3 typed lines; the wheel's and the system's don't count
    said(store, "NoodleBonk", "this lobby needs a nap", None, at=100, hero="Mercy")
    count, lines = hook_lines.for_year(year(store), KEPT, False, path)
    assert count == 4
    assert shown(lines) == [("Play of the year", "Nobody answered. You said hello anyway.")]
    assert lines[0].badge == "26" and lines[0].colour and lines[0].avatar is None


def test_without_a_kept_encore_it_is_my_most_loved_line(db, no_ocr):
    store, path = db
    said(store, text="laughed at by two of them", laughs=2, at=0)
    said(store, text="from the match with a heart", loved=True, at=100, channel="team")
    said(store, text="nobody laughed at this one", at=200)
    said(store, "NoodleBonk", "somebody else was the funniest", None, loved=True, laughs=3, at=300)
    said(store, "Biscuit", "my crew was funny too honestly", "crew", loved=True, laughs=3, at=400)
    count, lines = hook_lines.for_year(year(store), HOUSE, False, path)
    assert shown(lines) == [("Me", "from the match with a heart")]  # never the house line
    assert (lines[0].line.channel, lines[0].line.role, lines[0].colour) == ("team", "me", None)
    assert count == 13


def test_without_a_heart_it_is_the_line_most_people_laughed_at(db, no_ocr):
    store, path = db
    said(store, text="one of them laughed at this", laughs=1, at=0)
    said(store, text="three laughed at it", laughs=3, at=100)
    said(store, text="gg", laughs=5, at=200)  # filler is no hook
    assert shown(hook_lines.for_year(year(store), HOUSE, False, path)[1]) == [
        ("Me", "three laughed at it")]  # fmt: skip


def test_my_name_shows_only_with_hide_names_off_and_only_when_it_is_mine(db, no_ocr):
    store, path = db
    said(store, text="i am the payload now", laughs=2)
    assert shown(hook_lines.for_year(year(store), HOUSE, True, path)[1])[0][0] == "Marv"
    assert shown(hook_lines.for_year(year(store), HOUSE, False, path)[1])[0][0] == "Me"
    said(store, "Marvelous", "a fuzzy match is not my name", "me", loved=True, at=100)
    assert shown(hook_lines.for_year(year(store), HOUSE, True, path)[1]) == [
        ("Me", "a fuzzy match is not my name")]  # fmt: skip


def test_no_line_with_a_known_name_and_nobody_elses_line(db, no_ocr, monkeypatch):
    store, path = db
    store.add_player("TurboSnail", NOW)
    said(store, text="turbosnail is throwing again", loved=True, laughs=3)
    said(store, text="biscuit carried me all night", loved=True, laughs=3, at=100)  # Settings
    said(store, "NoodleBonk", "this lobby needs a nap", None, loved=True, laughs=3, at=200)
    y = year(store, my_typed=2)
    assert hook_lines.for_year(y, HOUSE, True, path) == (12, [])  # the text and the number
    said(store, text="we are so back tonight", loved=True, at=300)
    assert shown(hook_lines.for_year(y, HOUSE, True, path)[1]) == [
        ("Marv", "we are so back tonight")]  # fmt: skip


def test_one_lol_is_a_coincidence_and_filler_is_nobodys_favourite(db, no_ocr):
    """#876: "2nd tank gone" + one "lol" within 8 s was the hook. Without a heart on the match
    a line needs two laughers; then the text and the number alone are the hook."""
    store, path = db
    said(store, text="2nd tank gone", laughs=1)
    said(store, text="nobody laughed at this one", at=100)
    said(store, text="glhf everyone", laughs=4, at=200)  # two words
    said(store, text="a line far too long for one big bubble under a logo", laughs=4, at=300)
    assert hook_lines.for_year(year(store), HOUSE, False, path)[1] == []
    said(store, text="two of them laughed", laughs=2, at=400)
    assert shown(hook_lines.for_year(year(store), HOUSE, False, path)[1]) == [
        ("Me", "two of them laughed")]  # fmt: skip


def test_it_looks_past_many_lines_it_may_not_show(db, no_ocr):
    store, path = db
    store.add_player("TurboSnail", NOW)
    said(store, text="the one line with no name", laughs=2)
    for n in range(60):  # all ranked before it: three laughers each
        said(store, text=f"turbosnail threw match number {n}", laughs=3, at=100 + n * 50)
    assert shown(hook_lines.for_year(year(store), HOUSE, False, path)[1]) == [
        ("Me", "the one line with no name")]  # fmt: skip


def test_my_own_picture_of_the_hero_i_played_is_the_avatar(db, no_ocr, art):
    store, path = db
    said(store, text="i am the payload now", hero="Mercy")
    said(store, text="a line with no hero known", loved=True, at=100)
    line = hook_lines.for_year(year(store), HOUSE, False, path)[1][0]
    assert line.line.text == "a line with no hero known" and line.avatar is None
    store.set_loved(1, NOW)
    store.set_loved(2, None)
    line = hook_lines.for_year(year(store), HOUSE, False, path)[1][0]
    assert line.line.text == "i am the payload now" and line.avatar.getpixel((5, 5))[1] == 255


def test_without_a_database_it_is_my_own_number_and_the_kept_line_or_none(tmp_path, no_ocr):
    y = Yapped(year=2026, my_typed=41)
    assert hook_lines.for_year(y, HOUSE, False, tmp_path / "none.db") == (41, [])
    count, lines = hook_lines.for_year(y, KEPT, False, tmp_path / "none.db")
    assert count == 41 and shown(lines) == [("Play of the year", KEPT.tagline)]


# The name cover is not the hook's any more (#844); it stays for the receipt (#845).


def test_no_pictures_while_a_match_runs(monkeypatch):
    class Running:
        running = True

    monkeypatch.setattr(hook_lines.runtime, "pictures", object())
    monkeypatch.setattr(hook_lines.runtime, "matches", Running())
    monkeypatch.setattr(line_cover, "reader", lambda name: pytest.fail("OCR during a match"))
    assert hook_lines.sources() is None


def test_the_names_come_from_the_database(db, monkeypatch):
    store, path = db
    chat(store)
    monkeypatch.setattr(hook_lines.runtime, "pictures", type("P", (), {"path": None})())
    monkeypatch.setattr(hook_lines.runtime, "matches", None)
    monkeypatch.setattr(line_cover, "reader", lambda name: lambda picture: [])
    src = hook_lines.sources(path)
    assert src is not None
    conn = yapped.open_read_only(path)
    assert src.names == frozenset(yapped.names(conn))
    conn.close()


def test_a_receipt_of_picked_lines_covers_a_group_leaders_name(db, monkeypatch):
    """#858: only the game's group row holds the name, and it isn't one of the lines."""
    store, path = db
    said = "gg LeaderGuy you carried"
    message = store.message(
        store.add_message(ts=NOW, channel="match", text=said, speaker_raw="NoodleBonk")
    )
    row = [("[", False), ("NoodleBonk", True), ("]: gg ", False), ("LeaderGuy", True)]
    picture, found = drawn([[*row, (" you carried", False)]])
    pictures = type("P", (), {"path": lambda self, message_id, ts: path})()
    monkeypatch.setattr(hook_lines.runtime, "pictures", pictures)
    monkeypatch.setattr(hook_lines.runtime, "matches", None)
    monkeypatch.setattr(hook_lines.images, "read", lambda where: picture)

    def receipt(still: str):  # the names read anew; `still`: what the covered picture reads
        monkeypatch.setattr(line_cover, "reader", lambda name: reader(found, still))
        return hook_lines.receipt([message], True, False, NOW, hook_lines.sources(path), {})

    before = receipt("gg LeaderGuy you carried")  # the control: nobody knows it yet, it shows
    assert before is not None and hot(before) > 100
    store.add_message(ts=NOW - 60, channel="system",
                      text="LeaderGuy's group wants to stay as a team")  # fmt: skip
    after = receipt("gg you carried")
    assert after is not None and hot(after) == 0


LINE = (7, NOW, "NoodleBonk", "gg ez")


def test_a_covered_picture_hides_every_name_but_the_kept_ones(db, covers):
    _, path = db
    assert hook_lines._covered(source(path), {}, LINE, "Player 1", True) is not None
    assert covers[0]["label"] == "Player 1"
    assert covers[0]["names"] == {"noodlebonk", "pixelgoat"}  # mine and my crew's stay
    hook_lines._covered(source(path), {}, LINE, "Player 1", False)
    assert covers[1]["names"] == {"noodlebonk", "pixelgoat", "marv", "biscuit"}


def test_a_kept_speaker_stays_when_settings_spell_the_name_another_way(db, covers):
    _, path = db
    mine = (8, NOW, "Marvin", "he is not wrong tho")
    hook_lines._covered(source(path, names=("noodlebonk", "marvin")), {}, mine, None, True)
    assert covers[0]["label"] is None and covers[0]["names"] == {"noodlebonk"}


def test_a_picture_is_read_once_and_an_unsure_one_is_none(db, covers):
    _, path = db
    cache: dict = {}
    unsure = (9, NOW, "NoodleBonk", "unsure about this one")
    for _ in range(2):
        assert hook_lines._covered(source(path), cache, unsure, "Player 1", True) is None
        assert hook_lines._covered(source(path), cache, LINE, "Player 1", True) is not None
    assert len(covers) == 2


def test_a_heros_own_picture_goes_along_with_the_hero_label_only(db, covers, art):
    _, path = db
    hook_lines._covered(source(path), {}, LINE, "Mercy", True, "Mercy")
    assert covers[0]["label"] == "Mercy" and covers[0]["badge"].height == 64
    hook_lines._covered(source(path), {}, LINE, "Player 1", True, "Mercy")
    assert covers[1]["badge"] is None  # another label: no face
    for file in (art / "heroes").iterdir():
        file.unlink()  # no picture: the plain hero name
    hook_lines.video_art.forget()
    hook_lines._covered(source(path), {}, LINE, "Mercy", True, "Mercy")
    assert covers[2]["label"] == "Mercy" and covers[2]["badge"] is None


def test_a_second_asker_waits_for_the_reading_and_gets_the_same_picture(db, covers, monkeypatch):
    _, path = db
    go, real = threading.Event(), hook_lines.line_cover.cover

    def slow(*args, **kwargs):
        go.wait(5)
        return real(*args, **kwargs)

    monkeypatch.setattr(line_cover, "cover", slow)
    cache, got = {}, []

    def ask() -> None:
        got.append(hook_lines._covered(source(path), cache, LINE, "Player 1", True))

    workers = [threading.Thread(target=ask) for _ in range(2)]
    for worker in workers:
        worker.start()
    go.set()
    for worker in workers:
        worker.join(10)
    assert len(got) == 2 and got[0] is got[1] is not None
    assert len(covers) == 1  # one reading, both see its picture


# The receipt (#845): the picture of the clip's punchline.


def proof(path, messages, hide=True, crew=True, cache=None):
    cache = {} if cache is None else cache
    return hook_lines.receipt(messages, hide, crew, NOW, source(path), cache)


def test_the_receipt_is_the_last_lines_picture_named_as_its_bubble(db, covers):
    store, path = db
    _, messages = chat(store)
    assert proof(path, messages) is not None
    assert covers[-1]["speaker"] == "PixelGoat" and covers[-1]["text"] == "ty ty"
    assert covers[-1]["label"] == snap_lines(messages, True, True, NOW)[-1].who == "Player 2"
    assert covers[-1]["names"] == {"noodlebonk", "pixelgoat"}
    # Hide names off: the bubble says the name, the picture still hides the others
    assert proof(path, messages, hide=False, crew=False) is not None
    assert covers[-1]["label"] == "Player 2"
    assert covers[-1]["names"] == {"noodlebonk", "pixelgoat"}
    # more lines than a clip shows: the punchline is still the last one
    many = [messages[0]] * 24 + [messages[3]]
    assert proof(path, many) is not None and covers[-1]["text"] == "ty ty"


def test_my_own_and_my_crews_names_follow_the_switches(db, covers):
    store, path = db
    _, messages = chat(store)
    mine = messages[:2]  # ends on my own line
    proof(path, mine)
    assert covers[-1]["label"] is None and "marv" not in covers[-1]["names"]
    proof(path, mine, crew=False)
    assert covers[-1]["label"] == "Me" and {"marv", "biscuit"} <= covers[-1]["names"]
    proof(path, mine, hide=False, crew=False)
    assert covers[-1]["label"] is None and "biscuit" not in covers[-1]["names"]


def test_a_name_only_settings_know_is_hidden_when_mine_are(db, covers):
    store, path = db
    _, messages = chat(store)
    src = source(path, names=("noodlebonk", "pixelgoat"))  # mine never stored like that
    hook_lines.receipt(messages, True, False, NOW, src, {})
    assert {"marv", "biscuit"} <= covers[-1]["names"]


def test_no_receipt_for_a_line_that_cant_be_covered(db, covers):
    store, path = db
    match, messages = chat(store)
    joined = store.add_message(ts=NOW + 9, channel="system", match_id=match,
                               text="[PixelGoat] started playing Overwatch.")  # fmt: skip
    wheel = store.add_message(ts=NOW + 10, channel="team", text="Hello!", match_id=match,
                              speaker_raw="NoodleBonk", hero="Mercy")  # fmt: skip
    for last in (joined, wheel):  # never another line's picture instead
        assert proof(path, [*messages, store.message(last)]) is None
    assert hook_lines.receipt(messages, True, True, NOW, None, {}) is None
    assert proof(path, []) is None
    assert covers == []
    unsure = store.add_message(ts=NOW + 11, channel="match", text="unsure", match_id=match,
                               speaker_raw="NoodleBonk")  # fmt: skip
    assert proof(path, [store.message(unsure)]) is None and len(covers) == 1


def test_a_receipt_that_fails_is_none(db, monkeypatch):
    store, path = db
    _, messages = chat(store)

    def broken(*args, **kwargs):
        raise OSError("gone")

    monkeypatch.setattr(hook_lines, "snap_lines", broken)
    assert proof(path, messages) is None
    assert proof(path, [object()]) is None  # nor on a line that lacks what is asked of it


@pytest.mark.parametrize("hide", [True, False])
def test_no_pixel_of_a_name_is_in_the_receipt(db, monkeypatch, hide):
    """Through the real cover, on a made-up picture whose names have their own colour."""
    store, path = db
    session = store.start_session(NOW - 600)
    match = store.start_match(session, NOW - 600, "heroselect", "push", "esperanca")
    line = store.add_message(ts=NOW, channel="match", text="gg pixelgoat you carried",
                             speaker_raw="NoodleBonk", match_id=match)  # fmt: skip
    picture, found = drawn(PICTURED)
    monkeypatch.setattr(hook_lines.images, "read", lambda path: picture)
    src = hook_lines.Sources(path, reader(found, "gg you carried"), lambda i, ts: path,
                             frozenset({"noodlebonk", "pixelgoat"}), OWN)  # fmt: skip
    out = hook_lines.receipt([store.message(line)], hide, True, NOW, src, {})
    assert out is not None and hot(out) == 0
