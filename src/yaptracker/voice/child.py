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
      text: the line, or its parts ("Noodle says", "nice"): each is a sound of its own, kept by
      itself and joined into one before it plays (#1028).
Up:   ("ready", load_s, mb, cpu) | ("broken", reason) once, after the model loaded (or not)
      ("playing", id, wait_s, make_s, cpu_s, sound_s, (kept, parts))   the line starts to
                                                  sound now; kept: how many of its parts
                                                  were made before (#1024)
      ("done", id, whole, mb, cpu)                it ended; whole=False: cut by a hush
`cpu`: the process's CPU seconds so far, for the app's "whole app" numbers; `mb`: its memory.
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
        while True:
            round_, asked, job, text, lang, voice, speed, volume, steps = self._jobs.get()
            if round_ != self._round:
                self._send("skipped", job, "hushed")
                continue
            wall, cpu = time.monotonic(), time.thread_time()
            texts = [text] if isinstance(text, str) else [part for part in text if part]
            name = None  # a name to make afterwards, for the next time
            try:
                parts, kept = [], 0
                if len(texts) == 2 and key_of(texts[0], lang, voice, speed, steps) not in sounds:
                    # A name nobody said yet: name and line as one sound, as before #1028. Two
                    # makings would cost this line about half a second of CPU more; the name
                    # alone is made once the line is on its way.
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
