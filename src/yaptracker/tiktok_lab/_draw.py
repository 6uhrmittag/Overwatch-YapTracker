"""What the ideas draw with (#1064): big display text, body text, a picture put somewhere
with a size and a strength, eases, and a bubble as the clips have them. All of it is Pillow on
the app's own fonts; nothing here knows about chat."""

import math
from functools import lru_cache

from PIL import Image, ImageDraw, ImageFont

from yaptracker import bubbles
from yaptracker.clip import HEIGHT, SAFE, WIDTH
from yaptracker.snaps import PRESETS, SnapLine, Style, _font

FPS = 30
# Everything is centred on the middle of the picture (Marv, 2026-12-30, #1117: on the safe
# zone's middle, 40 px to the left, a headline looks pushed aside). The safe zone leaves room
# for TikTok's buttons on the right, so what is centred may be this wide at most.
MIDDLE = WIDTH // 2
EDGE = 2 * (SAFE[2] - MIDDLE)  # for what stands still (a sheet of paper, a desk)
ROOM = EDGE - 40  # for what pops, shakes or sways: 20 px on each side for that
NIGHT, PASTEL = PRESETS["night"][1], PRESETS["pastel"][1]
BADGES = {"me": "ME", "my duo": "DUO", "somebody": "?"}
ROLES = {"me": "me", "my duo": "crew"}


def ease(x: float) -> float:
    """0..1, fast first and gently to rest."""
    x = max(0.0, min(1.0, x))
    return 1 - (1 - x) ** 3


def body(size: int, weight: int = 800) -> ImageFont.FreeTypeFont:
    """Nunito Sans at `size` pixels."""
    return _font("nunito-sans-latin.woff2", max(1, size // 2), weight)


@lru_cache(maxsize=256)
def title(text: str, size: int, colour: str, room: int = ROOM) -> Image.Image:
    """Display text (capitals), wrapped and centred, on a see-through ground."""
    rows = [""]
    for word in text.upper().split():
        longer = f"{rows[-1]} {word}".strip()
        if rows[-1] and bubbles._inked(longer, size, colour)[0].width > room:
            rows.append(word)
        else:
            rows[-1] = longer
    inked = [bubbles._inked(row, size, colour)[0] for row in rows if row] or [
        Image.new("RGBA", (1, 1))
    ]
    high = size * (len(inked) - 1) + max(picture.height for picture in inked) + 10
    out = Image.new("RGBA", (max(picture.width for picture in inked), high))
    for n, picture in enumerate(inked):
        out.alpha_composite(picture, ((out.width - picture.width) // 2, n * size))
    return out


def wrapped(text: str, font: ImageFont.FreeTypeFont, room: int) -> list[str]:
    rows = [""]
    for word in text.split():
        longer = f"{rows[-1]} {word}".strip()
        if rows[-1] and font.getlength(longer) > room:
            rows.append(word)
        else:
            rows[-1] = longer
    return rows


def put(ground: Image.Image, picture: Image.Image, x: float, y: float, size: float = 1.0,
        strength: float = 1.0) -> None:  # fmt: skip
    """`picture` with its middle at (x, y), `size` times as big, `strength` 0..1 see-through."""
    if strength <= 0 or size <= 0:
        return
    if size != 1.0:
        picture = picture.resize((max(1, round(picture.width * size)),
                                  max(1, round(picture.height * size))),
                                 Image.Resampling.BILINEAR)  # fmt: skip
    if strength < 1:
        picture = picture.copy()
        picture.putalpha(picture.getchannel("A").point(lambda v: int(v * strength)))
    ground.paste(picture, (round(x - picture.width / 2), round(y - picture.height / 2)), picture)


@lru_cache(maxsize=64)
def bubble(who: str, text: str, style: Style, width: int = ROOM, label: str = "",
           big: bool = False) -> Image.Image:  # fmt: skip
    """A chat line as the clips draw it. `who`: "me", "my duo" or "somebody": never a name.
    `label`: other words over the bubble (the slug's "the big one")."""
    line = SnapLine("match", label or who, text, role=ROLES.get(who, ""))
    return bubbles.bubble(line, style, width, punchline=big, badge=BADGES.get(who, "?")).picture


@lru_cache(maxsize=8)
def ground(style: Style, seed: int = 0) -> Image.Image:
    return bubbles.ground(style, (WIDTH, HEIGHT), seed).convert("RGB")


def wobble(t: float, speed: float = 1.3, far: float = 18.0) -> float:
    """A slow sway, so nothing ever looks frozen."""
    return far * math.sin(t * speed)


def card(size: tuple[int, int], radius: int, fill: str) -> Image.Image:
    out = Image.new("RGBA", size)
    ImageDraw.Draw(out).rounded_rectangle((0, 0, size[0] - 1, size[1] - 1), radius, fill=fill)
    return out
