"""Words a reader may not know (#665): which English lines go out for a plain version."""

import logging
from types import SimpleNamespace

import pytest

from yaptracker import slang
from yaptracker.auto_translate import AutoTranslate, _to_send
from yaptracker.store.repo import Store
from yaptracker.translate import Translation

READ = {"EN", "DE"}


@pytest.mark.parametrize(
    ("line", "words"),
    [
        ("Gg mandem styll", ["mandem", "styll"]),  # Marv's and Void's evening (#665)
        ("Ahlie sooooo active", ["ahlie"]),  # stretched "sooooo" is "so"
        ("wagwan bruv u good", ["wagwan", "bruv"]),  # "u" everybody knows
        ("dat ana is peng innit", ["dat", "peng", "innit"]),
        ("no cap this lobby bussin", ["bussin"]),
        ("skibidi rizz ohio gyatt", ["skibidi", "rizz", "gyatt"]),  # Ohio is a place
        ("arvo games are always cooked", ["arvo"]),  # not from the Australian lists
        ("yeet him off the map", ["yeet"]),  # not "yet": only stretched words are shortened
    ],
)
def test_slang_words_are_found(line, words):
    assert slang.unknown(line) == words


@pytest.mark.parametrize(
    "line",
    [
        "gg wp everyone",
        "who wants to swap to tank?",
        "omg that ult was insane",
        "ana diff tbh",  # gaming terms
        "tracer come heereee I have cookies",  # stretched letters
        "hahahah jajaja xDDD lool",  # laughing
        "Thanks! [icon:thumbs-up]",  # a game icon's name
        "lucio speed boost on kings row",  # heroes and maps, also without accents
        "bro that was some fucking shit lmao",  # every chat has these
        "naah yepp",  # stretched chat words
        "how naïve of me",  # an English word with an accent
    ],
)
def test_plain_lines_have_no_unknown_words(line):
    assert slang.unknown(line) == []


def test_names_in_the_chat_are_no_slang():
    names = slang.name_words(["Tw1gs", "snugglebuggo", None])
    assert slang.unknown("snugglebuggo carried us", names) == []
    assert slang.unknown("snugglebuggo carried us") == ["snugglebuggo"]


def test_the_word_list_is_bundled_with_its_licence():
    words = slang.english()
    assert len(words) > 50_000 and {"the", "reckon", "dont", "colour", "color"} <= words
    assert not {"mandem", "innit", "arvo"} & words
    licence = slang.resources.files("yaptracker").joinpath("data", "words_en-LICENSE.txt")
    assert "Kevin Atkinson" in licence.read_text(encoding="utf-8")


def _line(text, **more):
    fields = {"channel": "match", "hero": None, "role": None, "translation": None,
              "translation_from": None, "speaker_raw": "Kettle", "text": text} | more  # fmt: skip
    return SimpleNamespace(**fields)


def test_english_slang_goes_out_only_for_the_ai():
    lines = [_line("you are so peng innit"), _line("can we group up please"),
             _line("alter der tank pennt heute"), _line("que pasa con el tanque")]  # fmt: skip
    assert _to_send(lines, READ) == ([lines[3]], 0)  # DeepL: as before
    assert _to_send(lines, READ, plain=True) == ([lines[0], lines[3]], 1)  # not German lines
    french = _line("merci beaucoup les amis bonne chance")  # French read too: no slang check
    assert _to_send([french], {"EN", "DE", "FR"}, plain=True) == ([], 0)


class Echo:
    """A translator that says every line is English: nothing to translate."""

    def __init__(self):
        self.sent = []

    def usage(self, ask=True):
        return None

    def translate_many(self, texts, context=None):
        self.sent += texts
        return [Translation(t, "English", code="EN") for t in texts]


@pytest.fixture
def store(tmp_path):
    s = Store.open(tmp_path / "yaptracker.db", tmp_path / "backups")
    yield s
    s.close()


def test_the_evening_log_counts_the_lines_sent_for_slang(store, caplog):
    caplog.set_level(logging.INFO, "yaptracker.auto_translate")
    echo, day = Echo(), {"now": "2026-11-29"}
    auto = AutoTranslate(lambda: store, lambda: echo, lambda: True, lambda: READ,
                         plain=lambda: True, today=lambda: day["now"])  # fmt: skip
    auto.step()  # just switched on
    # "Gg mandem styll" has no English word the local check knows: it was always sent
    for text in ("Gg mandem styll", "can we group up please", "you are so peng innit",
                 "this lobby is bussin no cap"):  # fmt: skip
        store.add_message(ts=1.0, channel="match", text=text, speaker_raw="Kettle")
    auto.step()
    assert echo.sent == ["Gg mandem styll", "you are so peng innit", "this lobby is bussin no cap"]
    assert "2 English line(s) sent for words you may not know (2 today)" in caplog.text
    day["now"] = "2026-11-30"
    store.add_message(ts=2.0, channel="match", text="you allow it fam", speaker_raw="Kettle")
    auto.step()
    assert "1 English line(s) sent for words you may not know (1 today)" in caplog.text
