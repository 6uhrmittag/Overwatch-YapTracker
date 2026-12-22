"""Tidy up light readings (#336): a light match's frames read again with the best quality when
idle; better readings replace light ones, missed lines go in at their real time."""

import json
import logging
import threading
import time
from pathlib import Path

import numpy as np
import pytest

from yaptracker.capture.source import Region
from yaptracker.matches import MatchTracker
from yaptracker.ocr.engine import OcrLine
from yaptracker.pause import Pause
from yaptracker.reader import ChatReader
from yaptracker.store.repo import Store

REPLAY = Path(__file__).parent / "fixtures" / "dedup" / "esperanca-match-end.json"
T0 = 1000.0


@pytest.fixture
def store(tmp_path):
    s = Store.open(tmp_path / "yaptracker.db", tmp_path / "backups")
    yield s
    s.close()


def light(lines):
    """Windows OCR, roughly: misses mossyfox's "gg" and garbles "Enemy"."""
    return [OcrLine(o.text.replace("Enemy", "Enemv"), o.confidence, o.box)
            for o in lines if "mossyfox" not in o.text]  # fmt: skip


def replay():
    shots = []
    for f in json.loads(REPLAY.read_text(encoding="utf-8"))["frames"]:
        lines = [OcrLine(o["text"], o["confidence"], Region(*o["box"])) for o in f["ocr"]]
        shots.append((T0 + f["t"], np.zeros((395, 615, 3), np.uint8), lines))
    return shots


def stored(store, match_id):
    return [(m.ts, m.speaker_raw, m.text) for m in store.messages(match_id)]


def match(store, mode="COMPETITIVE"):
    tracker = MatchTracker(store, Pause())
    tracker.capture_alive(T0)
    tracker.new_match(T0, source="heroselect", mode=mode, map_name="Esperança")
    return tracker


def reader_for(store, tracker, best, clock, **kwargs):
    """best: the best engine's reading of each image, by id(); light() reads it worse."""
    return ChatReader(lambda image: light(best[id(image)]), store, tracker,
                      clock=lambda: clock[0], min_gap_s=0.0,
                      read_kept=lambda image, mode: best[id(image)], **kwargs)  # fmt: skip


def test_the_tidy_up_ends_with_the_best_readings_and_the_missed_lines(store, caplog):
    shots = replay()
    best = {id(image): lines for _, image, lines in shots}
    best_tracker = match(store)
    best_reader = ChatReader(lambda image: best[id(image)], store, best_tracker)
    for t, image, _ in shots:
        best_reader.read_frame(t, image)
    expected = stored(store, best_tracker.match_id)

    tracker, clock = match(store), [T0]
    reader = reader_for(store, tracker, best, clock)
    for t, image, _ in shots:
        clock[0] = t
        reader.read_frame(t, image)  # live, light
        reader.keep_for_tidy(image)
    light_lines = stored(store, tracker.match_id)
    assert not any(speaker == "mossyfox" for _, speaker, _ in light_lines)
    assert ("MaybeMaybe", "Enemv Tracer!") in [(who, text) for _, who, text in light_lines]
    with caplog.at_level(logging.INFO, logger="yaptracker.reader"):
        while (kept := reader.tidy_frames.pop()) is not None:
            reader.tidy_frame(kept)
    assert stored(store, tracker.match_id) == expected
    assert f"tidied match {tracker.match_id}: 1 fixed, 1 found" in caplog.text
    assert reader.tidied == (tracker.match_id, 1, 1)


def line(text, y):
    return OcrLine(text, 0.99, Region(64, y, 400, 24))


def test_lines_fixed_or_deleted_by_hand_stay_as_they_are(store):
    image = np.zeros((100, 400, 3), np.uint8)
    best = {id(image): [line("[Pip]: Oops", 10), line("[Pip]: hello", 40)]}
    tracker, clock = match(store), [T0 + 5]
    reader = reader_for(store, tracker, best, clock)
    reader.read_frame(T0 + 5, image)
    oops, hello = store.messages(tracker.match_id)
    store.edit_message(oops.id, "Oops!!", T0 + 60)  # fixed by hand
    store.delete_message(hello.id, T0 + 60)
    reader.keep_for_tidy(image)
    reader.tidy_frame(reader.tidy_frames.pop())
    assert [m.text for m in store.messages(tracker.match_id)] == ["Oops!!"]  # hello stays gone
    assert reader.tidied == (tracker.match_id, 0, 0)


def test_the_tidy_up_waits_for_idle_and_pauses_when_a_match_starts(store):
    a, b = np.zeros((100, 400, 3), np.uint8), np.zeros((100, 400, 3), np.uint8)
    best = {id(a): [line("[Pip]: hi", 10)],
            id(b): [line("[Pip]: hi", 10), line("[Pip]: bye", 40)]}  # fmt: skip
    tracker, clock = match(store), [T0 + 5]
    idle = threading.Event()
    reader = reader_for(store, tracker, best, clock, idle=idle.is_set)
    reader.read_frame(T0 + 5, a)
    reader.keep_for_tidy(a)
    clock[0] = T0 + 8
    reader.keep_for_tidy(b)  # light never saw "bye"
    reader.start()
    try:
        time.sleep(0.1)
        assert len(reader.tidy_frames) == 2  # a match runs: hands off
        idle.set()
        _wait(lambda: reader.tidied is not None)
    finally:
        reader.stop()
    assert [(m.ts, m.text) for m in store.messages(tracker.match_id)] == [
        (T0 + 5, "hi"),
        (T0 + 8, "bye"),  # at its real time
    ]


def _wait(done, timeout=10.0):
    end = time.monotonic() + timeout
    while not done():
        assert time.monotonic() < end, "the reader didn't get there in time"
        time.sleep(0.01)


def test_light_repeats_and_pieces_the_best_reader_doesnt_confirm_go(store, caplog):
    """#432: light stored "so please no killing" twice (the opened box) and a piece of it;
    the best reading of the same frames has it once. The rest goes, a line fixed by hand stays."""
    first, opened = np.zeros((100, 400, 3), np.uint8), np.zeros((100, 400, 3), np.uint8)
    best = {id(first): [line("[Pip]: so please no killing", 10)],
            id(opened): [line("[Pip]: so please no killing", 10),
                         line("[Match] PRESS TAB TO CYCLE CHANNELS", 70)]}  # fmt: skip
    tracker, clock = match(store, mode="QUICK PLAY"), [T0 + 5]
    reader = reader_for(store, tracker, best, clock)
    m = tracker.match_id
    real = store.add_message(ts=T0 + 5, channel="match", text="so please no killing",
                             speaker_raw="Pip", match_id=m)  # fmt: skip
    piece = store.add_message(ts=T0 + 6, channel="match", text="so please n", speaker_raw="Pip",
                              match_id=m)  # fmt: skip
    repeat = store.add_message(ts=T0 + 60, channel="match", text="so please no killing",
                               speaker_raw="Pipl", match_id=m)  # fmt: skip
    mine = store.add_message(ts=T0 + 61, channel="match", text="wp", speaker_raw="Pip", match_id=m)
    store.edit_message(mine, "well played", T0 + 70)  # touched by hand: never removed
    reader.keep_for_tidy(first)
    clock[0] = T0 + 60
    reader.keep_for_tidy(opened)
    with caplog.at_level(logging.INFO, logger="yaptracker.reader"):
        while (kept := reader.tidy_frames.pop()) is not None:
            reader.tidy_frame(kept)
    left = {msg.id for msg in store.messages(m)}
    assert real in left and mine in left and piece not in left and repeat not in left
    assert f"tidied match {m}: 1 fixed, 0 found, 2 removed" in caplog.text  # fixed: its reading


def test_the_tidy_up_says_when_it_starts_pauses_and_resumes(store, caplog):
    a, b = np.zeros((100, 400, 3), np.uint8), np.zeros((100, 400, 3), np.uint8)
    best = {id(a): [line("[Pip]: hi", 10)], id(b): [line("[Pip]: hi", 10)]}
    tracker, clock = match(store), [T0 + 5]
    idle = [True]
    reader = reader_for(store, tracker, best, clock, idle=lambda: idle[0])
    reader.keep_for_tidy(a)
    reader.keep_for_tidy(b)
    m = tracker.match_id
    with caplog.at_level(logging.INFO, logger="yaptracker.reader"):
        reader.tidy_frame(reader.tidy_frames.pop())
        idle[0] = False  # the next match starts
        reader._note_tidy_paused()
        reader._note_tidy_paused()  # said once
        idle[0] = True
        reader.tidy_frame(reader.tidy_frames.pop())
    said = [r.getMessage() for r in caplog.records if "tid" in r.getMessage()]
    assert said == [
        f"tidy: match {m} started, 2 frame(s) kept",
        f"tidy: match {m} paused, 1 frame(s) left: a match runs",
        f"tidy: match {m} resumed, 1 frame(s) left",
        f"tidied match {m}: 0 fixed, 1 found, 0 removed (light readings the best reader didn't "
        "confirm: repeats, pieces)",
    ]


LIGHT_139 = Path(__file__).parent / "fixtures" / "dedup" / "light-match-139.json"


def test_match_139_read_light_then_tidied_up_is_the_best_transcript(store):
    """#432's replay: Marv's Quick Play match read live with Windows OCR (repeats, pieces,
    garbled callouts), then tidied up with the best reader, ends with exactly the lines the best
    reader alone stores (the three lines of the first frame share one moment, so only the
    order among them may differ)."""
    from collections import Counter

    frames = json.loads(LIGHT_139.read_text(encoding="utf-8"))["frames"]

    def read(items):
        return [OcrLine(o["text"], o["confidence"], Region(*o["box"])) for o in items]

    images = [np.zeros((8, 8, 3), np.uint8) for _ in frames]  # the fixture has OCR text only
    light_read = {id(im): read(f["light"]) for im, f in zip(images, frames, strict=True)}
    best_read = {id(im): read(f["best"]) for im, f in zip(images, frames, strict=True)}

    best_tracker = match(store, mode="QUICK PLAY")
    best_reader = ChatReader(lambda im: best_read[id(im)], store, best_tracker)
    for im, f in zip(images, frames, strict=True):
        best_reader.read_frame(T0 + f["t"], im)
    best_only = Counter((m.speaker_raw, m.text) for m in store.messages(best_tracker.match_id))
    best_tracker.end_match(T0 + frames[-1]["t"] + 1, "defeat")

    later = T0 + 10_000  # the same match again, read light
    tracker = MatchTracker(store, Pause())
    tracker.capture_alive(later)
    tracker.new_match(later, source="heroselect", mode="QUICK PLAY")
    clock = [later]
    reader = ChatReader(lambda im: light_read[id(im)], store, tracker, clock=lambda: clock[0],
                        min_gap_s=0.0, read_kept=lambda im, mode: best_read[id(im)])  # fmt: skip
    for im, f in zip(images, frames, strict=True):
        clock[0] = later + f["t"]
        reader.read_frame(later + f["t"], im)
        reader.keep_for_tidy(im)
    live = Counter((m.speaker_raw, m.text) for m in store.messages(tracker.match_id))
    assert live != best_only  # light alone: repeats, pieces, garbled callouts
    while (kept := reader.tidy_frames.pop()) is not None:
        reader.tidy_frame(kept)
    tidied = Counter((m.speaker_raw, m.text) for m in store.messages(tracker.match_id))
    assert tidied == best_only


# --- a deleted row keeps its own line out, and nothing else (#874) --------------------------
def tidied_after_delete(store, name, light_text, *frames, hero=None):
    """A light row deleted 5 s into the match, then the tidy-up of `frames`: (seconds, the best
    reader's texts, newest last). -> (the texts shown, the lines the tidy-up counts as found)."""

    def said(text):
        return f"{name} ({hero}): {text}" if hero else f"[{name}]: {text}"

    tracker, clock, best, images = match(store, mode="QUICK PLAY"), [T0], {}, []
    reader = reader_for(store, tracker, best, clock)
    row = store.add_message(ts=T0 + 5, channel="team" if hero else "match", speaker_raw=name,
                            hero=hero, text=light_text, match_id=tracker.match_id)  # fmt: skip
    store.delete_message(row, T0 + 20)
    for t, texts in frames:
        images.append(np.zeros((200, 400, 3), np.uint8))  # kept: id() is the key
        best[id(images[-1])] = [line(said(text), 10 + 30 * n) for n, text in enumerate(texts)]
        clock[0] = T0 + t
        reader.keep_for_tidy(images[-1])
    while (kept := reader.tidy_frames.pop()) is not None:
        reader.tidy_frame(kept)
    return [m.text for m in store.messages(tracker.match_id)], reader.tidied[2]


@pytest.mark.parametrize(
    ("name", "deleted", "found"),
    [
        ("NoodleBonker", "hor noooc", "gg"),
        ("NoodleBonker", "hor nooooooc", "oh no"),
        ("Pip", "hor noooc", "oh no"),  # short lines alike enough even with a short name
        ("NoodleBonker", "gg", "gg wp"),  # one starts the other, still two lines
        ("NoodleBonker", "gg", "ty"),
        ("NoodleBonker", "?", "k"),  # nothing but marks is no reading of a letter
    ],
)
def test_a_deleted_row_isnt_taken_for_another_line_of_the_same_player(store, name, deleted, found):
    """The name counted in the likeness: a long one made any two short lines the same line, and
    the one light reading had missed was never stored."""
    assert tidied_after_delete(store, name, deleted, (8, [found])) == ([found], 1)


@pytest.mark.parametrize(
    ("name", "hero", "deleted", "read"),
    [
        ("Pip", None, "so please no killing", "so please no killing"),
        ("NoodleBonker", None, "so plcase no kiling", "so please no killing"),
        ("NoodleBonker", None, "gg", "GG!"),
        ("NoodleBonker", None, "og", "gg"),  # one letter of two is only 50/100 alike
        ("Pip", "Ana", "I need heallng!", "I need healing!"),
    ],
)
def test_a_deleted_line_read_a_little_differently_stays_gone(store, name, hero, deleted, read):
    assert tidied_after_delete(store, name, deleted, (5, [read]), hero=hero) == ([], 0)


def test_a_deleted_gg_keeps_one_gg_out_not_the_next_one(store):
    assert tidied_after_delete(store, "NoodleBonker", "gg", (5, ["gg"]), (11, ["gg", "gg"])) == (
        ["gg"], 1)  # fmt: skip


def test_the_only_gg_the_best_reader_sees_is_the_deleted_one(store):
    """Up to 15 s later, as before #874: the same words can't be told apart."""
    assert tidied_after_delete(store, "NoodleBonker", "gg", (12, ["gg"])) == ([], 0)


@pytest.mark.parametrize(
    ("deleted", "frames"),
    [
        ("so please no killing", [(5, ["so please"]), (5.5, ["so please no killing"])]),
        ("so please", [(5, ["so please no killing"])]),
        ("gg ez", [(5, ["gg ez noobs"])]),
    ],
)
def test_a_deleted_line_read_cut_once_stays_gone(store, deleted, frames):
    assert tidied_after_delete(store, "NoodleBonker", deleted, *frames) == ([], 0)


@pytest.mark.parametrize(
    ("deleted", "read"),
    [
        # Half the letters read wrong: 55/100 alike, less than the two lines "gg wp" and "gg ez"
        # (60) or a garbage row and "oh no" (57). No likeness tells them apart, and a real line
        # lost is worse than a deleted one that comes back.
        ("og vvp", "gg wp"),
        # A row the AI correction hid, and the best reader reads the fading line as other garbage.
        ("hor noooc", "honev is nol"),
    ],
)
def test_known_cost_a_deleted_row_read_very_differently_comes_back(store, deleted, read):
    """Kept out before #874 when the player's name made up for it."""
    assert tidied_after_delete(store, "NoodleBonker", deleted, (5, [read])) == ([read], 1)


@pytest.mark.parametrize("flagged", [True, False])
def test_the_light_row_of_a_line_wins_over_a_deleted_one_that_isnt_it(store, flagged):
    """The deleted row is more alike, by the name and a "gg" in it, but isn't the line: the light
    row that is gets the best reading and keeps its id, so its picture and translation too."""
    tracker, clock = match(store, mode="QUICK PLAY"), [T0 + 8]
    image = np.zeros((200, 400, 3), np.uint8)
    reader = reader_for(store, tracker, {id(image): [line("[NoodleBonker]: gg", 10)]}, clock)
    deleted, light_row = (
        store.add_message(ts=T0 + t, channel="match", speaker_raw="NoodleBonker", text=text,
                          match_id=tracker.match_id)
        for t, text in ((6, "hor gg"), (8, "qq"))
    )  # fmt: skip
    store.delete_message(deleted, T0 + 7)
    if flagged:
        store.set_flag(light_row, "manual")
    reader.keep_for_tidy(image)
    reader.tidy_frame(reader.tidy_frames.pop())
    assert [(m.id, m.text) for m in store.messages(tracker.match_id)] == [(light_row, "gg")]
