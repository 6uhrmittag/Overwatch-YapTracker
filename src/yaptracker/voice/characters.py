"""Characters of our own (#1033): voices made on the PC from the ten there are. Two of them are
blended, the pitch is moved, and an effect goes on top. Plain numpy, about 0.001 to 0.13 s of
CPU a line.

They are our own: no real voice is cloned or imitated, no game audio goes in, and no voice
carries the name of a hero or an actor (the guardrail "no Blizzard art, logos or fonts" counts
for voices too). A character is named after what it sounds like.

Their ids come after the ten plain voices (0-9), which keep their numbers and their meaning.
Everything here gives the same sound for the same line every time (the noise has fixed seeds):
kept sounds and the phrases made ahead stay right.
"""

from dataclasses import dataclass

import numpy as np

FIRST = 10  # 0-9 are the plain voices


@dataclass(frozen=True)
class Character:
    id: int
    name: str
    mix: tuple[tuple[int, float], ...]  # (plain voice, how much of it)
    speed: float  # times the speed of Settings
    pitch: float  # above 1: higher (and made slower first, so it is as fast in the end)
    effect: str


CHARACTERS = (
    Character(10, "Big knight", ((6, 0.6), (9, 0.4)), 0.91, 0.86, "armor"),
    Character(11, "Little gremlin", ((3, 0.6), (1, 0.4)), 1.18, 1.22, ""),
    Character(12, "Talking machine", ((5, 0.5), (8, 0.5)), 0.91, 0.96, "machine"),
    Character(13, "Old soldier", ((9, 0.6), (7, 0.4)), 1.02, 0.97, "radio"),
    Character(14, "Ghost", ((4, 0.7), (6, 0.3)), 0.86, 0.94, "cave"),
    Character(15, "Pilot", ((0, 0.5), (3, 0.5)), 1.09, 1.1, "cockpit"),
    Character(16, "Healer", ((2, 0.5), (4, 0.5)), 0.91, 1.0, "chapel"),
)
_BY_ID = {character.id: character for character in CHARACTERS}
IDS = tuple(_BY_ID)
QUIET_TAIL = 0.03  # of the peak: an echo's tail below this is cut, with a short fade
FADE_S = 0.03


def of(voice: int) -> Character | None:
    return _BY_ID.get(voice)


def blended(character: Character, styles: np.ndarray) -> np.ndarray:
    """The character's style: its voices' styles, weighted. styles: one row a plain voice."""
    total = sum(share for _, share in character.mix)
    mixed = sum(styles[voice] * share for voice, share in character.mix) / total
    return np.asarray(mixed, np.float32)[None]


def pitched(audio: np.ndarray, pitch: float) -> np.ndarray:
    """Played faster (higher) or slower (lower): the sound was made that much slower or faster
    before, so it lasts as long as it should."""
    if pitch == 1.0 or not len(audio):
        return audio
    at = np.arange(int(len(audio) / pitch)) * pitch
    return np.interp(at, np.arange(len(audio)), audio).astype(np.float32)


def _loudest_at_one(x: np.ndarray) -> np.ndarray:
    return x / max(1e-6, float(np.abs(x).max()))


def _band(x: np.ndarray, rate: int, low: float, high: float) -> np.ndarray:
    """Only what is between low and high (Hz), with soft edges."""
    spectrum = np.fft.rfft(x)
    hz = np.fft.rfftfreq(len(x), 1 / rate)
    keep = 1 / (1 + (low / np.maximum(hz, 1)) ** 6) / (1 + (hz / high) ** 6)
    return np.fft.irfft(spectrum * keep, len(x))


def _radio(x: np.ndarray, rate: int) -> np.ndarray:
    hiss = np.random.default_rng(0).standard_normal(len(x))
    return 0.9 * np.tanh(4 * _loudest_at_one(_band(x, rate, 400, 3000))) + 0.01 * hiss


def _machine(x: np.ndarray, rate: int) -> np.ndarray:
    t = np.arange(len(x)) / rate
    y = 0.55 * x + 0.6 * x * np.sign(np.sin(2 * np.pi * 55 * t))
    delay = int(0.009 * rate)
    if len(y) > delay:
        y[delay:] += 0.5 * y[:-delay].copy()
    return _band(y, rate, 120, 6500)


def _room(x: np.ndarray, rate: int, seconds: float, share: float) -> np.ndarray:
    """An echoing room: the sound plus itself through `seconds` of fading noise."""
    n = int(seconds * rate)
    echo = np.random.default_rng(1).standard_normal(n) * np.exp(-6 * np.arange(n) / n)
    echo /= np.sqrt((echo**2).sum())
    size = len(x) + n
    wet = np.fft.irfft(np.fft.rfft(x, size) * np.fft.rfft(echo, size), size)
    return np.concatenate([x, np.zeros(n)]) + share * wet


def _heavy(x: np.ndarray, rate: int) -> np.ndarray:
    y = _loudest_at_one(x)
    return np.tanh(1.6 * (y + 0.35 * _band(y, rate, 40, 220)))


_EFFECTS = {
    "armor": lambda x, rate: _room(_heavy(x, rate), rate, 0.7, 0.25),
    "machine": _machine,
    "radio": _radio,
    "cave": lambda x, rate: _room(x, rate, 1.4, 0.6),
    "cockpit": lambda x, rate: 0.5 * _radio(x, rate) + 0.6 * _loudest_at_one(x),
    "chapel": lambda x, rate: _room(x, rate, 0.5, 0.15),
}


def dressed(audio: np.ndarray, rate: int, voice: int) -> np.ndarray:
    """A trimmed sound with the character's effect on it, its loudest sample at 1 again. A
    plain voice's sound comes back as it is. After trimming, so an echo's tail isn't cut as
    "silence"; the tail ends where it is too quiet to hear, in a short fade."""
    return dressed_as(audio, rate, of(voice))


def dressed_as(audio: np.ndarray, rate: int, character: Character | None) -> np.ndarray:
    """`dressed` for a character given as it is (a video's voice, #1064)."""
    if character is None or not character.effect or not len(audio):
        return audio
    out = _loudest_at_one(_EFFECTS[character.effect](audio.astype(np.float64), rate))
    loud = np.nonzero(np.abs(out) > QUIET_TAIL)[0]
    fade = int(FADE_S * rate)
    out = out[: min(len(out), loud[-1] + 1 + fade)] if len(loud) else out
    if len(out) > fade:
        out[-fade:] *= np.linspace(1.0, 0.0, fade)
    return out.astype(np.float32)
