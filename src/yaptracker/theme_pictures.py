"""A theme's background picture (#981). It comes from strangers, so only PNG, JPEG and WebP are
opened, size and pixels are looked at first, and what we keep is our own JPEG made from the pixels:
no metadata, and the original is never saved or shown.

Blur, brightness, contrast and saturation are worked into a finished picture once. The window shows
that as a plain image: the game runs next to it. No UI code in here."""

import io
import warnings

import numpy as np
from PIL import Image, ImageEnhance, ImageFilter, ImageOps

MAX_BYTES = 15 * 1024 * 1024
MAX_PIXELS = 40_000_000  # an 8K screenshot has 33 million
FORMATS = ("PNG", "JPEG", "WEBP")
FULL = (2560, 1440)  # it covers a window of this size, no bigger
BLURRED = (1280, 720)  # enough once it is blurred
PREVIEW = (960, 540)  # while the sliders move
SOFT = 6  # a blur from here on hides the smaller size
WRONG = "This isn't a picture YapTracker can use. Pick a PNG, a JPEG or a WebP."
TOO_BIG = "This picture is too big. 15 MB and 40 million pixels are the most."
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
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", Image.DecompressionBombWarning)  # our limit is lower
            picture = Image.open(io.BytesIO(data), formats=FORMATS)
    except Image.DecompressionBombError:
        raise PictureError(TOO_BIG) from None
    except Exception:  # an SVG, a GIF, a text, half a header
        raise PictureError(WRONG) from None
    if picture.width * picture.height > MAX_PIXELS:  # from its header, nothing is unpacked yet
        raise PictureError(TOO_BIG)
    try:
        picture.draft("RGB", FULL)  # a big JPEG: only as many pixels as we need
        pixels = _smaller(ImageOps.exif_transpose(picture), FULL).convert("RGBA")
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
    return picture.resize(now, Image.Resampling.LANCZOS)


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
    if blur:  # the setting is pixels in a window 1920 wide
        done = done.filter(ImageFilter.GaussianBlur(blur * done.width / 1920))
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
    """Its bright parts and its dark parts, one colour each: what text over it has to stand. A
    glyph covers about a cell of the small copy, and 2 % of the picture may be brighter (or
    darker) than this. Per channel, so no mix with a panel comes out brighter either."""
    small = np.asarray(finished.resize((160, 90), Image.Resampling.BOX)).reshape(-1, 3)
    dark, bright = np.percentile(small, (2, 98), axis=0)
    return _hex(bright), _hex(dark)


def accent(finished: Image.Image) -> str | None:
    """A lively colour that is more than a dot in the picture; None: it has only greys."""
    small = finished.resize((160, 90), Image.Resampling.BOX)
    few = small.quantize(24, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE)
    colours = np.array(few.getpalette(), dtype=float).reshape(-1, 3)
    best, found = 0.0, None
    for count, index in few.getcolors():
        share, colour = count / (160 * 90), colours[index]
        lively = (colour.max() - colour.min()) / 255  # vivid and not too dark
        score = lively * share**0.25
        if share >= 0.01 and lively >= 0.15 and score > best:
            best, found = score, _hex(colour)
    return found
