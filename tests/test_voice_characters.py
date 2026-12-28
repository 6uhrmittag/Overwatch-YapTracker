"""Our own characters (#1033): blended voices, the pitch moved, an effect on top."""

import json

import numpy as np

from yaptracker import config, paths
from yaptracker.voice import characters
from yaptracker.voice.engine import VOICES, spoken
from yaptracker.voice.service import a_voice, voice_name

RATE = 8000


def speech(seconds: float = 0.5) -> np.ndarray:
    t = np.arange(int(seconds * RATE)) / RATE
    return (np.sin(2 * np.pi * 180 * t) * np.hanning(len(t))).astype(np.float32)


def test_the_ten_voices_keep_their_numbers_and_characters_come_after():
    assert characters.FIRST == VOICES and min(characters.IDS) == VOICES
    assert len(set(characters.IDS)) == len(characters.CHARACTERS) == 7
    for character in characters.CHARACTERS:
        assert all(0 <= voice < VOICES for voice, _ in character.mix)
        assert voice_name(character.id) == character.name and a_voice(character.id) == character.id
    assert voice_name(3) == "Voice 4" and a_voice(3) == 3 and a_voice(23) == 3
    assert characters.of(9) is None


def test_no_voice_is_named_after_a_hero():
    """A character is named after what it sounds like; a hero's name is never in it."""
    from yaptracker import game_lists

    heroes = [name.casefold() for name in game_lists.lists()["heroes"]]
    for character in characters.CHARACTERS:
        assert not any(hero in character.name.casefold() for hero in heroes)


def test_an_effect_is_the_same_sound_every_time_and_a_plain_voice_stays_as_it_is():
    sound = speech()
    assert characters.dressed(sound, RATE, 3) is sound
    for character in characters.CHARACTERS:
        once = characters.dressed(sound, RATE, character.id)
        again = characters.dressed(sound.copy(), RATE, character.id)
        assert np.array_equal(once, again)  # fixed noise: kept sounds stay right
        if character.effect:
            assert not np.array_equal(once[: len(sound)], sound)
            assert abs(float(np.abs(once).max()) - 1.0) < 1e-5
            assert abs(float(once[-1])) < 0.01  # an echo ends in a fade, not in a cut
    cave = characters.dressed(sound, RATE, 14)
    assert len(sound) < len(cave) < len(sound) + 1.4 * RATE  # the echo's quiet end is cut


def test_pitch_moves_the_length_and_the_style_is_a_weighted_mix():
    assert len(characters.pitched(speech(), 1.25)) == int(len(speech()) / 1.25)
    assert characters.pitched(speech(), 1.0) is not None
    styles = np.arange(VOICES * 2, dtype=np.float32).reshape(VOICES, 1, 2)
    knight = characters.CHARACTERS[0]  # 0.6 of voice 7 and 0.4 of voice 10
    assert np.allclose(characters.blended(knight, styles), 0.6 * styles[6] + 0.4 * styles[9])
    assert characters.blended(knight, styles).shape == (1, 1, 2)


class Engine:
    rate = RATE

    def say(self, text, lang, voice, speed, steps):
        return np.concatenate([np.zeros(RATE // 4, np.float32), speech(), np.zeros(RATE // 4)])


def test_a_sound_is_trimmed_first_and_then_gets_its_effect():
    plain = spoken(Engine(), "hello", "en", 3, 1.1, 6)
    ghost = spoken(Engine(), "hello", "en", 14, 1.1, 6)
    assert len(plain) < RATE and len(ghost) > len(plain)  # the echo's tail is kept


def test_characters_can_be_ticked_and_nothing_else_slips_in():
    paths.config_file().parent.mkdir(parents=True, exist_ok=True)
    paths.config_file().write_text(json.dumps({"read_aloud_voices": [2, 12, 16, 17, 99, "3"]}))
    config.forget()
    assert config.read_aloud_voices() == (2, 12, 16)
