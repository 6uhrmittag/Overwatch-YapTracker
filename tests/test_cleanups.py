"""One-time clean-ups of lines that were never chat (#422)."""

import time

from yaptracker.cleanups import remove_input_hints_once
from yaptracker.store.repo import Store

T0 = time.mktime((2026, 10, 11, 19, 38, 0, 0, 0, -1))


def test_stored_chat_field_hints_go_once_with_the_player_they_made(tmp_path):
    store = Store.open(tmp_path / "yaptracker.db", tmp_path / "backups")
    try:
        match = store.start_match(store.start_session(T0), T0, "heroselect", "UNRANKED")
        made = store.add_player("Match", T0)  # a player only the hint made
        pip = store.add_player("Pip", T0)
        store.add_message(ts=T0 + 1, channel="unknown", text="PRESS TAB TO CYCLE CHANNELS",
                          speaker_raw="Match", player_id=made, match_id=match)  # fmt: skip
        store.add_message(ts=T0 + 2, channel="match", text="gg", speaker_raw="Pip",
                          player_id=pip, match_id=match)  # fmt: skip
        done = []
        assert remove_input_hints_once(store, tmp_path / "backups", lambda: bool(done),
                                       lambda: done.append(True)) == 1  # fmt: skip
        assert [m.text for m in store.messages(match)] == ["gg"]
        assert [p.display_name for p in store.players()] == ["Pip"]
        assert list((tmp_path / "backups").glob("yaptracker-before-cleanup-*.db"))
        assert remove_input_hints_once(store, tmp_path / "backups", lambda: bool(done),
                                       lambda: done.append(True)) == 0  # once  # fmt: skip
    finally:
        store.close()


def test_lines_stored_without_text_go_once(tmp_path):
    """#424: a callout stored before its message row was read had empty text (30 such lines in
    Marv's data). They go once; a line with only an icon (◇) stays."""
    from yaptracker.cleanups import remove_empty_lines_once

    store = Store.open(tmp_path / "yaptracker.db", tmp_path / "backups")
    try:
        match = store.start_match(store.start_session(T0), T0, "heroselect", "UNRANKED")
        for n, text in enumerate(["", "  ", "gg", "◇"]):
            store.add_message(ts=T0 + n, channel="team", text=text, speaker_raw="Void",
                              hero="Doctrine", match_id=match, has_glyphs=text == "◇")  # fmt: skip
        done = []
        assert remove_empty_lines_once(store, tmp_path / "backups", lambda: bool(done),
                                       lambda: done.append(True)) == 2  # fmt: skip
        assert [m.text for m in store.messages(match)] == ["gg", "◇"]
        assert remove_empty_lines_once(store, tmp_path / "backups", lambda: bool(done),
                                       lambda: done.append(True)) == 0  # fmt: skip
    finally:
        store.close()


def test_older_matches_map_and_mode_go_through_the_game_lists_once(tmp_path):
    """#435: matches from before #276 kept hero select's raw readings."""
    from yaptracker.cleanups import normalise_places_once

    store = Store.open(tmp_path / "yaptracker.db", tmp_path / "backups")
    try:
        session = store.start_session(T0)
        rows = [("3 COLO SEO", "UINRK NKED"), ("66", "ATTACK"), ("KING'S ROW", "UNRANKED"),
                ("Eichenwalde", "UNRANKED"), (None, None)]  # fmt: skip
        ids = [store.start_match(session, T0 + n, "heroselect", mode, place)
               for n, (place, mode) in enumerate(rows)]  # fmt: skip
        done = []
        assert normalise_places_once(store, tmp_path / "backups", lambda: bool(done),
                                     lambda: done.append(True)) == 3  # fmt: skip
        places = {i: (m, q) for i, m, q in store.match_places()}
        assert [places[i] for i in ids] == [("Colosseo", "UNRANKED"), (None, None),
                                            ("King's Row", "UNRANKED"), ("Eichenwalde", "UNRANKED"),
                                            (None, None)]  # fmt: skip
        assert list((tmp_path / "backups").glob("yaptracker-before-cleanup-*.db"))
        assert normalise_places_once(store, tmp_path / "backups", lambda: bool(done),
                                     lambda: done.append(True)) == 0  # fmt: skip
    finally:
        store.close()


def test_a_fix_list_in_the_data_folder_is_applied_once_with_a_backup_and_a_report(tmp_path):
    """#685: lines an AI correction made worse, a repeat, a lost line and a player only a wrong
    name made, from a list looked through by hand."""
    import json

    from yaptracker.cleanups import FIX_LIST, apply_fix_list
    from yaptracker.identity import Identity
    from yaptracker.players import PlayerMatcher

    store = Store.open(tmp_path / "y.db", tmp_path / "b")
    me = Identity(me=("NoodleBonk",))
    players = PlayerMatcher(store, lambda: me)
    pip = players.link("Pip", 90.0)

    def line(ts, speaker, text, ai=None, player=None):
        mid = store.add_message(ts=ts, channel="match", speaker_raw=speaker, text=text,
                                player_id=player)  # fmt: skip
        if ai:
            store.ai_correct_message(mid, text=ai[1], speaker_raw=ai[0], has_glyphs=False, ts=ts)
        return mid

    cut = line(100.0, "Pip", "Canal looks weird this time of the year",
               ai=("Pip", "Canal looks weird this time of"), player=pip)  # fmt: skip
    own = line(101.0, "NoodleBonk", "big words", ai=("NoodleBononk", "big words for u"))
    fancy = store.add_player("ŠŊÖRK", 102.0)
    named = line(102.0, "Snork", "hi", ai=("ŠŊÖRK", "hi"), player=fancy)
    repeat = line(103.0, "Pip", "hope this roadtri funnn")
    glued = line(104.0, "NoodleBonk", "wildest name", player=None)
    by_hand = line(105.0, "Pip", "helo", ai=("Pip", "hello"), player=pip)
    store.edit_message(by_hand, "hello there", 106.0)
    actions = [
        {"do": "fix", "id": cut, "was": ["Pip", "Canal looks weird this time of"],
         "text": "Canal looks weird this time of the year", "ocr_text": True},
        {"do": "fix", "id": own, "was": ["NoodleBononk", "big words for u"],
         "speaker": "NoodleBonk"},
        {"do": "fix", "id": named, "was": ["ŠŊÖRK", "hi"], "speaker": "Snork"},
        {"do": "delete", "id": repeat, "was": ["Pip", "hope this roadtri funnn"], "why": "holed"},
        {"do": "add", "after": glued, "speaker": "?", "text": "she looks like a cartoon"},
        {"do": "fix", "id": by_hand, "was": ["Pip", "hello"], "text": "helo", "ocr_text": True},
        {"do": "drop_player", "id": fancy, "name": "ŠŊÖRK"},
    ]  # fmt: skip
    (tmp_path / FIX_LIST).write_text(json.dumps({"name": "t", "actions": actions}), "utf-8")
    report = apply_fix_list(store, tmp_path / "b", tmp_path, players.link, me.role)
    m = store.message
    assert (m(cut).text, m(cut).ai_corrected_at, m(cut).original_text) == (
        "Canal looks weird this time of the year",
        None,
        None,
    )
    assert (m(own).speaker_raw, m(own).role, m(own).player_id, m(own).text) == (
        "NoodleBonk",
        "me",
        None,
        "big words for u",
    )  # the AI's good text stays
    assert m(own).ai_corrected_at is not None and m(own).speaker_ocr is None
    snork = m(named).player_id
    assert m(named).speaker_raw == "Snork" and snork not in (None, fancy)
    assert store.player_name(fancy) is None and store.player_name(snork) == "Snork"
    assert m(named).ai_corrected_at is None  # only the name was the AI's: no mark left
    assert not store.is_live(repeat) and m(by_hand).text == "hello there"  # a hand edit stays
    said = [(x.speaker_raw, x.text) for x in sorted(store.lines_since(0.0), key=lambda x: x.ts)]
    assert (
        said.index(("?", "she looks like a cartoon"))
        == said.index(("NoodleBonk", "wildest name")) + 1
    )
    assert "5 of 7 applied" not in report[0] and "6 of 7 applied" in report[0]
    assert any("fixed by hand" in line for line in report)
    assert list((tmp_path / "b").glob("yaptracker-before-cleanup-*.db"))
    assert (tmp_path / "cleanup-t-report.txt").exists() and not (tmp_path / FIX_LIST).exists()
    # the list back in place: a second run changes nothing
    (tmp_path / "cleanup-t.done.json").replace(tmp_path / FIX_LIST)
    again = apply_fix_list(store, tmp_path / "b", tmp_path, players.link, me.role)
    assert "0 of 7 applied" in again[0] and len(store.lines_since(0.0)) == len(said)
    assert apply_fix_list(store, tmp_path / "b", tmp_path, players.link, me.role) == []  # no file
    store.close()


def test_a_fix_list_with_a_mistake_in_it_changes_nothing(tmp_path, caplog):
    import json

    from yaptracker.cleanups import FIX_LIST, apply_fix_list

    store = Store.open(tmp_path / "y.db", tmp_path / "b")
    mid = store.add_message(ts=100.0, channel="match", speaker_raw="Pip", text="helo")
    good = {"do": "fix", "id": mid, "was": ["Pip", "helo"], "text": "hello"}
    for bad in ({"do": "remove", "id": mid}, {"do": "drop_player", "name": "Pip"},
                {"do": "fix", "id": mid, "was": "helo"}):  # fmt: skip
        (tmp_path / FIX_LIST).write_text(json.dumps({"name": "t", "actions": [good, bad]}), "utf-8")
        with caplog.at_level("WARNING"):
            assert apply_fix_list(store, tmp_path / "b", tmp_path, lambda n, ts: None,
                                  lambda n: None) == []  # fmt: skip
        assert store.message(mid).text == "helo" and "nothing changed" in caplog.text
        assert not (tmp_path / "b").exists() or not list((tmp_path / "b").glob("*cleanup*"))
    store.close()


def test_a_text_from_the_list_counts_as_fixed_by_hand_and_an_added_line_stands_in_its_place(
        tmp_path):  # fmt: skip
    import json

    from yaptracker.cleanups import FIX_LIST, apply_fix_list

    store = Store.open(tmp_path / "y.db", tmp_path / "b")
    a, b, c = (store.add_message(ts=100.0, channel="match", speaker_raw="Pip", text=text)
               for text in ("one", "two", "thre"))  # one frame: the same time  # fmt: skip
    later = store.add_message(ts=100.0005, channel="match", speaker_raw="Pip", text="four")
    x, y = (store.add_message(ts=200.0, channel="match", speaker_raw="Pip", text=text)
            for text in ("first", "third"))  # one frame; a lost line belongs between  # fmt: skip
    actions = [{"do": "fix", "id": c, "was": ["Pip", "thre"], "text": "three"},
               {"do": "fix", "id": y, "was": ["Pip", "third"], "after": x},  # only its place
               {"do": "add", "after": x, "speaker": "?", "text": "second"},
               {"do": "add", "after": c, "speaker": "Bo", "text": "gg"}]  # fmt: skip
    # with a byte order mark, as Windows tools write it
    (tmp_path / FIX_LIST).write_text(json.dumps({"name": "a:b", "actions": actions}), "utf-8-sig")
    bo, linked = store.add_player("Bo", 90.0), []
    report = apply_fix_list(store, tmp_path / "b", tmp_path,
                            lambda name, ts: linked.append(name) or (bo if name == "Bo" else None),
                            lambda name: None)  # fmt: skip
    assert "4 of 4 applied" in report[0] and (tmp_path / "cleanup-a_b.done.json").exists()
    fixed = store.message(c)
    assert (fixed.text, fixed.original_text) == ("three", "thre") and fixed.edited_at is not None
    lines = sorted(store.lines_since(0.0), key=lambda m: (m.ts, m.id))
    assert [m.text for m in lines] == ["one", "two", "three", "gg", "four", "first", "second",
                                       "third"]  # fmt: skip
    assert linked == ["?", "Bo"] and lines[3].ts < store.message(later).ts
    store.close()
