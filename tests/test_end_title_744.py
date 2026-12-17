"""The map from the end screen's title strip (#744): junk after the name, DEFEAT read as
"DEEEAT", accents and digits. Synthetic reads of every map in the game lists, and real reads
(map names and outcome words only) of the 2026-12-10 recording and an end sample."""

import string
import unicodedata

import pytest

from yaptracker import game_lists
from yaptracker.signals import _letters, title_end, title_map

OUTCOMES = {"VICTORY": "victory", "DEFEAT": "defeat", "DEEEAT": "defeat"}
JUNK = ["", " IE MO", "ETOO", " IME SMO", " EAE .", "LEN", " 0"]  # what real reads had after it
MAPS = game_lists.lists()["maps"]


def unaccented(name: str) -> str:
    """As OCR mostly reads the title: upper case, no accents."""
    plain = unicodedata.normalize("NFKD", name.upper())
    return "".join(ch for ch in plain if not unicodedata.combining(ch))


def one_letter_off(shown: str):
    """Every read with one letter lost, added, or read as another letter or digit."""
    signs = string.ascii_uppercase + string.digits
    for i, ch in enumerate(shown):
        yield from (shown[:i] + c + shown[i:] for c in signs)
        if ch.isalnum():
            yield shown[:i] + shown[i + 1 :]
            yield from (shown[:i] + c + shown[i + 1 :] for c in signs if c != ch)
    yield from (shown + c for c in signs)


def test_every_map_is_named_after_every_outcome_with_junk_after_it():
    """But Paris with letters after it: maybe Paraíso with two lost (see below)."""
    for name in MAPS:
        for shown in {name.upper(), unaccented(name)}:  # "PARAÍSO" and "PARAISO"
            for word, outcome in OUTCOMES.items():
                for junk in JUNK:
                    title = f"{word} {shown}{junk}"
                    letters_after = junk.strip(" 0") and name in game_lists._inside_another()
                    expected = None if letters_after else name
                    assert (title_end(title), title_map(title)) == ((True, outcome), expected)


def test_one_wrong_letter_is_the_same_map_or_none_never_another():
    """Each misread with one of the junk tails (or none), the outcome words in turn."""
    words, n = list(OUTCOMES), 0
    for name in MAPS:
        for misread in one_letter_off(unaccented(name)):
            junk, word = JUNK[n % len(JUNK)], words[n % len(words)]
            assert title_map(f"{word} {misread}{junk}") in (name, None), (misread + junk, word)
            n += 1
    assert n > 50_000


def a_few_off(shown: str):
    """Per letter: lost, read as another, one added before it (the letter by place)."""
    for i, ch in enumerate(shown):
        if ch.isalnum():
            other = string.ascii_uppercase[(i + len(shown)) % 26]
            yield shown[:i] + shown[i + 1 :]
            yield shown[:i] + (other if other != ch else "Q") + shown[i + 1 :]
            yield shown[:i] + other + shown[i:]


# Named right before #744, none now: two maps fit ("PARAIS" is Paris with a letter added)
TWO_FIT = {"PARAISNO"}


def test_what_the_whole_read_named_before_is_still_named():
    """Before #744 the title's map was hero select's map_name on the letters after the outcome,
    the whole read at 80. Each misread it named right still is, but for reads two maps fit."""
    named = lost = 0
    for name in MAPS:
        for misread in a_few_off(unaccented(name)):
            for junk in ("", " 0"):  # digits were left out
                text = f"VICTORY {misread}{junk}"
                if game_lists.map_name(_letters(text)[len("VICTORY") :]) == name:
                    named += 1
                    if title_map(text) != name:
                        assert misread in TWO_FIT, (text, title_map(text))
                        lost += 1
    assert named > 3000 and lost == 2 * len(TWO_FIT)


@pytest.mark.parametrize(
    "read, map_name",
    [("VICTORY NEPOL", "Nepal"), ("VICTORY NEPOL 0", "Nepal"), ("VICTORY BUSAM", "Busan"),
     ("VICTORY ILIQS", "Ilios"), ("VICTORY OASIZ", "Oasis"), ("VICTORY SAMOO", "Samoa"),
     ("VICTORY PARIZ", "Paris"), ("VICTORY PETRO", "Petra"), ("DEFEAT DORABO", "Dorado"),
     ("VICTORY EICHANWOLDE", "Eichenwalde"), ("DEFEAT JANKERTAWN", "Junkertown"),
     ("VICTORY PASIS", None)],  # Paris or Oasis
)  # fmt: skip
def test_a_whole_read_with_a_letter_or_two_wrong_still_names_its_map(read, map_name):
    assert title_map(read) == map_name


@pytest.mark.parametrize(
    "read, outcome, map_name",
    [
        ("VICTORY  NePAL IE MO ", "victory", "Nepal"),
        ("DEEEATPARAISOETOO", "defeat", "Paraíso"),
        ("DEEEAT PRAISOETOO", "defeat", "Paraíso"),
        ("DEEEAT RUNASAPLEN", "defeat", "Runasapi"),
        ("VICTORY BUsAN ImE SMO':", "victory", "Busan"),
        ("DEEEAT NEON JUNCTON", "defeat", "Neon Junction"),
        ("DEEEAT cEsPeRAncA O...", "defeat", "Esperança"),
        ("DEEEAT  SHAMBALuMONASTERY ", "defeat", "Shambali Monastery"),
        ("VICTORY ncHenWAldE CO. ", "victory", "Eichenwalde"),
        ("VICtOry  coLossEo .e ", "victory", "Colosseo"),
        # Grímsvötn with two wrong letters of nine (77.8): too far for any map, none
        ("VICTORY cRiMsvouN EAE .", "victory", None),
        # digits in front of the outcome don't count for it, only after it (Route 66)
        ("10 VICTORY NEPAL", "victory", "Nepal"),
        ("1 DRAW KING'S ROW", "draw", "King's Row"),
        ("VICTORY ROUTE 66 E", "victory", "Route 66"),
        ("DEEEAT NEPAL", "defeat", "Nepal"),
        # Paris is in Paraíso: with letters after it, maybe Paraíso with two lost
        ("VICTORY PARIS", "victory", "Paris"),
        ("VICTORY PARISETOO", "victory", None),
        ("VICTORY PARAISOETOO", "victory", "Paraíso"),
    ],
)
def test_real_title_reads(read, outcome, map_name):
    assert (title_end(read), title_map(read)) == ((True, outcome), map_name)


@pytest.mark.parametrize(
    "read",
    ["HEROESEVENTSBATLEPASSSHOPSTORY", "DOLEOUFUE", "REWARPS", "YOU ARE NOW DEATH SPECTATING: ",
     "UNRANKED ATTACK", "DEFEND", "DEFENSE MATRIX", "DEFENT IE MO", "DEFEAD NEPAL",
     "DEFEND KINGS ROW", "DEFENDNEPAL"],
)  # fmt: skip
def test_other_text_at_that_spot_ends_nothing_and_names_no_map(read):
    """Real reads of the title strip with no title up (menus, spectating), and look-alikes: the
    side word DEFEND of hero select, under the strip, is no DEFEAT with a wrong letter."""
    assert (title_end(read), title_map(read)) == ((False, None), None)
