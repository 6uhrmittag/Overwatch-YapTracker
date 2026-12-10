"""YAPPED's share picture (#705): your yapper card and five numbers as one PNG.

Drawn with Pillow and the bundled fonts, like Yap snaps, so it looks the same on every PC.
No other player's name is ever on it. Your crew's name only with Hide names off.
"""

import time
from functools import cache
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

from yaptracker import yapped_cards
from yaptracker.yapped import Yapped

WIDTH, HEIGHT = 1080, 1350
NIGHT, TEXT, SOFT, ACCENT = "#0d1016", "#f2f4f8", "#c3cad8", "#ff9c2a"
_FONTS = Path(__file__).parent / "ui" / "static" / "fonts"
_EMOJI = Path(__file__).parent / "data" / "emoji_cards"  # Noto Emoji, one per card
FULL_YEAR_DAYS = 300  # as the opener: from here on it is "all 12 months"


@cache
def _font(family: str, size: int, ext: bool = False) -> ImageFont.FreeTypeFont:
    subset = "latin-ext" if ext else "latin"
    if family == "display":  # Barlow Condensed 800 italic: headlines and names
        return ImageFont.truetype(str(_FONTS / f"barlow-condensed-800-italic-{subset}.woff2"), size)
    font = ImageFont.truetype(str(_FONTS / f"nunito-sans-{subset}.woff2"), size)
    font.set_variation_by_axes([800])
    return font


def _runs(text: str, family: str, size: int) -> list[tuple[str, ImageFont.FreeTypeFont]]:
    """The text in pieces, each with the font file that has its letters (ő is in latin-ext)."""
    runs: list[tuple[str, ImageFont.FreeTypeFont]] = []
    for ch in text:
        font = _font(family, size, ext=ord(ch) > 0xFF and not 0x2000 <= ord(ch) <= 0x206F)
        if runs and runs[-1][1] is font:
            runs[-1] = (runs[-1][0] + ch, font)
        else:
            runs.append((ch, font))
    return runs


def _width(text: str, family: str, size: int) -> int:
    return round(sum(font.getlength(part) for part, font in _runs(text, family, size)))


def _fit(text: str, family: str, size: int, width: int) -> int:
    """The size at which the text fits the width, from `size` down."""
    while size > 18 and _width(text, family, size) > width:
        size -= 2
    return size


def _centred(draw: ImageDraw.ImageDraw, y: int, text: str, family: str, size: int, fill: str,
             centre: int = WIDTH // 2) -> None:  # fmt: skip
    x = centre - _width(text, family, size) / 2
    for part, font in _runs(text, family, size):
        draw.text((x, y), part, font=font, fill=fill)
        x += font.getlength(part)


def _wrap(text: str, family: str, size: int, width: int) -> list[str]:
    lines: list[str] = []
    for word in text.split():
        longer = f"{lines[-1]} {word}" if lines else word
        if lines and _width(longer, family, size) <= width:
            lines[-1] = longer
        else:
            lines.append(word)
    return lines


def _ground(colour: str) -> Image.Image:
    """Night, with the card's colour glowing in from two corners."""
    small = Image.new("RGB", (WIDTH // 10, HEIGHT // 10), NIGHT)
    draw = ImageDraw.Draw(small)
    draw.ellipse((-40, -40, 60, 60), fill=colour)
    draw.ellipse((60, 95, 150, 175), fill=ACCENT)
    glow = small.filter(ImageFilter.GaussianBlur(22)).resize(
        (WIDTH, HEIGHT), Image.Resampling.BICUBIC
    )
    return Image.blend(Image.new("RGB", (WIDTH, HEIGHT), NIGHT), glow, 0.55)


WORD = "word of the year"  # its cell is drawn in the accent colour


def numbers(y: Yapped) -> list[tuple[str, str]]:
    """The five headline numbers as (number, what it is). One without data is left out; the
    word is the most written one that is nobody's name."""
    found = [(f"{y.my_typed:,}", "yaps")]
    if y.share_word:
        word, times = y.share_word
        found.append((word, f"{WORD} \u00d7{times:,}"))
    found.append((f"{y.yappers_met:,}", "yappers met"))
    found.append((f"{y.evenings:,}", "evenings"))
    if y.my_typed:
        found.append((f"{y.peak_hour}:00", "peak yap hour"))
    return found


def subtitle(y: Yapped, crew: str | None) -> str:
    if y.days_tracked >= FULL_YEAR_DAYS:
        span = "all 12 months of it"
    else:
        span = "the one day of it" if y.days_tracked == 1 else f"all {y.days_tracked} days of it"
    return f"{span} · with {crew}" if crew else span


def render(y: Yapped, crew: str | None = None, tagline: str | None = None) -> Image.Image:
    """The picture. `crew`: the crew's name, only given when names may show. `tagline`: the
    encore's one line, under the card."""
    card = yapped_cards.of(y)
    image = _ground(card.colour)
    draw = ImageDraw.Draw(image)
    _centred(draw, 70, f"YAPPED {y.year}", "display", 120, TEXT)
    _centred(draw, 205, subtitle(y, crew), "body", 34, SOFT)

    # The card
    left, top, right, bottom = 90, 290, WIDTH - 90, 800
    draw.rounded_rectangle((left, top + 14, right, bottom + 14), 44, fill="#05070a")  # its shadow
    draw.rounded_rectangle((left, top, right, bottom), 44, fill=card.colour, outline=NIGHT,
                           width=8)  # fmt: skip
    picture = _EMOJI / f"{ord(card.emoji[0]):x}.png"
    if picture.exists():
        with Image.open(picture) as file:
            emoji = file.convert("RGBA").resize((190, 190), Image.Resampling.LANCZOS)
        image.paste(emoji, (WIDTH // 2 - 95, top + 30), emoji)
    inner = right - left - 80
    size = _fit(card.name.upper(), "display", 92, inner)
    _centred(draw, top + 235, card.name.upper(), "display", size, NIGHT)
    for n, line in enumerate(_wrap(card.says(y), "body", 36, inner)[:3]):
        _centred(draw, top + 350 + n * 48, line, "body", 36, "#1a1f29")

    down = 0
    if tagline:
        quoted = f'"{tagline}"'
        _centred(draw, 826, quoted, "display", _fit(quoted, "display", 44, WIDTH - 140), ACCENT)
        down = 34

    # The numbers: three, then two
    shown = numbers(y)
    rows = [shown[:3], shown[3:]]
    for row, cells in enumerate(rows):
        for n, (big, label) in enumerate(cells):
            centre = round(WIDTH * (n + 0.5) / len(cells)) if cells else 0
            room = WIDTH // len(cells) - 40
            _centred(draw, 880 + down + row * 190, big, "display", _fit(big, "display", 88, room),
                     ACCENT if label.startswith(WORD) else TEXT, centre)  # fmt: skip
            _centred(draw, 980 + down + row * 190, label, "body", _fit(label, "body", 26, room),
                     SOFT, centre)  # fmt: skip
    _centred(draw, HEIGHT - 62, "YAPTRACKER", "display", 30, "#6f788c")
    return image


def save(image: Image.Image, folder: Path, year: int, now: float | None = None) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y-%m-%d-%H%M%S", time.localtime(now))
    path = folder / f"yapped-{year}-{stamp}.png"
    image.save(path, optimize=True)
    return path
