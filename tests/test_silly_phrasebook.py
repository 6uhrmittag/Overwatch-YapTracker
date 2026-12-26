"""Pocket phrasebook (#908): only sure languages you don't read, for 2 minutes in a match."""

import pytest

from silly_rig import DUO
from yaptracker import config, runtime
from yaptracker.silly import phrasebook


@pytest.mark.parametrize(
    "text, code",
    [
        ("hola de donde eres", "ES"),
        ("merci pour les soins", "FR"),
        ("obrigado mano", "PT"),
        ("grazie ragazzi", "IT"),
        ("siema gramy dobrze", "PL"),
        ("bedankt jullie", "NL"),
        ("wir spielen zusammen", "DE"),
        ("selam kanka", "TR"),
        ("we are the best", "EN"),
        ("hola", None),  # one short word is no language
        ("que vamos", None),  # Spanish or Portuguese?
        ("gg wp", None),
        ("", None),
    ],
)
def test_two_sure_words(text, code):
    assert phrasebook.spoken(text) == code


def test_a_translation_knows_better_and_what_you_read_is_left_out(rig):
    rig.start()
    line = rig.say("tortillaTank", "vale")
    lab = rig.lab("phrasebook")
    assert phrasebook.newest(lab.typed, {"EN"}) is None
    rig.store.set_translation(line, "ok", "PT-BR", "EN")
    lab = rig.lab("phrasebook")
    assert phrasebook.newest(lab.typed, {"EN"}) == ("PT", "tortillaTank")
    assert phrasebook.newest(lab.typed, {"EN", "PT"}) is None


def test_every_language_has_three_phrases():
    for name, *phrases in phrasebook.PHRASES.values():
        assert name and len(phrases) == 3 and all(len(p) == 2 for p in phrases)


async def test_it_opens_for_a_stranger_only(rig):
    rig.start()
    rig.say(DUO, "hola de donde eres", ago=5)
    rig.say("Bapricot", "hola de donde eres", ago=130)
    async with rig.live("phrasebook") as user:
        await user.should_see(phrasebook.WAITING)
        rig.say("tortillaTank", "hola de donde eres", ago=0)
        await user.should_see("muchas gracias", retries=60)
        await user.should_see("Spanish")


async def test_not_for_a_language_you_read(rig):
    config.save_read_languages({"EN", "ES"})
    rig.start()
    rig.say("tortillaTank", "hola de donde eres", ago=5)
    async with rig.live("phrasebook") as user:
        await user.should_see(phrasebook.WAITING)


@pytest.mark.parametrize("outcome", ["victory", "defeat"])
async def test_shut_after_the_match_whatever_the_result(rig, outcome):
    rig.start()
    rig.say("tortillaTank", "hola de donde eres", ago=5)
    rig.end(outcome)
    async with rig.live("phrasebook") as user:
        await user.should_see(phrasebook.WAITING)


async def test_it_says_so_when_chat_is_read_after_the_match(rig, monkeypatch):
    class Reading:
        def chosen(self):
            return "after"

        def now(self):
            return "after"

    monkeypatch.setattr(runtime, "reading", Reading())
    rig.start()
    async with rig.live("phrasebook") as user:
        await user.should_see(phrasebook.LATER)
