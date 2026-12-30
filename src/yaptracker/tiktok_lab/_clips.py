"""The slug's acts (#1116): short clips of her eating cake, sneezing or dancing, for the diary
video. They are the USER's own files in data\\video-art\\slug: animated WebP pictures, and a
clips.json that says what happens in each. YapTracker never bundles, downloads or commits them,
and nothing is sent. No folder, or a file that doesn't fit: no clip, never an error.

A whole clip would be about 340 MB of pictures, so only one frame of it is ever kept.
"""

import json
import logging
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image

from yaptracker import video_art

log = logging.getLogger(__name__)

SIZE = (720, 1280)  # the stage is drawn for this
MOST_FRAMES = 400  # about 17 s; the real ones have 124
STILL = 8.0  # measured on the real clips: up to 5 she stands still, a moving frame is 10 or more


@dataclass(frozen=True)
class Clip:
    path: Path
    mood: str
    words: frozenset[str]  # casefolded: "weiß" is "weiss"
    at: float  # seconds until the reaction is strongest
    top: int  # the highest point anything moves at, in the video's 1080x1920
    over_paper: bool  # something flies over the paper
    fps: float
    frames: int
    size: tuple[int, int]


def folder() -> Path:
    return video_art.folder() / "slug"


def _number(value: Any, low: float, high: float) -> bool:
    return type(value) in (int, float) and low <= value <= high


def _open(path: Path) -> Image.Image:
    return Image.open(path, formats=["WEBP"])


@lru_cache(maxsize=64)
def _header(path: Path, mtime_ns: int, bytes_: int) -> tuple[tuple[int, int], int]:
    """A file's size and how many frames it has; no frame is decoded."""
    with _open(path) as opened:
        return opened.size, getattr(opened, "n_frames", 1)


def _clip(root: Path, entry: Any, fps: float) -> Clip:
    """One entry of clips.json; raises ValueError or OSError when it can't be used."""
    if not isinstance(entry, dict):
        raise ValueError("not an entry")
    name, mood, words = entry.get("file"), entry.get("mood"), entry.get("words")
    at, top, over = entry.get("at"), entry.get("top"), entry.get("over_paper")
    if not isinstance(name, str) or not name.lower().endswith(".webp") or set(name) & set("/\\:"):
        raise ValueError("not a plain .webp file name")
    if not isinstance(mood, str) or not isinstance(over, bool):
        raise ValueError("mood or over_paper is wrong")
    if not isinstance(words, list) or not all(isinstance(word, str) for word in words):
        raise ValueError("words is no list of words")
    if not _number(at, 0, 600) or type(top) is not int or not 0 <= top <= 1920:
        raise ValueError("at or top is wrong")
    path = root / name
    stat = path.stat()
    size, frames = _header(path, stat.st_mtime_ns, stat.st_size)
    if size != SIZE or not 2 <= frames <= MOST_FRAMES:
        raise ValueError(f"{size[0]}x{size[1]} with {frames} frames")
    known = frozenset(word.casefold() for word in words)
    return Clip(path, mood, known, float(at), top, over, float(fps), frames, size)


def found(root: Path | None = None) -> tuple[Clip, ...]:
    """The clips that can be used now, in the order of clips.json. Never raises."""
    root = root or folder()
    try:
        listed = json.loads((root / "clips.json").read_text(encoding="utf-8-sig"))
    except FileNotFoundError:
        return ()
    except (OSError, ValueError, RecursionError) as error:
        log.warning("slug clips: clips.json can't be read: %s", error)
        return ()
    entries, fps = (listed.get("clips"), listed.get("fps")) if isinstance(listed, dict) else (0, 0)
    if not isinstance(entries, list) or listed.get("size") != [*SIZE] or not _number(fps, 1, 60):
        log.warning("slug clips: clips.json needs size %s, fps 1 to 60 and clips", [*SIZE])
        return ()
    clips = []
    for number, entry in enumerate(entries, 1):
        try:
            clips.append(_clip(root, entry, fps))
        except (OSError, ValueError, SyntaxError, Image.DecompressionBombError) as error:
            log.info("slug clips: number %d in clips.json is left out: %s", number, error)
    return tuple(clips)


class Reader:
    """A clip's frames, one at a time. In order is quick; going back decodes from the start
    again (Pillow does that by itself). A frame that can't be decoded raises OSError."""

    def __init__(self, clip: Clip) -> None:
        self._frames = clip.frames
        self._image = _open(clip.path)
        self._kept: tuple[int, Image.Image] | None = None

    def frame(self, index: int) -> Image.Image:
        """The frame as RGB; the same picture again for the same index, so don't draw on it."""
        index = max(0, min(self._frames - 1, index))
        if self._kept is None or self._kept[0] != index:
            try:
                self._image.seek(index)
                self._kept = index, self._image.convert("RGB")
            except EOFError as error:  # Pillow has both for a broken frame
                raise OSError(f"frame {index} can't be decoded") from error
        return self._kept[1]

    def close(self) -> None:
        self._kept = None
        self._image.close()

    def __enter__(self) -> "Reader":
        return self

    def __exit__(self, *_: object) -> None:
        self.close()


def still(clip: Clip) -> tuple[int, int] | None:
    """How many frames she stands still at the start and at the end; (0, 0) when nothing moves
    at all. One pass over the whole clip: None when any frame of it can't be decoded."""
    moving = []
    try:
        with Reader(clip) as reader:
            start = None
            for index in range(clip.frames):
                small = np.asarray(reader.frame(index).reduce(4), dtype=np.float32)
                start = small if start is None else start
                change = np.abs(small - start).mean(axis=2)
                high, wide = change.shape
                blocks = change.reshape(high // 10, 10, wide // 10, 10).mean(axis=(1, 3))
                if blocks.max() > STILL:
                    moving.append(index)
    except (OSError, ValueError, SyntaxError, EOFError):
        return None
    return (moving[0], clip.frames - 1 - moving[-1]) if moving else (0, 0)
