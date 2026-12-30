"""The voice in its own process (#982), like the chat reader's OCR (ocr/child.py): making a line
of speech takes about a second of one core, and that must never sit in the process that
captures, reads and stores chat. It also plays the sound, so stopping it is one message away.
Every line comes out of one sound output (voice/stream.py, #1078) on one thread, the ones made
here and the online ones: two can't sound at once.

One thread of work, at normal priority (#998): it does nothing between lines, and a line is a
second of one core. Below normal, that second took up to 40 s to get beside a match on an
8-core PC at 100 %, and the line was read half a minute late. A line that still waits longer
than LATE_S for a core while it is made is dropped. The process is started only while "Read
chat aloud" is on, and it ends when the parent says so or goes (its pipe closes, also when
the parent is killed). Two one-way pipes: lines to say go down one, what happened to them
comes up the other.

Down: ("say", id, text, lang, voice, speed, volume, steps, online, who) | ("hush",) | None (end).
      who: a number for who speaks (0: nobody known). Between two lines that follow each
      other closely comes a short pause, a longer one when another person speaks (#1078).
      online: None, or (model, voice) for an online voice (#1032, voice/online.py): the name
      and the line are asked of OpenRouter as one text (#1077: one voice says both) and play
      while they arrive. No first sound in time, an error, no key: name and line are made
      here, as ever, by `voice`.
      ("key", key): the user's OpenRouter key, or "" (online voices are off). Only over this
      pipe: never an argument or in the environment, where other programs could read it.
      ("ahead", folder, [(words, lang, voice)], speed, steps): sounds to have ready (#1030),
      loaded from the folder or made and saved there, one at a time while no line waits;
      ("rest", yes): a match runs, nothing is made ahead (the start: yes).
      text: the line, or its parts ("Noodle says", "nice"): each is a sound of its own, kept by
      itself and joined into one before it plays (#1028).
Up:   ("ready", load_s, mb, cpu) | ("broken", reason) once, after the model loaded (or not)
      ("playing", id, wait_s, make_s, cpu_s, sound_s, (kept, parts))   the line starts to
                                                  sound now; kept: how many of its parts
                                                  were made before (#1024). A third entry
                                                  "name first": only the name sounds yet, the
                                                  line is still made; make_s and cpu_s are 0
                                                  and sound_s is a guess (#1035)
      ("joined", id, gap_s, make_s, cpu_s, sound_s)   after "name first": the line follows
                                                  now, gap_s after the name's last sample
                                                  (the least: Windows starts a sound late)
      ("done", id, whole, mb, sound_s, why, pause_s, cpu)
                                                  it ended: Windows is done with its last
                                                  sample. whole=False: cut, and `why` says by
                                                  what. sound_s: from Windows taking its first
                                                  sample to the end; pause_s: waited before it
`cpu`: the process's CPU seconds so far, for the app's "whole app" numbers; `mb`: its memory.
      ("ahead", made, ready, wanted, cpu_s)       a list was read (made 0) or is through:
                                                  `ready` of `wanted` sounds are there
      ("trouble", what)                           something failed that no line waits for
      ("skipped", id, why)                        never sounded: hushed first, nothing to say,
                                                  or "too late" (making it took too long)
      ("online", id, how, why, sent, letters, model, voice, first_s, anew)
                                                  before "playing", for a line with an online
                                                  voice. how: "asked" (it comes from
                                                  OpenRouter), "kept" (it came before: free),
                                                  "failed" (why; the line is made here). sent:
                                                  its words went out, so it is billed.
"""

import contextlib
import logging
import multiprocessing
import os
import queue
import sys
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from yaptracker import priority

log = logging.getLogger(__name__)

LATE_S = 8.0  # a line that waited this long for a core while it was made is dropped
# Set while the child starts: in the exe it is the exe started again, and logs.setup() must
# tell it from the window's process (which owns window.log).
CHILD_ENV = "YAPTRACKER_VOICE_CHILD"
HUSH_S = 2.0  # how long a hush keeps cutting a line that was just about to sound
AHEAD_LOOK_S = 0.5  # with no line waiting, this often one sound is made ahead (#1030)
# The name sounds first (#1035) when its line will most likely be made this long after the name
# ended at the latest: a breath between "Noodle says" and the line. Guessed from how long the
# last lines took for each letter; the real gap is in the log.
NAME_GAP_S = 0.3
SHORT_WORDS = 2  # a line of so few words is always a sound of its own, never one with its name
# Between two lines (#1078): from the last sound of one to the first of the next. Only when the
# line before ended less than this ago: a line after a quiet moment starts at once.
PAUSE_S = 0.4  # another person speaks
SAME_PAUSE_S = 0.15  # the same person goes on
PAUSE_LOOK_S = 0.02  # how often a hush is looked for while a pause lasts
AWAKE_S = 1.0  # a sound ended this short ago: the output needs no silence to wake up
TAIL_S = 0.1  # the silence kept behind a line made here (it is made with more)
PACE_WEIGHT = 0.3  # how much the newest line counts in that guess
FOLLOW_S = 60.0  # the line after a name never comes (it can't happen): the sound thread goes on
FOLLOW_LOOK_S = 0.05  # how often a hush is looked for while the line after a name is made
WARM_S = 5.0  # in a match, this often it is seen to that a connection for online voices is open


def real_engine(folder: Path):
    from yaptracker.voice.engine import Supertonic

    return Supertonic(folder)


@dataclass
class _Made:
    """A line made here, ready for the sound output: 16 bit samples, and how much silence is
    at their start and end (engine.joined)."""

    pcm: bytes
    rate: int
    lead: float
    tail: float


def real_output():
    from yaptracker.voice import stream

    return stream.output()


def real_speech():
    from yaptracker.voice.online import Speech

    return Speech()


def memory_mb() -> float:
    """This process's memory right now (Windows: its working set), for the log (#986)."""
    try:
        if sys.platform == "win32":
            import ctypes
            from ctypes import wintypes

            class Counters(ctypes.Structure):
                _fields_ = [("cb", wintypes.DWORD), ("faults", wintypes.DWORD)] + [
                    (name, ctypes.c_size_t) for name in (
                        "peak", "now", "paged_peak", "paged", "nonpaged_peak", "nonpaged",
                        "pagefile", "pagefile_peak")]  # fmt: skip

            counters = Counters()
            counters.cb = ctypes.sizeof(counters)
            kernel32 = ctypes.WinDLL("kernel32")
            kernel32.GetCurrentProcess.restype = wintypes.HANDLE
            psapi = ctypes.WinDLL("psapi")
            psapi.GetProcessMemoryInfo.argtypes = (wintypes.HANDLE, ctypes.c_void_p,
                                                   wintypes.DWORD)  # fmt: skip
            psapi.GetProcessMemoryInfo(kernel32.GetCurrentProcess(), ctypes.byref(counters),
                                       counters.cb)  # fmt: skip
            return counters.now / 1e6
        with open("/proc/self/statm", encoding="ascii") as file:
            return int(file.read().split()[1]) * os.sysconf("SC_PAGE_SIZE") / 1e6
    except Exception:  # a number for the log, never in the voice's way
        return 0.0


class _Server:
    """The child's side. The main thread only reads the pipe, so a hush is heard at once. One
    thread makes the sound of a line, another plays it: the next line is made while this one
    still sounds (#986: making takes about as long as a short line lasts, and lines in a burst
    waited behind both). Never more than one finished line waits to be played."""

    def __init__(self, down, up, folder: Path, make_engine, make_output=real_output,
                 late_s: float = 0.0, make_speech=real_speech) -> None:  # fmt: skip
        from yaptracker.voice.arriving import Kept

        self._down, self._up, self._folder = down, up, folder
        self._late_s = late_s or LATE_S
        self._make_engine = make_engine
        # One sound output for every line (#1078), made here or online. Online voices
        # (#1032): who asks for their sound, and the lines that came whole.
        self._output, self._speech, self._kept = make_output(), make_speech(), Kept()
        # The line that sounded last, for the pause before the next: when it ended, who
        # spoke, how much silence it ended in. Only the sound thread looks at these.
        self._ended: float | None = None
        self._ended_who, self._ended_tail = 0, 0.0
        self._key = ""  # the user's OpenRouter key; "": no line goes online
        self._warmed = 0.0
        self._jobs: queue.Queue = queue.Queue()
        self._sounds: queue.Queue = queue.Queue(maxsize=1)
        self._lock = threading.Lock()
        self._sending = threading.Lock()  # two threads answer over one pipe
        self._round = 0  # goes up with every hush: lines of an older round stay silent
        self._sounding: int | None = None  # the round of the line that plays right now
        self._plan: tuple | None = None  # the newest "ahead"; taken by the making thread
        self._resting = True  # nothing is made ahead until the parent says so
        self._pace: tuple[float, float] | None = None  # s to make, s of sound: for each letter

    def _send(self, *message) -> bool:
        try:
            with self._sending:
                self._up.send(message)
            return True
        except (BrokenPipeError, OSError, ValueError):
            return False

    def serve(self) -> None:
        threading.Thread(target=self._make, name="voice", daemon=True).start()
        threading.Thread(target=self._play, name="voice sound", daemon=True).start()
        while True:
            try:
                request = self._down.recv()
            except (EOFError, OSError):
                break  # the parent is gone (also killed): so are we
            if request is None:
                break
            if request[0] == "hush":
                self._hush()
            elif request[0] == "say":
                self._jobs.put((self._round, time.monotonic(), *request[1:]))
            elif request[0] == "ahead":
                with self._lock:
                    self._plan = request[1:]
            elif request[0] == "rest":
                with self._lock:
                    self._resting = bool(request[1])
            elif request[0] == "key":
                with self._lock:
                    self._key = str(request[1] or "")
                if not request[1]:
                    self._speech.close()
        self._hush()

    def _hush(self) -> None:
        with self._lock:
            self._round += 1
        # A line may be between "it's still wanted" and its first sample: cut until it's over.
        end = time.monotonic() + HUSH_S
        while time.monotonic() < end:
            with self._lock:
                if self._sounding is None or self._sounding == self._round:
                    return
            with contextlib.suppress(Exception):
                self._output.stop()
            time.sleep(0.02)

    def _make(self) -> None:
        from yaptracker.voice.cache import Sounds, key_of
        from yaptracker.voice.engine import LEAD_S, joined, pcm16, spoken
        from yaptracker.voice.engine import TAIL_S as MADE_TAIL_S

        started = time.monotonic()
        try:
            engine = self._make_engine(self._folder)
            engine.say("Okay.", "en", 0, 1.1, 2)  # the first line is much slower than the rest
        except Exception as error:  # a model file is missing or broken: said in Settings
            self._send("broken", f"{type(error).__name__}: {error}")
            return
        self._send("ready", time.monotonic() - started, memory_mb(), time.process_time())
        sounds = Sounds(engine.rate)
        ahead = _Ahead(engine, sounds, self._send)
        while True:
            try:
                line = self._jobs.get(timeout=AHEAD_LOOK_S)
            except queue.Empty:  # nobody waits: one sound of the list, then look again
                with self._lock:
                    plan, self._plan, resting = self._plan, None, self._resting
                self._warm(resting)
                try:
                    ahead.step(plan, resting)
                except Exception as error:  # never in the way of a line, but said in the log
                    self._send("trouble", f"making phrases ahead: {type(error).__name__}: {error}")
                continue
            round_, asked, job, text, lang, voice, speed, volume, steps, online, who = line
            if round_ != self._round:
                self._send("skipped", job, "hushed")
                continue
            wall, cpu = time.monotonic(), time.thread_time()
            texts = [text] if isinstance(text, str) else [part for part in text if part]
            # An online voice first: when it can't, name and line are made here, below.
            if online is not None and self._online(line, texts):
                continue
            name = None  # a name to make afterwards, for the next time
            follow = None  # the name sounds already: the line goes to the sound thread here
            try:
                parts, kept = [], 0
                keys = [key_of(part, lang, voice, speed, steps) for part in texts]
                if len(texts) == 2 and keys[0] in sounds and keys[1] not in sounds:
                    follow = self._name_first(sounds.get(keys[0]), texts[1], engine.rate, volume,
                                              (round_, job, wall - asked, who))  # fmt: skip
                if (len(texts) == 2 and keys[0] not in sounds and keys[1] not in sounds
                        and len(texts[1].split()) > SHORT_WORDS):  # fmt: skip
                    # A name nobody said yet before a line nobody said yet: both as one sound,
                    # as before #1028. Two makings would cost this line about half a second of
                    # CPU more; the name alone is made once the line is on its way. (A line
                    # that is kept gets only its name made: one making as well.) Never a short
                    # line (#1037): in one sound the model squeezes a word or two after a name
                    # ("nice" 0.34 s against 0.43 s alone), and "hii" after a name wasn't heard.
                    name, texts = texts[0], [f"{texts[0]}: {texts[1]}"]
                    whole = spoken(engine, texts[0], lang, voice, speed, steps)
                    self._paced(texts[0], time.monotonic() - wall, len(whole) / engine.rate)
                    parts, texts = [whole], []
                for part in texts:
                    key = key_of(part, lang, voice, speed, steps)
                    audio = sounds.get(key)  # the same words by the same voice: made before
                    if audio is None:
                        began = time.monotonic()
                        audio = spoken(engine, part, lang, voice, speed, steps)
                        sounds.put(key, audio)
                        self._paced(part, time.monotonic() - began, len(audio) / engine.rate)
                    else:
                        kept += 1
                    parts.append(audio)
                if follow is not None:  # its name sounds: only the line, right behind it
                    parts = parts[1:]
                    audio = joined(parts if len(parts[-1]) else [], engine.rate, lead=0.0)
                else:
                    # the last part is the line itself: without it there is nothing to say
                    audio = joined(parts if parts and len(parts[-1]) else [], engine.rate)
                sound = None
                if len(audio):
                    sound = _Made(pcm16(audio, volume), engine.rate,
                                  0.0 if follow is not None else LEAD_S, MADE_TAIL_S)  # fmt: skip
            except Exception as error:
                self._skip(job, f"failed: {type(error).__name__}: {error}", follow)
                continue
            if sound is None:
                self._skip(job, "nothing to say", follow)
                continue
            if round_ != self._round:
                self._skip(job, "hushed", follow)
                continue
            took, worked = time.monotonic() - wall, time.thread_time() - cpu
            # Only the time it waited for a core counts (#998): a long line on a slow PC takes
            # long to make and is still wanted; one that stood in line for 8 s is not.
            if took - worked > self._late_s:
                self._skip(job, "too late", follow)
                continue
            if follow is not None:
                follow.put((sound, took, worked, len(audio) / engine.rate))
                continue
            made = (wall - asked, took, worked, len(audio) / engine.rate, (kept, len(parts)))
            # waits while one waits already
            self._sounds.put((round_, job, sound, made, None, who))
            if name and self._jobs.empty():  # nobody waits: the name for this speaker's next line
                with contextlib.suppress(Exception):
                    key = key_of(name, lang, voice, speed, steps)
                    sounds.put(key, spoken(engine, name, lang, voice, speed, steps))  # fmt: skip

    def _warm(self, in_match: bool) -> None:
        """A match runs and online voices are on: a connection is open before a line needs
        one. On a thread of its own: connecting can take seconds, and a line must not wait."""
        with self._lock:
            wanted = bool(self._key) and in_match
        if not wanted or time.monotonic() - self._warmed < WARM_S:
            return
        self._warmed = time.monotonic()
        threading.Thread(target=self._speech.warm, name="voice warm", daemon=True).start()

    def _online(self, line: tuple, texts: list[str]) -> bool:
        """An online voice speaks the line. True: it is on its way to the sound thread (or it
        was hushed). False: the PC's voice makes it, as if nobody had asked.

        What goes out is the name and the line as one text ("Noodle says: nice"), so one
        voice says both (#1077; Marv, 2026-12-29: names may go online), and nothing else."""
        from yaptracker.voice import online as net
        from yaptracker.voice.arriving import Arriving, Line, kept, key_of

        (round_, asked, job, text, lang, voice, speed, volume, steps, (model, voice_id),
         speaker) = line  # fmt: skip
        # The line by its place, never "the last part that isn't empty": with an empty line
        # that would be the name, and a name alone is nothing to say.
        said = text if isinstance(text, str) else (text[-1] if text else "")
        name = text[0] if not isinstance(text, str) and len(text) == 2 else ""
        words = f"{name}: {said}" if name and isinstance(said, str) else said
        wall, cpu = time.monotonic(), time.thread_time()
        offered = net.MODELS.get(model)
        who = offered.voice(voice_id) if offered is not None else None
        with self._lock:
            key = self._key

        def told(how: str, why: str = "", sent: bool = False, first: float = 0.0,
                 anew: bool = False) -> None:  # fmt: skip
            self._send("online", job, how, why, sent, len(words), model, voice_id, first, anew)

        if not isinstance(said, str) or not said.strip() or not 1 <= len(texts) <= 2:
            told("failed", "no line to speak")
            return False
        if who is None or not key:
            told("failed", "not a voice the app offers" if who is None else "no OpenRouter key")
            return False
        kept_key = key_of(model, voice_id, words, speed)
        found = self._kept.get(kept_key)
        if found is None:
            try:  # FIRST_S at the latest: `ask` gives up by itself
                answer = self._speech.ask(key, model, voice_id, words, speed)
            except Exception as error:
                told("failed", str(error) or type(error).__name__, bool(getattr(error, "sent", 0)))
                return False
            arriving = Arriving(answer, lambda rate, pcm: self._kept.put(kept_key, rate, pcm))
            told("asked", "", True, answer.first_s, answer.anew)
        else:
            arriving = kept(*found)
            told("kept")
        sound = Line(arriving, who.gain * min(1.0, max(0.0, volume)), len(words))
        if round_ != self._round:
            sound.close()
            self._send("skipped", job, "hushed")
            return True
        seconds = sound.seconds()
        if found is not None:  # all there: its length is known, whatever its thread is at
            seconds = len(found[1]) / 2 / found[0]
        made = (wall - asked, time.monotonic() - wall, time.thread_time() - cpu,
                seconds, (int(found is not None), 1, "online"))  # fmt: skip
        self._sounds.put((round_, job, sound, made, None, speaker))  # waits while one waits
        return True

    def _paced(self, text: str, took: float, sound_s: float) -> None:
        """How long a line takes to make and to say, for each letter: the newest lines count
        most, since a match that fills every core makes the next one slow too."""
        letters = max(1, len(text))
        new = (took / letters, sound_s / letters)
        old = self._pace or new
        self._pace = tuple(a + PACE_WEIGHT * (b - a) for a, b in zip(old, new, strict=True))

    def _name_first(self, name, line: str, rate: int, volume: float, job: tuple):
        """The name's sound is there and the line's isn't (#1035): the name starts now and the
        line is made while it sounds, when the line will most likely be ready as the name ends.
        Returns where the line is handed to the sound thread, or None: both as one sound."""
        from yaptracker.voice.engine import LEAD_S, joined, pcm16

        with self._lock:
            quiet = self._sounding is None
        if self._pace is None or not quiet or not self._sounds.empty() or not len(name):
            return None  # a line sounds anyway: this one is made meanwhile, whole
        if not any(letter.isalnum() for letter in line):
            return None  # nothing to say in it (engine.say): its name must not sound alone
        # No silence behind the name: the sound thread keeps the gap before its line.
        head = joined([name], rate, tail=0.0)
        make_s, sound_s = (per_letter * len(line) for per_letter in self._pace)
        if make_s > len(head) / rate + NAME_GAP_S:
            return None
        round_, number, waited, who = job
        follow: queue.Queue = queue.Queue(maxsize=1)
        made = (waited, 0.0, 0.0, len(head) / rate + sound_s, (1, 2, "name first"))
        sound = _Made(pcm16(head, volume), rate, LEAD_S, 0.0)
        self._sounds.put((round_, number, sound, made, follow, who))
        return follow

    def _skip(self, job: int, why: str, follow=None) -> None:
        """A line that never sounds. Its name may sound already: then the sound thread says so,
        after the name."""
        if follow is None:
            self._send("skipped", job, why)
        else:
            follow.put(why)

    def _pause(self, round_: int, who: int, sound) -> tuple[float, bool]:
        """The pause before a line (#1078): PAUSE_S of silence after the line before when
        another person speaks, SAME_PAUSE_S when the same one goes on. Only what is missing
        is waited for: the line before ended a moment ago already, and both may bring silence
        of their own. A line after a quiet moment doesn't wait at all. A hush ends the pause.
        Returns how long was waited, and whether the output is still awake (the line before
        ended a moment ago): then a line made here needs no silence in front."""
        if self._ended is None:
            return 0.0, False
        began = time.monotonic()
        awake = began - self._ended < AWAKE_S
        gap = SAME_PAUSE_S if who and who == self._ended_who else PAUSE_S
        lead = sound.lead if isinstance(sound, _Made) and not awake else 0.0
        until = self._ended + gap - self._ended_tail - lead
        if began >= until:
            return 0.0, awake
        while time.monotonic() < until and round_ == self._round:
            time.sleep(min(PAUSE_LOOK_S, max(0.0, until - time.monotonic())))
        return time.monotonic() - began, awake

    def _sound(self, sound, awake: bool = False):
        """One sound through the output; returns when Windows is done with its last sample
        (stream.Played). A line made here: without the silence in front when the output is
        awake anyway, and with a short one behind it."""
        from yaptracker.voice.arriving import Line

        if isinstance(sound, Line):  # an online line: it plays while it arrives
            try:
                return self._output.play(sound.chunks(), sound.rate)
            finally:
                sound.close()
        front = int(sound.lead * sound.rate) * 2 if awake else 0
        back = int(max(0.0, sound.tail - TAIL_S) * sound.rate) * 2
        return self._output.play([sound.pcm[front : len(sound.pcm) - back]], sound.rate)

    def _play(self) -> None:
        from yaptracker.voice.arriving import Line
        from yaptracker.voice.engine import GAP_S

        while True:
            round_, job, sound, made, follow, who = self._sounds.get()
            with self._lock:
                wanted = round_ == self._round
                if wanted:
                    self._sounding = round_
            paused = 0.0
            if wanted:  # the pause counts as sounding: a hush must end it
                paused, awake = self._pause(round_, who, sound)
                wanted = round_ == self._round
            if not wanted:
                if isinstance(sound, Line):
                    sound.close()
                with self._lock:
                    if self._sounding == round_:
                        self._sounding = None
                self._send("skipped", job, "hushed")
                continue
            self._send("playing", job, *made)
            whole, why, sounded = True, "", 0.0
            try:
                online = isinstance(sound, Line)
                played = self._sound(sound, awake)
                first = played.started
                if online:
                    whole = played.whole and not sound.arriving.broke
                    if played.error or sound.arriving.broke:  # it ended in a fade
                        why = "its online sound broke off"
                        self._send("trouble", f"line {job}: its online sound broke off")
                else:
                    whole = played.whole
                tail = 0.0 if online or follow is not None else min(TAIL_S, sound.tail)
                if follow is not None and whole:  # that was the name: its line is made meanwhile
                    ended = played.ended
                    with self._lock:  # nothing sounds while the line is waited for: a hush
                        self._sounding = None  # must not wait for it (it looks at the round)
                    line = None
                    while line is None and round_ == self._round:
                        try:
                            line = follow.get(timeout=FOLLOW_LOOK_S)
                        except queue.Empty:
                            if time.monotonic() - ended > FOLLOW_S:
                                line = "failed: the line never came"
                    with self._lock:
                        wanted = round_ == self._round and not isinstance(line, str)
                        if wanted:
                            self._sounding = round_
                    if not wanted:
                        self._ended, self._ended_who, self._ended_tail = ended, who, 0.0
                        self._send("skipped", job, line if isinstance(line, str) else "hushed")
                        continue
                    sound, took, worked, sound_s = line
                    # A breath between the name and its line, as between the parts of one
                    # sound; a line that was ready sooner waits for it.
                    while time.monotonic() < ended + GAP_S and round_ == self._round:
                        time.sleep(PAUSE_LOOK_S)
                    self._send("joined", job, time.monotonic() - ended, took, worked, sound_s)
                    played = self._sound(sound, awake=True)
                    whole, tail = played.whole, min(TAIL_S, sound.tail)
                sounded = played.ended - first if first else 0.0
                self._ended, self._ended_who, self._ended_tail = played.ended, who, tail
                if not whole and not why:
                    why = "hushed" if round_ != self._round else "stopped"
            except Exception as error:  # no sound device: the line is lost, the voice lives
                self._send("skipped", job, f"no sound: {type(error).__name__}: {error}")
            else:
                self._send("done", job, whole and round_ == self._round, memory_mb(), sounded,
                           why, paused, time.process_time())  # fmt: skip
            finally:
                with self._lock:
                    self._sounding = None


class _Ahead:
    """Sounds to have ready (#1030), on the making thread, between lines. A new list is loaded
    from its folder at once, also during a match (reading a file costs nothing); what is
    missing is made one sound a step, and only while the parent doesn't say "rest"."""

    def __init__(self, engine, sounds, send) -> None:
        self._engine, self._sounds, self._send = engine, sounds, send
        self._folder: Path | None = None
        self._todo: list[tuple] = []  # (key, words, lang, voice, speed, steps)
        self._wanted = self._made = 0
        self._cpu = 0.0

    def step(self, plan: tuple | None, resting: bool) -> None:
        import numpy as np

        from yaptracker.voice.ahead import file_of
        from yaptracker.voice.cache import key_of
        from yaptracker.voice.engine import spoken

        if plan is not None:
            folder, items, speed, steps = plan
            self._folder, self._todo, self._made, self._cpu = Path(folder), [], 0, 0.0
            keys = {}
            for words, lang, voice in items:
                keys[key_of(words, lang, voice, speed, steps)] = (words, lang, voice)
            self._wanted = len(keys)
            self._sounds.only(set(keys))  # another speed, a voice no longer ticked
            for key, (words, lang, voice) in keys.items():
                file = self._folder / file_of(key)
                try:
                    self._sounds.pin(key, np.load(file))
                    continue
                except Exception:  # not there yet, empty or half written: made anew
                    pass
                pcm = self._sounds.kept(key)
                if pcm is not None:  # made this evening, or for a list before: now on disk too
                    self._sounds.pin(key, pcm)
                    self._save(key, pcm)
                else:
                    self._todo.append((key, words, lang, voice, speed, steps))
            names = {file_of(key) for key in keys}
            with contextlib.suppress(OSError):
                for old in self._folder.glob("*.npy"):
                    if old.name not in names:
                        old.unlink()
            self._send("ahead", 0, self._wanted - len(self._todo), self._wanted, 0.0)
        if self._todo and not resting:
            key, words, lang, voice, speed, steps = self._todo.pop(0)
            cpu = time.thread_time()
            audio = spoken(self._engine, words, lang, voice, speed, steps)
            self._cpu += time.thread_time() - cpu
            if len(audio):
                pcm = self._sounds.pcm(audio)
                self._sounds.pin(key, pcm)
                self._made += 1
                self._save(key, pcm)
            else:
                self._wanted -= 1  # nothing to say in it: not a sound to wait for
            if not self._todo:  # the list is through
                self._send("ahead", self._made, self._wanted, self._wanted, self._cpu)

    def _save(self, key: tuple, pcm) -> None:
        import numpy as np

        from yaptracker.voice.ahead import file_of

        with contextlib.suppress(OSError):  # a full disk: it is made again next time
            self._folder.mkdir(parents=True, exist_ok=True)
            part = self._folder / (file_of(key) + ".part")
            with open(part, "wb") as file:
                np.save(file, pcm)
            os.replace(part, self._folder / file_of(key))


def _main(down, up, folder, make_engine, make_output=real_output, late_s: float = 0.0,
          make_speech=real_speech) -> None:  # fmt: skip
    """The child's whole life."""
    priority.brakes(False)  # normal priority, efficiency mode off by name (#998)
    try:
        _Server(down, up, Path(folder), make_engine, make_output, late_s,
                make_speech).serve()  # fmt: skip
    finally:
        os._exit(0)  # not through the worker's teardown: it may be in the middle of a line


class VoiceChild:
    """The parent's end. Nothing here waits for the child: say() and hush() only send, and what
    comes back arrives in `on_event(kind, *details)` on this object's own thread. `on_gone(why)`:
    the process ended though nobody stopped it."""

    def __init__(
        self,
        folder: Path,
        on_event: Callable[..., None] = lambda *event: None,
        on_gone: Callable[[str], None] = lambda why: None,
        make_engine: Callable = real_engine,
        make_output: Callable = real_output,
        late_s: float = 0.0,
        make_speech: Callable = real_speech,
    ) -> None:
        self._folder, self._make_engine = folder, make_engine
        self._make_output, self._make_speech = make_output, make_speech
        self._late_s = late_s
        self.on_event, self.on_gone = on_event, on_gone
        self._lock = threading.Lock()
        self._process: multiprocessing.process.BaseProcess | None = None
        self._down = None
        self._stopped = False
        self._ids = 0
        self.cpu_s = 0.0  # the process's, as it last said: for the "whole app" numbers
        self.pid: int | None = None

    def start(self) -> None:
        """Raises OSError when the process can't start."""
        context = multiprocessing.get_context("spawn")  # Windows has nothing else
        down_theirs, down_ours = context.Pipe(duplex=False)
        up_ours, up_theirs = context.Pipe(duplex=False)
        process = context.Process(
            target=_main, name="voice child", daemon=True,
            args=(down_theirs, up_theirs, str(self._folder), self._make_engine,
                  self._make_output, self._late_s, self._make_speech),
        )  # fmt: skip
        os.environ[CHILD_ENV] = "1"
        try:
            process.start()
        except BaseException as error:
            down_ours.close()
            up_ours.close()
            if isinstance(error, Exception) and not isinstance(error, OSError):
                raise OSError(f"{type(error).__name__}: {error}") from error
            raise
        finally:
            os.environ.pop(CHILD_ENV, None)
            down_theirs.close()  # ours are the only other ends: each side sees the other go
            up_theirs.close()
        with self._lock:
            self._process, self._down, self.pid = process, down_ours, process.pid
        threading.Thread(
            target=self._listen, args=(process, up_ours), name="voice child's answers", daemon=True
        ).start()

    @property
    def alive(self) -> bool:
        process = self._process
        return process is not None and process.is_alive()

    def say(self, text: str | tuple[str, ...], lang: str, voice: int, speed: float,
            volume: float, steps: int, online: tuple[str, str] | None = None,
            who: int = 0) -> int | None:  # fmt: skip
        """Its id for the events to come; None when the child isn't there. online: (model,
        voice) of an online voice for name and line; `voice` speaks both when the online
        voice can't. who: a number for who speaks, for the pause between two people."""
        with self._lock:
            self._ids += 1
            job = self._ids
            sent = self._tell(("say", job, text, lang, voice, speed, volume, steps, online,
                               who))  # fmt: skip
            return job if sent else None

    def key(self, key: str) -> None:
        """The user's OpenRouter key for online voices, or "": none of them. Over the pipe
        only."""
        with self._lock:
            self._tell(("key", key))

    def hush(self) -> None:
        """Silence at once: the line that sounds is cut, the ones waiting are forgotten."""
        with self._lock:
            self._tell(("hush",))

    def ahead(self, folder: Path, items: list, speed: float, steps: int) -> None:
        """Sounds to have ready: loaded from the folder, the missing ones made between lines."""
        with self._lock:
            self._tell(("ahead", str(folder), items, speed, steps))

    def rest(self, yes: bool) -> None:
        """A match runs (yes): nothing is made ahead until it is over."""
        with self._lock:
            self._tell(("rest", yes))

    def _tell(self, message) -> bool:
        if self._down is None or self._stopped:
            return False
        try:
            self._down.send(message)
            return True
        except (BrokenPipeError, OSError, ValueError):
            return False

    def _listen(self, process, up) -> None:
        try:
            while True:
                try:
                    event = up.recv()
                except (EOFError, OSError):
                    break
                if event[0] in ("ready", "done"):
                    self.cpu_s = float(event[-1])
                try:
                    self.on_event(*event)
                except Exception:
                    log.exception("voice: an answer of the voice's process went wrong here")
        finally:
            up.close()
        process.join(2.0)
        if not self._stopped:
            self.on_gone(f"exit code {process.exitcode}")

    def stop(self) -> None:
        """For good. The sound ends with the process."""
        with self._lock:
            self._stopped = True
            process, down = self._process, self._down
            self._process = self._down = self.pid = None
        if down is not None:
            with contextlib.suppress(OSError, ValueError):
                down.send(None)
            down.close()
        if process is not None:
            process.join(1.0)
            if process.is_alive():
                process.kill()
                process.join(1.0)
