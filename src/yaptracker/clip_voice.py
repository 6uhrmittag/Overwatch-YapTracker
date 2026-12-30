"""A voice for a yap clip (#1133): the PC's voices (the ones of Read chat aloud and the TikTok
Lab) read each line as it pops in, one voice per speaker. Only what stands in the bubble is
said: the line as it is shown, never a name or a label. Nothing is sent anywhere, and no
online voice is used (nobody has checked those providers' terms for publishing).
"""

import math
from collections.abc import Sequence

import numpy as np

from yaptracker import video_sound
from yaptracker.clip import FPS
from yaptracker.snaps import SnapLine
from yaptracker.tiktok_lab import Voice, plain
from yaptracker.tiktok_lab._words import spoken
from yaptracker.voice import live

# Told apart by ear: higher and lower ones take turns. The first is whoever speaks first.
VOICES = tuple(plain(n) for n in (2, 7, 0, 5, 3, 8, 1, 6, 4, 9))
PAUSE = 8  # frames between the end of one line's voice and the next line
LEAD = 3  # frames a bubble is there before its voice starts: the pop is seen first
PER_LINE_S = 25.0  # how long the voice may take for one line, on top of loading itself

Job = tuple[str, Voice, str]  # as `tiktok_lab._voice.make` takes them


def jobs(lines: Sequence[SnapLine]) -> list[Job | None]:
    """What the voice says for each line, in whose voice; None: nothing (a system line, a
    line of icons). The same speaker has the same voice through all the lines given.
    A line too short to tell its language ("ja genau") is read in the one its speaker's
    other lines here are in, as Read chat aloud does; nobody else's language is guessed
    onto them."""
    clear = [None if line.channel == "system" else live.language(line.text) for line in lines]
    theirs: dict[str, str] = {}
    for line, lang in zip(lines, clear, strict=True):
        if lang:
            theirs.setdefault(line.who, lang)
    cast: dict[str, Voice] = {}
    out: list[Job | None] = []
    for line, sure in zip(lines, clear, strict=True):
        lang = sure or theirs.get(line.who) or "en"
        words = "" if line.channel == "system" else spoken(line.text, lang)
        if not words:
            out.append(None)
            continue
        voice = cast.setdefault(line.who, VOICES[len(cast) % len(VOICES)])
        out.append((words, voice, lang))
    return out


def waits(sounds: Sequence[np.ndarray | None]) -> list[int]:
    """Frames each line needs before the next one may pop in (`Clip(waits=...)`)."""
    return [
        0 if sound is None or not len(sound)
        else LEAD + math.ceil(len(sound) / video_sound.RATE * FPS) + PAUSE
        for sound in sounds
    ]  # fmt: skip


def track(frames: int, said: Sequence[int], sounds: Sequence[np.ndarray | None],
          lead: int = 0) -> bytes:  # fmt: skip
    """The sound of one video: each line's voice from the frame its bubble pops in at
    (`Clip.said`), `lead` frames later when a hook plays first. As `write_mp4` takes it."""
    mix = video_sound.Mix(frames / FPS)
    for at, sound in zip(said, sounds, strict=True):
        if sound is not None and len(sound):
            mix.add((lead + at + LEAD) / FPS, sound, kind="voice")
    return mix.pcm(("voice",))
