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

Down: ("say", id, text, lang, voice, speed, volume, steps) | ("hush",) | None (end).
      ("ahead", folder, [(words, lang, voice)], speed, steps): sounds to have ready (#1030),
      loaded from the folder or made and saved there, one at a time while no line waits;
      ("rest", yes): a match runs, nothing is made ahead (the start: yes).
      text: the line, or its parts ("Noodle says", "nice"): each is a sound of its own, kept by
      itself and joined into one before it plays (#1028).
Up:   ("ready", load_s, mb, cpu) | ("broken", reason) once, after the model loaded (or not)
      ("playing", id, wait_s, make_s, cpu_s, sound_s, (kept, parts))   the line starts to
                                                  sound now; kept: how many of its parts
                                                  were made before (#1024)
      ("done", id, whole, mb, cpu)                it ended; whole=False: cut by a hush
`cpu`: the process's CPU seconds so far, for the app's "whole app" numbers; `mb`: its memory.
      ("ahead", made, ready, wanted, cpu_s)       a list was read (made 0) or is through:
                                                  `ready` of `wanted` sounds are there
      ("trouble", what)                           something failed that no line waits for
      ("skipped", id, why)                        never sounded: hushed first, nothing to say,
                                                  or "too late" (making it took too long)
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


def real_engine(folder: Path):
    from yaptracker.voice.engine import Supertonic

    return Supertonic(folder)


def real_player():
    from yaptracker.voice import sound

    return sound.player()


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

    def __init__(self, down, up, folder: Path, make_engine, make_player,
                 late_s: float = 0.0) -> None:  # fmt: skip
        self._down, self._up, self._folder = down, up, folder
        self._late_s = late_s or LATE_S
        self._make_engine, self._player = make_engine, make_player()
        self._jobs: queue.Queue = queue.Queue()
        self._sounds: queue.Queue = queue.Queue(maxsize=1)
        self._lock = threading.Lock()
        self._sending = threading.Lock()  # two threads answer over one pipe
        self._round = 0  # goes up with every hush: lines of an older round stay silent
        self._sounding: int | None = None  # the round of the line that plays right now
        self._plan: tuple | None = None  # the newest "ahead"; taken by the making thread
        self._resting = True  # nothing is made ahead until the parent says so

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
            time.sleep(0.02)

    def _make(self) -> None:
        from yaptracker.voice.cache import Sounds, key_of
        from yaptracker.voice.engine import joined, trimmed, wav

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
                try:
                    ahead.step(plan, resting)
                except Exception as error:  # never in the way of a line, but said in the log
                    self._send("trouble", f"making phrases ahead: {type(error).__name__}: {error}")
                continue
            round_, asked, job, text, lang, voice, speed, volume, steps = line
            if round_ != self._round:
                self._send("skipped", job, "hushed")
                continue
            wall, cpu = time.monotonic(), time.thread_time()
            texts = [text] if isinstance(text, str) else [part for part in text if part]
            name = None  # a name to make afterwards, for the next time
            try:
                parts, kept = [], 0
                keys = [key_of(part, lang, voice, speed, steps) for part in texts]
                if len(texts) == 2 and keys[0] not in sounds and keys[1] not in sounds:
                    # A name nobody said yet before a line nobody said yet: both as one sound,
                    # as before #1028. Two makings would cost this line about half a second of
                    # CPU more; the name alone is made once the line is on its way. (A line
                    # that is kept gets only its name made: one making as well.)
                    name, texts = texts[0], [f"{texts[0]}: {texts[1]}"]
                    whole = trimmed(engine.say(texts[0], lang, voice, speed, steps), engine.rate)
                    parts, texts = [whole], []
                for part in texts:
                    key = key_of(part, lang, voice, speed, steps)
                    audio = sounds.get(key)  # the same words by the same voice: made before
                    if audio is None:
                        audio = trimmed(engine.say(part, lang, voice, speed, steps), engine.rate)
                        sounds.put(key, audio)
                    else:
                        kept += 1
                    parts.append(audio)
                # the last part is the line itself: without it there is nothing to say
                audio = joined(parts if parts and len(parts[-1]) else [], engine.rate)
                sound = wav(audio, engine.rate, volume) if len(audio) else b""
            except Exception as error:
                self._send("skipped", job, f"failed: {type(error).__name__}: {error}")
                continue
            if not sound:
                self._send("skipped", job, "nothing to say")
                continue
            if round_ != self._round:
                self._send("skipped", job, "hushed")
                continue
            took, worked = time.monotonic() - wall, time.thread_time() - cpu
            # Only the time it waited for a core counts (#998): a long line on a slow PC takes
            # long to make and is still wanted; one that stood in line for 8 s is not.
            if took - worked > self._late_s:
                self._send("skipped", job, "too late")
                continue
            made = (wall - asked, took, worked, len(audio) / engine.rate, (kept, len(parts)))
            self._sounds.put((round_, job, sound, made))  # waits while one is waiting already
            if name and self._jobs.empty():  # nobody waits: the name for this speaker's next line
                with contextlib.suppress(Exception):
                    key = key_of(name, lang, voice, speed, steps)
                    sounds.put(key, trimmed(engine.say(name, lang, voice, speed, steps),
                                            engine.rate))  # fmt: skip

    def _play(self) -> None:
        while True:
            round_, job, sound, made = self._sounds.get()
            with self._lock:
                wanted = round_ == self._round
                if wanted:
                    self._sounding = round_
            if not wanted:
                self._send("skipped", job, "hushed")
                continue
            self._send("playing", job, *made)
            try:
                self._player.play(sound)
            except Exception as error:  # no sound device: the line is lost, the voice lives
                self._send("skipped", job, f"no sound: {type(error).__name__}: {error}")
            else:
                self._send("done", job, round_ == self._round, memory_mb(), time.process_time())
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
        from yaptracker.voice.engine import trimmed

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
            audio = trimmed(self._engine.say(words, lang, voice, speed, steps), self._engine.rate)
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


def _main(down, up, folder, make_engine, make_player, late_s: float = 0.0) -> None:
    """The child's whole life."""
    priority.brakes(False)  # normal priority, efficiency mode off by name (#998)
    try:
        _Server(down, up, Path(folder), make_engine, make_player, late_s).serve()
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
    ) -> None:
        self._folder, self._make_engine, self._make_player = folder, make_engine, make_player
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
                  self._make_player, self._late_s),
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
            volume: float, steps: int) -> int | None:  # fmt: skip
        """Its id for the events to come; None when the child isn't there."""
        with self._lock:
            self._ids += 1
            job = self._ids
            sent = self._tell(("say", job, text, lang, voice, speed, volume, steps))
            return job if sent else None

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
