"""Where the voice comes out (#982, #1078): the PC's normal sound output, through Windows'
`waveOut` (winmm, through ctypes, standard library only). Only in the voice's own process.
Nothing goes into the game or voice chat. Every line plays here, one after the other on one
thread: the ones made on the PC, and the online ones.

Sound plays while it still arrives (#1032, #1041): an online voice sends a line in pieces, and
waiting for the last one would give away the half second it is faster by. A line made on the PC
is one piece.

`play` takes the pieces as they come (16 bit, mono) and returns when the last sample has played;
`stop` is called from another thread and is silent at once.

- The first sample plays once START_S of sound is there (or all of it): a line never starts
  with a stutter.
- The pieces are read on a thread of their own, so a network that waits never holds the sound.
- Sound that runs dry before more came leaves no click: one block is always held back, and it
  ends in a fade when nothing follows in time; the next block begins with one.
- The output stays open between lines: opening it took 0.1 to 0.5 s beside a match (measured on
  Marv's PC, 2026-12-28). One for each rate (the PC's voice has 44.1 kHz, the online ones
  24 kHz), so lines of both kinds in turn open nothing anew. `close` lets them go.
- A line is over when Windows says it is done with its last block, not when its length has gone
  by (#1011: ended by the clock, the last word was cut). `Played` has when Windows took the
  first block and when it was done with the last one.
- Windows reads the blocks while they play: each one and its header are held here until Windows
  says it is done with them. Asked with a look every LOOK_S, never with a callback: a callback
  would run on Windows' own thread, in the middle of Python's.
"""

import contextlib
import ctypes
import sys
import threading
import time
from collections import deque
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Protocol

import numpy as np

WAVE_MAPPER, WAVE_FORMAT_PCM, WHDR_DONE = 0xFFFFFFFF, 1, 0x1
START_S = 0.15  # this much sound is there before the first sample plays
BLOCK_S = 0.04  # the pieces handed to Windows; one of them is held back while more may come
LOOK_S = 0.01  # how often to look for new pieces and for blocks Windows is done with
LATE_S = 3.0  # Windows still holds a block this long after it should have played: given up


class WAVEFORMATEX(ctypes.Structure):
    _fields_ = [
        ("wFormatTag", ctypes.c_uint16), ("nChannels", ctypes.c_uint16),
        ("nSamplesPerSec", ctypes.c_uint32), ("nAvgBytesPerSec", ctypes.c_uint32),
        ("nBlockAlign", ctypes.c_uint16), ("wBitsPerSample", ctypes.c_uint16),
        ("cbSize", ctypes.c_uint16),
    ]  # fmt: skip


class WAVEHDR(ctypes.Structure):
    _fields_ = [
        ("lpData", ctypes.c_void_p), ("dwBufferLength", ctypes.c_uint32),
        ("dwBytesRecorded", ctypes.c_uint32), ("dwUser", ctypes.c_size_t),
        ("dwFlags", ctypes.c_uint32), ("dwLoops", ctypes.c_uint32),
        ("lpNext", ctypes.c_void_p), ("reserved", ctypes.c_size_t),
    ]  # fmt: skip


@dataclass
class Played:
    seconds: float  # of sound handed to the sound output
    whole: bool  # False: stopped, or the pieces ended with an error
    dry: int = 0  # how often the sound ran dry before more came
    error: str = ""  # what went wrong with the pieces ("" when nothing did)
    started: float = 0.0  # when Windows took the first block (monotonic); 0: it never did
    ended: float = 0.0  # when Windows was done with the last one, or the sound was cut


class Output(Protocol):
    def play(self, chunks: Iterable[bytes], rate: int, gain: float = 1.0) -> Played: ...

    def stop(self) -> None: ...

    def close(self) -> None: ...


def _winmm():
    mm = ctypes.WinDLL("winmm")
    handle, pointer, size = ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint32
    mm.waveOutOpen.argtypes = (pointer, ctypes.c_uint32, pointer, ctypes.c_size_t,
                               ctypes.c_size_t, ctypes.c_uint32)  # fmt: skip
    for name in ("waveOutPrepareHeader", "waveOutWrite", "waveOutUnprepareHeader"):
        getattr(mm, name).argtypes = (handle, pointer, size)
    mm.waveOutReset.argtypes = mm.waveOutClose.argtypes = (handle,)
    return mm


def faded(block: bytes, out: bool) -> bytes:
    """The block's loudness going to nothing (out) or coming from nothing: no click."""
    samples = np.frombuffer(block, "<i2").astype(np.float32)
    ramp = np.linspace(1.0, 0.0, len(samples)) if out else np.linspace(0.0, 1.0, len(samples))
    return (samples * ramp).astype("<i2").tobytes()


def louder(block: bytes, gain: float) -> bytes:
    """The volume in the samples, never past what 16 bit hold."""
    if gain == 1.0:
        return block
    samples = np.frombuffer(block, "<i2").astype(np.float32) * gain
    return np.clip(samples, -32768, 32767).astype("<i2").tobytes()


class _Feed:
    """The pieces, read on a thread of their own: the network may wait, the sound must not."""

    def __init__(self, chunks: Iterable[bytes]) -> None:
        self._chunks, self._parts, self._lock = chunks, [], threading.Lock()
        self.over, self.error = False, ""
        self._closed = False
        threading.Thread(target=self._run, name="voice stream", daemon=True).start()

    def _run(self) -> None:
        try:
            for chunk in self._chunks:
                if self._closed:  # stopped: nobody takes the rest, so it isn't read either
                    break
                with self._lock:
                    self._parts.append(bytes(chunk))
        except Exception as error:  # the connection broke: what came is played, faded out
            if not self._closed:
                self.error = f"{type(error).__name__}: {error}"
        finally:
            self.over = True
            self._end()  # on this thread: a generator can only be closed where it runs

    def take(self) -> bytes:
        with self._lock:
            parts, self._parts = self._parts, []
        return b"".join(parts)

    def close(self) -> None:
        """The sound is over or stopped: no more pieces are read. Whoever sends them is told
        at once when that works from here (an HTTP answer that waits for the network is
        closed, and its read ends); a generator that waits right now can't be closed from
        another thread, it ends on its own after its next piece."""
        self._closed = True
        self._end()

    def _end(self) -> None:
        close = getattr(self._chunks, "close", None)
        if close is not None:
            with contextlib.suppress(Exception):
                close()


class WaveOut:
    """`mm`: winmm, or a fake. One thread plays; `stop` may come from any."""

    def __init__(self, mm=None) -> None:
        self._mm = mm or _winmm()
        self._cut = threading.Event()
        self._handles: dict[int, ctypes.c_void_p] = {}  # rate -> its output, kept open
        self._handle: ctypes.c_void_p | None = None  # the one that plays now
        self._playing_rate = 1
        self._first = 0.0  # when Windows took this line's first block
        self._due = 0.0  # when everything handed to Windows so far should have played

    def stop(self) -> None:
        self._cut.set()

    def open(self, rate: int) -> None:
        """The sound output for this rate, kept open. Before a line's first piece is there, so
        opening it costs the line nothing. Raises OSError when Windows has none."""
        handle = self._handles.get(rate)
        if handle is None:
            handle = ctypes.c_void_p()
            form = WAVEFORMATEX(WAVE_FORMAT_PCM, 1, rate, rate * 2, 2, 16, 0)
            if self._mm.waveOutOpen(ctypes.byref(handle), WAVE_MAPPER, ctypes.byref(form),
                                    0, 0, 0):  # fmt: skip
                raise OSError("Windows has no sound output for the voice")
            self._handles[rate] = handle
        self._handle, self._playing_rate = handle, rate

    def close(self) -> None:
        handles, self._handles, self._handle = self._handles, {}, None
        for handle in handles.values():
            self._mm.waveOutReset(handle)
            self._mm.waveOutClose(handle)

    def play(self, chunks: Iterable[bytes], rate: int, gain: float = 1.0) -> Played:
        self._cut.clear()
        self.open(rate)  # before anything is read: without an output nothing is asked for
        feed = _Feed(chunks)
        held: deque = deque()  # (header, buffer) Windows still reads: kept until it is done
        broken = False
        self._first = self._due = 0.0
        try:
            played = self._play(feed, rate, gain, held)
            played.started, played.ended = self._first, time.monotonic()
            return played
        except OSError:  # the output went away (a headset unplugged): the next line opens anew
            broken = True
            raise
        finally:
            feed.close()
            if self._handle is not None:
                if held:  # stopped, or failed: silence now, and Windows lets go of every block
                    self._mm.waveOutReset(self._handle)
                for header, _ in held:
                    self._mm.waveOutUnprepareHeader(
                        self._handle, ctypes.byref(header), ctypes.sizeof(header)
                    )
                if broken:
                    self.close()

    def _play(self, feed: _Feed, rate: int, gain: float, held: deque) -> Played:
        block, start = int(BLOCK_S * rate) * 2, int(START_S * rate) * 2
        ready: deque[bytes] = deque()  # whole blocks not yet handed to Windows
        rest = b""
        started = dry = False
        played = dried = 0
        while not self._cut.is_set():
            over = feed.over  # before the take: a piece that came just before the end is in it
            rest += feed.take()
            while len(rest) >= block:
                ready.append(rest[:block])
                rest = rest[block:]
            if over and len(rest) >= 2:
                rest = rest[: len(rest) // 2 * 2]  # half a sample at the end is no sound
                if ready and len(rest) < block // 2:
                    ready[-1] += rest  # too short for a fade of its own
                else:
                    ready.append(rest)
                rest = b""
            while held and held[0][0].dwFlags & WHDR_DONE:
                header, _ = held.popleft()
                self._mm.waveOutUnprepareHeader(
                    self._handle, ctypes.byref(header), ctypes.sizeof(header)
                )
            started = started or over or sum(map(len, ready)) >= start
            if started:
                # One block stays here while more may come. When Windows is on its last block
                # and nothing followed, that block goes out ending in a fade, while the last
                # one still plays: the sound runs dry without a click. It then waits for
                # START_S of sound again, and the first block after begins with a fade.
                last = over and not feed.error
                while len(ready) > (0 if last else 1):
                    piece = ready.popleft()
                    if dry:
                        piece, dry = faded(piece, out=False), False
                    played += self._write(louder(piece, gain), held)
                if ready and not last and (over or len(held) <= 1):
                    piece = ready.popleft()
                    if dry:  # one block alone after a dry spell: in and out
                        piece = faded(piece, out=False)
                    played += self._write(louder(faded(piece, out=True), gain), held)
                    dry, dried, started = True, dried + (0 if over else 1), over
            if over and not ready and not held:
                return Played(played / 2 / rate, not feed.error, dried, feed.error)
            if held and time.monotonic() > self._due + LATE_S:
                # Windows never called a block done (the output went away in the middle):
                # the line is given up, and the next one opens the output anew.
                raise OSError("Windows never finished the sound")
            time.sleep(LOOK_S)
        return Played(played / 2 / rate, False, dried, feed.error)

    def _write(self, piece: bytes, held: deque) -> int:
        buffer = ctypes.create_string_buffer(piece, len(piece))
        header = WAVEHDR(ctypes.cast(buffer, ctypes.c_void_p), len(piece), 0, 0, 0, 0, None, 0)
        size = ctypes.sizeof(header)
        if self._mm.waveOutPrepareHeader(self._handle, ctypes.byref(header), size):
            raise OSError("Windows didn't take the sound")
        held.append((header, buffer))  # from here on Windows may read it
        if self._mm.waveOutWrite(self._handle, ctypes.byref(header), size):
            raise OSError("Windows didn't take the sound")
        now = time.monotonic()
        self._first = self._first or now
        self._due = max(self._due, now) + len(piece) / 2 / self._playing_rate
        return len(piece)


class SilentOutput:
    """No loudspeaker (Linux, --dev, tests): a line "plays" for as long as it would sound, at
    most `seconds`, so queueing and stopping behave as on Windows."""

    def __init__(self, seconds: float = 0.0) -> None:
        self._seconds, self._cut = seconds, threading.Event()

    def play(self, chunks: Iterable[bytes], rate: int, gain: float = 1.0) -> Played:
        self._cut.clear()
        size, error = 0, ""
        try:
            for chunk in chunks:
                size += len(chunk)
                if self._cut.is_set():
                    break
        except Exception as failed:
            error = f"{type(failed).__name__}: {failed}"
        sound = size // 2 / rate
        started = time.monotonic()
        cut = self._cut.wait(min(self._seconds, sound))
        return Played(sound, not cut and not error, 0, error, started, time.monotonic())

    def stop(self) -> None:
        self._cut.set()

    def close(self) -> None:
        pass


def output() -> Output:
    return WaveOut() if sys.platform == "win32" else SilentOutput()
