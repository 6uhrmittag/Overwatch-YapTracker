"""A video's sound (#1064): voice, music and effects mixed into one track, in plain numpy.

Everything that sounds is made here by our own code: soft pads, plucks, bell notes, a pop, a
boom, a crash. No sound files and no samples, so nothing of anybody else's is in a video.
A `Mix` takes sounds at their times; the music gets quieter while a voice speaks, nothing
clips, and the end fades out. Out comes PCM as `clip_video.write_mp4(sound=...)` takes it:
16 bit, 44.1 kHz, stereo.
"""

from collections.abc import Sequence

import numpy as np

RATE = 44_100
PEAK = 0.89  # the loudest sample of a finished track
DUCK = 0.6  # how much of the music goes while a voice speaks
DUCK_S = 0.18  # how fast it goes and comes back
FADE_S = 0.4  # the end of every track
KINDS = ("voice", "music", "effect")


def midi(number: float) -> float:
    """A note's pitch in Hz; 69 is the A above middle C."""
    return 440.0 * 2 ** ((number - 69) / 12)


def _t(seconds: float) -> np.ndarray:
    return np.arange(int(seconds * RATE)) / RATE


def note(hz: float, seconds: float = 1.2, kind: str = "bell") -> np.ndarray:
    """One note: "bell" rings out, "pluck" is short and dry, "pad" swells and goes."""
    t = _t(seconds)
    wave = 2 * np.pi * hz * t
    if kind == "pluck":
        start = np.minimum(1, t * 400)
        return (np.sign(np.sin(wave)) * 0.25 * np.exp(-9 * t)
                + np.sin(wave) * 0.5 * np.exp(-6 * t)) * start  # fmt: skip
    if kind == "pad":
        swell = np.sin(np.pi * np.minimum(1, t / max(seconds, 1e-6))) ** 0.6
        return (np.sin(wave) + np.sin(wave * 1.004) + 0.3 * np.sin(2 * wave)) * 0.2 * swell
    if kind != "bell":
        raise ValueError(f"no such note: {kind}")
    ring = (np.sin(wave) + 0.4 * np.sin(2.01 * wave) * np.exp(-3 * t)
            + 0.2 * np.sin(3.98 * wave) * np.exp(-7 * t))  # fmt: skip
    return ring * np.exp(-3.2 * t) * np.minimum(1, t * 300) * 0.5


def pop() -> np.ndarray:
    """A bubble popping in."""
    t = _t(0.09)
    return np.sin(2 * np.pi * (380 + 5000 * t) * t) * np.exp(-35 * t) * 0.6


def boom() -> np.ndarray:
    """A low drum, as under a film's title card."""
    t = _t(1.1)
    fall = 38 * t + 60 * (1 - np.exp(-18 * t)) / 18
    return np.sin(2 * np.pi * fall) * np.exp(-3.5 * t) * np.minimum(1, t * 500) * 0.95


def crash() -> np.ndarray:
    """Something falls over: noise on a boom. The same noise every time."""
    t = _t(1.0)
    noise = np.random.default_rng(3).standard_normal(len(t))
    return np.clip(noise * np.exp(-6 * t) * 0.35 + boom()[: len(t)] * 0.7, -1, 1)


def at_rate(audio: np.ndarray, rate: int) -> np.ndarray:
    """A sound made at another rate (the voice's), as the mix wants it."""
    if rate == RATE or not len(audio):
        return np.asarray(audio, np.float64)
    spots = np.arange(int(len(audio) * RATE / rate)) * rate / RATE
    return np.interp(spots, np.arange(len(audio)), audio)


def _box(values: np.ndarray, width: int) -> np.ndarray:
    """The sum of the `width` values around each one; as long as `values`, however short."""
    sums = np.concatenate([[0.0], np.cumsum(values)])
    spots = np.arange(len(values))
    return (
        sums[np.minimum(len(values), spots + width // 2 + 1)]
        - sums[np.maximum(0, spots - width // 2)]
    )


class Mix:
    """`Mix(12.5).add(1.0, voice)`, ..., then `.pcm()`. Times in seconds; a sound that would
    run past the end is cut there."""

    def __init__(self, seconds: float) -> None:
        self.seconds = max(0.0, float(seconds))
        size = round(self.seconds * RATE)  # round: 8.2 s is 246 frames, not 245.999 of them
        self._tracks = {kind: np.zeros(size) for kind in KINDS}

    def add(self, at: float, sound: np.ndarray, gain: float = 1.0, kind: str = "effect") -> "Mix":
        track = self._tracks[kind]
        start = round(at * RATE)
        piece = np.asarray(sound, np.float64)[max(0, -start) :]  # before the start: cut there
        start = max(0, start)
        piece = piece[: max(0, len(track) - start)]
        track[start : start + len(piece)] += piece * gain
        return self

    def _speaking(self) -> np.ndarray:
        """0..1 over the track: 1 where a voice sounds, with soft edges."""
        voice = np.abs(self._tracks["voice"])
        if not voice.any():
            return np.zeros(len(voice))
        width = max(1, int(DUCK_S * RATE))
        loud = (voice > 0.02 * voice.max()).astype(np.float64)
        # a voice has gaps between its waves: hold each loud moment, then smooth the edges
        held = (_box(loud, width) > 0).astype(np.float64)
        return np.clip(_box(held, width) / width, 0, 1)

    def mixed(self, kinds: Sequence[str] | None = None) -> np.ndarray:
        """The track as numbers between -1 and 1. `kinds`: only these, e.g. ("voice",)."""
        silent = np.zeros(len(self._tracks["voice"]))
        kinds = KINDS if kinds is None else kinds
        parts = {kind: self._tracks[kind] if kind in kinds else silent for kind in KINDS}
        music = parts["music"] * (1 - DUCK * self._speaking())
        whole = np.tanh((parts["voice"] + music + parts["effect"]) * 1.1)
        peak = float(np.abs(whole).max()) if len(whole) else 0.0
        if peak > PEAK:
            whole = whole * (PEAK / peak)
        fade = min(len(whole), int(FADE_S * RATE))
        if fade:
            whole[-fade:] *= np.linspace(1.0, 0.0, fade)
        return whole

    def pcm(self, kinds: Sequence[str] | None = None) -> bytes:
        """16 bit, 44.1 kHz, the same on the left and the right."""
        mono = (self.mixed(kinds) * 32767).astype("<i2")
        return np.repeat(mono, 2).tobytes()

    def loudness(self, fps: int = 30) -> list[float]:
        """How loud the voice is in every frame, 0..1: what a drawn mouth follows."""
        voice = np.abs(self._tracks["voice"])
        frames = round(self.seconds * fps)
        peak = float(voice.max()) if len(voice) else 0.0
        if not peak:
            return [0.0] * frames
        edges = [RATE * n // fps for n in range(frames + 1)]
        return [min(1.0, float(voice[a:b].mean()) / peak * 5) if b > a else 0.0
                for a, b in zip(edges, edges[1:], strict=False)]  # fmt: skip
