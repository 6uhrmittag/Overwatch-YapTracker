"""AI correction's client and triggers (#637). No real OpenRouter call: a fake `send`."""

import io
import json
import urllib.error

import pytest

from yaptracker import ai_correct, ai_translate, glyphs
from yaptracker.ai_translate import Spend
from yaptracker.identity import Identity

PNG = b"\x89PNG fake"


def answer(content: str, cost: float = 0.00005) -> dict:
    return {"choices": [{"message": {"content": content}}], "usage": {"cost": cost}}


def corrector(tmp_path, replies, key="sk-test", limit=300, clock=lambda: 1_795_700_000.0):
    sent = []

    def send(req, timeout):
        body = json.loads(req.data)
        sent.append(body)
        reply = replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply

    c = ai_correct.Corrector(lambda: key, lambda: 1.0, Spend(tmp_path / "spend.json"),
                             limit=lambda: limit, send=send, clock=clock)  # fmt: skip
    return c, sent


def test_only_the_picture_goes_with_the_prompt_and_the_privacy_routing(tmp_path):
    c, sent = corrector(tmp_path, [answer('{"text": "[Pip]: gg", "icons": []}')])
    got = c.correct(PNG)
    assert (got.row, got.model, got.error) == ("[Pip]: gg", ai_correct.MODEL, None)
    (body,) = sent
    assert body["provider"] == ai_translate.PROVIDER  # zero retention, no Vertex (#583)
    (message,) = body["messages"]
    kinds = [part["type"] for part in message["content"]]
    assert kinds == ["text", "image_url"] and message["content"][0]["text"] == ai_correct.PROMPT
    assert message["content"][1]["image_url"]["url"].startswith("data:image/png;base64,")
    assert c.spend.used() == 0.00005


def test_a_remark_after_the_json_and_a_leading_icon_are_left_out(tmp_path):
    content = '{"text": "◇ [Pip]: Thanks! ◇", "icons": ["thumbs up"]}\n\n{"note": "x"}'
    c, _ = corrector(tmp_path, [answer(content)])
    got = c.correct(PNG)
    assert got.row == "[Pip]: Thanks! ◇" and got.icons == ["thumbs up"]


def test_the_fallback_answers_when_the_default_fails(tmp_path):
    busy = urllib.error.HTTPError(ai_translate.URL, 429, "busy", {}, io.BytesIO(b""))
    c, sent = corrector(tmp_path, [busy, answer('{"text": "[Pip]: hi"}')])
    got = c.correct(PNG)
    assert got.row == "[Pip]: hi" and got.model == ai_correct.FALLBACK
    assert [b["model"] for b in sent] == [ai_correct.MODEL, ai_correct.FALLBACK]
    assert sent[1]["reasoning"] == ai_translate.LITTLE_THINKING  # Sonnet must think a little


def test_a_wrong_key_isnt_asked_again_with_the_fallback(tmp_path):
    wrong = urllib.error.HTTPError(ai_translate.URL, 401, "no", {}, io.BytesIO(b""))
    c, sent = corrector(tmp_path, [wrong])
    assert c.correct(PNG).error == ai_translate.WRONG_KEY and len(sent) == 1


def test_no_key_sends_nothing(tmp_path):
    c, sent = corrector(tmp_path, [], key="")
    assert c.correct(PNG).error == ai_translate.NO_KEY and sent == []


def test_the_evening_limit_and_the_monthly_cap_stop_it(tmp_path):
    c, sent = corrector(tmp_path, [answer('{"text": "a"}')] * 3, limit=2)
    assert c.correct(PNG).row and c.correct(PNG).row
    assert "2 lines" in c.correct(PNG).error and len(sent) == 2
    capped, sent = corrector(tmp_path / "x", [])
    capped.spend.add(5.0)
    assert capped.correct(PNG).error == ai_translate.capped(1.0) and sent == []


def test_a_new_evening_starts_counting_again(tmp_path):
    now = {"t": 1_795_700_000.0}
    c, _ = corrector(tmp_path, [answer('{"text": "a"}')] * 2, limit=1, clock=lambda: now["t"])
    assert c.correct(PNG).row
    now["t"] += 24 * 3600
    assert c.correct(PNG).row and c.sent_tonight == 1


def triggers(text, speaker="Pip", channel="match", **kw):
    args = {"readings_disagree": False, "wrapped": False, "known_names": ["pip", "pickle"],
            "edited_speakers": set(), "looks_german": lambda t: False} | kw  # fmt: skip
    return ai_correct.triggers(text, speaker, channel, **args)


def test_a_plain_line_of_a_known_name_isnt_sent():
    assert triggers("good game everyone") == set()


def test_each_trigger():
    assert triggers("gg wp", readings_disagree=True) == {"readings disagree"}
    assert "name near-miss" in triggers("good game", speaker="Picklle")
    assert "name near-miss" not in triggers("good game", speaker="Pickle")  # the name itself
    assert triggers("Thanks! ◇") == {"icon"}
    assert triggers("schöne grüße") == {"German"}
    assert triggers("ok") == {"very short"}
    assert triggers("a long line", wrapped=True) == {"wrapped"}
    assert triggers("good game", edited_speakers={"pip"}) == {"speaker edited lately"}


@pytest.mark.parametrize("text", ["(*", "*__*", "(I)", "()l", "^^", "(╯°□°)╯︵ ┻━┻", "◇ :)"])
def test_a_kaomoji_is_mostly_symbols_and_is_sent_for_it(text):
    assert ai_correct.mostly_symbols(text)
    assert "symbols" in triggers(text)  # the AI may know characters the reader lacks (#893)


@pytest.mark.parametrize("text", ["ok", "gg", "xD", ":3", "T_T", "gg :)", "Thanks! ◇", "◇", "42"])
def test_words_with_an_emoticon_arent_mostly_symbols(text):
    assert not ai_correct.mostly_symbols(text)


def test_system_lines_arent_short_or_german():
    assert triggers("You endorsed Jörg!", speaker=None, channel="system") == set()


def test_offline_isnt_asked_again_with_the_fallback_and_doesnt_count(tmp_path):
    offline = urllib.error.URLError("no route")
    c, sent = corrector(tmp_path, [offline])
    assert c.correct(PNG).error == ai_translate.OFFLINE and len(sent) == 1
    assert c.sent_tonight == 0  # the evening's limit is for lines OpenRouter saw


def test_a_timeout_counts_as_spent_and_the_fallback_gets_its_turn(tmp_path):
    c, sent = corrector(tmp_path, [TimeoutError("timed out"), answer('{"text": "[Pip]: hi"}', 0)])
    got = c.correct(PNG)
    assert got.row == "[Pip]: hi" and c.spend.used() == ai_correct.COST_GUESS[ai_correct.MODEL]
    assert sent[1]["max_tokens"] > 1000  # Sonnet's thinking doesn't eat the answer


def test_a_dropped_answer_doesnt_escape(tmp_path):
    import http.client

    c, _ = corrector(tmp_path, [http.client.IncompleteRead(b"{"), http.client.IncompleteRead(b"")])
    assert c.correct(PNG).error == ai_translate.OFFLINE


def test_an_icon_only_row_or_odd_icons_are_handled():
    import pytest

    with pytest.raises(ValueError):
        ai_correct.parse('{"text": "◇", "icons": []}')
    assert ai_correct.parse('{"text": "[Pip]: <3 ◇", "icons": "heart"}')[1] == ["heart"]


# --- storing the AI's reading and the worker (#637) ------------------------------------------
import numpy as np  # noqa: E402

from yaptracker.store.repo import Store  # noqa: E402


def stored(tmp_path, text="Thanks! ◇", speaker="Plp"):
    store = Store.open(tmp_path / "y.db", tmp_path / "b")
    message_id = store.add_message(ts=100.0, channel="match", speaker_raw=speaker, text=text)
    return store, message_id


def test_the_ai_reading_keeps_ocrs_and_a_hand_edit_wins(tmp_path):
    store, mid = stored(tmp_path)
    assert store.ai_correct_message(mid, text="Thanks! [icon:thumbs-up]", speaker_raw="Pip",
                                     has_glyphs=True, ts=101.0)  # fmt: skip
    m = store.message(mid)
    assert (m.text, m.speaker_raw, m.ai_corrected_at) == ("Thanks! [icon:thumbs-up]", "Pip", 101.0)
    assert (m.original_text, m.speaker_ocr) == ("Thanks! ◇", "Plp")
    store.update_message(mid, channel="match", text="Thanks!", speaker_raw="Plp")  # later OCR
    m = store.message(mid)
    assert (m.text, m.speaker_raw) == ("Thanks! [icon:thumbs-up]", "Pip")  # the AI's stays
    store.edit_message(mid, "thanks!!", 102.0)
    m = store.message(mid)
    assert m.text == "thanks!!" and m.edited_at == 102.0  # the hand edit wins
    store.update_message(mid, channel="match", text="Thanks!", speaker_raw="Plp")
    assert store.message(mid).speaker_raw == "Pip"  # the AI's name isn't lost to an edit
    assert not store.ai_correct_message(mid, text="x", speaker_raw="Pip", has_glyphs=False,
                                        ts=103.0)  # fmt: skip
    store.close()


def test_the_name_ocr_read_is_kept_only_when_the_ai_changed_it(tmp_path):
    store, mid = stored(tmp_path, text="gg ez", speaker="Pip")
    store.ai_correct_message(mid, text="gg ez!", speaker_raw="Pip", has_glyphs=False, ts=1.0)
    assert store.message(mid).speaker_ocr is None
    store.close()


class FakeCorrector:
    def __init__(self, row):
        self.row, self.sent = row, 0

    def correct(self, png):
        self.sent += 1
        return ai_correct.Correction(row=self.row, model=ai_correct.MODEL)


def worker(tmp_path, store, row, relinked=None, labels=None, saved=None, player=None, names=None):
    picture = tmp_path / "line.png"
    import cv2

    cv2.imwrite(str(picture), np.full((40, 400, 3), 20, np.uint8))
    return ai_correct.Worker(
        FakeCorrector(row), store, lambda mid, ts: picture,
        relink=lambda speaker, ts: (relinked.append(speaker), player)[1]
        if relinked is not None else player,
        saved=(saved.append if saved is not None else lambda mid: None),
        label=(labels.append if labels is not None else lambda entry: None),
        names=lambda: names or ai_correct.Names(trusted=frozenset({"pip"})),
    )  # fmt: skip


def test_the_worker_stores_a_different_reading_relinks_the_name_and_keeps_a_label(tmp_path):
    store, mid = stored(tmp_path, text="hello there", speaker="Plp")
    pip = store.add_player("Pip", 50.0)
    relinked, labels, saved = [], [], []
    w = worker(tmp_path, store, "[Pip]: hello there", relinked, labels, saved, player=pip)
    w.handle(ai_correct.Waiting(mid, 100.0, frozenset({"name near-miss"}), 0.0))
    m = store.message(mid)
    assert m.speaker_raw == "Pip" and m.player_id == pip and relinked == ["Pip"]
    assert saved == [mid] and labels[0]["ocr_speaker"] == "Plp" and labels[0]["source"] == "ai"
    assert w.counts == {"name near-miss": 1} and w.corrected == 1
    store.close()


def test_the_same_reading_changes_nothing(tmp_path):
    store, mid = stored(tmp_path, text="hello there", speaker="Pip")
    w = worker(tmp_path, store, "[Pip]: hello there")
    w.handle(ai_correct.Waiting(mid, 100.0, frozenset({"very short"}), 0.0))
    assert store.message(mid).ai_corrected_at is None and w.corrected == 0
    store.close()


@pytest.mark.parametrize(("channel", "ocr", "ai"), [
    ("match", "(*", "(*_^)"), ("group", "(I)", "(o_o)"), ("team", "*__*", "*_*"),
])  # fmt: skip
def test_a_kaomoji_keeps_ocrs_text_but_a_misread_name_is_still_fixed(tmp_path, caplog, channel,
                                                                      ocr, ai):  # fmt: skip
    """The AI made "(*_^)" of an OCR "(*" (#887): for a line of symbols OCR's text stays."""
    store, mid = stored(tmp_path, text=ocr, speaker="Plp")
    store.update_message(mid, channel=channel, text=ocr, speaker_raw="Plp")
    labels = []
    w = worker(tmp_path, store, f"[Pip]: {ai}", labels=labels, player=store.add_player("Pip", 50.0))
    with caplog.at_level("INFO", logger="yaptracker.ai_correct"):
        w.handle(ai_correct.Waiting(mid, 100.0, frozenset({"name near-miss"}), 0.0))
    m = store.message(mid)
    assert (m.speaker_raw, m.text, m.channel) == ("Pip", ocr, channel)
    assert f"line {mid} keeps OCR's text (symbols)" in caplog.text and w.refused == 1
    assert labels == []  # OCR's reading of a kaomoji is nothing to train a reader on
    store.close()


def test_words_where_ocr_read_marks_are_still_corrected(tmp_path):
    store, mid = stored(tmp_path, text="|||", speaker="Pip")
    w = worker(tmp_path, store, "[Pip]: lll")
    w.handle(ai_correct.Waiting(mid, 100.0, frozenset({"readings disagree"}), 0.0))
    assert store.message(mid).text == "lll" and w.corrected == 1
    store.close()


@pytest.mark.parametrize(("ocr", "ai"), [
    ("I 5 *_*13", "◇ つ *_* ◇つ"),  # the reader has no such letters: digits and an I for them
    ("()l", "(╯°□°)╯︵ ┻━┻"),
    ("hi (I) all", "hi (╯°□°)╯︵ ┻━┻ all"),
])  # fmt: skip
def test_a_kaomoji_with_characters_ocr_cant_write_is_taken(tmp_path, ocr, ai):
    """#893: the AI read it right, and "drops words OCR read" threw it away. Such characters
    are in the picture; nobody guesses them from OCR's reading."""
    store, mid = stored(tmp_path, text=ocr, speaker="Pip")
    w = worker(tmp_path, store, f"[Pip]: {ai}")
    w.handle(ai_correct.Waiting(mid, 100.0, frozenset({"readings disagree"}), 0.0))
    m = store.message(mid)
    assert glyphs.unnamed(m.text) == ai and m.original_text == ocr and w.corrected == 1
    store.close()


@pytest.mark.parametrize(("ocr", "ai"), [("gg wp", "wp ❤"), ("no u r", "no ❤")])
def test_short_words_arent_pieces_of_a_kaomoji(ocr, ai):
    """Review: one unknown character in the answer must not let "gg" go."""
    assert ai_correct.worse_text(ocr, ai) is not None


def test_real_words_are_still_never_dropped_for_a_kaomoji(tmp_path):
    store, mid = stored(tmp_path, text="nice shot there buddy", speaker="Pip")
    w = worker(tmp_path, store, "[Pip]: nice つ")
    w.handle(ai_correct.Waiting(mid, 100.0, frozenset({"readings disagree"}), 0.0))
    assert store.message(mid).text == "nice shot there buddy" and w.refused == 1
    store.close()


def test_a_kaomoji_with_the_right_name_is_left_alone(tmp_path):
    store, mid = stored(tmp_path, text="(*", speaker="Pip")
    w = worker(tmp_path, store, "[Pip]: (*_^)")
    w.handle(ai_correct.Waiting(mid, 100.0, frozenset({"readings disagree"}), 0.0))
    m = store.message(mid)
    assert m.text == "(*" and m.ai_corrected_at is None and w.corrected == 0
    store.close()


def test_a_line_fixed_by_hand_is_never_sent(tmp_path):
    store, mid = stored(tmp_path, text="helo", speaker="Pip")
    store.edit_message(mid, "hello", 101.0)
    w = worker(tmp_path, store, "[Pip]: hullo")
    w.handle(ai_correct.Waiting(mid, 100.0, frozenset({"very short"}), 0.0))
    assert w._corrector.sent == 0 and store.message(mid).text == "hello"
    store.close()


def test_a_line_is_sent_once_it_has_settled(tmp_path):
    store, mid = stored(tmp_path)
    now = {"t": 0.0}
    w = ai_correct.Worker(FakeCorrector("x"), store, lambda m, t: None, relink=lambda s, t: None,
                          clock=lambda: now["t"])  # fmt: skip
    w.submit(mid, 100.0, set())  # no trigger: never queued
    assert w._queue == []
    w.submit(mid, 100.0, {"icon"})
    now["t"] = 2.0
    w.submit(mid, 100.0, {"icon", "wrapped"})  # read differently: it waits anew, once
    now["t"] = ai_correct.SETTLE_S + 1.9
    assert w._next() is None  # still being read (#685)
    now["t"] = ai_correct.SETTLE_S + 2.0
    got = w._next()
    assert (got.message_id, got.why) == (mid, {"icon", "wrapped"}) and w._next() is None
    w.submit(mid, 100.0, {"icon"})  # a change while it is on its way: not sent twice
    assert w._queue == []
    store.close()


def test_a_line_that_is_no_longer_doubtful_or_whose_picture_is_stale_leaves_the_queue(tmp_path):
    store, mid = stored(tmp_path)
    w = ai_correct.Worker(FakeCorrector("x"), store, lambda m, t: None, relink=lambda s, t: None,
                          clock=lambda: 0.0)  # fmt: skip
    w.submit(mid, 100.0, {"wrapped"})
    w.submit(mid, 100.0, set())
    assert w._queue == []
    store.close()


def test_a_later_ocr_reading_keeps_the_ais_player_marks_and_icons(tmp_path):
    store, mid = stored(tmp_path, text="gg ◇", speaker="Plp")
    pip = store.add_player("Pip", 50.0)
    store.ai_correct_message(mid, text="gg [icon:thumbs-up]", speaker_raw="Pip", has_glyphs=True,
                             ts=101.0)  # fmt: skip
    store.set_message_player(mid, pip)
    store.set_not_foreign(mid, "EN", "EN")
    store.update_message(mid, channel="match", text="gg", speaker_raw="Plp", has_glyphs=False)
    m = store.message(mid)
    assert (m.player_id, m.has_glyphs, m.translation_from) == (pip, 1, "EN")
    store.close()


def test_undoing_a_hand_edit_of_an_ai_line_keeps_its_mark_and_ocrs_reading(tmp_path):
    store, mid = stored(tmp_path, text="helo", speaker="Pip")
    store.ai_correct_message(mid, text="hello", speaker_raw="Pip", has_glyphs=False, ts=101.0)
    before = store.message(mid)
    store.edit_message(mid, "hello!!", 102.0)
    store.unedit_message(mid, before.text, before.edited_at)
    m = store.message(mid)
    assert (m.text, m.original_text, m.ai_corrected_at) == ("hello", "helo", 101.0)
    store.update_message(mid, channel="match", text="helo", speaker_raw="Pip")
    assert store.message(mid).text == "hello"
    store.close()


def test_the_tidy_up_may_still_remove_an_ai_line_no_best_reading_confirms(tmp_path):
    """A light reader's fragment ("gg" beside the real line) the AI read as the whole row is
    still a fragment: the tidy-up decides as for any line (#432, review of #637)."""
    store = Store.open(tmp_path / "y.db", tmp_path / "b")
    match = store.start_match(store.start_session(90.0), 95.0, "heroselect")
    mid = store.add_message(ts=100.0, match_id=match, channel="match", speaker_raw="Plp",
                            text="helo")  # fmt: skip
    store.ai_correct_message(mid, text="x", speaker_raw="Pip", has_glyphs=False, ts=1.0)
    assert mid not in store.hand_touched(match)
    store.close()


def test_switched_off_nothing_more_goes_out(tmp_path):
    store, mid = stored(tmp_path, text="hello there", speaker="Plp")
    on = {"v": True}
    w = worker(tmp_path, store, "[Pip]: hello there")
    w._enabled = lambda: on["v"]
    w.submit(mid, 100.0, {"icon"})
    on["v"] = False
    w._clock = lambda: 1e9
    assert w._next() is None and w._queue == []
    w.handle(ai_correct.Waiting(mid, 100.0, frozenset({"icon"}), 0.0))
    assert w._corrector.sent == 0
    store.close()


def test_when_the_name_doesnt_line_up_ocrs_reading_stays(tmp_path):
    store, mid = stored(tmp_path, text="helo", speaker="Plp")
    w = worker(tmp_path, store, "Pip: hello")  # no brackets: the parser finds no name
    w.handle(ai_correct.Waiting(mid, 100.0, frozenset({"very short"}), 0.0))
    m = store.message(mid)
    assert (m.speaker_raw, m.text, m.ai_corrected_at) == ("Plp", "helo", None)
    store.close()


# --- part 3: the doubt checks, labels, the mark, Settings -----------------------------------
from types import SimpleNamespace  # noqa: E402

from yaptracker.capture.source import Region  # noqa: E402
from yaptracker.dedup import Yap  # noqa: E402
from yaptracker.parser import parse  # noqa: E402


def yap_of(*rows, box=None):
    yap = Yap(id=1, first_seen=100.0)
    for text, confidence in rows:
        (line,) = parse([OcrLine_(text, confidence, box or Region(0, 0, 400, 24))])
        yap.add(line)
    return yap


def OcrLine_(text, confidence, box):  # noqa: N802
    from yaptracker.ocr.engine import OcrLine

    return OcrLine(text, confidence, box)


def doubt(store_names=(), edited=()):
    store = SimpleNamespace(trusted_names=lambda: list(store_names),
                            edited_speakers=lambda since: set(edited))  # fmt: skip
    return ai_correct.Doubt(store, lambda text: False)


def test_readings_that_disagree_and_wrapped_lines_are_doubtful():
    d = doubt(["Pip"])
    assert d.why(yap_of(("[Pip]: good game everyone", 0.99))) == set()
    two = yap_of(("[Pip]: good game everyone", 0.99), ("[Pip]: good gane everyone", 0.98))
    assert d.why(two) == {"readings disagree"}
    from dataclasses import replace

    wrapped = Yap(id=2, first_seen=1.0)
    (line,) = parse([OcrLine_("[Pip]: good game everyone", 0.99, Region(0, 0, 400, 50))])
    wrapped.add(replace(line, head=Region(0, 0, 400, 24)))
    assert d.why(wrapped) == {"wrapped"}


def test_a_speaker_edited_lately_is_doubtful():
    assert doubt(["Pip"], edited={"pip"}).why(yap_of(("[Pip]: good game all", 0.99))) == {
        "speaker edited lately"}  # fmt: skip


def test_labels_go_to_a_file_per_month(tmp_path):
    ai_correct.save_label(tmp_path, {"id": 1, "ts": 1_795_700_000.0, "text": "hi"})
    ai_correct.save_label(tmp_path, {"id": 2, "ts": 1_795_700_001.0, "text": "ho"})
    (path,) = tmp_path.glob("*.jsonl")
    assert path.name.startswith("2026-") and len(path.read_text().splitlines()) == 2


def test_the_settings_words():
    from yaptracker.ui.reading import ai_words

    assert "Off" in ai_words(True, False, 0, 0, 0.0, 1.0)
    assert ai_words(False, True, 0, 0, 0.0, 1.0).startswith("Needs an OpenRouter key")
    said = ai_words(True, True, 12, 40, 0.01, 1.0)
    assert "12 lines corrected, 40 looked at" in said and "$0.01 of $1.00" in said
    assert "limit is reached" in ai_words(True, True, 0, 0, 1.0, 1.0)


def test_each_line_goes_to_the_ai_once_a_run(tmp_path):
    store, mid = stored(tmp_path, text="hello there", speaker="Pip")
    w = worker(tmp_path, store, "[Pip]: hello there")  # the AI agrees: nothing changes
    w.handle(ai_correct.Waiting(mid, 100.0, frozenset({"readings disagree"}), 0.0))
    w.submit(mid, 100.0, {"readings disagree"})  # a later, different OCR reading
    assert w._queue == [] and w._corrector.sent == 1
    store.close()


def test_a_corrected_name_drops_the_player_the_misread_made_and_may_greet(tmp_path):
    store, mid = stored(tmp_path, text="hello there", speaker="Plp")
    misread, pip = store.add_player("Plp", 99.0), store.add_player("Pip", 50.0)
    store.set_message_player(mid, misread)
    dropped, heard = [], []
    w = worker(tmp_path, store, "[Pip]: hello there", player=pip)
    w._orphan = lambda pid: dropped.append(store.drop_player_if_unused(pid))
    w._heard = lambda pid, match: heard.append(pid)
    w.handle(ai_correct.Waiting(mid, 100.0, frozenset({"name near-miss"}), 0.0))
    assert dropped == [True] and heard == [pip]
    assert [p.display_name for p in store.players()] == ["Pip"]
    store.close()


def test_near_miss_names_come_from_players_worth_trusting(tmp_path):
    store, mid = stored(tmp_path, text="a", speaker="Pip")
    regular, one_off = store.add_player("Pip", 1.0), store.add_player("Plp", 2.0)
    for n in range(3):
        store.add_message(ts=200.0 + n, channel="match", speaker_raw="Pip", text="hi",
                          player_id=regular)  # fmt: skip
    store.add_message(ts=300.0, channel="match", speaker_raw="Plp", text="hi", player_id=one_off)
    assert store.trusted_names() == ["Pip"]
    assert store.names_read_often() == ["Pip"]  # the spelling itself, read 3 times (#685)
    store.close()


# --- never a worse reading than OCR's (#685) ---------------------------------------------


@pytest.mark.parametrize(("ocr", "ai", "why"), [
    ("Canal looks weird this time of the year", "Canal looks weird this time of", "cut"),
    ("Hacked healthpack here!", "Hacked healthpack", "cut"),
    ("wildest name []: she looks like a cartoon", "wildest name °", "cut"),
    ("[Bo] will be avoided for 7 days.", "will be avoided for 7 days.", "drops words"),
    ("they want a team they canceled the request", "they canceled the request", "drops words"),
    ("honey is not vegan noooooooooooooo", "honey is not vegan nooooooooooocooc", "garbles"),
    ("hope this roadtripp is fun", "hope this roadtrip is fun", "repeated letters"),
    ("omg heiiiiii", "omg heiiiiiii", "repeated letters"),
    ("that was GG WP", "that was GG", "cut"),  # capitals at the end are chat too
    ("NICE ONE TEAM", "NICE", "cut"),
    ("where r u", "where r", "cut"),
    ("this is fine", "this fine", "drops words"),
    ("u r a god", "a god", "drops words"),
    ("gg [icon:heal]", "gg", "loses an icon"),
])  # fmt: skip
def test_a_worse_text_is_refused(ocr, ai, why):
    assert why in ai_correct.worse_text(ocr, ai)


@pytest.mark.parametrize(("ocr", "ai"), [
    ("lbuprofen", "Ibuprofen"),
    ("please dont leave the : ddddnoı6", "please dont leave the groupppp :("),
    ("big words for someone with ur", "big words for someone with ur stats"),
    ("helo there", "hello there"),  # a doubled letter OCR lost
    ("gg ◇ wp", "gg wp"),  # a bare ◇ is often bright map: the AI may take it out
    ("gg [icon:heal]", "gg ◇"),
    ("how we wiiiii", "how we wiiiiiiin"),
    ("My op s107iApeei s! (Xuen15ues) this!", "My ultimate (Kekkai Sanctuary) is ready now!"),
    ("lel", "lol"),
])  # fmt: skip
def test_a_better_text_is_taken(ocr, ai):
    assert ai_correct.worse_text(ocr, ai) is None


def test_the_ais_name_is_only_taken_for_a_name_we_trust():
    names = ai_correct.Names(own=frozenset({"noodlebonk", "moonpebble"}),
                             trusted=frozenset({"pip", "pickle"}),
                             role=Identity(("NoodleBonk",), ("MoonPebble",)).role)  # fmt: skip
    keep = ai_correct.name_to_keep
    assert keep("Plp", "Pip", names) is None  # a misreading of a regular
    assert keep("oonPebble", "MoonPebble", names) is None  # the crew name, exactly
    assert "own or crew" in keep("NoodleBonk", "NoodleBononk", names)
    assert "own or crew" in keep("MoonPebble", "MoonPebble1", names)
    assert "own or crew" in keep("NoodleBonkl", "NoodleBononk", names)  # misread, still me
    assert "no player we know" in keep("SNORKELB3", "ŠŊÖRKĒLB3", names)  # never a new player
    assert "a player we know" in keep("Pickle", "Pip", names)  # both known: OCR's stays
    assert "a player we know" in keep("Pickle", "NoodleBonk", names)  # nor does it become me
    assert keep("pip", "Pip", names) is None  # capitals only
    often = ai_correct.Names(names.own, names.trusted | {"oonpebble"}, names.role)
    assert keep("oonPebble", "MoonPebble", often) is None  # misread often, still the crew
    assert keep("Pip", "Pip", names) is None and keep(None, "Pip", names) is None


def test_a_good_text_with_a_broken_own_name_keeps_the_name(tmp_path, caplog):
    store, mid = stored(tmp_path, text="big words for someone with ur", speaker="NoodleBonk")
    relinked, labels = [], []
    names = ai_correct.Names(own=frozenset({"noodlebonk"}),
                             role=Identity(me=("NoodleBonk",)).role)  # fmt: skip
    w = worker(tmp_path, store, "[NoodleBononk]: big words for someone with ur stats",
               relinked, labels, names=names)  # fmt: skip
    with caplog.at_level("INFO", logger="yaptracker.ai_correct"):
        w.handle(ai_correct.Waiting(mid, 100.0, frozenset({"wrapped"}), 0.0))
    m = store.message(mid)
    assert (m.speaker_raw, m.text) == ("NoodleBonk", "big words for someone with ur stats")
    assert m.speaker_ocr is None and relinked == [] and w.refused == 1
    assert labels[0]["speaker"] == "NoodleBonk"
    assert f"line {mid} keeps OCR's name (an own or crew name is never changed)" in caplog.text
    store.close()


def test_a_cut_answer_changes_nothing_and_is_logged(tmp_path, caplog):
    store, mid = stored(tmp_path, text="Hacked healthpack here!", speaker="Pip")
    labels = []
    w = worker(tmp_path, store, "[Pip]: Hacked healthpack", labels=labels)
    with caplog.at_level("INFO", logger="yaptracker.ai_correct"):
        w.handle(ai_correct.Waiting(mid, 100.0, frozenset({"wrapped"}), 0.0))
    m = store.message(mid)
    assert m.text == "Hacked healthpack here!" and m.ai_corrected_at is None
    assert labels == [] and w.corrected == 0 and w.refused == 1
    assert "keeps OCR's text (cut" in caplog.text
    store.close()


def test_an_unknown_name_from_the_ai_never_makes_a_player(tmp_path):
    store, mid = stored(tmp_path, text="hello there", speaker="SNORKELB3")
    store.set_message_player(mid, store.add_player("SNORKELB3", 99.0))
    relinked = []
    for spelling in ("ŠŊÖRKĒLB3", "ŞŊÔRKĔLB3"):
        w = worker(tmp_path, store, f"[{spelling}]: hello there", relinked)
        w.handle(ai_correct.Waiting(mid, 100.0, frozenset({"name near-miss"}), 0.0))
    assert relinked == [] and store.message(mid).speaker_raw == "SNORKELB3"
    assert [p.display_name for p in store.players()] == ["SNORKELB3"]
    store.close()


def test_a_line_with_a_second_speaker_glued_on_is_never_sent(tmp_path):
    store, mid = stored(tmp_path, text="wildest name []: she looks like a cartoon", speaker="Pip")
    w = worker(tmp_path, store, "[Pip]: wildest name °")
    w.handle(ai_correct.Waiting(mid, 100.0, frozenset({"wrapped"}), 0.0))
    assert w._corrector.sent == 0 and store.message(mid).ai_corrected_at is None
    assert ai_correct.two_lines("+1 original [Bo]: <3") and not ai_correct.two_lines("[x] or :)")
    assert not ai_correct.two_lines("Thanks! [icon:thumbs-up] :)")
    store.close()


def test_a_line_ocr_read_anew_meanwhile_is_left_alone_and_may_be_sent_again(tmp_path):
    store, mid = stored(tmp_path, text="helo there", speaker="Plp")
    for was in (("Plp", "helo"), ("Pip", "helo there")):  # the text or the name read anew
        assert not store.ai_correct_message(mid, text="hello there", speaker_raw="Plp",
                                            has_glyphs=False, ts=101.0, was=was)  # fmt: skip
    assert store.message(mid).ai_corrected_at is None

    class ReadAnew(FakeCorrector):
        def correct(self, png):  # OCR's better reading lands while the AI reads
            store.update_message(mid, channel="match", text="helo there friend", speaker_raw="Plp")
            return super().correct(png)

    w = worker(tmp_path, store, "[Plp]: hello there")
    w._corrector = ReadAnew("[Plp]: hello there")
    w.handle(ai_correct.Waiting(mid, 100.0, frozenset({"readings disagree"}), 0.0))
    assert store.message(mid).text == "helo there friend" and mid not in w._asked
    assert [q.message_id for q in w._queue] == [mid]  # the new reading waits its turn
    store.close()


def test_a_name_nobody_can_read_is_neither_guessed_nor_given_by_the_ai(tmp_path):
    names = ai_correct.Names(trusted=frozenset({"pip"}))
    assert "nobody can read" in ai_correct.name_to_keep("?", "°", names)  # (#686)
    assert "nobody can read" in ai_correct.name_to_keep("?", "Pip", names)
    assert "nobody can read" in ai_correct.name_to_keep("Zorp", "?", names)
    store, mid = stored(tmp_path, text="hi", speaker="?")
    for n in range(3):
        store.add_message(ts=200.0 + n, channel="match", speaker_raw="?", text="hi")
    assert store.names_read_often() == []
    store.close()


def test_a_system_line_the_parser_doesnt_know_keeps_its_name(tmp_path):
    """#685: "[Bo] will be avoided ..." re-read by the AI was parsed as chat by Bo, and the
    name went out of the text."""
    ocr = "[Bo] wil be avoided as a teammate for 7 days"
    row = "[Bo] will be avoided as a teammate for 7 days."
    judged = ai_correct.judged
    assert judged(row + " ◇", "Bo", ocr, system=True).text == row  # no ◇ glued on
    assert judged("[Bo]: hi", "Bo", "[Bo] hl", system=True).text == "[Bo] hi"  # as it's stored
    # a system line has its name in its text: all of the answer or none, so the two never
    # say different names (an unknown name, or a name we trust with a text that is refused)
    assert "system line" in judged(row.replace("Bo", "Bu"), "Bo", ocr, system=True).skip
    names = ai_correct.Names(trusted=frozenset({"pip"}))
    known = judged("[Zed] started playing Overwatch.", "Plp", "[Plp] started playing Overwatch.",
                   True, lambda: names)  # fmt: skip
    cut = judged("[Pip] will be avoided", "Pipp", "[Pipp] will be avoided for a week", True,
                 lambda: names)  # fmt: skip
    assert known.skip and cut.skip
    # without its brackets, or another row altogether: the answer is skipped
    assert judged("Bo left the game.", "Bo", "[Bo] left the game.", True).skip
    assert judged("[Bo] hi there", None, "You endorsed Pip!", True).skip
    store = Store.open(tmp_path / "y.db", tmp_path / "b")
    mid = store.add_message(ts=100.0, channel="system", speaker_raw="Bo", text=ocr)
    w = worker(tmp_path, store, row)
    w.handle(ai_correct.Waiting(mid, 100.0, frozenset({"wrapped"}), 0.0))
    m = store.message(mid)
    assert (m.speaker_raw, m.text) == ("Bo", row)
    store.close()


def test_an_answer_with_the_row_below_in_it_is_skipped_name_and_text(tmp_path):
    names = ai_correct.Names(trusted=frozenset({"pip"}))
    got = ai_correct.judged("[Pip]: Encore guys [Plp]: hello", "Plp", "hello", False,
                            lambda: names)  # fmt: skip
    assert "another speaker" in got.skip
    store, mid = stored(tmp_path, text="hello", speaker="Plp")
    w = worker(tmp_path, store, "[Pip]: Encore guys [Plp]: hello", names=names)
    w.handle(ai_correct.Waiting(mid, 100.0, frozenset({"wrapped"}), 0.0))
    assert store.message(mid).speaker_raw == "Plp" and w.corrected == 0
    store.close()


def test_a_deleted_line_is_never_sent_and_never_queued_again(tmp_path):
    """Review of #685: the write failed on a deleted line, and it went back into the queue to
    be sent every few seconds."""
    store, mid = stored(tmp_path, text="helo there", speaker="Pip")
    store.delete_message(mid, 105.0)
    w = worker(tmp_path, store, "[Pip]: hello there")
    w.handle(ai_correct.Waiting(mid, 100.0, frozenset({"wrapped"}), 0.0))
    assert w._corrector.sent == 0 and w._queue == []

    class DeletedMeanwhile(FakeCorrector):
        def correct(self, png):
            store.delete_message(other, 106.0)
            return super().correct(png)

    other = store.add_message(ts=101.0, channel="match", speaker_raw="Pip", text="helo you")
    w._corrector = DeletedMeanwhile("[Pip]: hello you")
    w.handle(ai_correct.Waiting(other, 101.0, frozenset({"wrapped"}), 0.0))
    assert w._queue == [] and store.message(other).ai_corrected_at is None
    store.close()


def test_a_reopened_line_may_be_sent_once_more_and_only_once(tmp_path):
    """#696: OCR read the corrected line longer; the AI looks at the whole reading too."""
    store, mid = stored(tmp_path, text="hope this roadtri", speaker="Pip")
    now = {"t": 0.0}
    w = worker(tmp_path, store, "[Pip]: hope this roadtri")
    w._clock = lambda: now["t"]
    w.handle(ai_correct.Waiting(mid, 100.0, frozenset({"wrapped"}), 0.0))
    w.submit(mid, 100.0, {"wrapped"})
    assert w._queue == []  # asked already
    for _ in range(2):
        w.forget(mid)
        w.submit(mid, 100.0, {"wrapped"})
        now["t"] += ai_correct.SETTLE_S
        while (waiting := w._next()) is not None:
            w.handle(waiting)
    assert w._corrector.sent == 2
    store.close()


def test_an_answer_to_a_picture_the_reader_called_stale_meanwhile_is_dropped(tmp_path):
    store, mid = stored(tmp_path, text="helo there", speaker="Pip")

    class NotNowMeanwhile(FakeCorrector):
        again = False

        def correct(self, png):  # the reader: the picture shows an older reading now
            w.submit(mid, 100.0, set())
            if self.again:  # ...and one frame later it is the stored reading's again
                w.submit(mid, 100.0, {"wrapped"})
            return super().correct(png)

    w = worker(tmp_path, store, "[Pip]: hello there")
    w._corrector = slow = NotNowMeanwhile("[Pip]: hello there")
    w.handle(ai_correct.Waiting(mid, 100.0, frozenset({"wrapped"}), 0.0))
    assert store.message(mid).ai_corrected_at is None and mid not in w._asked and w._queue == []
    w.submit(mid, 100.0, {"wrapped"})  # the reader, once the picture is the stored reading's
    assert [q.message_id for q in w._queue] == [mid]
    # the usual order: "not now", then "now" while the request is still out: queued by itself
    w._queue.clear()
    slow.again = True
    w.handle(ai_correct.Waiting(mid, 100.0, frozenset({"wrapped"}), 0.0))
    assert store.message(mid).ai_corrected_at is None
    assert [(q.message_id, q.why) for q in w._queue] == [(mid, {"wrapped"})]
    # and never more than SENDS requests for one line, however often it changes
    for _ in range(5):
        w._queue.clear()
        w.handle(ai_correct.Waiting(mid, 100.0, frozenset({"wrapped"}), 0.0))
    assert slow.sent == ai_correct.SENDS
    store.close()


def test_a_row_the_ai_reads_as_the_line_said_just_before_is_that_line_again(tmp_path, caplog):
    """#691, 2026-11-30 19:49: the fading line was read as garbage and stored as a new row;
    the AI then wrote the whole line into it, and the message stood twice."""
    store, first = stored(tmp_path, text="honey is not vegan noooooooooooooo", speaker="Pip")
    garbage = store.add_message(ts=110.0, channel="match", speaker_raw="Pip", text="hor nooooooc")
    saved = []
    w = worker(tmp_path, store, "[Pip]: honey is not vegan! nooooooooooooo", saved=saved)
    with caplog.at_level("INFO", logger="yaptracker.ai_correct"):
        w.handle(ai_correct.Waiting(garbage, 110.0, frozenset({"readings disagree"}), 0.0))
    live = [m.text for m in store.lines_since(0.0) if store.is_live(m.id)]
    assert live == ["honey is not vegan noooooooooooooo"] and saved == [garbage]
    assert f"line {garbage} hidden: the AI reads it as line {first} once more" in caplog.text
    assert store.message(garbage).text == "hor nooooooc"  # hidden as it was read, not rewritten
    store.close()


def test_short_repeats_and_other_peoples_lines_stay_two(tmp_path):
    store, first = stored(tmp_path, text="gg", speaker="Pip")
    again = store.add_message(ts=105.0, channel="match", speaker_raw="Pip", text="og")
    other = store.add_message(ts=106.0, channel="match", speaker_raw="Bo",
                              text="honey is not vegen noooo")  # fmt: skip
    late = store.add_message(ts=200.0, channel="match", speaker_raw="Pip",
                             text="gg wp everyone that waz fun")  # fmt: skip
    store.add_message(ts=150.0, channel="match", speaker_raw="Pip",
                      text="gg wp everyone that was fun")  # fmt: skip
    for mid, row in ((again, "[Pip]: gg"), (other, "[Bo]: honey is not vegan noooo"),
                     (late, "[Pip]: gg wp everyone that was fun")):  # fmt: skip
        w = worker(tmp_path, store, row)
        w.handle(ai_correct.Waiting(mid, 100.0, frozenset({"very short"}), 0.0))
    assert all(store.is_live(mid) for mid in (first, again, other, late))
    assert store.message(again).text == "og"  # a real second "gg", misread: kept, not a copy
    assert store.message(other).text == "honey is not vegan noooo"  # nobody said it before
    assert store.message(late).text == "gg wp everyone that was fun"  # 50 s later: a new line
    store.close()


def test_what_looks_like_a_repeat_but_isnt_one_is_left_alone(tmp_path):
    """Review of #691: callouts and system lines said twice are two; a line stored late with
    its real time has a later id; a hand edit always wins; a near miss may be typed twice."""
    store = Store.open(tmp_path / "y.db", tmp_path / "b")

    def add(ts, text, speaker="Pip", channel="match", hero=None):
        return store.add_message(ts=ts, channel=channel, speaker_raw=speaker, text=text, hero=hero)

    def ask(mid, row, corrector=None):
        w = worker(tmp_path, store, row)
        w._corrector = corrector or w._corrector
        w.handle(ai_correct.Waiting(mid, 100.0, frozenset({"very short"}), 0.0))
        return store.message(mid)

    add(100.0, "I need healing!", channel="team", hero="Ana")
    callout = add(103.0, "I need heallng!", channel="team", hero="Ana")
    assert ask(callout, "Pip (Ana): I need healing!").text.startswith("I need healing!")
    add(200.0, "You have joined a group!", None, "system")
    system = add(210.0, "You have joined a qroup!", None, "system")
    assert ask(system, "You have joined a group!").text == "You have joined a group!"
    add(900.0, "can we group up please")  # said later, stored first
    early = add(300.0, "can we qroup up pleose")
    assert ask(early, "[Pip]: can we group up please").text == "can we group up please"
    add(400.0, "push the cart now please")
    twice = add(412.0, "push the cort now please")  # nearly right: perhaps typed twice
    assert store.is_live(twice) and ask(twice, "[Pip]: push the cart now please").text == (
        "push the cort now please"
    )
    add(500.0, "honey is not vegan noooooo")
    garbage = add(508.0, "hor nooooooc")

    class EditedMeanwhile(FakeCorrector):
        def correct(self, png):
            store.edit_message(garbage, "what a save lol", 509.0)
            return super().correct(png)

    edited = ask(garbage, "", EditedMeanwhile("[Pip]: honey is not vegan noooooo"))
    assert store.is_live(garbage) and edited.text == "what a save lol"
    add(600.0, "hello there")
    mark = add(605.0, "_")
    assert ask(mark, "[Pip]: ◇").text == "◇"  # nothing but an icon is no repeat of anything
    store.close()


def test_the_hidden_row_leaves_no_player_behind_and_a_misread_name_is_the_same_speaker(tmp_path):
    store, first = stored(tmp_path, text="honey is not vegan noooooo", speaker="NoodleBonk")
    real, wrong = store.add_player("NoodleBonk", 90.0), store.add_player("NoodleBcnk", 109.0)
    store.set_message_player(first, real)
    garbage = store.add_message(ts=110.0, channel="match", speaker_raw="NoodleBcnk",
                                text="hor noooc", player_id=wrong)  # fmt: skip
    dropped = []
    w = worker(tmp_path, store, "[NoodleBcnk]: honey is not vegan noooooo")
    w._orphan = lambda pid: dropped.append(store.drop_player_if_unused(pid))
    w.handle(ai_correct.Waiting(garbage, 110.0, frozenset({"readings disagree"}), 0.0))
    assert not store.is_live(garbage) and dropped == [True]
    assert [p.display_name for p in store.players()] == ["NoodleBonk"]
    store.close()


# --- typed twice or read twice: only the screen can tell (#776) ----------------------------
from yaptracker.matches import MatchTracker  # noqa: E402
from yaptracker.ocr.engine import OcrLine  # noqa: E402
from yaptracker.pause import Pause  # noqa: E402
from yaptracker.reader import ChatReader  # noqa: E402

LINE, GARBLED = "[Pip]: honey is not vegan noooooooo", "[Pip]: hor nooooooc"


def replayed(tmp_path, frames):
    """Frames of (seconds, [(row's y, what OCR read)]) through the reader into a store, then
    the AI's look at the last line stored. -> the match's lines still shown, the log's ids."""
    store = Store.open(tmp_path / "y.db", tmp_path / "b")
    tracker = MatchTracker(store, Pause())
    tracker.capture_alive(1000.0)
    tracker.new_match(1000.0, source="heroselect")
    read = {}
    reader = ChatReader(lambda image: read[id(image)], store, tracker)
    images = []  # kept: id() is the key
    for t, rows in frames:
        images.append(np.zeros((395, 615, 3), np.uint8))
        read[id(images[-1])] = [OcrLine(text, 0.95, Region(10, y, 400, 22)) for y, text in rows]
        reader.read_frame(1000.0 + t, images[-1])
    stored_lines = store.messages(tracker.match_id)
    assert [m.text for m in stored_lines] == ["honey is not vegan noooooooo", "hor nooooooc"]
    w = worker(tmp_path, store, LINE)
    last = stored_lines[-1]
    w.handle(ai_correct.Waiting(last.id, last.ts, frozenset({"readings disagree"}), 0.0))
    shown = [m.text for m in store.messages(tracker.match_id)]
    store.close()
    return shown


def test_a_fading_line_read_as_garbage_in_its_own_place_is_hidden(tmp_path):
    """#691 as frames: the garbage stands where the line stood, and the line is read no more."""
    frames = [(0, [(300, LINE)]), (1, [(300, LINE)]), (3, [(300, LINE)]),
              (9, [(300, GARBLED)]), (10, [(300, GARBLED)])]  # fmt: skip
    assert replayed(tmp_path, frames) == ["honey is not vegan noooooooo"]


@pytest.mark.xfail(strict=True, reason="#776: the worker sees only the store, where a second "
                   "send read badly and a fading line read badly look the same")  # fmt: skip
def test_a_line_typed_twice_whose_second_reading_is_garbled_stays_two_lines(tmp_path):
    """#776: the first line is still read, one row up, in the frames that show the second one:
    two rows on screen are two messages. Today the second one is hidden."""
    both = [(270, LINE), (300, GARBLED)]
    frames = [(0, [(300, LINE)]), (1, [(300, LINE)]), (3, [(300, LINE)]),
              (8, both), (9, both), (11, both)]  # fmt: skip
    assert len(replayed(tmp_path, frames)) == 2
