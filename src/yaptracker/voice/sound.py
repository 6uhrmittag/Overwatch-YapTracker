"""Where the voice comes out (#982): the PC's normal sound output, through Windows' own
PlaySound (winmm, standard library only). Only in the voice's own process. Nothing goes into the
game or voice chat.

`play` returns when the sound is over; `stop` is called from another thread and cuts it."""

import io
import sys
import threading
import time
import wave
from typing import Protocol


class Player(Protocol):
    def play(self, wav: bytes) -> None: ...

    def stop(self) -> None: ...


SND_ASYNC, SND_NODEFAULT, SND_MEMORY, SND_NOSTOP = 0x1, 0x2, 0x4, 0x10
LATE_S = 3.0  # Windows may start a sound this late; past it the sound counts as over
LOOK_S = 0.05  # how often to ask Windows whether it still sounds
TAIL_S = 0.1


def _length(sound: bytes) -> float:
    with wave.open(io.BytesIO(sound)) as file:
        return file.getnframes() / file.getframerate()


def _winmm():
    import ctypes

    call = ctypes.WinDLL("winmm", use_last_error=True).PlaySoundW
    call.argtypes = (ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint32)
    call.restype = ctypes.c_int
    return call


class WinSound:
    """PlaySound from memory, started without waiting (SND_ASYNC) and then waited for here.
    Not `winsound.PlaySound`: it plays from memory only while it blocks, and Windows then makes
    every stop from another thread wait until the sound is over (measured, #983: 5-7 s for a
    6 s sound). The async play stops at once; Windows reads the bytes while it plays, so they
    are held here until it is over or stopped.

    Over is when Windows says so, not when the sound's length has gone by (#1011): Windows
    starts a sound late (0.13-0.67 s on Marv's PC with the game running, more when the PC is
    busy), and ending it by the clock cut the last word. `call`: PlaySoundW, or a fake."""

    def __init__(self, call=None) -> None:
        self._play = call or _winmm()
        self._cut = threading.Event()
        self._held: bytes | None = None
        self._quiet = _silence(LOOK_S)  # held for good: Windows reads it while it "plays"

    def play(self, sound: bytes) -> None:
        self._cut.clear()
        self._held = sound
        try:
            if not self._play(sound, None, SND_MEMORY | SND_ASYNC | SND_NODEFAULT):
                raise OSError("Windows didn't play the sound (no sound output?)")
            self._cut.wait(_length(sound))
            late = time.monotonic() + LATE_S
            # Windows refuses the look from the moment the sound was asked for, also before
            # its first sample (measured: looked at every 20 ms from the call on, never
            # accepted before the end), so a short line that starts late is waited for too.
            while not self._cut.is_set() and self.busy() and time.monotonic() < late:
                self._cut.wait(LOOK_S)
            self._cut.wait(TAIL_S)  # the sound card may still hold the last bit
        finally:
            self._play(None, None, 0)  # over or cut: Windows lets go of the bytes
            self._held = None

    def stop(self) -> None:
        self._cut.set()
        self._play(None, None, 0)

    def busy(self) -> bool:
        """Something of ours still sounds: a moment of silence that must not stop a sound
        (SND_NOSTOP) is refused while one plays. Accepted, it is what plays now; the caller
        ends it."""
        return not self._play(
            self._quiet, None, SND_MEMORY | SND_ASYNC | SND_NODEFAULT | SND_NOSTOP
        )


def _silence(seconds: float, rate: int = 8000) -> bytes:
    out = io.BytesIO()
    with wave.open(out, "wb") as file:
        file.setnchannels(1)
        file.setsampwidth(2)
        file.setframerate(rate)
        file.writeframes(bytes(2 * int(seconds * rate)))
    return out.getvalue()


class Silent:
    """No loudspeaker (Linux, --dev, tests): a line "plays" for as long as it would sound, at
    most `seconds`, so queueing and stopping behave as on Windows."""

    def __init__(self, seconds: float = 0.0) -> None:
        self._seconds, self._cut = seconds, threading.Event()

    def play(self, sound: bytes) -> None:
        self._cut.clear()
        self._cut.wait(min(self._seconds, _length(sound)))

    def stop(self) -> None:
        self._cut.set()


def player() -> Player:
    return WinSound() if sys.platform == "win32" else Silent()
