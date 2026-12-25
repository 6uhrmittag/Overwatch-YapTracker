"""Overwatch's heroes, maps and queue names (#276), bundled in data/game_lists.json by
tools/refresh_game_lists.py at build time. OCR'd names are matched against them; what matches
nothing is none rather than garbage ("INRONKED ALU9CK"). Never online at runtime."""

import json
import re
import string
import unicodedata
from functools import cache
from pathlib import Path

from rapidfuzz import fuzz, process

LISTS = Path(__file__).parent / "data" / "game_lists.json"
MATCH = 80  # on the letters only: OCR drops spaces ("LIJIANGTOWER") and swaps a letter or two


def display(text: str) -> str:
    """A map or queue name to show: as stored when it's written like a name ("Throne of Anubis"),
    else in words ("KING'S ROW" -> "King's Row"; str.title makes "King'S Row")."""
    return text if text not in (text.upper(), text.lower()) else string.capwords(text.lower())


@cache
def lists() -> dict:
    return json.loads(LISTS.read_text(encoding="utf-8"))


def _letters(text: str) -> str:
    return re.sub(r"[^0-9a-z]", "", text.casefold())


def _best(text: str | None, names: list[str], cutoff: int = MATCH) -> str | None:
    if not text or len(_letters(text)) < 2:
        return None
    keys = {name: _letters(name) for name in names}
    found = process.extractOne(_letters(text), keys, scorer=fuzz.ratio, score_cutoff=cutoff)
    return found[2] if found else None


LOOSE_QUEUE = 70  # a washed-out queue word, after _fold (#537)
LOOSE_MARGIN = 15  # ...and this far ahead of the next queue, so it's never a coin toss
LOOSE_LETTERS = 5


def _fold(text: str) -> str:
    """Overwatch's italic hero-select type: OCR reads its A as O ("INRONKED", #537)."""
    return _letters(text).replace("o", "a")


@cache
def _folded_queues() -> dict[str, str]:
    return {name: _fold(name) for name in lists()["queues"]}


def _candidates(text: str) -> list[str]:
    words = text.split()
    # the queue is the first one or two words; the side ("ATTACK") follows it
    return [" ".join(words[:n]) for n in (2, 1) if len(words) >= n]


def queue(text: str | None) -> str | None:
    """The queue name at the start of hero select's top line ("UINRANKED ATTACK")."""
    for candidate in _candidates(text or ""):
        if found := _best(candidate, lists()["queues"]):
            return found
    return None


def loose_queue(text: str | None) -> str | None:
    """A washed-out queue word on hero select's top line, where queue() finds none: HDR glare
    leaves fragments ("IINRONKE", "UNRANEES") that clearly point at one queue. Real other text
    at that spot (ATTACK, DEFEND, menus) scored at most 62 on Marv's samples."""
    for candidate in _candidates(text or ""):
        if found := queue(candidate):
            return found
        if len(_letters(candidate)) < LOOSE_LETTERS:
            continue
        best = process.extract(_fold(candidate), _folded_queues(), scorer=fuzz.ratio, limit=2)
        if best and best[0][1] >= LOOSE_QUEUE and best[0][1] - best[1][1] >= LOOSE_MARGIN:
            return best[0][2]
    return None


# The queues that start with a U, by what follows the U: "nr" + A (read as H too), "ngew" (#554)
AFTER_U = {"UNRANKED": re.compile(r"nr[ah]"), "UNGEWERTET": re.compile(r"ngew")}


def title_queue(text: str | None) -> str | None:
    """The queue from a read of the title band alone (#554). On a bright map the big white title
    loses its middle and end ("UNRODIAEE", "IINrh EOED", "INRHINR EIL") but keeps its start.
    Overwatch's italic U reads as "II", "JI", "HI", "I" or nothing ("NRHINKEU"): what follows it
    is enough, as no other text at that spot starts so (Marv's 272 samples; a general first-three-
    letters rule would turn "COMPLETE" or "COMBAT" into Competitive, and so would loose_queue's
    fragment match here: it's only for the top line of a full look)."""
    if found := queue(text):
        return found
    letters = _fold(text or "")
    if len(letters) < 3:
        return None
    after_u = letters.lstrip("ijhu")
    return next((name for name, stem in AFTER_U.items() if stem.match(after_u)), None)


def map_name(text: str | None) -> str | None:
    """The map from hero select's bottom line; a sub-map after "·" is left out ("LIJIANG
    TOWER·NIGHT MARKET" -> Lijiang Tower), so is a cut-off word ("NEPAL NE" -> Nepal)."""
    if not text:
        return None
    head = re.split(r"[·•|]", text)[0].strip()
    if found := _best(head, lists()["maps"]):
        return found
    words = head.split()  # OCR may add a stray word or a cut-off one at the end
    for n in range(len(words) - 1, 0, -1):
        if found := _best(" ".join(words[:n]), lists()["maps"]):
            return found
    return None


def plain_letters(text: str) -> str:
    """Lower-case letters and digits, accents folded instead of dropped: "Grímsvötn" ->
    "grimsvotn", as the end screen's title reads it (#744). Hero select keeps _letters."""
    return re.sub(r"[^0-9a-z]", "", unicodedata.normalize("NFKD", text.casefold()))


@cache
def _plain_maps() -> dict[str, str]:
    return {name: plain_letters(name) for name in lists()["maps"]}


TITLE_MATCH = 85  # a map name at the start of the end screen's title, junk after it (#744)
SHORT_NAME = 5  # letters: a name this short never fits with a letter lost ("PARA" isn't Paris)
LOST_LETTERS = 2  # another map's name this much longer may be it with letters lost


@cache
def _inside_another() -> frozenset[str]:
    """Maps whose letters lie in order in another map's name at most LOST_LETTERS longer: Paris
    in Paraíso. Read with junk after it, it may be the other one with letters lost (#744)."""

    def inside(short: str, long: str) -> bool:
        letters = iter(long)
        return all(ch in letters for ch in short)

    maps = _plain_maps()
    return frozenset(
        name
        for name, own in maps.items()
        for other in maps.values()
        if 0 < len(other) - len(own) <= LOST_LETTERS and inside(own, other)
    )


def map_at_start(text: str | None) -> str | None:
    """The map a read starts with, whatever junk follows: the end screen's title reads "NEPAL IE
    MO", "PARAISOETOO", "BUSAN IME SMO" after the outcome (#744). Each name is compared with the
    read's start at its own length and one letter more or less (a letter lost or added); the
    best fit wins, unless another map fits too: at its own length ("PARISO..." is Paris and
    junk, or Paraíso with a letter lost), or at all when the best isn't exact ("PARAIS" is
    Paris with a letter added, or Paraíso with one lost). Then it's none: never a wrong map for
    one letter lost, added or misread (tests/test_end_title_744.py).

    An exact name inside a slightly longer one (_inside_another) counts only with nothing but
    digits after it: "PARISETOO" is Paris and junk, or Paraíso with two letters lost.

    Nothing fits at the start: the whole read, digits left out, at MATCH, as before #744 ("NEPOL",
    "EICHANWOLDE"); none when two maps get there ("PASIS": Paris or Oasis)."""
    key = plain_letters(text or "")
    fits: dict[str, float] = {}
    whole: dict[str, float] = {}
    for name, own in _plain_maps().items():
        size = len(own)
        low = size - 1 if size > SHORT_NAME else size
        scores = {n: fuzz.ratio(key[:n], own) for n in range(low, size + 2)}
        fits[name], whole[name] = max(scores.values()), scores[size]
    best = max(fits, key=lambda name: (fits[name], len(_plain_maps()[name])))
    if fits[best] < TITLE_MATCH:
        read = re.sub(r"\d", "", key)
        close = [name for name, own in _plain_maps().items() if fuzz.ratio(read, own) >= MATCH]
        return close[0] if len(close) == 1 else None
    after = key[len(_plain_maps()[best]) :]
    if fits[best] == 100 and best in _inside_another() and after and not after.isdigit():
        return None
    others = (whole[name] if fits[best] == 100 else fits[name] for name in fits if name != best)
    return None if max(others) >= TITLE_MATCH else best  # two maps fit: no guess


def hero(text: str | None) -> str | None:
    """A hero name from a comms-wheel line, e.g. "Zenyata" -> Zenyatta; None if unknown."""
    return _best(text, lists()["heroes"])


HERO_LIKE = 65  # the brackets after a name hold a hero, a letter or two misread (#887)


def hero_like(text: str | None) -> bool:
    """Loosely a hero's name: "Mel" for Mei, "Echa" for Echo, which hero() doesn't take (one
    wrong letter of three is too many for it). Three letters at least, so "(l)", "(xD)" and
    "(o_o)" are never one. Only to tell a comms-wheel line from typed text with brackets."""
    return len(_letters(text or "")) >= 3 and _best(text, lists()["heroes"], HERO_LIKE) is not None


def map_type(name: str | None) -> frozenset[str]:
    """The map's types ("escort", "hybrid", "control"...) as the API names them (#364); empty
    for a map the lists don't know. `name` as map_name() returns it."""
    return frozenset(lists().get("map_types", {}).get(name or "", ()))
