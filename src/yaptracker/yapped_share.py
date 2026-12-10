"""YAPPED's share picture (#705, #729): your yapper card, framed like the end of a match.

SEASON VICTORY! on top, the encore's line as the PLAY OF THE YEAR, the game's numbers in a
strip and four boxes: words and shapes of our own, no logo, art or font of the game.

Drawn with Pillow and the bundled fonts, like Yap snaps, so it looks the same on every PC.
No other player's name is ever on it. Your crew's name only with Hide names off.
"""

import time
from functools import cache
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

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
    if family in ("display", "quote"):  # Barlow Condensed italic: 800 headlines, 700 the quote
        weight = 800 if family == "display" else 700
        return ImageFont.truetype(
            str(_FONTS / f"barlow-condensed-{weight}-italic-{subset}.woff2"), size
        )
    font = ImageFont.truetype(str(_FONTS / f"nunito-sans-{subset}.woff2"), size)
    font.set_variation_by_axes([800 if family == "bold" else 500])  # "body": the quiet weight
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


def _rgba(colour: str, alpha: float = 1.0) -> tuple[int, int, int, int]:
    c = colour.lstrip("#")
    return (int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16), round(alpha * 255))


def _ground(colour: str) -> Image.Image:
    """Night, the card's colour glowing in top left, orange bottom right, a little blue top
    right."""
    r0, g0, b0, _ = _rgba(colour)
    glows = (
        (0, 0, 90, (r0 * 0.75, g0 * 0.56, b0 * 0.69), 0.55),
        (108, 135, 95, _rgba(ACCENT)[:3], 0.45),
        (108, 0, 50, _rgba("#5b6cff")[:3], 0.18),
    )
    small = Image.new("RGBA", (WIDTH // 10, HEIGHT // 10), _rgba(NIGHT))
    px = small.load()
    for y in range(small.height):
        for x in range(small.width):
            r, g, b, _ = px[x, y]
            for gx, gy, radius, (cr, cg, cb), strength in glows:
                k = max(0.0, 1 - ((x - gx) ** 2 + (y - gy) ** 2) ** 0.5 / radius) * strength
                r, g, b = r + (cr - r) * k, g + (cg - g) * k, b + (cb - b) * k
            px[x, y] = (round(r), round(g), round(b), 255)
    return small.resize((WIDTH, HEIGHT), Image.Resampling.BICUBIC)


WORD = "word of the year"  # its box is drawn in the accent colour

# The layout (#729, docs/ui/mockup/yapped-share-card.png). A tag or strip is a slanted bar:
# (left, top, width, height, skew). Its text is centred on its middle line by the text's
# visible glyphs, and the strip's chevron tips sit on that same line.
SEASON = (WIDTH // 2 - 175, 34, 350, 56, 14)
PLAY = (WIDTH // 2 - 190, 806, 380, 52, 12)
STRIP = (70, 1000, WIDTH - 140, 64, 14)
STRIP_TEXT = WIDTH // 2 + 30  # its text's centre: the chevrons take the left end
CHEVRONS, CHEVRON = (92, 114, 136), 36  # their left edges, and their size
CARD = (90, 300, WIDTH - 90, 770)
BOX_Y, BOX_H, BOX_GAP, BOXES = 1090, 150, 22, 4
BOX_W = (WIDTH - 140 - BOX_GAP * (BOXES - 1)) // BOXES
_S = 2  # shapes are drawn at twice the size and scaled down: smooth slanted edges
REPO = "github.com/6uhrmittag/Overwatch-YapTracker"


def numbers(y: Yapped) -> list[tuple[str, str]]:
    """The numbers in the boxes as (number, what it is). One without data is left out; the
    word is the most written one that is nobody's name."""
    found = [(f"{y.my_typed:,}", "yaps")]
    if y.share_word:
        word, times = y.share_word
        found.append((word, f"{WORD} \u00d7{times:,}"))
    found.append((f"{y.yappers_met:,}", "yappers met"))
    if y.my_typed:
        found.append((f"{y.peak_hour}:00", "peak yap hour"))
    return found


def game_strip(y: Yapped) -> str:
    """The game's own numbers in one line; a part without data is left out."""
    parts = []
    if y.played_matches:
        parts.append(f"{y.played_matches:,} " + ("MATCH" if y.played_matches == 1 else "MATCHES"))
    if y.decided_matches:
        parts.append(f"{y.victories:,} W / {y.decided_matches - y.victories:,} L")
    if y.top_maps:
        parts.append(f"HOME MAP: {y.top_maps[0][0].upper()}")
    return "  \u00b7  ".join(parts)


def subtitle(y: Yapped, crew: str | None) -> str:
    if y.days_tracked >= FULL_YEAR_DAYS:
        span = "12 months of Overwatch chat"
    else:
        days = "one day" if y.days_tracked == 1 else f"{y.days_tracked} days"
        span = f"{days} of Overwatch chat"
    return f"{span} \u00b7 with {crew}" if crew else span


def _box_lefts(count: int) -> list[int]:
    """The boxes' left edges: a row of `count`, centred."""
    row = count * BOX_W + (count - 1) * BOX_GAP
    return [(WIDTH - row) // 2 + n * (BOX_W + BOX_GAP) for n in range(count)]


def _shapes(colour: str, play: bool, strip: bool, boxes: int) -> Image.Image:
    """Every flat shape, on a see-through layer."""
    layer = Image.new("RGBA", (WIDTH * _S, HEIGHT * _S), (0, 0, 0, 0))
    draw = ImageDraw.Draw(layer)

    def bar(x: float, y: float, w: float, h: float, skew: float, fill: tuple) -> None:
        corners = ((x + skew, y), (x + w + skew, y), (x + w - skew, y + h), (x - skew, y + h))
        draw.polygon([(cx * _S, cy * _S) for cx, cy in corners], fill=fill)

    bar(*SEASON, _rgba(ACCENT))
    left, top, right, bottom = (edge * _S for edge in CARD)
    draw.rounded_rectangle((left, top + 14 * _S, right, bottom + 14 * _S), 44 * _S,
                           fill=_rgba("#05070a"))  # fmt: skip
    draw.rounded_rectangle((left, top, right, bottom), 44 * _S, fill=_rgba(colour))
    if play:
        bar(*PLAY, _rgba(ACCENT))
    if strip:
        bar(*STRIP, _rgba("#ffffff", 0.07))
        tip = STRIP[1] + STRIP[3] / 2  # the chevrons' tips: on the strip's middle line
        for n, x in enumerate(CHEVRONS):
            s, y = CHEVRON, tip - CHEVRON / 2
            arrow = ((x, y), (x + s * 0.55, tip), (x, y + s), (x + s * 0.3, y + s),
                     (x + s * 0.85, tip), (x + s * 0.3, y))  # fmt: skip
            draw.polygon([(cx * _S, cy * _S) for cx, cy in arrow],
                         fill=_rgba(ACCENT, 0.9 - n * 0.25))  # fmt: skip
    for x in _box_lefts(boxes):
        bar(x, BOX_Y, BOX_W, BOX_H, 10, _rgba("#ffffff", 0.06))
        bar(x - 6, BOX_Y + BOX_H - 6, BOX_W * 0.45, 6, 0, _rgba(ACCENT))
    return layer.resize((WIDTH, HEIGHT), Image.Resampling.LANCZOS)


def _ink(draw: ImageDraw.ImageDraw, text: str, family: str, size: int) -> tuple:
    """The box of the text's visible glyphs, drawn from (0, 0): left, top, right, bottom."""
    x, boxes = 0.0, []
    for part, font in _runs(text, family, size):
        boxes.append(draw.textbbox((x, 0), part, font=font))
        x += font.getlength(part)
    return (min(b[0] for b in boxes), min(b[1] for b in boxes),
            max(b[2] for b in boxes), max(b[3] for b in boxes))  # fmt: skip


def _ink_centred(draw: ImageDraw.ImageDraw, cx: float, cy: float, text: str, family: str,
                 size: int, fill: str) -> None:  # fmt: skip
    """The text with the middle of its visible glyphs on (cx, cy): not of its line box, which
    sits lower for capitals (#729)."""
    left, top, right, bottom = _ink(draw, text, family, size)
    x, y = cx - (left + right) / 2, cy - (top + bottom) / 2
    for part, font in _runs(text, family, size):
        draw.text((x, y), part, font=font, fill=fill)
        x += font.getlength(part)


def _in_bar(draw: ImageDraw.ImageDraw, bar: tuple, text: str, size: int, fill: str,
            cx: float | None = None, room: int | None = None) -> None:  # fmt: skip
    x, y, w, h, skew = bar
    size = _fit(text, "display", size, room or w - 2 * skew - 24)
    _ink_centred(draw, x + w / 2 if cx is None else cx, y + h / 2, text, "display", size, fill)


def render(y: Yapped, crew: str | None = None, tagline: str | None = None) -> Image.Image:
    """The picture. `crew`: the crew's name, only given when names may show. `tagline`: the
    encore's one line, under the card as the play of the year."""
    card = yapped_cards.of(y)
    shown, strip = numbers(y), game_strip(y)
    image = _ground(card.colour)
    image.alpha_composite(_shapes(card.colour, bool(tagline), bool(strip), len(shown)))
    draw = ImageDraw.Draw(image)
    _in_bar(draw, SEASON, "SEASON VICTORY!", 46, "#14161c")
    _centred(draw, 84, f"YAPPED {y.year}", "display", 124, TEXT)
    line = subtitle(y, crew)
    _centred(draw, 222, line, "body", _fit(line, "body", 32, WIDTH - 120), SOFT)

    # The card
    left, top, right, _ = CARD
    picture = _EMOJI / f"{ord(card.emoji[0]):x}.png"
    if picture.exists():
        with Image.open(picture) as file:
            emoji = file.convert("RGBA").resize((170, 170), Image.Resampling.LANCZOS)
        image.alpha_composite(emoji, (WIDTH // 2 - 85, top + 30))
    inner = right - left - 80
    name = card.name.upper()
    _centred(draw, top + 225, name, "display", _fit(name, "display", 104, inner), NIGHT)
    size = 34
    while size > 24 and len(_wrap(card.says(y), "bold", size, inner)) > 2:
        size -= 2
    for n, row in enumerate(_wrap(card.says(y), "bold", size, inner)[:2]):
        _centred(draw, top + 370 + n * 44, row, "bold", size, "#1a1f29")

    if tagline:
        _in_bar(draw, PLAY, "PLAY OF THE YEAR", 40, "#14161c")
        quoted = f"\u201c{tagline}\u201d"
        _centred(draw, 880, quoted, "quote", _fit(quoted, "quote", 50, WIDTH - 140), ACCENT)
    if strip:
        _in_bar(draw, STRIP, strip, 40, TEXT, cx=STRIP_TEXT, room=760)
    for (big, label), x in zip(shown, _box_lefts(len(shown)), strict=True):
        centre = x + BOX_W // 2
        _centred(draw, BOX_Y + 22, big, "display", _fit(big, "display", 70, BOX_W - 30),
                 ACCENT if label.startswith(WORD) else TEXT, centre)  # fmt: skip
        _centred(draw, BOX_Y + 104, label, "body", _fit(label, "body", 22, BOX_W - 20), SOFT,
                 centre)  # fmt: skip
    _centred(draw, HEIGHT - 92, "YAPTRACKER", "display", 34, "#8a93a8")
    _centred(draw, HEIGHT - 50, REPO, "body", 20, "#5f6779")
    return image.convert("RGB")


def save(image: Image.Image, folder: Path, year: int, now: float | None = None) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y-%m-%d-%H%M%S", time.localtime(now))
    path = folder / f"yapped-{year}-{stamp}.png"
    image.save(path, optimize=True)
    return path
