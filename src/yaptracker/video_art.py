"""Your own logo and hero pictures for videos (#831, #832).

YapTracker never bundles, downloads or commits Blizzard logos, art or fonts. The videos can
show them only when the USER puts their own pictures in data\\video-art: logo.png (or .webp),
logo-dark.png for light grounds, and heroes\\<hero>.png, named like the hero ("lucio.png" fits
"Lúcio"). They are only ever resized (aspect kept, no recolour, no crop), stay on this PC and go
nowhere but the video.
"""

import os
import unicodedata
from functools import lru_cache
from pathlib import Path

from PIL import Image

from yaptracker import paths

FOLDER = "video-art"
HEROES = "heroes"
SUFFIXES = (".png", ".webp")
MAX_SIDE = 8000  # px; a bigger file is not a logo, and decoding it would cost memory


def folder(data_dir: Path | None = None) -> Path:
    return (data_dir or paths.data_dir()) / FOLDER


def ensure(data_dir: Path | None = None) -> Path:
    """Make the folder and its heroes folder (for "Open folder"); returns the folder."""
    root = folder(data_dir)
    (root / HEROES).mkdir(parents=True, exist_ok=True)
    return root


def _find(directory: Path, match) -> Path | None:
    """The first file in `directory` (suffix order .png, .webp) whose stem `match` accepts."""
    if not directory.is_dir():
        return None
    files = sorted(p for p in directory.iterdir() if p.is_file())
    for suffix in SUFFIXES:
        for path in files:
            if path.suffix.lower() == suffix and match(path.stem):
                return path
    return None


def logo(root: Path | None = None) -> Path | None:
    return _find(root or folder(), lambda stem: stem.casefold() == "logo")


def logo_dark(root: Path | None = None) -> Path | None:
    """The logo for light grounds (#840)."""
    return _find(root or folder(), lambda stem: stem.casefold() == "logo-dark")


def _key(text: str) -> str:
    """Letters and digits only, without accents or case: "Lúcio" and "lucio" are one key."""
    plain = unicodedata.normalize("NFKD", text)
    plain = "".join(c for c in plain if not unicodedata.combining(c))
    return "".join(c for c in plain.casefold() if c.isalnum())


def hero(name: str | None, root: Path | None = None) -> Path | None:
    key = _key(name or "")
    if not key:
        return None
    return _find((root or folder()) / HEROES, lambda stem: _key(stem) == key)


def picture(path: Path, height: int) -> Image.Image | None:
    """The file as RGBA at exactly `height` px, aspect kept; None if it isn't a usable picture."""
    try:
        return _load(path, path.stat().st_mtime_ns, height)
    except OSError:
        return None


@lru_cache(maxsize=64)
def _load(path: Path, mtime_ns: int, height: int) -> Image.Image | None:
    try:
        with Image.open(path) as opened:
            width, tall = opened.size
            if not (0 < width <= MAX_SIDE and 0 < tall <= MAX_SIDE) or height < 1:
                return None
            rgba = opened.convert("RGBA")
        new_width = max(1, round(width * height / tall))
        if new_width > MAX_SIDE:  # a strip a few pixels high: not a picture for a video
            return None
        return rgba.resize((new_width, height), Image.Resampling.LANCZOS)
    except (OSError, ValueError, Image.DecompressionBombError):
        return None


def boxed(path: Path, high: int, wide: int) -> Image.Image | None:
    """The file as RGBA fitted into `high` x `wide`, aspect kept, a small one made bigger: one
    resize from the file's own pixels. None if it isn't a usable picture."""
    try:
        return _load_boxed(path, path.stat().st_mtime_ns, high, wide)
    except OSError:
        return None


@lru_cache(maxsize=8)
def _load_boxed(path: Path, mtime_ns: int, high: int, wide: int) -> Image.Image | None:
    try:
        with Image.open(path) as opened:
            width, tall = opened.size
            if not (0 < width <= MAX_SIDE and 0 < tall <= MAX_SIDE):
                return None
            rgba = opened.convert("RGBA")
        return fitted(rgba, high, wide, grow=True)
    except (OSError, ValueError, Image.DecompressionBombError):
        return None


def fitted(picture: Image.Image, high: int, wide: int, grow: bool = False) -> Image.Image:
    """The picture resized to fit `high` x `wide`, aspect kept; made bigger only with `grow`."""
    scale = min(high / picture.height, wide / picture.width)
    if not grow:
        scale = min(1.0, scale)
    size = (max(1, round(picture.width * scale)), max(1, round(picture.height * scale)))
    return picture.resize(size, Image.Resampling.LANCZOS)


def listing(root: Path | None = None) -> tuple:
    """What is in the folder now, to notice a change: every picture's name and time."""
    root = root or folder()
    found = []
    for place in (root, root / "heroes"):
        try:
            found += [(entry.name, entry.stat().st_mtime_ns) for entry in os.scandir(place)
                      if entry.is_file()]  # fmt: skip
        except OSError:  # no folder yet
            continue
    return tuple(sorted(found))


def forget() -> None:
    _load.cache_clear()
    _load_boxed.cache_clear()
