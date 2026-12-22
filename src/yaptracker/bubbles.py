"""Big bubbles (#841, drawing #842): one chat line as a chat bubble, for the videos.

A bubble per line: a rounded box in the card's colour with an outline in the channel's colour,
the text big enough for a phone, who said it above the bubble's left edge, and a round avatar
on its left whose centre is the bubble's centre. Behind it all `ground()`: the look's
background with a few soft colour blobs.

Pure drawing with Pillow and the bundled fonts, like the snap (`snaps.Style` gives the colours
and the font). All sizes are real pixels of a 1080 px wide video. Nothing here knows about
frames or the safe zone: the caller says how wide a line may be (`width`) and places the
pictures; `pop()` and `punch()` say how big a bubble is while it pops in.
"""

import colorsys
import math
import random
from dataclasses import dataclass

from PIL import Image, ImageDraw, ImageFilter, ImageFont

from yaptracker.glyphs import GLYPH
from yaptracker.snaps import (
    _CHANNELS,
    SCALE,
    SnapLine,
    Style,
    _emoji,
    _emoji_code,
    _font,
    _is_ext,
    _mix,
    _runs,
    _tokens,
)

AVATAR, GAP = 120, 20  # the avatar's diameter; between it and the bubble
RADIUS, EDGE = 48, 5  # the bubble's corners and its outline (the avatar's ring too)
PAD_X, PAD_Y = 40, 26  # between the outline and the text
MIN_WIDE = 160  # a bubble is never narrower ("k"), its text then stands in the middle
TEXT, BIG, SMALL, LABEL = 74, 96, 46, 44  # the text, the punchline's, a translation, who said it
WEIGHT, SMALL_WEIGHT = 900, 600  # Nunito Sans is a variable font: 200 to 1000
LABEL_HIGH, LABEL_IN, LABEL_UP = 46, 16, 9  # the label's room; from the bubble's left; above it
BADGE = 64  # "2" or "ME" in an avatar without a picture; smaller when it has to be
MIN_WIDTH = 400  # the least `width` a line can be drawn in: room for any one letter or emoji

POP, PUNCH = 7, 14  # frames a bubble's pop takes, and the punchline's
POP_PEAK, PEAK = 1.04, 1.08  # the biggest a bubble gets on the way; PEAK: the punchline, the most
_POP_LOW, _PUNCH_LOW, _POP_TOP, _PUNCH_TOP = 0.85, 0.8, 4, 8  # where it starts; the peak's step

_PITCH = {TEXT: 88, BIG: 112, SMALL: 58}  # from one row of text to the next
_CHIP_GAP = 10  # after an emoji
_SMALL_GAP = 10  # between the text and its translation
ELLIPSIS = "\u2026"  # ends a text that was cut short (`max_high`); both fonts have it
_SMOOTH = 4  # shapes are drawn this much bigger and scaled down: smooth round edges
_DISPLAY = "barlow-condensed-800-italic-{}.woff2"

Box = tuple[int, int, int, int]


@dataclass(frozen=True)
class Bubble:
    """One line, drawn. The boxes are (left, top, right, bottom) inside `picture`."""

    picture: Image.Image  # RGBA, the whole unit: avatar, label and bubble; see-through around
    bubble: Box
    avatar: Box  # its place also when nothing is drawn there (no picture, no badge)
    label: Box | None  # None: nobody to name (a system line)
    cut: bool = False  # `max_high` cost the text its end: it stops in "…"


def pop(step: int) -> float:
    """How big a bubble is `step` frames into its pop: 0.85, up to 1.04, back to exactly 1.
    Step 0 is the frame it appears in (0.85), step `POP` and every later one is 1: ask with
    `frame - its first frame`, as `clip._state` counts its steps."""
    return _curve(step, POP, _POP_TOP, _POP_LOW, POP_PEAK)


def punch(step: int) -> float:
    """The punchline's pop: 0.8, up to 1.08, back to exactly 1. Longer, it lands harder."""
    return _curve(step, PUNCH, _PUNCH_TOP, _PUNCH_LOW, PEAK)


def _curve(step: int, steps: int, top: int, low: float, peak: float) -> float:
    """Fast up to the peak (reached at step `top`), gently back down; never above the peak."""
    if step >= steps:
        return 1.0
    if step <= 0:
        return low
    if step <= top:
        return low + (peak - low) * (1 - (1 - step / top) ** 2)
    back = (step - top) / (steps - top)
    return peak + (1.0 - peak) * (1 - math.cos(back * math.pi)) / 2


def channel_colour(channel: str, style: Style) -> str:
    """The colour of a line's outline, label and ring. A channel nobody knows: a quiet one."""
    if channel in _CHANNELS:
        return str(getattr(style, channel))
    return _mix(style.text, style.card, 0.55)


CREW, CREW_ON_LIGHT = "#b98cff", "#7c4ddb"  # the crew's colour (#876): YAPPED's purple


def line_colour(line: SnapLine, style: Style) -> str:
    """The colour of this line's outline, label and ring: its channel's, and for a line of
    the crew the crew's own, so a duo's chat isn't one colour from top to bottom."""
    if line.role == "crew" and line.channel != "system":
        red, green, blue = _rgb(style.card)
        light = (0.2126 * red + 0.7152 * green + 0.0722 * blue) / 255 > 0.5
        return CREW_ON_LIGHT if light else CREW
    return channel_colour(line.channel, style)


@dataclass(frozen=True)
class _Item:
    x: float
    kind: str  # "text", "emoji" (what = its code) or "glyph" (the diamond)
    what: str
    font: ImageFont.FreeTypeFont | None


@dataclass(frozen=True)
class _Row:
    px: int
    weight: int
    colour: str
    family: str
    items: tuple[_Item, ...]

    @property
    def middle(self) -> float:
        """The middle of a capital letter in this row: where an emoji's middle goes."""
        top, bottom = _high(_runs("H", self.px // SCALE, self.weight, self.family))
        return (top + bottom) / 2

    @property
    def chip_top(self) -> int:
        return round(self.middle - self.px / 2)

    @property
    def wide(self) -> float:
        """Up to the right edge of what is seen: the last word's space doesn't count."""
        if not self.items:
            return 0.0
        last = self.items[-1]
        if last.font is None:
            return last.x + self.px
        return last.x + last.font.getlength(last.what.rstrip())

    @property
    def ink(self) -> tuple[float, float]:
        """Top and bottom of what is seen in this row, from the row's own top."""
        tops, bottoms = [], []
        for item in self.items:
            if item.font is None:
                tops.append(float(self.chip_top))
                bottoms.append(float(self.chip_top + self.px))
            elif item.what.strip():
                _, top, _, bottom = item.font.getbbox(item.what)
                tops.append(top)
                bottoms.append(bottom)
        if not tops:  # nothing to see: where a capital would be
            return _high(_runs("H", self.px // SCALE, self.weight, self.family))
        return min(tops), max(bottoms)


def _high(runs: list[tuple]) -> tuple[float, float]:
    """Top and bottom of the text's visible glyphs, drawn at y = 0 (#729: not its line box)."""
    boxes = [font.getbbox(piece) for piece, font in runs]
    return min(b[1] for b in boxes), max(b[3] for b in boxes)


def _wide(text: str, size: int, weight: int, family: str) -> float:
    return float(sum(font.getlength(piece) for piece, font in _runs(text, size, weight, family)))


def _split(token: str, size: int, weight: int, family: str, room: int) -> list[str]:
    """A word wider than the bubble ("aaaaaaaa..." for a whole line) in pieces that fit, each
    cut between two letters marked with a hyphen (the piece fits with it)."""

    def fits(piece: str) -> bool:
        return _wide(piece, size, weight, family) <= room

    def cut(at: int) -> str:
        return rest[:at] + ("-" if rest[at - 1].isalnum() and rest[at].isalnum() else "")

    pieces, rest = [], token
    while len(rest.rstrip()) > 1 and not fits(rest.rstrip()):
        at = 1  # one letter always goes, however narrow the room
        while at + 1 < len(rest.rstrip()) and fits(cut(at + 1)):
            at += 1
        pieces.append(cut(at))
        rest = rest[at:]
    return [*pieces, rest]


def _wrap(text: str, px: int, weight: int, colour: str, family: str, room: int) -> list[_Row]:
    """The text in rows no wider than `room`. A bundled emoji and the diamond (an emoji or icon
    OCR couldn't spell) are squares as high as the text, like on a clip's card."""
    size = px // SCALE  # the snap's fonts are drawn at twice their number
    rows: list[list[_Item]] = [[]]
    x = 0.0
    for word in _tokens(text):
        emoji = _emoji_code(word)
        chip = word.strip() == GLYPH or emoji is not None
        for part in [word] if chip else _split(word, size, weight, family, room):
            runs = [] if chip else _runs(part, size, weight, family)
            wide = px + _CHIP_GAP if chip else sum(f.getlength(t) for t, f in runs)
            seen = px if chip else _wide(part.rstrip(), size, weight, family)
            if x and x + seen > room:
                rows.append([])
                x = 0.0
            if chip:
                rows[-1].append(_Item(x, "emoji" if emoji else "glyph", emoji or "", None))
            step = x
            for piece, font in runs:
                rows[-1].append(_Item(step, "text", piece, font))
                step += font.getlength(piece)
            x += wide
    return [_Row(px, weight, colour, family, tuple(items)) for items in rows]


def _mask(size: tuple[int, int], radius: int) -> Image.Image:
    """A rounded box (a circle, with the radius half its size) as a smooth mask."""
    big = Image.new("L", (size[0] * _SMOOTH, size[1] * _SMOOTH), 0)
    ImageDraw.Draw(big).rounded_rectangle(
        (0, 0, big.width - 1, big.height - 1), radius=radius * _SMOOTH, fill=255
    )
    return big.reduce(_SMOOTH)


def shape(size: tuple[int, int], radius: int, fill: str, edge: str) -> Image.Image:
    """A rounded box in `fill` with an outline (`EDGE` px) in `edge`."""
    picture = Image.new("RGBA", size, edge)
    picture.putalpha(_mask(size, radius))
    inner = (size[0] - 2 * EDGE, size[1] - 2 * EDGE)
    picture.paste(Image.new("RGBA", inner, fill), (EDGE, EDGE), _mask(inner, max(0, radius - EDGE)))
    return picture


def _display(text: str, px: int) -> list[tuple[str, ImageFont.FreeTypeFont]]:
    """Barlow Condensed 800 italic, each piece with the font file that has its letters."""
    runs: list[tuple[str, ImageFont.FreeTypeFont]] = []
    for ch in text:
        font = _font(_DISPLAY.format("latin-ext" if _is_ext(ch) else "latin"), px // SCALE)
        if runs and runs[-1][1] is font:
            runs[-1] = (runs[-1][0] + ch, font)
        else:
            runs.append((ch, font))
    return runs


def _inked(text: str, px: int, colour: str) -> tuple[Image.Image, int]:
    """The text in the display font, cut to its visible glyphs, on a see-through ground; and
    how far under the picture's top its capitals stand (accents reach above, tails below)."""
    runs = _display(text, px)
    x, boxes = 0.0, []
    for piece, font in runs:
        left, top, right, bottom = font.getbbox(piece)
        boxes.append((x + left, top, x + right, bottom))
        x += font.getlength(piece)
    left, top = math.floor(min(b[0] for b in boxes)), math.floor(min(b[1] for b in boxes))
    right, bottom = math.ceil(max(b[2] for b in boxes)), math.ceil(max(b[3] for b in boxes))
    mask = Image.new("L", (max(1, right - left), max(1, bottom - top)), 0)
    draw, x = ImageDraw.Draw(mask), 0.0
    for piece, font in runs:
        draw.text((x - left, -top), piece, fill=255, font=font)
        x += font.getlength(piece)
    picture = Image.new("RGBA", mask.size, colour)
    picture.putalpha(mask)
    capital = _font(_DISPLAY.format("latin"), px // SCALE).getbbox("H")
    return picture, round(capital[3]) - top


def _label(who: str, colour: str, room: int) -> tuple[Image.Image, int] | None:
    """Who said it, in capitals. A name longer than the room loses its end."""
    said = " ".join(who.upper().split())
    while said:
        made = _inked(said, LABEL, colour)
        if made[0].width <= room:
            return made
        said = said[:-1].rstrip()
    return None


def _avatar(picture: Image.Image | None, badge: str, style: Style, colour: str) -> Image.Image:
    """The round avatar: the given picture filling the circle (its middle; around a see-through
    cut-out the card's colour), or the card's colour with a short text. A ring in the
    channel's colour around both. Neither a picture nor a text (a system line): nothing, an
    empty ring would only raise a question."""
    if picture is None and not badge.strip():
        return Image.new("RGBA", (AVATAR, AVATAR), (0, 0, 0, 0))
    made = shape((AVATAR, AVATAR), AVATAR // 2, style.card, colour)
    inner = AVATAR - 2 * EDGE
    if picture is not None:
        rgba = picture.convert("RGBA")
        grow = inner / min(rgba.size)
        size = (max(inner, round(rgba.width * grow)), max(inner, round(rgba.height * grow)))
        rgba = rgba.resize(size, Image.Resampling.LANCZOS)
        left, top = (size[0] - inner) // 2, (size[1] - inner) // 2
        face = Image.new("RGBA", (inner, inner), style.card)
        face.alpha_composite(rgba.crop((left, top, left + inner, top + inner)))
        made.paste(face, (EDGE, EDGE), _mask((inner, inner), inner // 2))
        return made
    said, px = "".join(badge.upper().split()), BADGE
    text = _inked(said, px, colour)[0]
    while px > 24 and text.width > inner - 34:
        px -= 4
        text = _inked(said, px, colour)[0]
    made.alpha_composite(text, ((AVATAR - text.width) // 2, (AVATAR - text.height) // 2))
    return made


def _size(text: str, family: str, room: int, punchline: bool) -> int:
    """How big the text is: a punchline's is bigger, unless one of its words ("Entschuldigung")
    would then not fit a row and be cut."""
    if not punchline:
        return TEXT
    words = [w.rstrip() for w in _tokens(text) if w.strip() != GLYPH and _emoji_code(w) is None]
    fit = all(_wide(word, BIG // SCALE, WEIGHT, family) <= room for word in words)
    return BIG if fit else TEXT


def _rows(line: SnapLine, style: Style, colour: str, room: int, punchline: bool) -> list[_Row]:
    """The line's text, and under it its translation: smaller and softer."""
    ink = colour if line.channel == "system" else style.text  # like Live and the card (#401)
    px = _size(line.text, style.font, room, punchline)
    rows = _wrap(line.text, px, WEIGHT, ink, style.font, room)
    if style.translations and line.translation:
        soft = _mix(style.text, style.card, 0.3)
        rows += _wrap(line.translation, SMALL, SMALL_WEIGHT, soft, style.font, room)
    return rows


def _ends(row: _Row, room: int) -> _Row:
    """The row ending in "…": more was said than is shown. It loses words until that fits."""
    dots, font = _runs(ELLIPSIS, row.px // SCALE, row.weight, row.family)[0]
    items, end = list(row.items), 0.0
    while items:
        last = items[-1]
        if last.font is None:  # an emoji
            end = last.x + row.px + _CHIP_GAP
            if end + font.getlength(dots) <= room:
                break
            items.pop()
            continue
        said = last.what.rstrip(" -")  # no space and no cut's hyphen before the dots
        end = last.x + last.font.getlength(said)
        if said and end + font.getlength(dots) <= room:
            items[-1] = _Item(last.x, last.kind, said, last.font)
            break
        if len(said) > 1 and len(items) == 1:  # the row's only word: it loses letters
            items[-1] = _Item(last.x, last.kind, said[:-1], last.font)
        else:
            items.pop()
    else:
        end = 0.0
    return _Row(
        row.px, row.weight, row.colour, row.family, (*items, _Item(end, "text", dots, font))
    )


def _even(rows: list[_Row]) -> int:
    """How high the bubble around the rows is. Even: the avatar's centre is the bubble's."""
    high = 2 * PAD_Y + _tops(rows)[-1]
    return high + high % 2


def _stand(high: int, over: int) -> tuple[int, int]:
    """Where a bubble `high` px high starts under `over` px of label, and how high the whole
    unit is. A low bubble: room above and below for the avatar."""
    top = max(over, (AVATAR - high + 1) // 2)
    return top, max(top + high, top + high // 2 + AVATAR // 2)


def _fitted(line: SnapLine, style: Style, colour: str, room: int, punchline: bool,
            over: int, max_high: int | None) -> list[_Row]:  # fmt: skip
    """The line's rows, no more of them than a unit `max_high` px high holds: first the
    punchline's text gets as small as any line's, then the translation goes, then the text
    loses its last rows and ends in "…"."""
    rows = _rows(line, style, colour, room, punchline)

    def fits() -> bool:
        return max_high is None or _stand(_even(rows), over)[1] <= max_high

    if not fits() and rows[0].px == BIG:
        rows = _rows(line, style, colour, room, False)
    if not fits():
        rows = [row for row in rows if row.px != SMALL]
    if fits():
        return rows
    while len(rows) > 1 and not fits():
        rows.pop()
    if not fits():
        raise ValueError(f"a bubble needs more than {max_high} px of height")
    return [*rows[:-1], _ends(rows[-1], room)]


def _tops(rows: list[_Row]) -> list[int]:
    """Where each row starts, and at the end where the next one would."""
    tops, y = [], 0
    for before, row in zip([None, *rows], rows, strict=False):
        if before is not None and row.px == SMALL and before.px != SMALL:
            y += _SMALL_GAP
        tops.append(y)
        y += _PITCH[row.px]
    return [*tops, y]


def _write(picture: Image.Image, rows: list[_Row], box: Box) -> None:
    """The rows into the bubble at `box`: what is seen of them, as one block, in its middle."""
    tops = _tops(rows)
    first, last = tops[0] + rows[0].ink[0], tops[-2] + rows[-1].ink[1]
    down = box[1] + round((box[3] - box[1]) / 2 - (first + last) / 2)
    widest = max(row.wide for row in rows)
    left = box[0] + max(PAD_X, round((box[2] - box[0] - widest) / 2))
    draw = ImageDraw.Draw(picture)
    for row, top in zip(rows, tops, strict=False):
        y = down + top
        for item in row.items:
            x = left + item.x
            if item.kind == "emoji":
                art = _emoji(item.what, row.px)
                picture.alpha_composite(art, (round(x), y + row.chip_top))
            elif item.kind == "glyph":
                cx, cy, r = round(x) + row.px // 2, y + round(row.middle), row.px // 2 - 6
                draw.polygon([(cx, cy - r), (cx + r, cy), (cx, cy + r), (cx - r, cy)],
                             outline=row.colour, width=EDGE)  # fmt: skip
            else:
                draw.text((x, y), item.what, fill=row.colour, font=item.font)


def bubble(line: SnapLine, style: Style, width: int, punchline: bool = False,
           avatar: Image.Image | None = None, badge: str = "",
           max_high: int | None = None, colour: str | None = None) -> Bubble:  # fmt: skip
    """The line as a bubble with its avatar and label, at most `width` wide (avatar, gap and
    bubble together; at least `MIN_WIDTH`). The bubble is as wide as its text needs and grows
    downwards with every row; the avatar's centre is always the bubble's centre.

    `punchline`: the bigger text, as long as every word of it fits a row that big. `avatar`:
    the speaker's own picture; without one a circle with `badge` in it ("2", "ME"). The label
    is `line.who` in capitals; "" means no label. `max_high`: the whole picture (label and
    bubble) is at most that high; a line too long for it loses its translation, then the end
    of its text ("…"). Too little for the label and one row of text: a ValueError. `colour`:
    for a bubble that is nobody's chat line (YAPPED's play of the year), instead of the
    line's own (`line_colour`)."""
    if width < MIN_WIDTH:
        raise ValueError(f"a bubble needs at least {MIN_WIDTH} px, not {width}")
    colour = colour or line_colour(line, style)
    room = width - AVATAR - GAP  # the widest the bubble may be
    label = _label(line.who, colour, room - LABEL_IN)
    over = max(LABEL_HIGH, label[1] + LABEL_UP) if label else 0  # more for accents: "É"
    rows = _fitted(line, style, colour, room - 2 * PAD_X, punchline, over, max_high)
    wide = max(MIN_WIDE, math.ceil(max(row.wide for row in rows)) + 2 * PAD_X)
    high = _even(rows)

    left = AVATAR + GAP
    top = _stand(high, over)[0]
    middle = top + high // 2
    box = (left, top, left + wide, top + high)
    face = (0, middle - AVATAR // 2, AVATAR, middle + AVATAR // 2)
    named = None
    if label:
        x, y = left + LABEL_IN, top - LABEL_UP - label[1]
        named = (x, y, x + label[0].width, y + label[0].height)
    size = (max(box[2], named[2] if named else 0), max(box[3], face[3]))

    picture = Image.new("RGBA", size, (0, 0, 0, 0))
    radius = min(RADIUS, high // 2, wide // 2) if style.rounded else 0
    picture.alpha_composite(shape((wide, high), radius, style.card, colour), box[:2])
    picture.alpha_composite(_avatar(avatar, badge, style, colour), face[:2])
    if label and named:
        picture.alpha_composite(label[0], named[:2])
    _write(picture, rows, box)
    last = rows[-1].items[-1:]
    cut = max_high is not None and bool(last) and last[0].what == ELLIPSIS
    return Bubble(picture, box, face, named, cut)


def _rgb(colour: str) -> tuple[int, int, int]:
    return int(colour[1:3], 16), int(colour[3:5], 16), int(colour[5:7], 16)


def _purple(warm: str, cool: str) -> str:
    """The colour halfway from the cool one up the colour wheel to the warm one: between a
    blue and an orange that is a purple (their plain mix would be a grey)."""
    one, two = (colorsys.rgb_to_hsv(*(v / 255 for v in _rgb(c))) for c in (warm, cool))
    hue = ((one[0] + (1.0 if one[0] < two[0] else 0.0) + two[0]) / 2) % 1.0  # through magenta
    r, g, b = colorsys.hsv_to_rgb(hue, (one[1] + two[1]) / 2, (one[2] + two[2]) / 2)
    return f"#{round(r * 255):02x}{round(g * 255):02x}{round(b * 255):02x}"


def ground(style: Style, size: tuple[int, int] = (1080, 1920), seed: int = 0) -> Image.Image:
    """What the bubbles stand on: the look's background with four soft colour blobs (the
    accent, the team colour, a purple between them). Drawn at a quarter of the size, blurred
    and scaled up: draw it once per video. The same `seed`, the same picture; another seed
    moves the blobs a little."""
    w, h = max(1, size[0] // 4), max(1, size[1] // 4)
    shift = random.Random(seed)
    light = sum(_rgb(style.background)) > 382
    purple = _purple(style.accent, style.team)
    # colour, centre (x, y) and radius as parts of the picture's width, how strong
    spots = (
        (style.accent, 0.08, 0.06, 0.62, 0.22),
        (style.team, 1.0, 0.40, 0.58, 0.22),
        (purple, 0.05, 0.78, 0.66, 0.17),
        (style.accent, 0.95, 1.0, 0.50, 0.14),
    )
    picture = Image.new("RGB", (w, h), style.background)
    for colour, at_x, at_y, radius, strength in spots:
        cx = (at_x + shift.uniform(-0.08, 0.08)) * w
        cy = (at_y + shift.uniform(-0.05, 0.05)) * h
        r = radius * w
        if light:  # on a light ground: pastel, never mud
            colour, strength = _mix(colour, "#ffffff", 0.35), strength * 1.3
        else:  # on a dark one: a glow; the bubbles' cards stay darker than it
            strength *= 0.7
        mask = Image.new("L", (w, h), 0)
        ImageDraw.Draw(mask).ellipse((cx - r, cy - r, cx + r, cy + r), fill=round(255 * strength))
        picture.paste(colour, (0, 0), mask.filter(ImageFilter.GaussianBlur(r * 0.45)))
    return picture.resize(size, Image.Resampling.BICUBIC)
