"""A voice for a yap clip (#1133, #1135): the voices of Settings, Read chat aloud, read each
line as it pops in. Only what stands in the bubble is said: the line as it is shown, never a
name or a label.

Whose voice: as Read chat aloud deals them (`voice/cast.py`): one of the ticked voices by who
somebody is, a voice picked on a profile wins, and with Voices set to Online (Marv, 2026-12-30:
"use the same voice as set in the settings. if set to online, use online") the online voices
of that model. Then a line's text goes to OpenRouter, through `voice/online.py` and its
routing, and nothing else: no name in front, no picture, no id, never a flagged line. A line
no online voice answers is this PC's to read.
"""

import logging
import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass

import numpy as np

from yaptracker import config, video_sound
from yaptracker.clip import FPS
from yaptracker.snaps import SnapLine
from yaptracker.tiktok_lab import Voice, character
from yaptracker.tiktok_lab._words import spoken
from yaptracker.voice import heroes, live, online
from yaptracker.voice.cast import Cast, key_of

PAUSE = 8  # frames between the end of one line's voice and the next line
LEAD = 3  # frames a bubble is there before its voice starts: the pop is seen first
PER_LINE_S = 25.0  # how long the voice may take for one line, on top of loading itself
ONLINE_WAIT_S = 20.0  # for an online line's first sound: nobody listens live, a video can wait
GIVE_UP = 2  # online lines without an answer in a row: the rest is the PC's voice's
log = logging.getLogger(__name__)

Job = tuple[str, Voice, str]  # as `tiktok_lab._voice.make` takes them


class Stopped(Exception):
    """Nobody waits for the voices any more."""


@dataclass(frozen=True)
class Said:
    """One line's voice."""

    words: str  # as a voice says them (voice/words.py)
    lang: str
    pc: Voice  # this PC's voice for whoever said it
    online: tuple[str, str] | None = None  # (model, voice) to ask first; None: the PC's reads it

    @property
    def job(self) -> Job:
        return (self.words, self.pc, self.lang)


def cast(lines: Sequence[SnapLine], messages: Sequence | None = None,
         picked: Callable[[int], int | None] | None = None, online_on: bool = False,
         pc_ok: bool = True,
         flagged: Callable[[object], bool] | None = None) -> list[Said | None]:  # fmt: skip
    """Who reads each line; None: nobody (a system line, a line of icons). The same person
    has the same voice through all the lines given.

    `messages`: the stored line behind each shown one: who somebody is comes from there (the
    player, else the name as read), as for Read chat aloud, so a yapper sounds here as there.
    `picked`: the voice picked on a player's profile; it wins and is a PC voice. `online_on`:
    Voices are set to Online and may be asked. `pc_ok`: this PC's voice can speak right now;
    if not, online voices read for everybody, picked or not. `flagged`: whether a stored
    line is flagged right now (the store knows; the line given may be an older reading).

    Never online, as for Read chat aloud: a flagged line and a callout (a line with a hero).
    Without `messages` nobody can tell, so nothing goes online then.

    A line too short to tell its language ("ja genau") is read in the one its speaker's other
    lines here are in; nobody else's language is guessed onto them."""
    behind = list(messages) if messages is not None else [None] * len(lines)
    online_on = online_on and messages is not None
    if flagged is None:
        flagged = lambda m: bool(getattr(m, "flagged", None))  # noqa: E731
    # One person, one voice: a line stored without its player (a misread) belongs to the
    # player another line here has under the same name.
    ids = {
        m.speaker_raw.casefold(): m.player_id
        for m in behind
        if getattr(m, "player_id", None) is not None and getattr(m, "speaker_raw", None)
    }

    def player_of(m) -> int | None:
        mine = getattr(m, "player_id", None)
        name = getattr(m, "speaker_raw", None)
        return mine if mine is not None or not name else ids.get(name.casefold())

    keys = [
        key_of(player_of(m), getattr(m, "speaker_raw", None) or line.who)
        for line, m in zip(lines, behind, strict=True)
    ]
    clear = [None if line.channel == "system" else live.language(line.text) for line in lines]
    theirs: dict[int, str] = {}
    for key, lang in zip(keys, clear, strict=True):
        if lang:
            theirs.setdefault(key, lang)
    pcs, onlines = Cast(), Cast()
    ticked = config.read_aloud_voices()
    as_hero = config.read_aloud_hero() and not online_on  # as there: a character is a PC voice
    model = config.read_aloud_online_model() if online_on else ""
    offered = config.read_aloud_online_voices(model) if online_on else ()
    dealt: dict[int, int] = {}  # a person's PC voice: from their first line here on
    own: set[int] = set()  # who has a voice picked on their profile
    out: list[Said | None] = []
    for line, m, key, sure in zip(lines, behind, keys, clear, strict=True):
        lang = sure or theirs.get(key) or "en"
        words = "" if line.channel == "system" else spoken(line.text, lang)
        if not words:
            out.append(None)
            continue
        if key not in dealt:
            player = player_of(m)
            pick = picked(player) if picked is not None and player is not None else None
            hero = heroes.character(getattr(m, "hero", None)) if as_hero else None
            if pick is not None:
                own.add(key)
                dealt[key] = pcs.voice(key, (), pick)
            else:
                dealt[key] = hero if hero is not None else pcs.voice(key, ticked)
        ask = None
        local = flagged(m) or bool(getattr(m, "hero", None))  # flagged, or a callout
        if online_on and not local and not (key in own and pc_ok):
            ask = (model, onlines.voice(key, offered))
        if (local or not online_on) and not pc_ok:  # nobody may read it right now
            out.append(None)
            continue
        out.append(Said(words, lang, character(dealt[key]), ask))
    return out


def jobs(lines: Sequence[SnapLine]) -> list[Job | None]:
    """The lines for this PC's voice alone, as `tiktok_lab._voice.make` takes them."""
    return [said.job if said is not None else None for said in cast(lines)]


def _sound(raw: bytes, rate: int, gain: float) -> np.ndarray:
    """An online voice's answer (16 bit, mono) as the mixer takes it: `video_sound.RATE`."""
    heard = np.frombuffer(raw[: len(raw) // 2 * 2], "<i2").astype(np.float64) / 32768.0 * gain
    if not len(heard) or rate == video_sound.RATE:
        return heard
    there = np.arange(round(len(heard) * video_sound.RATE / rate)) * (rate / video_sound.RATE)
    return np.interp(there, np.arange(len(heard)), heard)


def ask_online(said: Sequence[Said | None], key: str, spend, cap: float,
               stop: Callable[[], bool] = lambda: False,
               speech: online.Speech | None = None,
               kept: dict | None = None) -> list[np.ndarray | None]:  # fmt: skip
    """The sound of every line that has an online voice, one request a line; None where it
    has none, the month's cap is reached, or the answer failed, came late or broke off: that
    line is the PC's voice's then. Every line that was sent is counted in the month's
    spending, answered or not. Raises Stopped when `stop` says nobody waits any more.

    After GIVE_UP lines in a row without an answer nothing more is asked: trouble that
    repeats would cost a wait and a line's price for every line left. `kept`: answers from an
    earlier try, by voice and words; a line found there isn't asked, or paid for, again."""
    kept = kept if kept is not None else {}
    failed = 0
    mine = speech is None
    speech = speech or online.Speech(first_s=ONLINE_WAIT_S)
    out: list[np.ndarray | None] = []
    try:
        for line in said:
            if line is None or line.online is None:
                out.append(None)
                continue
            if stop():
                raise Stopped
            model, voice = line.online
            sound, sent = kept.get((model, voice, line.words)), False
            if sound is not None or failed >= GIVE_UP:
                out.append(sound)
                continue
            try:
                if spend.used() < cap:
                    answer = speech.ask(key, model, voice, line.words)
                    sent = True
                    try:
                        raw = b"".join(answer.pieces)
                    finally:
                        answer.close()
                    if answer.pieces.whole and raw:
                        named = online.MODELS[model].voice(voice)
                        sound = _sound(raw, answer.rate, named.gain if named else 1.0)
            except online.Failed as error:
                sent = sent or error.sent
                log.info("clip voice: no online voice for a line (%s): the PC's reads it", error)
            except Exception:  # the net, in the middle of a line; never the text in the log
                log.warning("clip voice: an online line broke off: the PC's voice reads it")
            if sent:
                try:
                    spend.add(online.cost(model, line.words))
                except Exception:  # then nothing more goes out: the cap can't be held
                    log.exception("clip voice: the month's spending can't be written")
                    cap = 0.0
            failed = 0 if sound is not None else failed + 1
            if sound is not None:
                kept[(model, voice, line.words)] = sound
            out.append(sound)
    finally:
        if mine:
            speech.close()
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
