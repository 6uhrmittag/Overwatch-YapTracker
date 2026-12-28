"""An online line on its way to the loudspeaker (#1032, #1052), in the voice's own process.

OpenRouter sends a line's sound in pieces (voice/online.py). They are read as fast as they come
on a thread of their own, so the answer never waits in the network while the line before still
sounds, and played from memory as far as they are there (voice/stream.py). A line that came
whole is kept for its model and voice: said again, it costs nothing and is there at once.

In front of the line goes its name ("Noodle says"), made by the PC's voice: a name never leaves
the PC. It is brought to the line's rate and loudness here.
"""

import threading
from collections import OrderedDict
from collections.abc import Callable, Iterator

import numpy as np

from yaptracker.voice import cache

KEPT_S = 300.0  # seconds of online sound kept at most: about 14 MB at 24 kHz
LONGEST_S = 6.0  # a longer line is a sentence of its own: it won't come again (as cache.py)
GAP_S = 0.12  # between the name and its line (engine.GAP_S)
KNEE = 0.8  # of full scale: what goes above it is bent, never cut
LETTER_S = 0.07  # a letter of a line sounds about this long: a guess until the line is all there


def louder(pcm: bytes, gain: float) -> bytes:
    """16 bit samples times `gain`. A voice's gain comes from its loudest sample lines
    (online.Voice), and a line can be louder than those were: what would go past full scale is
    bent towards it above KNEE instead of cut flat, which would crackle."""
    sound = np.frombuffer(pcm, "<i2").astype(np.float32) * (gain / 32768.0)
    level = np.abs(sound)
    over = level > KNEE
    if over.any():
        bent = KNEE + (1 - KNEE) * np.tanh((level[over] - KNEE) / (1 - KNEE))
        sound[over] = np.sign(sound[over]) * bent
    return (sound * 32767.0).astype("<i2").tobytes()


def at_rate(audio: np.ndarray, rate: int, new: int) -> np.ndarray:
    """A sound at another rate: the name the PC's voice made (44.1 kHz) for an online line
    (24 kHz). Through its spectrum, so nothing above the new rate's reach folds back as noise."""
    if rate == new or not len(audio):
        return audio.astype(np.float32)
    size = round(len(audio) * new / rate)
    spectrum = np.fft.rfft(audio)[: size // 2 + 1]
    return (np.fft.irfft(spectrum, size) * (size / len(audio))).astype(np.float32)


def name_pcm(name: np.ndarray, rate: int, new: int, loudness: float) -> bytes:
    """A name as engine.spoken gives it (its loudest sample at 1), ready to go in front of an
    online line: at the line's rate, `loudness` of full scale, the gap behind it."""
    sound = np.clip(at_rate(name, rate, new) * loudness, -1.0, 1.0)
    return (sound * 32767.0).astype("<i2").tobytes() + bytes(2 * int(GAP_S * new))


def key_of(model: str, voice: str, text: str, speed: float) -> tuple:
    """The same words by the same online voice ("GG!" and "gg" are one sound, as cache.py)."""
    return model, voice, cache.key_of(text, "", 0, speed, 0)[0], round(float(speed), 2)


class Kept:
    """Online lines that came whole, as they came (16 bit, before the volume): the newest, the
    one used longest ago goes first. Asked from two threads."""

    def __init__(self, kept_s: float = KEPT_S, longest_s: float = LONGEST_S) -> None:
        self._most, self._longest = kept_s, longest_s
        self._lock = threading.Lock()
        self._sounds: OrderedDict[tuple, tuple[int, bytes]] = OrderedDict()
        self._seconds = 0.0

    def get(self, key: tuple) -> tuple[int, bytes] | None:
        with self._lock:
            found = self._sounds.get(key)
            if found is not None:
                self._sounds.move_to_end(key)
            return found

    def put(self, key: tuple, rate: int, pcm: bytes) -> None:
        seconds = len(pcm) / 2 / rate
        with self._lock:
            if not pcm or seconds > self._longest or key in self._sounds:
                return
            self._sounds[key] = (rate, pcm)
            self._seconds += seconds
            while self._seconds > self._most:
                _, (old_rate, old) = self._sounds.popitem(last=False)
                self._seconds -= len(old) / 2 / old_rate


class BrokeOff(Exception):
    """An online line ended before its end. Whoever plays it ends the sound in a fade."""


class Arriving:
    """An answer's sound (online.Answer), read on its own thread from the moment it is there.
    Whoever plays it iterates it and gets what came so far, then waits for more; after the
    last piece of a line that broke off, BrokeOff. `close` from any thread: nobody wants the
    rest. `keep(rate, pcm)` is called once it came whole.

    Every piece handed on holds whole samples: the network cuts where it likes, also in the
    middle of one, and a sound that goes on half a sample off is noise."""

    def __init__(self, answer, keep: Callable[[int, bytes], None] = lambda rate, pcm: None):
        self.rate = int(answer.rate)
        self._answer, self._keep = answer, keep
        self._parts: list[bytes] = []
        self._changed = threading.Condition()
        self._over = self._closed = False
        self.broke = False  # it ended before its end, and nobody asked for that
        threading.Thread(target=self._read, name="voice arriving", daemon=True).start()

    def _read(self) -> None:
        rest = b""
        try:
            for piece in self._answer.pieces:
                rest += piece
                even = len(rest) & ~1
                if even:
                    with self._changed:
                        self._parts.append(rest[:even])
                        self._changed.notify_all()
                    rest = rest[even:]
                if self._closed:
                    break
        except Exception:  # whatever the network did: what came is all there is
            pass
        finally:
            whole = bool(getattr(self._answer.pieces, "whole", False)) and not self._closed
            self._answer.close()
            with self._changed:
                self._over, self.broke = True, not whole and not self._closed
                self._changed.notify_all()
            if whole:
                self._keep(self.rate, b"".join(self._parts))

    def __iter__(self) -> Iterator[bytes]:
        at = 0
        while True:
            with self._changed:
                while at >= len(self._parts) and not self._over and not self._closed:
                    self._changed.wait(0.5)
                if self._closed:
                    return
                if at >= len(self._parts):
                    if self.broke:
                        raise BrokeOff("the online sound broke off")
                    return
                part = self._parts[at]
            at += 1
            yield part

    def seconds(self) -> float | None:
        """How long it sounds, once it is all there; None before."""
        with self._changed:
            if not self._over:
                return None
            return sum(len(part) for part in self._parts) / 2 / self.rate

    def close(self) -> None:
        self._closed = True
        self._answer.close()
        with self._changed:
            self._changed.notify_all()


class _Whole:
    """A kept line, in the shape of an answer."""

    def __init__(self, rate: int, pcm: bytes) -> None:
        self.rate = rate
        self.pieces = _Once(pcm)

    def close(self) -> None:
        pass


class _Once:
    whole = True

    def __init__(self, pcm: bytes) -> None:
        self._pcm = pcm

    def __iter__(self) -> Iterator[bytes]:
        yield self._pcm


def kept(rate: int, pcm: bytes) -> Arriving:
    """A kept line as one that arrives: all there at once."""
    return Arriving(_Whole(rate, pcm))


class Line:
    """What the sound thread plays for an online line: its name first (made on the PC), then
    the line as it arrives, as loud as the volume says."""

    def __init__(self, arriving: Arriving, head: bytes, gain: float, letters: int) -> None:
        self.arriving, self.rate = arriving, arriving.rate
        self._head, self._gain, self._letters = head, gain, letters

    def chunks(self) -> Iterator[bytes]:
        if self._head:
            yield self._head
        for piece in self.arriving:
            yield louder(piece, self._gain)

    def seconds(self) -> float:
        """How long it will sound: known once it is all there, a guess from its letters
        before."""
        line = self.arriving.seconds()
        return len(self._head) / 2 / self.rate + (
            line if line is not None else self._letters * LETTER_S
        )

    def close(self) -> None:
        self.arriving.close()
