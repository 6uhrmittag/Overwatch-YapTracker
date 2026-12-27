"""A theme's background picture (#981). It comes from strangers, so only PNG, JPEG and WebP are
opened, size and pixels are looked at first, and what we keep is our own JPEG made from the pixels:
no metadata, and the original is never saved or shown.

Blur, brightness, contrast and saturation are worked into a finished picture once. The window shows
that as a plain image: the game runs next to it. No UI code in here."""

import contextlib
import hashlib
import io
import os
import re
from collections import OrderedDict
from pathlib import Path

import numpy as np
from PIL import Image, ImageEnhance, ImageFilter, ImageOps

from yaptracker import paths

MAX_BYTES = 15 * 1024 * 1024
MAX_PIXELS = 40_000_000  # an 8K screenshot has 33 million
MAX_SIDE = 16_000
MAX_STRETCH = 2  # wider (or taller) than 2:1: only the middle is kept, no window shows the rest
FORMATS = ("PNG", "JPEG", "WEBP")
FULL = (2560, 1440)  # it covers a window of this size, no bigger
BLURRED = (1280, 720)  # enough once it is blurred
PREVIEW = (960, 540)  # while the sliders move
SOFT = 6  # a blur from here on hides the smaller size
CELLS = (160, 90)  # the small copy `ends` and `accent` look at: a cell is about a letter
WRONG = "This isn't a picture YapTracker can use. Pick a PNG, a JPEG or a WebP."
TOO_BIG = "This picture is too big. 15 MB and 40 million pixels are the most."
TOO_LONG = "This picture is too long. 16,000 pixels are the most on each side."
BROKEN = "This picture is broken. Pick another one."


class PictureError(Exception):
    """Why this picture can't be used, in words for the user."""


def take(data: bytes) -> Image.Image:
    """The pixels of a picture from outside, turned upright and no bigger than FULL needs. Known
    by its content, not its name. An animated one gives its first frame, see-through parts are
    black."""
    if len(data) > MAX_BYTES:
        raise PictureError(TOO_BIG)
    try:
        picture = Image.open(io.BytesIO(data), formats=FORMATS)
    except (Image.DecompressionBombError, Image.DecompressionBombWarning):
        raise PictureError(TOO_BIG) from None
    except Exception:  # an SVG, a GIF, a text, half a header
        raise PictureError(WRONG) from None
    # from its header, nothing is unpacked yet
    if max(picture.size) > MAX_SIDE:
        raise PictureError(TOO_LONG)
    if picture.width * picture.height > MAX_PIXELS:
        raise PictureError(TOO_BIG)
    try:
        lies = picture.getexif().get(0x0112, 1) >= 5  # a phone picture, saved on its side
        size = FULL[::-1] if lies else FULL
        picture.draft("RGB", size)  # a big JPEG: only as many pixels as we need
        if picture.mode.startswith("I;16"):  # 16-bit grey: Pillow would cut it off at 255
            picture = Image.fromarray((np.asarray(picture) >> 8).astype(np.uint8))
        pixels = ImageOps.exif_transpose(_smaller(_middle(picture), size)).convert("RGBA")
        ground = Image.new("RGBA", pixels.size, (0, 0, 0, 255))
        ground.alpha_composite(pixels)
        return Image.fromarray(np.asarray(ground.convert("RGB")))  # the pixels and nothing else
    except Exception:  # made-up files find many ways to fail
        raise PictureError(BROKEN) from None


def _smaller(picture: Image.Image, size: tuple[int, int]) -> Image.Image:
    """Just big enough to cover this size; a smaller one stays as it is."""
    share = max(size[0] / picture.width, size[1] / picture.height)
    if share >= 1:
        return picture
    if picture.mode not in ("RGB", "RGBA"):  # a palette can't be scaled
        picture = picture.convert("RGBA")
    now = (max(1, round(picture.width * share)), max(1, round(picture.height * share)))
    return picture.resize(now, Image.Resampling.LANCZOS, reducing_gap=2)


def _middle(picture: Image.Image) -> Image.Image:
    w, h = picture.size
    now = min(w, h * MAX_STRETCH), min(h, w * MAX_STRETCH)
    if now == (w, h):
        return picture
    left, top = (w - now[0]) // 2, (h - now[1]) // 2
    return picture.crop((left, top, left + now[0], top + now[1]))


def as_jpeg(picture: Image.Image) -> bytes:
    out = io.BytesIO()
    picture.save(out, "JPEG", quality=90, subsampling=0)
    return out.getvalue()


def finish(
    picture: Image.Image, settings: dict[str, int], size: tuple[int, int] = FULL
) -> Image.Image:
    """The picture as the window shows it, with the four settings worked in: like the CSS filters
    of the same names, in The Void's order."""
    blur = settings["blur"]
    if blur >= SOFT:
        size = min(size, BLURRED)
    done = _smaller(picture, size)
    if blur:  # the setting is pixels in a window of 1920x1080, which the picture covers
        share = min(done.width / 1920, done.height / 1080)
        done = done.filter(ImageFilter.GaussianBlur(blur * share))
    bright, contrast = settings["brightness"] / 100, settings["contrast"] / 100
    if (bright, contrast) != (1, 1):
        steps = [(min(255, v * bright) - 128) * contrast + 128 for v in range(256)]
        done = done.point([round(max(0, min(255, v))) for v in steps] * 3)
    if settings["saturation"] != 100:
        done = ImageEnhance.Color(done).enhance(settings["saturation"] / 100)
    return done


def _hex(rgb: np.ndarray) -> str:
    return "#" + "".join(f"{round(float(c)):02x}" for c in rgb)


def ends(finished: Image.Image) -> tuple[str, str]:
    """Its bright parts and its dark parts, one colour each: what text over it has to stand. Only
    0.1 % of the picture may be brighter (or darker) than this, a spot of about 60 pixels in a
    2560 window: less than a short word. Per channel, so no mix with a panel comes out brighter
    either."""
    small = np.asarray(finished.resize(CELLS, Image.Resampling.BOX)).reshape(-1, 3)
    dark, bright = np.percentile(small, (0.1, 99.9), axis=0)
    return _hex(bright), _hex(dark)


def accent(finished: Image.Image) -> str | None:
    """A lively colour that is more than a dot in the picture; None: it has only greys."""
    small = finished.resize(CELLS, Image.Resampling.BOX)
    few = small.quantize(24, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE)
    colours = np.array(few.getpalette(), dtype=float).reshape(-1, 3)
    best, found = 0.0, None
    for count, index in few.getcolors():
        share, colour = count / (CELLS[0] * CELLS[1]), colours[index]
        lively = (colour.max() - colour.min()) / 255  # vivid and not too dark
        score = lively * share**0.25
        if share >= 0.01 and lively >= 0.15 and score > best:
            best, found = score, _hex(colour)
    return found


# ---------- Files ----------
# p-<hash>.jpg: our copy, what an export takes along. f-<hash>.jpg: the finished one, what the
# window shows. v-<hash>.jpg: finished small while you change a theme, only in memory.

COPY = re.compile(r"p-[0-9a-f]{16}\.jpg")
FINISHED = re.compile(r"f-[0-9a-f]{16}\.jpg")
_NAMES = re.compile(r"[pf]-[0-9a-f]{16}\.jpg")
_previews: OrderedDict[str, bytes] = OrderedDict()


def folder() -> Path:
    return paths.data_dir() / "themes" / "pictures"


def _name(kind: str, data: bytes) -> str:
    """Another content is another name, so no cache ever shows an old picture."""
    return f"{kind}-{hashlib.sha256(data).hexdigest()[:16]}.jpg"


def write(path: Path, data: bytes) -> None:
    """All of it or nothing."""
    path.parent.mkdir(parents=True, exist_ok=True)
    half = path.with_name(path.name + ".part")
    try:
        half.write_bytes(data)
        os.replace(half, path)
    except OSError:
        half.unlink(missing_ok=True)
        raise


def keep(kind: str, data: bytes) -> str:
    name = _name(kind, data)
    if not whole(name):
        write(folder() / name, data)
    return name


def name_of(copy: bytes) -> str:
    return _name("p", copy)


def copy_of(data: bytes) -> bytes:
    """What we keep of a picture from outside. One that is, byte for byte, a copy we made (a theme
    of yours, exported and taken in again) stays as it is: once more would be another picture."""
    pixels = take(data)
    try:
        if (folder() / name_of(data)).read_bytes() == data:
            return data
    except OSError:
        pass
    return as_jpeg(pixels)


def opened(copy: bytes) -> Image.Image:
    """The pixels of our copy."""
    return Image.open(io.BytesIO(copy), formats=("JPEG",)).convert("RGB")


def save(copy: bytes, settings: dict[str, int]) -> tuple[str, str, str, str]:
    """Writes our copy and the finished picture: their names, and the finished one's `ends`."""
    done = finish(opened(copy), settings)
    return (keep("p", copy), keep("f", as_jpeg(done)), *ends(done))


def whole(name: str) -> bool:
    """The file is there and has a start and an end. Cheap: this runs when the window opens."""
    try:
        with (folder() / name).open("rb") as file:
            start = file.read(2)
            file.seek(-2, os.SEEK_END)
            return start == b"\xff\xd8" and file.read(2) == b"\xff\xd9"
    except OSError:
        return False


def tidy(in_use: str) -> None:
    """Deletes the pictures that no theme names any more. `in_use`: the theme files' text."""
    named = set(_NAMES.findall(in_use))
    for path in folder().glob("*.jpg"):
        if _NAMES.fullmatch(path.name) and path.name not in named:
            with contextlib.suppress(OSError):  # Windows, while a page still loads it: next time
                path.unlink()


def small(copy: bytes) -> Image.Image:
    """Our copy for `preview`: made once, so a moving slider only costs the filters."""
    return _smaller(opened(copy), PREVIEW)


def preview(small: Image.Image, settings: dict[str, int]) -> tuple[str, str, str]:
    """The finished picture, small and only in memory: its name and its `ends`."""
    done = finish(small, settings, PREVIEW)
    data = as_jpeg(done)
    name = _name("v", data)
    _previews[name] = data
    _previews.move_to_end(name)
    while len(_previews) > 6:  # a page only ever shows the newest
        _previews.popitem(last=False)
    return (name, *ends(done))


def served(name: str) -> bytes | None:
    """The bytes for the window: a finished picture or a preview, nothing else."""
    if (data := _previews.get(name)) is not None:
        return data
    if not FINISHED.fullmatch(name):
        return None
    try:
        return (folder() / name).read_bytes()
    except OSError:
        return None
