"""Which chat lines a hook shows, and under which label (#830). Made-up chat only."""

import time
from dataclasses import replace

import pytest
from PIL import Image

from yaptracker import hook_lines, line_cover, yapped
from yaptracker.snaps import Style
from yaptracker.store.repo import Store
from yaptracker.yapped import Person, Yapped

NOW = time.mktime((2026, 11, 20, 21, 0, 0, 0, 0, -1))


@pytest.fixture
def db(tmp_path):
    store = Store.open(tmp_path / "yaptracker.db", tmp_path / "backups")
    yield store, tmp_path / "yaptracker.db"
    store.close()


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
                              frozenset(names), frozenset({"marv", "biscuit"}))  # fmt: skip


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


def test_without_pictures_the_first_lines_are_redrawn(db):
    store, _ = db
    _, messages = chat(store)
    cards = hook_lines.for_clip(messages, True, True, Style(), NOW, None, {})
    assert len(cards) == hook_lines.REDRAWN
    assert all(card.mode == "RGBA" and card.width > 400 for card in cards)


def test_a_clip_shows_its_first_lines_as_pictures_with_the_others_hidden(db, covers):
    store, path = db
    _, messages = chat(store)
    cards = hook_lines.for_clip(messages, True, True, Style(), NOW, source(path), {})
    assert len(cards) == 3
    first, mine, crew = covers
    assert first["label"] == "Mercy"  # their wheel line in this match said so
    assert "noodlebonk" in first["names"] and "pixelgoat" in first["names"]
    assert mine["label"] is None and crew["label"] is None  # kept, as the switch says
    assert not {"marv", "biscuit"} & crew["names"] and "pixelgoat" in crew["names"]


def test_my_own_line_keeps_its_picture_when_settings_spell_my_name_another_way(db, covers):
    store, path = db
    _, messages = chat(store)
    src = replace(source(path), own=frozenset({"marvin"}))
    hook_lines.for_clip(messages, True, True, Style(), NOW, src, {})
    assert covers[1]["label"] is None and "marv" not in covers[1]["names"]
    assert "noodlebonk" in covers[1]["names"]


def test_names_shown_in_the_clip_still_hides_the_others_in_pictures(db, covers):
    store, path = db
    _, messages = chat(store)
    hook_lines.for_clip(messages, False, False, Style(), NOW, source(path), {})
    assert covers[0]["label"] == "Mercy" and "noodlebonk" in covers[0]["names"]
    assert covers[1]["label"] is None  # my own name may show: names are on


def test_hide_names_without_the_crew_hides_me_too(db, covers):
    store, path = db
    _, messages = chat(store)
    hook_lines.for_clip(messages, True, False, Style(), NOW, source(path), {})
    assert [asked["label"] for asked in covers] == ["Mercy", "Me", "Player 2"]
    assert {"marv", "biscuit"} <= covers[2]["names"]


def test_a_picture_is_read_once_and_an_unsure_one_falls_back(db, covers):
    store, path = db
    session = store.start_session(NOW)
    match = store.start_match(session, NOW, "heroselect", "push", "esperanca")
    ids = [store.add_message(ts=NOW + 1, channel="match", text="unsure about this one",
                             speaker_raw="NoodleBonk", match_id=match)]  # fmt: skip
    messages, cache = [store.message(i) for i in ids], {}
    for _ in range(2):
        cards = hook_lines.for_clip(messages, True, True, Style(), NOW, source(path), cache)
        assert len(cards) == 1 and cards[0].width > 400  # the redrawn card
    assert len(covers) == 1


def year(store, **more) -> Yapped:
    return Yapped(year=2026, **more)


def laughed(store, loved=False, who="NoodleBonk", text="who gave the tank a keyboard",
            player=None, at=0.0):  # fmt: skip
    session = store.start_session(NOW + at)
    match = store.start_match(session, NOW + at, "heroselect", "push", "esperanca")
    line = store.add_message(ts=NOW + at + 1, channel="match", text=text, speaker_raw=who,
                             match_id=match, player_id=player)  # fmt: skip
    store.add_message(ts=NOW + at + 4, channel="match", text="LOL", speaker_raw="Marv",
                      match_id=match, role="me")  # fmt: skip
    if loved:
        store.set_loved(match, NOW)
    return line


def test_yapped_picks_lines_somebody_laughed_at_loved_matches_first(db, covers):
    store, path = db
    laughed(store, at=100)
    laughed(store, loved=True, who="PixelGoat", text="i am the payload now", at=0)
    session = store.start_session(NOW + 500)
    match = store.start_match(session, NOW + 500, "heroselect", "push", "esperanca")
    store.add_message(ts=NOW + 501, channel="match", text="nobody laughed at this line",
                      speaker_raw="Quiet", match_id=match)  # fmt: skip
    cards = hook_lines.for_year(year(store), False, source(path), {}, path)
    assert len(cards) == 2
    assert [asked["text"] for asked in covers] == ["i am the payload now",
                                                   "who gave the tank a keyboard"]  # fmt: skip
    assert [asked["label"] for asked in covers] == ["Player 1", "Player 2"]


def test_yapped_never_shows_a_line_of_the_podium_or_a_nope(db, covers):
    store, path = db
    bestie, nope = store.add_player("PixelGoat", NOW), store.add_player("SaltShaker", NOW)
    store.set_verdict(nope, "avoid")
    laughed(store, who="PixelGoat", text="bestie said a funny thing", player=bestie, at=0)
    laughed(store, who="SaltShaker", text="nope said a funny thing", player=nope, at=100)
    y = year(store, podium=(Person(bestie, "PixelGoat", "friend", 3, 9),))
    assert hook_lines.for_year(y, False, source(path), {}, path) == []
    assert covers == []


def test_yapped_redraws_only_lines_without_a_known_name(db):
    store, path = db
    laughed(store, text="noodlebonk is throwing again", who="PixelGoat", at=0)
    laughed(store, text="this lobby needs a nap", who="NoodleBonk", at=100)
    cards = hook_lines.for_year(year(store), False, None, {}, path)
    assert len(cards) == 1  # the line with a name in it is left out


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


def test_a_heros_own_picture_goes_along_with_the_hero_label_only(db, covers, monkeypatch, tmp_path):
    store, path = db
    art = tmp_path / "art"
    (art / "heroes").mkdir(parents=True)
    Image.new("RGB", (20, 20), (0, 255, 0)).save(art / "heroes" / "mercy.png")
    monkeypatch.setattr(hook_lines.video_art, "folder", lambda data_dir=None: art)
    hook_lines.video_art.forget()
    _, messages = chat(store)
    hook_lines.for_clip(messages, True, True, Style(), NOW, source(path), {})
    assert covers[0]["label"] == "Mercy" and covers[0]["badge"] is not None
    assert covers[0]["badge"].height == 64
    assert covers[1]["badge"] is None and covers[2]["badge"] is None  # kept names: no label
    covers.clear()
    for file in (art / "heroes").iterdir():
        file.unlink()  # no picture: the plain hero name, as before
    hook_lines.for_clip(messages, True, True, Style(), NOW, source(path), {})
    assert covers[0]["label"] == "Mercy" and covers[0]["badge"] is None
    hook_lines.video_art.forget()


def test_yapped_numbers_only_the_lines_it_shows(db, covers):
    store, path = db
    laughed(store, who="Unsure1", text="unsure about this one", at=300)
    laughed(store, who="Unsure2", text="unsure about that one", at=200)
    laughed(store, who="NoodleBonk", text="this lobby needs a nap", at=100)
    assert len(hook_lines.for_year(year(store), False, source(path), {}, path)) == 1
    assert covers[-1]["label"] == "Player 1"


def test_yapped_keeps_a_name_only_when_settings_say_it_is_mine_or_my_crews(db, covers):
    store, path = db
    session = store.start_session(NOW)
    match = store.start_match(session, NOW, "heroselect", "push", "esperanca")
    for at, who in ((1, "OldCrewMate"), (20, "Biscuit")):  # both stored as crew, once
        store.add_message(ts=NOW + at, channel="match", text=f"line number {at} of them",
                          speaker_raw=who, match_id=match, role="crew")  # fmt: skip
        store.add_message(ts=NOW + at + 2, channel="match", text="haha", speaker_raw="Marv",
                          match_id=match, role="me")  # fmt: skip
    hook_lines.for_year(year(store), True, source(path), {}, path)
    labels = {asked["speaker"]: asked["label"] for asked in covers}
    assert labels == {"Biscuit": None, "OldCrewMate": "Player 1"}
    old = next(asked for asked in covers if asked["speaker"] == "OldCrewMate")
    assert "oldcrewmate" in old["names"]


def test_yapped_looks_past_many_lines_it_may_not_show(db, covers):
    store, path = db
    bestie = store.add_player("PixelGoat", NOW)
    for n in range(45):
        laughed(
            store, who="PixelGoat", text=f"bestie line number {n}", player=bestie, at=1000 + n * 20
        )
    laughed(store, who="NoodleBonk", text="this lobby needs a nap", at=0)
    y = year(store, podium=(Person(bestie, "PixelGoat", "friend", 3, 9),))
    assert len(hook_lines.for_year(y, False, source(path), {}, path)) == 1


def test_a_second_asker_waits_for_the_reading_and_gets_the_same_picture(db, covers, monkeypatch):
    import threading

    store, path = db
    _, messages = chat(store)
    go, real = threading.Event(), hook_lines.line_cover.cover

    def slow(*args, **kwargs):
        go.wait(5)
        return real(*args, **kwargs)

    monkeypatch.setattr(line_cover, "cover", slow)
    cache, got = {}, []

    def ask() -> None:
        cards = hook_lines.for_clip(messages[:1], True, True, Style(), NOW, source(path), cache)
        got.append(len(cards))

    workers = [threading.Thread(target=ask) for _ in range(2)]
    for worker in workers:
        worker.start()
    go.set()
    for worker in workers:
        worker.join(10)
    assert got == [1, 1] and len(covers) == 1  # one reading, both see its picture


def test_a_redrawn_hero_line_has_its_picture_in_the_hook_too(db, monkeypatch, tmp_path):
    store, path = db
    art = tmp_path / "art"
    (art / "heroes").mkdir(parents=True)
    Image.new("RGB", (20, 20), (0, 255, 0)).save(art / "heroes" / "mercy.png")
    monkeypatch.setattr(hook_lines.video_art, "folder", lambda data_dir=None: art)
    session = store.start_session(NOW)
    match = store.start_match(session, NOW, "heroselect", "push", "esperanca")
    line = store.add_message(ts=NOW + 1, channel="team", text="Hello!", speaker_raw="NoodleBonk",
                             match_id=match, hero="Mercy")  # fmt: skip
    (card,) = hook_lines.for_clip([store.message(line)], True, True, Style(), NOW, None, {})
    pixels = card.convert("RGB").getdata()
    assert sum(1 for r, g, b in pixels if g > 200 and r < 60 and b < 60) > 100
    hook_lines.video_art.forget()
