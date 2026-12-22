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
from yaptracker.yapped import Person, Yapped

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


def laughed(store, loved=False, who="NoodleBonk", text="who gave the tank a keyboard",
            player=None, at=0.0, role=None, hero=None):  # fmt: skip
    session = store.start_session(NOW + at)
    match = store.start_match(session, NOW + at, "heroselect", "push", "esperanca")
    line = store.add_message(ts=NOW + at + 1, channel="match", text=text, speaker_raw=who,
                             match_id=match, player_id=player, role=role)  # fmt: skip
    store.add_message(ts=NOW + at + 4, channel="match", text="LOL", speaker_raw="Laugher",
                      match_id=match)  # fmt: skip
    if hero:  # their wheel line in this match says who they played
        store.add_message(ts=NOW + at - 20, channel="team", text="Hello!", speaker_raw=who,
                          match_id=match, hero=hero)  # fmt: skip
    if loved:
        store.set_loved(match, NOW)
    return line


def test_yapped_picks_lines_somebody_laughed_at_loved_matches_first(db, no_ocr):
    store, path = db
    laughed(store, at=100)
    laughed(store, loved=True, who="PixelGoat", text="i am the payload now", at=0)
    session = store.start_session(NOW + 500)
    match = store.start_match(session, NOW + 500, "heroselect", "push", "esperanca")
    store.add_message(ts=NOW + 501, channel="match", text="nobody laughed at this line",
                      speaker_raw="Quiet", match_id=match)  # fmt: skip
    lines = hook_lines.for_year(year(store), False, path)
    assert shown(lines) == [("Player 1", "i am the payload now"),
                            ("Player 2", "who gave the tank a keyboard")]  # fmt: skip
    assert [made.badge for made in lines] == ["1", "2"]
    assert all(made.line.channel == "match" and made.avatar is None for made in lines)


def test_yapped_shows_three_lines_at_most(db, no_ocr):
    store, path = db
    for n in range(5):
        laughed(store, who=f"Yapper{n}", text=f"funny line number {n}", at=n * 100)
    lines = hook_lines.for_year(year(store), False, path)
    assert [who for who, _ in shown(lines)] == ["Player 1", "Player 2", "Player 3"]


def test_yapped_never_shows_a_line_of_the_podium_or_a_nope(db, no_ocr):
    store, path = db
    bestie, nope = store.add_player("PixelGoat", NOW), store.add_player("SaltShaker", NOW)
    store.set_verdict(nope, "avoid")
    laughed(store, who="PixelGoat", text="bestie said a funny thing", player=bestie, at=0)
    laughed(store, who="SaltShaker", text="nope said a funny thing", player=nope, at=100)
    y = year(store, podium=(Person(bestie, "PixelGoat", "friend", 3, 9),))
    assert hook_lines.for_year(y, False, path) == []
    listed = store.add_player("GrumpCat", NOW)  # a Nope of the year, verdict since changed
    laughed(store, who="GrumpCat", text="listed nope said a thing", player=listed, at=200)
    y = year(store, podium=y.podium, nopes=(Person(listed, "GrumpCat", "avoid", 1, 2),))
    assert hook_lines.for_year(y, True, path) == []


def test_yapped_leaves_out_every_line_with_a_known_name_in_it(db, no_ocr):
    store, path = db
    laughed(store, text="noodlebonk is throwing again", who="PixelGoat", at=0)
    laughed(store, text="this lobby needs a nap", who="NoodleBonk", at=100)
    laughed(store, text="pixelgoat carried", who="Biscuit", role="crew", at=200)  # my crew's too
    laughed(store, text="gg NoodleBonk's team", who="Marv", role="me", at=300)
    for crew_shown in (False, True):
        lines = hook_lines.for_year(year(store), crew_shown, path)
        assert shown(lines) == [("Player 1", "this lobby needs a nap")]


def test_yapped_leaves_out_a_line_with_a_name_only_settings_know(db, no_ocr, monkeypatch):
    store, path = db
    monkeypatch.setattr(hook_lines, "own_names", lambda: OWN | {"pudding"})  # never stored
    laughed(store, text="pudding is cooking tonight", who="NoodleBonk", at=0)
    laughed(store, text="this lobby needs a nap", who="NoodleBonk", at=100)
    for crew_shown in (False, True):
        lines = hook_lines.for_year(year(store), crew_shown, path)
        assert shown(lines) == [("Player 1", "this lobby needs a nap")]


def test_yapped_bans_the_podium_and_nopes_by_name_too(db, no_ocr):
    store, path = db
    bestie, nope = store.add_player("PixelGoat", NOW), store.add_player("SaltShaker", NOW)
    store.add_alias(nope, "SaltierShaker")
    store.set_verdict(nope, "avoid")
    other = store.add_player("Wobble", NOW)
    # their lines, stored without their player or under somebody else's row
    laughed(store, who="SaltShaker", text="nope line without a player", at=0)
    laughed(store, who="saltiershaker", text="nope line under an alias", at=100)
    laughed(store, who="SaltShaker", text="nope line on another row", player=other, at=200)
    laughed(store, who="PixelGoat", text="podium line without a player", at=300)
    laughed(store, who="Quiet", text="this lobby needs a nap", at=400)
    y = year(store, podium=(Person(bestie, "PixelGoat", "friend", 3, 9),),
             nopes=(Person(nope, "SaltShaker", "avoid", 1, 2),))  # fmt: skip
    assert shown(hook_lines.for_year(y, False, path)) == [("Player 1", "this lobby needs a nap")]
    plain = year(store)  # the verdict alone bans the Nope, the podium is the year's
    texts = [text for _, text in shown(hook_lines.for_year(plain, False, path))]
    assert texts == ["this lobby needs a nap", "podium line without a player"]


def test_yapped_names_the_hero_and_shows_my_own_picture_of_it(db, no_ocr, art):
    store, path = db
    laughed(store, who="NoodleBonk", text="this lobby needs a nap", at=300, hero="Mercy")
    laughed(store, who="PixelGoat", text="i am the payload now", at=200, hero="Kiriko")
    laughed(store, who="Quiet", text="who gave the tank a keyboard", at=100)
    lines = hook_lines.for_year(year(store), False, path)
    assert [who for who, _ in shown(lines)] == ["Mercy", "Kiriko", "Player 2"]
    mercy, kiriko, plain = lines
    assert mercy.avatar is not None and mercy.avatar.height >= 110  # big enough for the circle
    assert mercy.avatar.getpixel((5, 5))[:3] == (0, 255, 0)
    # no picture of Kiriko: the player's number, never a face; and no number is skipped
    assert (kiriko.avatar, kiriko.badge) == (None, "1")
    assert (plain.avatar, plain.badge) == (None, "2")


def test_yapped_never_gives_a_face_to_a_line_whose_hero_it_doesnt_know(db, no_ocr, art):
    store, path = db
    laughed(store, who="NoodleBonk", text="this lobby needs a nap", at=100)
    laughed(store, who="Marv", text="we are so back", role="me", at=0, hero="Mercy")
    lines = hook_lines.for_year(year(store), False, path)
    assert shown(lines) == [("Player 1", "this lobby needs a nap"), ("Me", "we are so back")]
    assert [made.avatar for made in lines] == [None, None]


def test_yapped_numbers_only_the_lines_it_shows(db, no_ocr):
    store, path = db
    laughed(store, who="Dropped1", text="noodlebonk again", at=300)
    laughed(store, who="Dropped2", text="noodlebonk and again", at=200)
    laughed(store, who="NoodleBonk", text="this lobby needs a nap", at=100)
    laughed(store, who="NoodleBonk", text="and so do i", at=50)  # the same player again
    lines = hook_lines.for_year(year(store), False, path)
    assert shown(lines) == [("Player 1", "this lobby needs a nap"), ("Player 1", "and so do i")]


def test_yapped_keeps_a_name_only_when_settings_say_it_is_mine_or_my_crews(db, no_ocr):
    store, path = db
    session = store.start_session(NOW)
    match = store.start_match(session, NOW, "heroselect", "push", "esperanca")
    for at, who in ((1, "OldCrewMate"), (20, "Biscuit")):  # both stored as crew, once
        store.add_message(ts=NOW + at, channel="match", text=f"line number {at} of them",
                          speaker_raw=who, match_id=match, role="crew")  # fmt: skip
        store.add_message(ts=NOW + at + 2, channel="match", text="haha", speaker_raw="Marv",
                          match_id=match, role="me")  # fmt: skip
    named = hook_lines.for_year(year(store), True, path)
    assert sorted(who for who, _ in shown(named)) == ["Biscuit", "Player 1"]
    hidden = hook_lines.for_year(year(store), False, path)  # Hide names: nobody's name
    assert sorted(who for who, _ in shown(hidden)) == ["Player 1", "Player 2"]


def test_yapped_looks_past_many_lines_it_may_not_show(db, no_ocr):
    store, path = db
    bestie = store.add_player("PixelGoat", NOW)
    for n in range(45):
        laughed(
            store, who="PixelGoat", text=f"bestie line number {n}", player=bestie, at=1000 + n * 20
        )
    laughed(store, who="NoodleBonk", text="this lobby needs a nap", at=0)
    y = year(store, podium=(Person(bestie, "PixelGoat", "friend", 3, 9),))
    assert len(hook_lines.for_year(y, False, path)) == 1


def test_nothing_yapped_shows_holds_a_name_of_the_players_table(db, no_ocr, art):
    """The whole way through `for_year` on a made-up year: no label, badge or text has a name."""
    store, path = db
    people = ["NoodleBonk", "PixelGoat", "SaltShaker", "Wobble", "TurboSnail", "Marv", "Biscuit"]
    ids = {name: store.add_player(name, NOW) for name in people}
    store.add_alias(ids["Wobble"], "WobbleTwo")
    store.set_verdict(ids["SaltShaker"], "avoid")
    said = [
        ("NoodleBonk", "this lobby needs a nap", None, "Mercy"),
        ("PixelGoat", "podium people stay out of it", None, None),
        ("SaltShaker", "nopes stay out of it too", None, None),
        ("Wobble", "turbosnail is throwing again", None, None),  # a name in the text
        ("TurboSnail", "blame wobbletwo honestly", None, "Kiriko"),  # an alias in the text
        ("TurboSnail", "i am the payload now", None, "Kiriko"),
        ("Wobble", "who gave the tank a keyboard", None, None),
        ("Marv", "we are so back", "me", None),
        ("Biscuit", "marv is cooking tonight", "crew", None),  # my own name in my crew's line
        ("Biscuit", "certified payload enjoyer", "crew", None),
    ]
    for n, (who, text, role, hero) in enumerate(said):
        laughed(store, who=who, text=text, player=ids[who], at=n * 100, role=role, hero=hero)
    y = year(store, podium=(Person(ids["PixelGoat"], "PixelGoat", "friend", 3, 9),))
    conn = yapped.open_read_only(path)
    found = hook_lines._candidates(conn, y)
    conn.close()
    assert any("turbosnail" in row[3] for row in found)  # a line with a name was a candidate
    secret = [name.casefold() for name in (*people, "WobbleTwo", "Laugher")]
    for crew_shown in (False, True):
        hook_lines.MOST, most = 99, hook_lines.MOST  # every line that may show, not three
        try:
            lines = hook_lines.for_year(y, crew_shown, path)
        finally:
            hook_lines.MOST = most
        allowed = {"marv", "biscuit"} if crew_shown else set()
        texts = [made.line.text for made in lines]
        assert sorted(texts) == sorted([
            "this lobby needs a nap", "i am the payload now", "who gave the tank a keyboard",
            "we are so back", "certified payload enjoyer",
        ])  # fmt: skip
        for made in lines:
            for said_ in (made.line.who, made.line.text, made.badge or "",
                          made.line.translation):  # fmt: skip
                held = [name for name in secret if name in said_.casefold()]
                assert set(held) <= allowed and (not held or said_ == made.line.who), said_
        labels = {made.line.text: (made.line.who, made.badge) for made in lines}
        assert labels["this lobby needs a nap"] == ("Mercy", None)  # my picture of Mercy
        assert labels["i am the payload now"][0] == "Kiriko"
        assert labels["who gave the tank a keyboard"][0].startswith("Player ")
        mine = ("Marv", None) if crew_shown else ("Me", None)
        assert labels["we are so back"] == mine
        crew = labels["certified payload enjoyer"]
        assert crew == ("Biscuit", None) if crew_shown else crew[0].startswith("Player ")
        numbers = sorted(int(made.badge) for made in lines if made.badge)
        assert numbers == list(range(1, len(numbers) + 1))  # in the order used, no gaps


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
