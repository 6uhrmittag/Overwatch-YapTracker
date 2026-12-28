"""Read chat aloud, the part the app holds (#982): the switch, the model and the voice's process
kept in step. Off means off: no process, no model in memory, nothing downloaded.

The process runs while the switch is on and the voice is on the disk. If it dies it is logged
and started once more; the second time the switch goes off and Settings says why.
"""

import logging
import shutil
import threading
import time
from collections.abc import Callable
from pathlib import Path

from yaptracker import config
from yaptracker.voice import ahead, characters, heroes
from yaptracker.voice.child import VoiceChild
from yaptracker.voice.engine import VOICES
from yaptracker.voice.model import VoiceModel

log = logging.getLogger(__name__)

TRY_IT = "Good game, well played! Thanks for the heals."
CALM_S = 60.0  # after a match nothing is made ahead for this long: its last lines go first
GAVE_UP = "The voice stopped twice, so I switched it off. Open logs says more."
BROKEN = "The voice couldn't start. Delete the voice and download it again."
NO_PROCESS = "The voice couldn't start. Open logs says more."


def voice_name(index: int) -> str:
    character = characters.of(index)
    return character.name if character is not None else f"Voice {index + 1}"


def a_voice(voice: int) -> int:
    """A voice there is: a character keeps its id, anything else is one of the ten."""
    return voice if characters.of(voice) is not None else voice % VOICES


class ReadAloud:
    def __init__(
        self,
        model: VoiceModel | None = None,
        make_child: Callable[..., VoiceChild] = VoiceChild,
        in_match: Callable[[], bool] = lambda: False,
    ) -> None:
        self.model = model or VoiceModel()
        self.model.on_change = self.sync
        self._make_child = make_child
        self._in_match = in_match  # common phrases are made ahead only outside a match (#1030)
        self._ahead: tuple | None = None  # the list the process was last given
        self._resting: bool | None = None  # and whether it was told to wait for the match's end
        self._calm = 0.0  # until then (monotonic) nothing is made ahead after a match
        self._lock = threading.RLock()
        self._child: VoiceChild | None = None
        self._restarted = False
        self._past_cpu_s = 0.0
        self._said: dict[int, tuple[str, int, int]] = {}  # id -> (lang, voice, chars), for the log
        self._peak_mb = 0.0
        self.generation = 0  # goes up when a process ends: its line numbers mean nothing now
        self.ready = False  # the model is loaded in the process: a line sounds within a second
        self.problem: str | None = None  # shown in Settings until the switch is flipped again
        self.listeners: list[Callable[..., None]] = []  # every event of the voice's process

    # From the app and Settings -------------------------------------------------------------

    @property
    def running(self) -> bool:
        return self._child is not None

    @property
    def cpu_s(self) -> float:
        child = self._child
        return self._past_cpu_s + (child.cpu_s if child is not None else 0.0)

    def switch(self, on: bool) -> None:
        config.save_read_aloud(on)
        with self._lock:
            self.problem, self._restarted = None, False
        self.sync()

    def sync(self) -> None:
        """Start or end the process, whatever the switch and the disk say now."""
        with self._lock:
            wanted = config.read_aloud() and self.model.state == "ready"
            if wanted and self._child is None:
                self._start(self.model.path)
            elif not wanted and self._child is not None:
                self._end()

    def say(self, text: str, lang: str, voice: int, before: str = "") -> int | None:
        """One line to the voice, with the volume and speed of Settings. None: it isn't on.
        before: who is talking ("Noodle says"), a sound of its own in front of the line."""
        child = self._child
        if child is None:
            return None
        words = (before, text) if before else text
        job = child.say(words, lang.lower(), a_voice(voice), config.read_aloud_speed(),
                        config.read_aloud_volume() / 100, config.read_aloud_steps())  # fmt: skip
        if job is not None:
            self._said[job] = (lang.lower(), voice, len(text) + len(before))
        return job

    def hush(self) -> None:
        child = self._child
        if child is not None:
            child.hush()

    def tick(self) -> None:
        """A few times a second (the live voice's loop): common phrases are made ahead for the
        ticked voices while no match runs (#1030), and the process is told when one begins.
        Told again when the voices or the speed change."""
        child = self._child
        if child is None or not self.ready:
            return
        voices = tuple(config.read_aloud_voices())
        if config.read_aloud_hero():  # the characters a hero can bring (#1050), ticked or not
            voices += tuple(voice for voice in heroes.USED if voice not in voices)
        speed, steps = config.read_aloud_speed(), config.read_aloud_steps()
        plan = (child, voices, speed, steps)
        if plan != self._ahead:
            self._ahead, self._resting = plan, None
            child.ahead(ahead.folder(self.model.path), ahead.phrases(voices), speed, steps)
        resting = bool(self._in_match())
        now = time.monotonic()
        if resting:
            self._calm = now + CALM_S
        elif now < self._calm:
            resting = True  # the match just ended: the "gg" lines come now, they go first
        if resting != self._resting:
            self._resting = resting
            child.rest(resting)

    def try_it(self, voice: int) -> bool:
        """Settings -> Try it: whatever sounds stops, and this voice says a line."""
        self.hush()
        return self.say(TRY_IT, "en", voice) is not None

    def delete_voice(self) -> bool:
        """The process first: Windows doesn't delete files it has open."""
        with self._lock:
            if self._child is not None:
                self._end()
            deleted = self.model.delete()
            if deleted:  # and the phrases made ahead with it (#1030)
                shutil.rmtree(ahead.folder(self.model.path), ignore_errors=True)
            if not deleted:
                self.sync()  # still there (a file was held): the voice goes on speaking
            return deleted

    def stop(self) -> None:
        """The app closes."""
        self.model.cancel()
        with self._lock:
            if self._child is not None:
                self._end()

    # The process ---------------------------------------------------------------------------

    def _start(self, folder: Path) -> None:
        child = self._make_child(folder)
        child.on_event = lambda *event, child=child: self._event(child, *event)
        child.on_gone = lambda why, child=child: self._gone(child, why)
        try:
            child.start()
        except OSError as error:
            log.warning("voice: its process can't start (%s)", error)
            self._give_up(NO_PROCESS)
            return
        self._child = child
        log.info("voice: its process starts (pid %s)", child.pid)

    def _end(self) -> None:
        child, self._child = self._child, None
        self.generation += 1
        self.ready = False
        self._said.clear()
        if child is not None:
            self._past_cpu_s += child.cpu_s
            child.stop()
            log.info("voice: its process is ended (%.0f MB at most, %.1f s CPU in all)",
                     self._peak_mb, self.cpu_s)  # fmt: skip
            self._peak_mb = 0.0

    def _give_up(self, why: str) -> None:
        self.problem = why
        config.save_read_aloud(False)
        self._end()

    def _gone(self, child: VoiceChild, why: str) -> None:
        with self._lock:
            if child is not self._child:
                return  # one we ended ourselves
            self._end()
            if self._restarted:
                log.warning("voice: its process died again (%s): Read chat aloud goes off", why)
                self._give_up(GAVE_UP)
                return
            self._restarted = True
            log.warning("voice: its process died (%s): starting it once more", why)
            self.sync()

    def _event(self, child: VoiceChild, kind: str, *details) -> None:
        if child is not self._child:
            return
        if kind == "ready":
            self.ready = True
            self._peak_mb = max(self._peak_mb, details[1])
            log.info("voice: ready, the model loaded in %.1f s, %.0f MB", details[0], details[1])
        elif kind == "broken":
            log.warning("voice: the model can't be loaded (%s): Read chat aloud goes off",
                        details[0])  # fmt: skip
            with self._lock:
                if child is self._child:
                    self._give_up(BROKEN)
        elif kind == "playing":
            job, waited, made, cpu, sound, *more = details
            lang, voice, chars = self._said.get(job, ("?", -1, 0))
            kept, parts, *first = more[0] if more else (0, 1)  # #1024, #1028
            how = "made"
            if first:  # #1035: the line is still made; "joined" says the rest
                how = "its name sounds first, the line is"
            elif kept:
                how = (
                    "made before, ready" if kept == parts else f"{kept} of {parts} parts kept, made"
                )
            log.info(
                "voice: line %d (%s, %s, %d chars) waited %.2f s, %s in %.2f s (%.2f s CPU), "
                "%.1f s of sound", job, voice_name(voice), lang, chars, waited, how, made, cpu,
                sound,
            )  # fmt: skip
        elif kind == "joined":
            job, gap, made, cpu, sound = details
            # the pause one hears: this, plus what Windows takes to start a sound (#1011)
            log.info("voice: line %d follows its name after at least %.2f s (made in %.2f s, "
                     "%.2f s CPU), %.1f s of sound", job, gap, made, cpu, sound)  # fmt: skip
        elif kind == "ahead":
            made, ready, wanted, cpu = details
            if made:
                log.info("voice: %d common phrases made ahead in %.0f s of CPU; %d of %d are "
                         "ready", made, cpu, ready, wanted)  # fmt: skip
            else:
                log.info("voice: %d of %d common phrases are ready", ready, wanted)
        elif kind == "trouble":
            log.warning("voice: %s", details[0])
        elif kind == "skipped":
            if not str(details[1]).startswith(("hushed", "nothing")):
                log.warning("voice: line %d not spoken (%s)", details[0], details[1])
            self._said.pop(details[0], None)
        elif kind == "done":
            self._peak_mb = max(self._peak_mb, details[2])
            self._said.pop(details[0], None)
        for listener in list(self.listeners):
            listener(kind, *details)
