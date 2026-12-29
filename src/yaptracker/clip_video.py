"""Frames in, a yap clip out (#788): an MP4 that phones and TikTok take as it is.

The encoder sits behind a small door (`Writer`), so everything around it runs and is tested on
Linux: Windows' own H.264 encoder writes the file (`mf_writer.py`, #786), then the index moves to
the front and the result is checked. No encoder (not Windows, or Windows without H.264):
`VideoUnavailable`, in words the dialog can show.
"""

import contextlib
import sys
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import Protocol

from yaptracker import mp4

FPS = 30
SOUND_RATE, SOUND_BLOCK = 44_100, 4  # a video's sound: 16 bit, stereo, as mf_writer takes it
SOUND_BYTES = 24_000  # a second, as the file keeps it (AAC)
BITRATE = 8_000_000  # what the encoder aims for; flat chat cards need far less
MAX_BYTES = 50 * 1024 * 1024


class VideoUnavailable(RuntimeError):
    """No video could be written; the message says why, for the user."""


class Writer(Protocol):
    def write(self, frame: bytes) -> None: ...  # BGRX bytes, top row first

    def close(self) -> None: ...


Opener = Callable[[Path, int, int, int, int], Writer]


def windows_writer(path: Path, width: int, height: int, fps: int, bitrate: int,
                   sound: bool = False) -> Writer:  # fmt: skip
    if sys.platform != "win32":
        raise VideoUnavailable("Videos are made by Windows' own encoder: this needs Windows.")
    from yaptracker.mf_writer import EncoderError, MfWriter

    try:
        return MfWriter(path, width, height, fps, bitrate, sound)
    except EncoderError as error:
        raise VideoUnavailable(f"Windows couldn't start its video encoder: {error}.") from error


def write_mp4(
    path: Path,
    frames: Iterable[bytes],
    width: int,
    height: int,
    fps: int = FPS,
    opener: Opener = windows_writer,
    progress: Callable[[int], None] | None = None,
    count: int | None = None,
    sound: bytes | None = None,
) -> mp4.Info:
    """Write the frames to `path`; `progress` hears how many are done. `count`, the number of
    frames if known, keeps a long clip under 50 MB. Written next to `path` first: when it
    fails nothing stays behind, and a video already at `path` stays as it was.
    `sound` (#1064): the whole sound as PCM, 16 bit, 44.1 kHz, stereo. It goes in piece by
    piece, one after every frame, and is cut or filled with silence to the pictures' length.
    The opener is then called with `sound=True`; without sound nothing changes."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    draft = path.with_name(f"{path.stem}.writing{path.suffix}")  # the encoder needs the .mp4
    room = MAX_BYTES * 0.9 - (count / fps * SOUND_BYTES if count and sound is not None else 0)
    bitrate = min(BITRATE, max(1, int(room * 8 * fps / count))) if count else BITRATE
    try:
        if sound is None:
            writer = opener(draft, width, height, fps, bitrate)
        else:
            writer = opener(draft, width, height, fps, bitrate, sound=True)  # type: ignore[call-arg]
        try:
            for done, frame in enumerate(frames, 1):
                writer.write(frame)
                if sound is not None:
                    writer.sound(_piece(sound, done - 1, fps))  # type: ignore[attr-defined]
                if progress:
                    progress(done)
        except BaseException:
            _abandon(writer)
            raise
        writer.close()
        if draft.stat().st_size > MAX_BYTES:
            raise VideoUnavailable("The video came out over 50 MB. Try fewer lines.")
        mp4.faststart(draft)
        was = mp4.info(draft)
        mp4.replace(draft, path)
        return was
    except (OSError, ValueError) as error:
        raise VideoUnavailable(f"The video couldn't be written: {error}.") from error
    finally:
        for spare in (draft, draft.with_suffix(draft.suffix + ".part")):
            with contextlib.suppress(OSError):
                spare.unlink(missing_ok=True)


def _piece(sound: bytes, frame: int, fps: int) -> bytes:
    """The sound that belongs to this frame; silence where the sound has ended."""
    start, end = (SOUND_RATE * n // fps * SOUND_BLOCK for n in (frame, frame + 1))
    piece = sound[start:end]
    return piece + bytes(end - start - len(piece))


def _abandon(writer: Writer) -> None:
    """Let go of the file without finishing it, however the writer does that."""
    drop = getattr(writer, "abandon", None) or writer.close
    with contextlib.suppress(OSError):
        drop()
