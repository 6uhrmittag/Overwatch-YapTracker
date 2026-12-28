"""Which lines may go to an online voice (#1032, #1053): only one without a name in it.

Everything here errs to the PC's side: a line that only might hold a name stays on the PC,
where the local voice speaks it. Nothing is lost by that but an online voice for one line.

- `shape`: the line looks like more than one person's words, or holds a name by its shape,
  whoever is known: a BattleTag, a handle, brackets or a speaker's colon (another row glued
  in), a phrase of the game's own rows. Asked of the text as it is stored.
- `Names`: every name the app has, compared in ways that forgive what people and the reader
  do to a name: case, digits and signs, repeated letters, accents and umlauts ("Jäger" =
  "jager" = "jaeger"), l for I, digits typed for letters ("K1ng" = "king"), a name typed in
  two words or two words in one, and a slip in a longer name.

What it can't know: a nickname nobody ever had as a name, and a short name misspelled.
"""

import re
import unicodedata
from collections.abc import Iterable

from rapidfuzz import fuzz, process
from rapidfuzz.distance import OSA  # a swapped pair of letters is one slip

from yaptracker import ai_correct, auto_translate, glyphs
from yaptracker.yapped import word_key

WHOLE_NAME = 5  # from this many letters on, a name is also looked for inside words
LONG_NAME = 8  # from here on two slips are forgiven, and one in a name that stands inside
INSIDE = 88  # rapidfuzz partial_ratio: a long name with a slip inside other letters
NEIGHBOURS = 3  # so many words in a row may be one name ("mr x", "pixel pan da")
NOBODY = {"you"}  # a row read as "You": no name, and "thank you" would never go online
_PLAIN = {"ä": "a", "ö": "o", "ü": "u", "ß": "ss", "ø": "o", "ł": "l", "æ": "ae", "œ": "oe",
          "đ": "d", "ð": "d", "þ": "th", "ı": "i"}  # fmt: skip
_LETTERS = str.maketrans(_PLAIN)  # letters that have no accent to take off
_SPELLED = re.compile(r"([aou])e")  # "jaeger": an umlaut typed without its dots
_DIGITS = str.maketrans("013457", "oleast")  # "K1ng", "T0m", "L33t": digits read as letters
_EDGE_DIGITS = re.compile(r"^\d+|\d+$")  # "K1ng77": the number at its end is no letter

_TAG = re.compile(r"\S\s*#\s*[\dIlOo]{3,}")  # Name#12345, also "Name #1234", "Name#I234"
_HANDLE = re.compile(r"@\s?\w")  # @somebody
# "Name:", "(Hero):", also "Name : hi" as the reader spaces it; ":)" and ":3" are neither
_SPEAKER = re.compile(r"[\w)\]][:：;]|[\w)\]]\s+[:：;]\s")
_WHEEL = re.compile(r"\w\s*\([^()]+\)")  # "Name (Hero) Hello!": a wheel line without its colon
_GAME_ROW = re.compile(
    r"\bendorsed\b|\bstarted (?:playing|spectating)\b|\bstopped playing\b|\bswitched to\b"
    r"|\bl?eft the (?:game|group)\b|\bjoined the (?:game|group)\b|\bjoined a group\b"
    r"|\bis now (?:online|offline|the group leader)\b|\binvited (?:you|to the group)\b"
    r"|\b(?:accepted|declined) your\b|\bwants to stay as a team\b|\bplaying overwatch\b"
    r"|\(was \w|\bwants to stop\b",
    re.IGNORECASE,
)


def _letters(text: str) -> str:
    """Casefolded, without accents, special letters as plain ones; everything else stays."""
    text = unicodedata.normalize("NFKD", text.casefold().translate(_LETTERS))
    return "".join(ch for ch in text if not unicodedata.combining(ch))


def _forms(letters: str) -> tuple[str, str]:
    """Letters as one way to write them, in two orders: repeats collapsed, an umlaut spelled
    out as the plain letter, l for i (the reader mixes I and l). Collapsing first keeps
    "Lili" apart from "l"; l for i first makes "BiII", "blll" and "Bill" one."""
    late = _SPELLED.sub(r"\1", word_key(letters)).replace("i", "l")
    early = _SPELLED.sub(r"\1", word_key(letters.replace("i", "l")))
    return late, early


def _words(text: str) -> list[str]:
    """The text's words as plain letters, split at everything that is no letter."""
    return "".join(ch if ch.isalpha() else " " for ch in _letters(text)).split()


def key(name: str) -> str:
    """A name in one piece ("Pixel Panda" = "pixel_panda99"), in the first of its forms."""
    return _forms("".join(_words(name)))[0]


def _ways(text: str) -> tuple[str, ...]:
    """A name or typed text with its digits dropped ("panda99"), read as letters ("K1ng"),
    and read as letters but for a number at its edges ("K1ng77")."""
    inner = " ".join(_EDGE_DIGITS.sub("", word).translate(_DIGITS) for word in text.split())
    return text, text.translate(_DIGITS), inner


def keys(name: str) -> set[str]:
    """Every key of a name or of one typed word. Never ""."""
    return {form for way in _ways(name) for form in _forms("".join(_words(way)))} - {""}


def raw(text: str) -> str:
    """Letters and digits as typed, casefolded: for names that have no other key ("Zzz",
    "69", "Lili" would all collapse to one letter or nothing)."""
    return "".join(ch for ch in text.casefold() if ch.isalnum())


def shape(text: str) -> str:
    """Why this stored text never goes online whatever names are known, or ""."""
    text = glyphs.unnamed(text or "")  # an icon's tag has brackets and is nobody
    if _TAG.search(text):
        return "a BattleTag in it"
    if _HANDLE.search(text):
        return "a handle in it"
    plain = " ".join(text.replace(glyphs.GLYPH, " ").split())
    if _GAME_ROW.search(plain) or auto_translate.outgoing(text) != plain:
        return "a game row glued on"
    if ("[" in text or "]" in text or ai_correct.two_lines(text) or _SPEAKER.search(text)
            or _WHEEL.search(text)):  # fmt: skip
        return "two people's lines in one"
    return ""


class Names:
    """The known names. `add` any time; `clear` asks whether a text has none."""

    def __init__(self, names: Iterable[str] = ()) -> None:
        self._keys: set[str] = set()
        self._raw: set[str] = set()  # as typed: also the names without any other key
        self._mid: list[str] = []  # keys of 5 to 7 letters: one slip
        self._long: list[str] = []  # 8 and more: two slips, and looked for inside
        self._unspaced: list[str] = []  # in a script without spaces: looked for inside
        self._typed_long: list[str] = []  # as typed, 5 and more: inside ("xXbobbyXx")
        self.add(names)

    def add(self, names: Iterable[str]) -> None:
        for name in names:
            typed = raw(name or "")
            if typed in NOBODY or not typed:
                continue
            found = {k for k in keys(name) if len(k) >= 2 and k not in NOBODY}
            if len(typed) >= 2 and typed not in self._raw:  # one letter or digit: nobody
                self._raw.add(typed)
                if len(typed) >= WHOLE_NAME:  # its key may be shorter: "Bobby" is "boby"
                    self._typed_long.append(typed)
            for k in found - self._keys:
                self._keys.add(k)
                if any(ord(ch) > 0x24F for ch in k):
                    self._unspaced.append(k)
                if len(k) >= LONG_NAME:
                    self._long.append(k)
                elif len(k) >= WHOLE_NAME:
                    self._mid.append(k)

    def __len__(self) -> int:
        return len(self._keys | self._raw)

    def clear(self, text: str) -> bool:
        """True: no known name in the text. Not as a word between any signs ("ana/kiri",
        "marv,pls", "name's", "@name99"), not as typed with its signs and digits ("k1ng",
        "mr_x"), not in two or three words ("mr x"), not a longer name inside or across words
        ("xXnameXx", "pixel panda"), and not a longer one with a slip in it."""
        typed = {raw(word) for word in text.split()}
        typed |= {raw(word) for word in re.split(r"[^\w]+|_", text)}
        if typed & self._raw:
            return False
        if any(name in raw(text) for name in self._typed_long):
            return False
        words: set[str] = set()
        wholes: set[str] = set()
        for way in _ways(text):
            parts = _words(way)
            for n in range(1, NEIGHBOURS + 1):  # each word, and neighbours as one: joined
                for i in range(len(parts) - n + 1):  # before collapsing ("dr rex" = "DrRex")
                    words.update(_forms("".join(parts[i : i + n])))
            wholes.update(_forms("".join(parts)))
            for word in way.split():  # as typed between spaces: "mr_x" is one word
                words.update(_forms("".join(_words(word))))
        words |= {word[:-1] for word in words if word.endswith("s")}
        words.discard("")
        if words & self._keys:
            return False
        for whole in wholes:
            if any(name in whole for name in self._long + self._mid + self._unspaced):
                return False
            if self._long and process.extractOne(
                    whole, self._long, scorer=fuzz.partial_ratio, score_cutoff=INSIDE):  # fmt: skip
                return False
        for word in words:
            if len(word) < WHOLE_NAME - 1:  # "kettl" is "ketl": a letter short of a name
                continue
            if self._mid and process.extractOne(
                    word, self._mid, scorer=OSA.distance, score_cutoff=1):  # fmt: skip
                return False
            if self._long and process.extractOne(
                    word, self._long, scorer=OSA.distance, score_cutoff=2):  # fmt: skip
                return False
        return True
