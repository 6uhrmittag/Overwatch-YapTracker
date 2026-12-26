"""Where the voice comes out (#982): the PC's normal sound output, through Windows' own
PlaySound (winmm, standard library only). Only in the voice's own process. Nothing goes into the
game or voice chat.

`play` returns when the sound is over; `stop` is called from another thread and cuts it."""

import io
import sys
import threading
import wave
from typing import Protocol


class Player(Protocol):
    def play(self, wav: bytes) -> None: ...

    def stop(self) -> None: ...


SND_ASYNC, SND_NODEFAULT, SND_MEMORY, SND_NOSTOP = 0x1, 0x2, 0x4, 0x10
TAIL_S = 0.25  # the sound card is a little behind: the last word isn't cut


def _length(sound: bytes) -> float:
    with wave.open(io.BytesIO(sound)) as file:
        return file.getnframes() / file.getframerate()


class WinSound:
    """PlaySound from memory, started without waiting (SND_ASYNC) and then waited for here.
    Not `winsound.PlaySound`: it plays from memory only while it blocks, and Windows then makes
    every stop from another thread wait until the sound is over (measured, #983: 5-7 s for a
    6 s sound). The async play stops at once; Windows reads the bytes while it plays, so they
    are held here until it is over or stopped."""

    def __init__(self) -> None:
        import ctypes

        self._play = ctypes.WinDLL("winmm", use_last_error=True).PlaySoundW
        self._play.argtypes = (ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint32)
        self._play.restype = ctypes.c_int
        self._cut = threading.Event()
        self._held: bytes | None = None

    def play(self, sound: bytes) -> None:
        self._cut.clear()
        self._held = sound
        try:
            if not self._play(sound, None, SND_MEMORY | SND_ASYNC | SND_NODEFAULT):
                raise OSError("Windows didn't play the sound (no sound output?)")
            self._cut.wait(_length(sound) + TAIL_S)
        finally:
            self._play(None, None, 0)  # over or cut: Windows lets go of the bytes
            self._held = None

    def stop(self) -> None:
        self._cut.set()
        self._play(None, None, 0)

    def busy(self) -> bool:
        """Something of ours still sounds (for the check on Windows, not for the app)."""
        quiet = _silence(0.05)
        played = self._play(quiet, None, SND_MEMORY | SND_ASYNC | SND_NODEFAULT | SND_NOSTOP)
        if played:
            self._play(None, None, 0)
        return not played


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
