"""The voice in its own process (#982), like the chat reader's OCR (ocr/child.py): making a line
of speech takes about a second of one core, and that must never sit in the process that
captures, reads and stores chat. It also plays the sound, so stopping it is one message away.

One thread of work, at normal priority (#998): it does nothing between lines, and a line is a
second of one core. Below normal, that second took up to 40 s to get beside a match on an
8-core PC at 100 %, and the line was read half a minute late. A line that still waits longer
than LATE_S for a core while it is made is dropped. The process is started only while "Read
chat aloud" is on, and it ends when the parent says so or goes (its pipe closes, also when
the parent is killed). Two one-way pipes: lines to say go down one, what happened to them
comes up the other.

Down: ("say", id, text, lang, voice, speed, volume, steps, online) | ("hush",) | None (end).
      online: None, or (model, voice) for an online voice (#1032, voice/online.py): the line's
      own words are asked of OpenRouter and play while they arrive; its name is made here and
      goes in front. No first sound in time, an error, no key: the line is made here, as ever.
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
      ("done", id, whole, mb, cpu)                it ended; whole=False: cut by a hush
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
NAME_TAIL_S = 0.1  # sound.TAIL_S: the player waits this long after a sound's last sample
PACE_WEIGHT = 0.3  # how much the newest line counts in that guess
FOLLOW_S = 60.0  # the line after a name never comes (it can't happen): the sound thread goes on
FOLLOW_LOOK_S = 0.05  # how often a hush is looked for while the line after a name is made
WARM_S = 5.0  # in a match, this often it is seen to that a connection for online voices is open
ONLINE_NAME = 0.8  # of full scale: a name in front of an online line, as loud as that line


def real_engine(folder: Path):
    from yaptracker.voice.engine import Supertonic

    return Supertonic(folder)


def real_player():
    from yaptracker.voice import sound

    return sound.player()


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

    def __init__(self, down, up, folder: Path, make_engine, make_player, late_s: float = 0.0,
                 make_output=real_output, make_speech=real_speech) -> None:  # fmt: skip
        from yaptracker.voice.arriving import Kept

        self._down, self._up, self._folder = down, up, folder
        self._late_s = late_s or LATE_S
        self._make_engine, self._player = make_engine, make_player()
        # Online voices (#1032): where their sound comes out as it arrives, who asks for it,
        # and the lines that came whole.
        self._output, self._speech, self._kept = make_output(), make_speech(), Kept()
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
                self._player.stop()
                self._output.stop()  # an online line plays through this one
            time.sleep(0.02)

    def _make(self) -> None:
        from yaptracker.voice.cache import Sounds, key_of
        from yaptracker.voice.engine import joined, spoken, wav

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
            round_, asked, job, text, lang, voice, speed, volume, steps, online = line
            if round_ != self._round:
                self._send("skipped", job, "hushed")
                continue
            wall, cpu = time.monotonic(), time.thread_time()
            texts = [text] if isinstance(text, str) else [part for part in text if part]
            # An online voice first, before anything joins a name to its line below: only
            # the line's own words may go out.
            if online is not None and self._online(engine, sounds, line, texts):
                continue
            name = None  # a name to make afterwards, for the next time
            follow = None  # the name sounds already: the line goes to the sound thread here
            try:
                parts, kept = [], 0
                keys = [key_of(part, lang, voice, speed, steps) for part in texts]
                if len(texts) == 2 and keys[0] in sounds and keys[1] not in sounds:
                    follow = self._name_first(sounds.get(keys[0]), texts[1], engine.rate, volume,
                                              (round_, job, wall - asked))  # fmt: skip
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
                sound = wav(audio, engine.rate, volume) if len(audio) else b""
            except Exception as error:
                self._skip(job, f"failed: {type(error).__name__}: {error}", follow)
                continue
            if not sound:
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
            self._sounds.put((round_, job, sound, made, None))  # waits while one waits already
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

    def _online(self, engine, sounds, line: tuple, texts: list[str]) -> bool:
        """An online voice speaks the line. True: it is on its way to the sound thread (or it
        was hushed). False: the PC's voice makes it, as if nobody had asked.

        What goes out is the line's own words, `texts[-1]`, and nothing else. Its name
        ("Noodle says") is made here meanwhile and goes in front of the line's sound."""
        from yaptracker.voice import online as net
        from yaptracker.voice.arriving import Arriving, Line, kept, key_of, name_pcm
        from yaptracker.voice.cache import key_of as local_key
        from yaptracker.voice.engine import spoken

        round_, asked, job, text, lang, voice, speed, volume, steps, (model, voice_id) = line
        # The line by its place, never "the last part that isn't empty": with an empty line
        # that would be the name, and a name never goes out.
        words = text if isinstance(text, str) else (text[-1] if text else "")
        wall, cpu = time.monotonic(), time.thread_time()
        offered = net.MODELS.get(model)
        who = offered.voice(voice_id) if offered is not None else None
        with self._lock:
            key = self._key

        def told(how: str, why: str = "", sent: bool = False, first: float = 0.0,
                 anew: bool = False) -> None:  # fmt: skip
            self._send("online", job, how, why, sent, len(words), model, voice_id, first, anew)

        if not isinstance(words, str) or not words.strip() or not 1 <= len(texts) <= 2:
            told("failed", "no line to speak")
            return False
        if who is None or not key:
            told("failed", "not a voice the app offers" if who is None else "no OpenRouter key")
            return False
        kept_key = key_of(model, voice_id, words, speed)
        found = self._kept.get(kept_key)
        box: dict = {}
        asking = None
        if found is None:

            def ask() -> None:
                try:
                    box["answer"] = self._speech.ask(key, model, voice_id, words, speed)
                except Exception as error:
                    box["error"] = error

            asking = threading.Thread(target=ask, name="voice asks", daemon=True)
            asking.start()
        head = b""
        if len(texts) == 2:  # the name: kept, or made while the answer is on its way
            try:
                name_key = local_key(texts[0], lang, voice, speed, steps)
                name = sounds.get(name_key)
                if name is None:
                    name = spoken(engine, texts[0], lang, voice, speed, steps)
                    sounds.put(name_key, name)
                if len(name):
                    head = name_pcm(name, engine.rate, net.RATE, ONLINE_NAME * volume)
            except Exception as error:  # the line still sounds, without its name
                self._send("trouble", f"a name for an online line: {type(error).__name__}")
        if asking is not None:
            asking.join()  # FIRST_S at the latest: `ask` gives up by itself
            error = box.get("error")
            if error is not None:
                told("failed", str(error) or type(error).__name__, bool(getattr(error, "sent", 0)))
                return False
            answer = box["answer"]
            arriving = Arriving(answer, lambda rate, pcm: self._kept.put(kept_key, rate, pcm))
            told("asked", "", True, answer.first_s, answer.anew)
        else:
            arriving = kept(*found)
            told("kept")
        if arriving.rate != net.RATE and head:  # never yet: the name would be at the wrong rate
            head = b""
        sound = Line(arriving, head, who.gain * min(1.0, max(0.0, volume)), len(words))
        if round_ != self._round:
            sound.close()
            self._send("skipped", job, "hushed")
            return True
        seconds = sound.seconds()
        if found is not None:  # all there: its length is known, whatever its thread is at
            seconds = len(head) / 2 / net.RATE + len(found[1]) / 2 / found[0]
        made = (wall - asked, time.monotonic() - wall, time.thread_time() - cpu,
                seconds, (int(found is not None), 1, "online"))  # fmt: skip
        self._sounds.put((round_, job, sound, made, None))  # waits while one waits already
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
        from yaptracker.voice.engine import joined, wav

        with self._lock:
            quiet = self._sounding is None
        if self._pace is None or not quiet or not self._sounds.empty() or not len(name):
            return None  # a line sounds anyway: this one is made meanwhile, whole
        if not any(letter.isalnum() for letter in line):
            return None  # nothing to say in it (engine.say): its name must not sound alone
        # No silence behind the name: Windows starts the line's sound 0.13-0.67 s after it is
        # asked to (#1011), and that is the pause already.
        head = joined([name], rate, tail=0.0)
        make_s, sound_s = (per_letter * len(line) for per_letter in self._pace)
        if make_s > len(head) / rate + NAME_GAP_S:
            return None
        round_, number, waited = job
        follow: queue.Queue = queue.Queue(maxsize=1)
        made = (waited, 0.0, 0.0, len(head) / rate + sound_s, (1, 2, "name first"))
        self._sounds.put((round_, number, wav(head, rate, volume), made, follow))
        return follow

    def _skip(self, job: int, why: str, follow=None) -> None:
        """A line that never sounds. Its name may sound already: then the sound thread says so,
        after the name."""
        if follow is None:
            self._send("skipped", job, why)
        else:
            follow.put(why)

    def _play(self) -> None:
        from yaptracker.voice.arriving import Line

        while True:
            round_, job, sound, made, follow = self._sounds.get()
            with self._lock:
                wanted = round_ == self._round
                if wanted:
                    self._sounding = round_
            if not wanted:
                if isinstance(sound, Line):
                    sound.close()
                self._send("skipped", job, "hushed")
                continue
            self._send("playing", job, *made)
            whole = True
            try:
                if isinstance(sound, Line):  # an online line: it plays while it arrives
                    try:
                        played = self._output.play(sound.chunks(), sound.rate)
                    finally:
                        sound.close()
                    whole = played.whole and not sound.arriving.broke
                    if played.error or sound.arriving.broke:  # it ended in a fade
                        self._send("trouble", f"line {job}: its online sound broke off")
                else:
                    self._player.play(sound)
                if follow is not None:  # that was the name: its line is made meanwhile
                    ended = time.monotonic()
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
                        self._send("skipped", job, line if isinstance(line, str) else "hushed")
                        continue
                    sound, took, worked, sound_s = line
                    # The pause one hears is longer than the wait here: the name's sound was
                    # over NAME_TAIL_S before play() came back, and Windows starts the line's
                    # sound late (0.13-0.67 s on Marv's PC, #1011), which nobody can measure.
                    gap = time.monotonic() - ended + NAME_TAIL_S
                    self._send("joined", job, gap, took, worked, sound_s)
                    self._player.play(sound)
            except Exception as error:  # no sound device: the line is lost, the voice lives
                self._send("skipped", job, f"no sound: {type(error).__name__}: {error}")
            else:
                self._send("done", job, whole and round_ == self._round, memory_mb(),
                           time.process_time())  # fmt: skip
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


def _main(down, up, folder, make_engine, make_player, late_s: float = 0.0,
          make_output=real_output, make_speech=real_speech) -> None:  # fmt: skip
    """The child's whole life."""
    priority.brakes(False)  # normal priority, efficiency mode off by name (#998)
    try:
        _Server(down, up, Path(folder), make_engine, make_player, late_s, make_output,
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
        make_player: Callable = real_player,
        late_s: float = 0.0,
        make_output: Callable = real_output,
        make_speech: Callable = real_speech,
    ) -> None:
        self._folder, self._make_engine, self._make_player = folder, make_engine, make_player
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
                  self._make_player, self._late_s, self._make_output, self._make_speech),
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
            volume: float, steps: int,
            online: tuple[str, str] | None = None) -> int | None:  # fmt: skip
        """Its id for the events to come; None when the child isn't there. online: (model,
        voice) of an online voice for the line; `voice` then speaks its name, and the line
        too when the online voice can't."""
        with self._lock:
            self._ids += 1
            job = self._ids
            sent = self._tell(("say", job, text, lang, voice, speed, volume, steps, online))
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
