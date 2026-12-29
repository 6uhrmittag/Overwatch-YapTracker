"""A look inside an MP4 (#786, #788): is it what phones and TikTok want, and make it so.

Pure Python, a few boxes only: enough to check a written yap clip (H.264 profile, size, frames a
second, where the index sits) and to move the index (`moov`) to the front, so a clip starts
playing before it has fully loaded. Windows' own encoder writes it at the end.
"""

import contextlib
import struct
import time
from dataclasses import dataclass
from pathlib import Path

_PARENTS = (b"moov", b"trak", b"mdia", b"minf", b"stbl")
_PROFILES = {66: "Baseline", 77: "Main", 88: "Extended", 100: "High"}


@dataclass(frozen=True)
class Info:
    order: tuple[str, ...]  # the top-level boxes: ("ftyp", "moov", "mdat")
    codec: str  # "avc1" = H.264
    profile: str  # "High", "Main", "Baseline" (or the number, as text)
    width: int
    height: int
    frames: int
    fps: float
    seconds: float
    audio: bool
    audio_seconds: float = 0.0  # how long the sound track is; 0 without one

    @property
    def faststart(self) -> bool:
        """The index comes before the pictures."""
        return self.order.index("moov") < self.order.index("mdat")


def _boxes(data: bytes, start: int = 0, end: int | None = None):
    """(type, start of the box, start of its content, end) for each box in a row."""
    end = len(data) if end is None else end
    while start + 8 <= end:
        size, kind = struct.unpack_from(">I4s", data, start)
        head = 8
        if size == 1:  # a 64-bit size follows
            size, head = struct.unpack_from(">Q", data, start + 8)[0], 16
        elif size == 0:  # to the end of the file
            size = end - start
        if size < head or start + size > end:
            raise ValueError("not an MP4: a box runs past its end")
        yield kind, start, start + head, start + size
        start += size


def _walk(data: bytes, start: int, end: int):
    """Every box inside the index, the nested ones too."""
    for kind, at, body, stop in _boxes(data, start, end):
        yield kind, at, body, stop
        if kind in _PARENTS:
            yield from _walk(data, body, stop)


def info(path: Path) -> Info:
    """What the file is. ValueError("not an MP4: ...") for anything else, a cut-off file too."""
    try:
        return _info(Path(path).read_bytes())
    except (struct.error, IndexError) as error:
        raise ValueError("not an MP4: it is cut off") from error


def _info(data: bytes) -> Info:
    top = list(_boxes(data))
    order = tuple(kind.decode("latin-1") for kind, *_ in top)
    if "moov" not in order or "mdat" not in order:
        raise ValueError("not an MP4: no index or no pictures")
    _, _, body, stop = next(b for b in top if b[0] == b"moov")
    codec, profile, width, height, frames, fps, seconds, audio = "", "", 0, 0, 0, 0.0, 0.0, False
    scale, video, sound, heard = 0, False, False, 0.0
    for kind, _, at, _end in _walk(data, body, stop):
        if kind == b"mdhd":  # the track's clock: ticks a second
            scale = struct.unpack_from(">I", data, at + (20 if data[at] == 1 else 12))[0]
        elif kind == b"hdlr":
            video = data[at + 8 : at + 12] == b"vide"
            sound = data[at + 8 : at + 12] == b"soun"
            audio = audio or sound
        elif kind == b"stsd" and video:
            entry = at + 8  # one sample entry: size, type, 78 bytes of picture facts, then boxes
            codec = data[entry + 4 : entry + 8].decode("latin-1")
            width, height = struct.unpack_from(">HH", data, entry + 32)
            for inner, _, config, _e in _boxes(data, entry + 86, entry + _u32(data, entry)):
                if inner == b"avcC":
                    profile = _PROFILES.get(data[config + 1], str(data[config + 1]))
        elif kind == b"stts" and video:  # runs of (how many frames, how long each)
            runs = [
                struct.unpack_from(">II", data, at + 8 + 8 * i) for i in range(_u32(data, at + 4))
            ]
            frames = sum(count for count, _ in runs)
            ticks = sum(count * each for count, each in runs)
            seconds = ticks / scale if scale else 0.0
            fps = frames / seconds if seconds else 0.0
        elif kind == b"stts" and sound and scale:
            heard = (
                sum(
                    _u32(data, at + 8 + 8 * i) * _u32(data, at + 12 + 8 * i)
                    for i in range(_u32(data, at + 4))
                )
                / scale
            )
    return Info(order, codec, profile, width, height, frames, fps, seconds, audio, heard)


def _u32(data: bytes | bytearray, at: int) -> int:
    return struct.unpack_from(">I", data, at)[0]


def replace(fresh: Path, path: Path) -> None:
    """Put the new file in place. A virus scanner may hold a just-written file for a moment."""
    for wait in (0.1, 0.3, 1.0, None):
        try:
            fresh.replace(path)
            return
        except PermissionError:
            if wait is None:
                raise
            time.sleep(wait)


def faststart(path: Path) -> bool:
    """Move the index to the front, right after `ftyp`. False if it already was there.
    When it fails the file stays as it was, and nothing else stays behind."""
    path = Path(path)
    spare = path.with_suffix(path.suffix + ".part")
    try:
        fresh = _index_first(path.read_bytes())
        if fresh is None:
            return False
        spare.write_bytes(fresh)
        replace(spare, path)
        return True
    except (struct.error, IndexError) as error:
        raise ValueError("not an MP4: it is cut off") from error
    finally:
        with contextlib.suppress(OSError):
            spare.unlink(missing_ok=True)


def _index_first(data: bytes) -> bytes | None:
    top = list(_boxes(data))
    kinds = [kind for kind, *_ in top]
    if b"moov" not in kinds or b"mdat" not in kinds:
        raise ValueError("not an MP4: no index or no pictures")
    if kinds.index(b"moov") < kinds.index(b"mdat"):
        return None
    _, at, body, stop = top[kinds.index(b"moov")]
    moov = bytearray(data[at:stop])
    # Every box behind `ftyp` moves back by the index's size, so the index's pointers to the
    # pictures (chunk offsets) must too.
    for kind, _, content, _end in _walk(bytes(moov), body - at, len(moov)):
        if kind in (b"stco", b"co64"):
            fmt, width = (">I", 4) if kind == b"stco" else (">Q", 8)
            for i in range(_u32(moov, content + 4)):
                spot = content + 8 + width * i
                moved = struct.unpack_from(fmt, moov, spot)[0] + len(moov)
                struct.pack_into(fmt, moov, spot, moved)
    first = top[0][3] if kinds[0] == b"ftyp" else 0
    return data[:first] + bytes(moov) + data[first:at] + data[stop:]
