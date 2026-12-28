"""Which lines may go to an online voice (#1032, #1053): only one without a name in it.

Everything here errs to the PC's side: a line that only might hold a name stays on the PC,
where the local voice speaks it. Nothing is lost by that but an online voice for one line.

- `shape`: the line looks like more than one person's words, whoever is known: a BattleTag,
  another speaker's row glued in, a game row glued on. Asked of the text as it is stored.
- `Names`: every name the app has, as keys that forgive what people and the reader do to a
  name: case, digits and signs, repeated letters, accents and umlauts ("Jäger" = "jager" =
  "jaeger"), l for I, digits typed for letters ("K1ng" = "king"), and a slip or two in a
  longer name.
"""

import re
import unicodedata
from collections.abc import Iterable

from rapidfuzz import fuzz, process

from yaptracker import ai_correct, auto_translate, glyphs
from yaptracker.yapped import word_key

WHOLE_NAME = 5  # from this many letters on, a name is also looked for inside words
NEAR_NAME = 85  # rapidfuzz ratio, as identity.MATCH: "moonpebble" is "MoonPebbIe"
NOBODY = {"you"}  # a row read as "You": no name, and "thank you" would never go online
_TAG = re.compile(r"\S#\d{3,}")  # Name#12345: a name and an id by its shape alone
_UMLAUTS = str.maketrans({"ä": "a", "ö": "o", "ü": "u", "ß": "ss"})
_SPELLED = re.compile(r"([aou])e")  # "jaeger": an umlaut typed without its dots
_DIGITS = str.maketrans("013457", "oleast")  # "K1ng", "T0m", "L33t": digits read as letters


def fold(text: str) -> str:
    """Letters and spaces only, as one way to write them: no case, no accents, umlauts typed
    either way, l for i (the reader mixes I and l), repeats collapsed word by word."""
    text = unicodedata.normalize("NFKD", text.casefold().translate(_UMLAUTS))
    text = "".join(ch if ch.isalpha() else " " for ch in text if not unicodedata.combining(ch))
    words = (word_key(_SPELLED.sub(r"\1", word).replace("i", "l")) for word in text.split())
    return " ".join(words)


def key(name: str) -> str:
    """A name as it is compared: `fold`, in one piece ("Pixel Panda" = "pixel_panda99")."""
    return word_key(fold(name).replace(" ", ""))


def keys(name: str) -> set[str]:
    """Every way a name or a typed word counts: with its digits dropped ("panda99" is
    "panda") and with them read as letters ("K1ng" is "king"). Never ""."""
    return {key(name), key(name.translate(_DIGITS))} - {""}


def shape(text: str) -> str:
    """Why this stored text never goes online whatever names are known, or ""."""
    if _TAG.search(text or ""):
        return "a BattleTag in it"
    if ai_correct.two_lines(text or ""):
        return "two people's lines in one"
    plain = " ".join(glyphs.unnamed(text or "").replace(glyphs.GLYPH, " ").split())
    if auto_translate.outgoing(text or "") != plain:
        return "a game row glued on"
    return ""


class Names:
    """The known names as keys. `add` any time; `clear` asks whether a text has none."""

    def __init__(self, names: Iterable[str] = ()) -> None:
        self._keys: set[str] = set()
        self._long: list[str] = []
        self.add(names)

    def add(self, names: Iterable[str]) -> None:
        for name in names:
            for found in keys(name or ""):
                # one letter names nobody; "you" is nobody
                if len(found) < 2 or found in NOBODY or found in self._keys:
                    continue
                self._keys.add(found)
                if len(found) >= WHOLE_NAME:
                    self._long.append(found)

    def __len__(self) -> int:
        return len(self._keys)

    def clear(self, text: str) -> bool:
        """True: no known name in the text. Not as a word between any signs ("ana/kiri",
        "marv,pls", "name's", "@name99"), not as a whole typed word with its signs and
        digits ("k1ng", "mr_x"), not a longer name inside or across words ("xXnameXx",
        "pixel panda"), and not one with a slip in it."""
        words = set(fold(text).split()) | set(fold(text.translate(_DIGITS)).split())
        for typed in text.split():  # as it was typed, between spaces: "mr_x" is one word
            words |= keys(typed)
        words |= {word[:-1] for word in words if word.endswith("s")}
        if words & self._keys:
            return False
        for way in (text, text.translate(_DIGITS)):
            whole = word_key("".join(fold(way).split()))
            if any(name in whole for name in self._long):
                return False
        for word in words:
            if len(word) >= WHOLE_NAME and process.extractOne(
                    word, self._long, scorer=fuzz.ratio, score_cutoff=NEAR_NAME):  # fmt: skip
                return False
        return True
