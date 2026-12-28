"""Voice fits the hero (#1050): who plays what, and which character that brings."""

from types import SimpleNamespace

from yaptracker import game_lists
from yaptracker.voice import characters, heroes
from yaptracker.voice.heroes import Heroes


def callout(who, hero, ts=1.0, match=1):
    return SimpleNamespace(match_id=match, hero=hero, speaker_raw=who, channel="team",
                           text="Group up!", ts=ts)  # fmt: skip


def system(text, ts=1.0, match=1):
    return SimpleNamespace(match_id=match, hero=None, speaker_raw=None, channel="system",
                           text=text, ts=ts)  # fmt: skip


def test_the_table_names_real_heroes_and_real_characters_and_no_hero_twice():
    known = set(game_lists.lists()["heroes"])
    named = [hero for line in heroes._KINDS.values() for hero in line.split("|")]
    assert set(named) <= known and len(named) == len(set(named))
    assert set(heroes.CHARACTER.values()) == set(characters.IDS) == set(heroes.USED)
    assert heroes.character("Reinhardt") == heroes.KNIGHT and heroes.character("Bastion") == 12
    assert heroes.character("Hanzo") is None  # not in the table: the normal voice
    assert heroes.character("A hero of next season") is None and heroes.character(None) is None
    # no character carries a hero's name
    assert not {c.name.casefold() for c in characters.CHARACTERS} & {h.casefold() for h in known}


def test_a_hero_is_known_from_a_callout_and_from_a_switch():
    who = Heroes()
    assert who.hero("Noodle", 1) is None
    who.note(callout("Noodle", "Mercy"))
    assert who.hero("Noodle", 1) == "Mercy" and who.hero("Noodlee", 1) == "Mercy"  # a reading slip
    assert who.hero("Somebody", 1) is None
    who.note(system("Noodle switched to Reinhardt (was Mercy).", ts=2.0))
    assert who.hero("Noodle", 1) == "Reinhardt"
    who.note(system("Lena switched to Ashe (was Sierra).", ts=3.0))  # never said a word before
    assert who.hero("Lena", 1) == "Ashe"
    who.note(system("Noodle left the game.", ts=4.0))
    assert who.hero("Noodle", 1) == "Reinhardt"


def test_one_misread_hero_changes_nothing_and_a_second_callout_does():
    who = Heroes()
    who.note(callout("Noodle", "Mercy", ts=1.0))
    who.note(callout("Noodle", "Mei", ts=2.0))  # read wrong once
    assert who.hero("Noodle", 1) == "Mercy"
    who.note(callout("Noodle", "Mercy", ts=3.0))
    who.note(callout("Noodle", "Mei", ts=4.0))  # again, but not twice in a row
    assert who.hero("Noodle", 1) == "Mercy"
    who.note(callout("Noodle", "Tracer", ts=5.0))
    who.note(callout("Noodle", "Tracer", ts=6.0))  # they switched, and the switch line was missed
    assert who.hero("Noodle", 1) == "Tracer"
    who.note(callout("Noodle", "Not a hero", ts=7.0))
    assert who.hero("Noodle", 1) == "Tracer"


def test_a_line_read_late_and_another_match_dont_count():
    who = Heroes()
    who.note(system("Noodle switched to Reinhardt (was Mercy).", ts=10.0))
    who.note(system("Noodle switched to Mercy (was Ana).", ts=5.0))  # the tidy-up's re-read
    assert who.hero("Noodle", 1) == "Reinhardt"
    who.note(callout("Lena", "Ana", ts=20.0, match=2))  # the next match: everybody picks anew
    assert who.hero("Noodle", 2) is None and who.hero("Lena", 2) == "Ana"
    who.note(callout("Noodle", "Mercy", ts=21.0, match=2))
    who.note(system("Lena switched to Mei (was Ana).", ts=8.0, match=1))  # match 1, read late
    assert who.hero("Noodle", 2) == "Mercy" and who.hero("Lena", 2) == "Ana"  # nothing forgotten
    assert who.hero("Noodle", 1) == "Reinhardt" and who.hero("Lena", 1) == "Mei"
    for match in range(3, 3 + heroes.MATCHES):
        who.note(callout("Somebody", "Ana", match=match))
    assert who.hero("Noodle", 1) is None and len(who._matches) == heroes.MATCHES
