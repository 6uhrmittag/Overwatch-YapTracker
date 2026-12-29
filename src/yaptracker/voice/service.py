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
ONLINE_FAILS = 3  # so many online lines in a row without sound: the PC's voice takes over
ONLINE_PAUSE_S = 300.0  # for this long
ONLINE_PAUSED = (
    "Online voices had trouble three times in a row. The PC's voice speaks for 5 minutes."
)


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
        # Online voices (#1032): the key the process was last given, and how they are doing.
        self._key_told: tuple | None = None
        self._online_fails = 0  # in a row
        self._online_again = 0.0  # until then (monotonic) the PC's voice speaks every line
        self.online_trouble = ""  # the last failure, in words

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

    def say(self, text: str, lang: str, voice: int, before: str = "",
            online: tuple[str, str] | None = None, who: int = 0) -> int | None:  # fmt: skip
        """One line to the voice, with the volume and speed of Settings. None: it isn't on.
        before: who is talking ("Noodle says"), a sound of its own in front of the line.
        online: (model, voice) of an online voice (#1032) for `before` and `text`, as one
        request (#1077); `voice` is the backup that speaks both when the online voice can't.
        The caller decides which lines may go out; while online voices are paused after
        trouble, the PC's voice speaks anyway. who: a number for who speaks: between two
        people's lines the voice makes a longer pause than between one person's (#1078)."""
        child = self._child
        if child is None:
            return None
        if online is not None and not self.online_ok():
            online = None
        if online is not None:
            # before the line, on the same pipe: the first line of a new process, or one
            # right after the switch, must not find the process without its key
            self._tell_key(child)
        words = (before, text) if before else text
        job = child.say(words, lang.lower(), a_voice(voice), config.read_aloud_speed(),
                        config.read_aloud_volume() / 100, config.read_aloud_steps(),
                        online, who)  # fmt: skip
        if job is not None:
            self._said[job] = (lang.lower(), voice, len(text) + len(before))
        return job

    def hush(self) -> None:
        child = self._child
        if child is not None:
            child.hush()

    def online_ok(self) -> bool:
        """Online voices may be asked right now: not while they are paused after trouble."""
        return time.monotonic() >= self._online_again

    @property
    def online_note(self) -> str:
        """For Settings: why the PC's voice speaks although online voices are on. "": it
        doesn't."""
        return "" if self.online_ok() else ONLINE_PAUSED

    def _tell_key(self, child) -> None:
        """The OpenRouter key goes to the process only while online voices are on, and again
        to every new process and after every change. Never logged."""
        key = config.openrouter_key() if config.read_aloud_online() else ""
        told = self._key_told
        has = told[1] if told is not None and told[0] is child else ""  # a new one has none
        if told is not None and told[1] != key:
            self._online_fails, self._online_again = 0, 0.0  # another key: tried anew
        self._key_told = (child, key)
        if key != has:
            child.key(key)

    def tick(self) -> None:
        """A few times a second (the live voice's loop): common phrases are made ahead for the
        ticked voices while no match runs (#1030), and the process is told when one begins.
        Told again when the voices or the speed change."""
        child = self._child
        if child is None or not self.ready:
            return
        self._tell_key(child)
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

    def try_online(self, model: str, voice: str) -> bool:
        """Settings -> Try it for an online voice: the same fixed line. It is
        billed like any line (the live voice counts it into the month's spending)."""
        self.hush()
        mine = config.read_aloud_voices()[0]  # speaks it when the online voice can't
        return self.say(TRY_IT, "en", mine, online=(model, voice)) is not None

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
            if first == ["online"]:  # #1032: the "online" line before this one says the rest
                how = "an online voice, handed over"
            elif first:  # #1035: the line is still made; "joined" says the rest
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
            log.info("voice: line %d follows its name after %.2f s (made in %.2f s, "
                     "%.2f s CPU), %.1f s of sound", job, gap, made, cpu, sound)  # fmt: skip
        elif kind == "ahead":
            made, ready, wanted, cpu = details
            if made:
                log.info("voice: %d common phrases made ahead in %.0f s of CPU; %d of %d are "
                         "ready", made, cpu, ready, wanted)  # fmt: skip
            else:
                log.info("voice: %d of %d common phrases are ready", ready, wanted)
        elif kind == "online":
            self._online(*details)
        elif kind == "trouble":
            log.warning("voice: %s", details[0])
        elif kind == "skipped":
            if not str(details[1]).startswith(("hushed", "nothing")):
                log.warning("voice: line %d not spoken (%s)", details[0], details[1])
            self._said.pop(details[0], None)
        elif kind == "done":
            job, whole, mb, *more = details
            self._peak_mb = max(self._peak_mb, mb)
            self._said.pop(job, None)
            if len(more) >= 3:  # when it really ended (#1078): Windows is done with it
                sound, why, pause = more[:3]
                log.info("voice: line %d ended: %.2f s of sound after a pause of %.2f s%s", job,
                         sound, pause, "" if whole else f", cut ({why or 'hushed'})")  # fmt: skip
        for listener in list(self.listeners):
            listener(kind, *details)

    def _online(self, job, how, why, sent, letters, model, voice, first_s, anew) -> None:
        """What became of a line with an online voice: said in the log, and three in a row
        without sound pause them. The cost is the caller's to count (it knows the cap)."""
        from yaptracker.voice import online

        offered = online.MODELS.get(model)
        named = offered.voice(voice) if offered is not None else None
        who = f"{offered.name} {named.name}" if named is not None else "?"
        if how == "failed":
            self._online_fails += 1
            self.online_trouble = str(why)
            log.warning("voice: line %d not online (%s): %s; the PC's voice takes it%s", job, who,
                        why, ", it was sent" if sent else "")  # fmt: skip
            if self._online_fails >= ONLINE_FAILS:
                self._online_fails, self._online_again = 0, time.monotonic() + ONLINE_PAUSE_S
                log.warning("voice: %d online lines in a row without sound: the PC's voice "
                            "speaks for %.0f minutes", ONLINE_FAILS,
                            ONLINE_PAUSE_S / 60)  # fmt: skip
            return
        self._online_fails = 0
        if how == "kept":
            log.info("voice: line %d online (%s): it came before, costs nothing", job, who)
        else:
            log.info("voice: line %d online (%s): first sound after %.2f s on %s connection, "
                     "%d letters, about $%.5f", job, who, first_s, "a new" if anew else "the kept",
                     letters, online.cost(model, "x" * int(letters)))  # fmt: skip
