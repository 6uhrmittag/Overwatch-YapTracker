"""Sounds the voice made already (#1024): "good game" by the same voice is the same sound every
time, and making it again costs a second of one core beside the game.

Only in the voice's own process and only in memory: gone when the process ends. Kept before the
volume is applied, so the slider doesn't empty it. Counted on Marv's chat (6,051 typed lines):
the 10 commonest phrases are 30 % of all lines; half of all lines are said only once, and those
only pass through here."""

from collections import OrderedDict

import numpy as np

KEPT_S = 300.0  # seconds of sound kept at most: about 26 MB at 44.1 kHz
LONGEST_S = 6.0  # a longer line is a sentence of its own: it won't come again


def key_of(text: str, lang: str, voice: int, speed: float, steps: int) -> tuple:
    """The same words by the same voice: "GG!" and "gg" are one sound. A question stays one."""
    words = " ".join(text.split()).lower().rstrip(" .!")  # not casefold: "Maßen" isn't "Massen"
    return words, lang.lower(), int(voice), round(float(speed), 2), int(steps)


class Sounds:
    """The newest sounds, the one used longest ago goes first. One thread uses it."""

    def __init__(self, rate: int, kept_s: float = KEPT_S, longest_s: float = LONGEST_S) -> None:
        self._rate, self._most, self._longest = rate, int(kept_s * rate), int(longest_s * rate)
        self._sounds: OrderedDict[tuple, np.ndarray] = OrderedDict()
        self._samples = 0
        self._ahead: dict[tuple, np.ndarray] = {}  # made ahead (#1030): these never go

    def __len__(self) -> int:
        return len(self._sounds)

    def __contains__(self, key: tuple) -> bool:
        return key in self._ahead or key in self._sounds

    def get(self, key: tuple) -> np.ndarray | None:
        sound = self._ahead.get(key)
        if sound is None:
            sound = self._sounds.get(key)
            if sound is None:
                return None
            self._sounds.move_to_end(key)
        return sound.astype(np.float32) / 32767

    def pin(self, key: tuple, pcm: np.ndarray) -> None:
        """A sound made ahead, as it is kept on disk (16 bit): there for good."""
        self._ahead[key] = pcm.astype(np.int16)

    def only(self, keys: set) -> None:
        """A new list of sounds made ahead: the ones it doesn't name are let go."""
        self._ahead = {key: pcm for key, pcm in self._ahead.items() if key in keys}

    def kept(self, key: tuple) -> np.ndarray | None:
        """The sound as it is kept (16 bit), to write it to disk."""
        found = self._ahead.get(key)
        return found if found is not None else self._sounds.get(key)

    @staticmethod
    def pcm(audio: np.ndarray) -> np.ndarray:
        """Whole, not clipped: a peak above 1 is brought down, the loudness is set when it
        plays."""
        loudest = max(1.0, float(np.abs(audio).max())) if len(audio) else 1.0
        return (audio / loudest * 32767).astype(np.int16)

    def put(self, key: tuple, audio: np.ndarray) -> None:
        if not len(audio) or len(audio) > self._longest or key in self:
            return
        self._sounds[key] = self.pcm(audio)
        self._samples += len(audio)
        while self._samples > self._most:
            _, old = self._sounds.popitem(last=False)
            self._samples -= len(old)
