"""Voices for a video (#1064): Supertonic (voice/engine.py) speaks into a buffer instead of a
loudspeaker, in a process of its own that ends after the job. Read chat aloud has its own
process and never notices. Only the PC's voices: no online voice goes into a video, because
nobody has checked those providers' terms for publishing.
"""

import contextlib
import logging
import multiprocessing
import os
import threading
from collections.abc import Callable, Sequence
from pathlib import Path

import numpy as np

from yaptracker import video_sound
from yaptracker.tiktok_lab import Voice
from yaptracker.voice import characters, engine, model

log = logging.getLogger(__name__)

Job = tuple[str, Voice, str]  # (the words to say, the voice, the language)
TIMEOUT_S = 240.0
LEVEL = 0.85  # every line's loudest sample: the voices differ a lot
THREADS = 2  # the game isn't running while this works


def available() -> bool:
    """The voice was downloaded (Settings → Read chat aloud)."""
    return model.installed()


def voiced(speaker, text: str, voice: Voice, lang: str = "en") -> np.ndarray | None:
    """One line at 44.1 kHz; None when nothing of it can be said."""
    as_character = characters.Character(-1, voice.name, voice.mix, voice.speed, voice.pitch,
                                        voice.effect)  # fmt: skip
    audio = speaker.say(text, lang, 0, 1.0, engine.STEPS, voice.seed, character=as_character)
    audio = engine.trimmed(np.asarray(audio, np.float32), speaker.rate)
    audio = characters.dressed_as(audio, speaker.rate, as_character)
    if not len(audio):
        return None
    out = video_sound.at_rate(audio, speaker.rate)
    return (out / max(1e-6, float(np.abs(out).max())) * LEVEL).astype(np.float32)


def _work(up, folder: str, jobs: Sequence[Job]) -> None:
    """The child: load the voice, say every line, send them back, end."""
    try:
        speaker = engine.Supertonic(Path(folder), threads=THREADS)
        up.send([voiced(speaker, *job) for job in jobs])
    except BaseException as error:  # the parent must hear of it, whatever it was
        up.send(f"{type(error).__name__}: {error}")
    finally:
        up.close()


class Stopped(Exception):
    """Overwatch started while a video was being made: the job waits until it is closed."""


POLL_S = 0.5
# Set by `_make.make` for the time of one job, for its own thread (two videos can be made at
# once, #1111): asked while the voice works; True kills it.
_job = threading.local()
_starting = threading.Lock()


@contextlib.contextmanager
def stopping(stop: Callable[[], bool] | None):
    """While this runs, a voice made on this thread ends as soon as `stop` says so."""
    _job.stop = stop
    try:
        yield
    finally:
        _job.stop = None


def _in_a_process(folder: Path, jobs: Sequence[Job], timeout: float) -> list:
    from yaptracker.voice.child import CHILD_ENV  # the child keeps its hands off the log file

    context = multiprocessing.get_context("spawn")
    ours, theirs = context.Pipe(duplex=False)
    process = context.Process(target=_work, name="video voice", daemon=True,
                              args=(theirs, str(folder), list(jobs)))  # fmt: skip
    with _starting:  # two videos at once: one's pop must not land before the other's start
        os.environ[CHILD_ENV] = "1"
        try:
            process.start()
        finally:
            os.environ.pop(CHILD_ENV, None)
            theirs.close()
    try:
        waited = 0.0
        while not ours.poll(POLL_S):
            waited += POLL_S
            stop = getattr(_job, "stop", None)
            if stop is not None and stop():
                process.kill()
                raise Stopped("Overwatch started: the voice stops")
            if waited >= timeout:
                raise TimeoutError("the voice took too long")
        answer = ours.recv()
    except EOFError as error:
        raise OSError("the voice's process ended without a word") from error
    finally:
        ours.close()
        process.join(5)
        if process.is_alive():
            process.kill()
    if isinstance(answer, str):
        raise OSError(answer)
    return answer


Run = Callable[[Path, Sequence[Job], float], list]


def make(jobs: Sequence[Job], folder: Path | None = None, timeout: float = TIMEOUT_S,
         run: Run = _in_a_process) -> list | None:  # fmt: skip
    """Every job's sound, in order (None for a line with nothing to say). None for all of it
    when there is no voice on this PC or it failed: the video then has music and text only."""
    folder = folder or model.model_dir()
    if not jobs:
        return []
    if not model.installed(folder):
        return None
    try:
        sounds = run(folder, jobs, timeout)
    except (OSError, TimeoutError, ValueError) as error:
        log.warning("tiktok lab: no voice for this video (%s)", error)
        return None
    return sounds if len(sounds) == len(jobs) else None
