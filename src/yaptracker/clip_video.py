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
BITRATE = 8_000_000  # what the encoder aims for; flat chat cards need far less
MAX_BYTES = 50 * 1024 * 1024


class VideoUnavailable(RuntimeError):
    """No video could be written; the message says why, for the user."""


class Writer(Protocol):
    def write(self, frame: bytes) -> None: ...  # BGRX bytes, top row first

    def close(self) -> None: ...


Opener = Callable[[Path, int, int, int, int], Writer]


def windows_writer(path: Path, width: int, height: int, fps: int, bitrate: int) -> Writer:
    if sys.platform != "win32":
        raise VideoUnavailable("Videos are made by Windows' own encoder: this needs Windows.")
    from yaptracker.mf_writer import EncoderError, MfWriter

    try:
        return MfWriter(path, width, height, fps, bitrate)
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
) -> mp4.Info:
    """Write the frames to `path`; `progress` hears how many are done. `count`, the number of
    frames if known, keeps a long clip under 50 MB. Written next to `path` first: when it
    fails nothing stays behind, and a video already at `path` stays as it was."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    draft = path.with_name(f"{path.stem}.writing{path.suffix}")  # the encoder needs the .mp4
    bitrate = min(BITRATE, int(MAX_BYTES * 8 * 0.9 * fps / count)) if count else BITRATE
    try:
        writer = opener(draft, width, height, fps, bitrate)
        try:
            for done, frame in enumerate(frames, 1):
                writer.write(frame)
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


def _abandon(writer: Writer) -> None:
    """Let go of the file without finishing it, however the writer does that."""
    drop = getattr(writer, "abandon", None) or writer.close
    with contextlib.suppress(OSError):
        drop()
