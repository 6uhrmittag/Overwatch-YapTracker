"""A yap clip's frames (#787): the picked lines as a vertical video, drawn with Pillow.

1080x1920 for a phone held upright. Each line is a big bubble (`bubbles.py`, #841) that pops in
on the beat, the last one lands harder (the punchline), then the picture holds for a second.
The bubbles stand as one stack in the middle of the room they have, on the look's ground with
its soft colour blobs. Same colours and font as the yap snap (`snaps.Style`), so a clip looks
like its snap. Everything drawn stays inside the part of the screen TikTok, Reels and Shorts
leave free (`SAFE`); a test checks every frame. Pure: no encoder here (`clip_video.py` writes
the file).
"""

import io
import math
import re
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass
from functools import cached_property, lru_cache

from PIL import Image, ImageDraw, ImageStat

from yaptracker import bubbles, video_art
from yaptracker.glyphs import GLYPH
from yaptracker.snaps import (
    _CHANNELS,
    MAX_LINES,
    SnapLine,
    Style,
    _emoji,
    _emoji_code,
    _font,
    _mix,
    _runs,
    _tokens,
)

WIDTH, HEIGHT, FPS = 1080, 1920, 30
# Free of every app's buttons and captions: the overlap of TikTok's, Reels' and Shorts' safe zones.
SAFE = (60, 210, 940, 1540)
BEATS = (100, 120, 140)  # beats a minute; a line pops in on a beat
LENGTHS = (None, 15, 30)  # seconds; None = as long as the lines need

_FOOT = 60  # the bottom of the safe zone: "made with YapTracker"
_AREA = (SAFE[0], SAFE[1], SAFE[2], SAFE[3] - _FOOT)  # where the bubbles live
_SHAKE = 8  # pixels, fading out
# A line with its avatar is at most this wide: at the punchline's biggest, shaken as far as it
# goes, it still ends inside the safe zone (2 px spare for the rounding).
_UNIT_W = int((SAFE[2] - SAFE[0] - 2 * _SHAKE - 2) / bubbles.PEAK) // 2 * 2
_GAP, _EDGE = 24, 24  # between two lines; under the newest one when the stack scrolls
_EASE, _FADE = 8, 2  # frames: the stack moving to its new place; a new line fading in
_VEIL, _VEILED = 120, 32  # a line cut at the area's top fades over this much; cut this far: all on
_NUMBERED = re.compile(r"Player (\d+)")  # as `snaps.snap_lines` names a hidden player
_CARD_W, _PAD = 820, 28  # `_card`, the look before the bubbles: the hook's redrawn lines (#844)
LOGO_HIGH, LOGO_WIDE = 230, 440  # the box the user's logo (#833) is fitted into (#840)
_LOGO_TOP, _LOGO_GAP = 8, 16  # above the logo (from the safe zone's top) and under it
_ART_HIGH, _ART_WIDE = 44, 88  # a hero's picture on a card
# frames: a line's pop, the punchline's, the hold at the end
_POP, _PUNCH, _HOLD = bubbles.POP, bubbles.PUNCH, FPS
_LINE_MAX = 2 * FPS  # no line waits longer than this for the next one, at any tempo
# Sizes in the snap's units (its fonts are drawn at twice the number): 22 = 44 px on the phone.
_NAME, _TEXT, _SMALL, _LABEL = 19, 22, 17, 13
_ROW = {_NAME: 50, _TEXT: 58, _SMALL: 46}


def placed_logo(logo: Image.Image) -> tuple[Image.Image, tuple[int, int, int, int]]:
    """The user's logo as it is drawn (resized, aspect kept) and its box: centred, at the top of
    the safe zone. The hook and a clip's last picture put it in the same place."""
    small = video_art.fitted(logo.convert("RGBA"), LOGO_HIGH, LOGO_WIDE, grow=True)
    left, top = (SAFE[0] + SAFE[2] - small.width) // 2, SAFE[1] + _LOGO_TOP
    return small, (left, top, left + small.width, top + small.height)


def picked_logo(
    logo: Image.Image | None, logo_dark: Image.Image | None, ground: Image.Image
) -> tuple[Image.Image, tuple[int, int, int, int]] | None:
    """Which of the user's logos goes on this ground, placed (#840): `logo_dark` where the ground
    behind the logo box is light, else `logo`; with only one of them, that one. None without one.
    `ground`: the whole picture as rendered, before anything stands on the logo's place."""
    chosen: Image.Image | None = logo or logo_dark
    if logo is not None and logo_dark is not None:
        left, top = (SAFE[0] + SAFE[2] - LOGO_WIDE) // 2, SAFE[1] + _LOGO_TOP
        behind = ground.crop((left, top, left + LOGO_WIDE, top + LOGO_HIGH)).convert("L")
        chosen = logo_dark if ImageStat.Stat(behind).mean[0] / 255 > 0.5 else logo
    return None if chosen is None else placed_logo(chosen)


def below_logo(box: tuple[int, int, int, int]) -> int:
    """Where the room under a placed logo starts."""
    return box[3] + _LOGO_GAP


def plan(count: int, bpm: int = 120, seconds: int | None = None,
         fast: bool = True) -> tuple[tuple[int, ...], int]:  # fmt: skip
    """When each line pops in (frame numbers) and how many frames the clip has.

    As long as the lines need: 7 to 20 s where that works, never under 3 s. 15 or 30 s: the lines
    spread over it (2 s a line at most), and the end holds for the rest. `fast`: over 20 s the
    lines come twice as fast; a part of several (#790) doesn't, there are more parts instead."""
    beat = FPS * 60 / bpm
    most = max(1, int(_LINE_MAX // beat))  # beats a line may get
    if seconds is None:
        each = next((b for b in range(2, most + 1) if (1 + count * b) * beat + _HOLD >= 7 * FPS),
                    most)  # fmt: skip
        if fast and each == 2 and (1 + count * each) * beat + _HOLD > 20 * FPS:
            each = 1
    else:
        each = max(1, min(most, int((seconds * FPS - _HOLD - beat) // (count * beat))))
    pops = tuple(round((1 + i * each) * beat) for i in range(count))
    total = max(round((1 + count * each) * beat), pops[-1] + _PUNCH) + _HOLD
    return pops, max(total, 3 * FPS, (seconds or 0) * FPS)


def _back(p: float) -> float:
    """Ease out with a small overshoot: 0 -> about 1.1 -> 1. (YAPPED's video pops with it.)"""
    return 1 + 2.70158 * (p - 1) ** 3 + 1.70158 * (p - 1) ** 2


@lru_cache(maxsize=4)
def _blobs(style: Style) -> Image.Image:
    """The ground of every clip in this look: drawn once, shared (parts!), never drawn on."""
    return bubbles.ground(style, (WIDTH, HEIGHT))


@lru_cache(maxsize=64)
def _veil(wide: int, high: int, level: int) -> Image.Image:
    """The mask that lays the ground back over the top of the area: all of it at the very top,
    nothing `high` px down. `level`: how much of that, in eighths. The last few rows of a line
    that is nearly gone go altogether: no hairline is left standing."""
    more = max(1.0, _VEILED / high)
    column = Image.new("L", (1, high))
    column.putdata([round(255 * level / 8 * min(1.0, more * (1 - y / high))) for y in range(high)])
    return column.resize((wide, high))


def _badge(who: str) -> str:
    """What stands in the avatar of someone without a picture: the number of "Player 2", "ME"
    for "Me" (the two names `snaps.snap_lines` gives hidden people), else the name's
    initials, two at most. Never a face: only the caller knows whose hero is whose."""
    numbered = _NUMBERED.fullmatch(who.strip())
    if numbered:
        return numbered[1]
    if who.strip().casefold() == "me":
        return "ME"
    words = [word for word in re.split(r"[\W_]+", who) if word] or who.split()
    return "".join(word[0] for word in words[:2]).upper()


class Frames:
    """A video as pictures: what the encoder, the preview and the post kit ask of one. A yap
    clip and YAPPED's video (`yapped_clip.py`) say what a frame looks like; the rest is here."""

    frames: int

    @property
    def seconds(self) -> float:
        return self.frames / FPS

    def _state(self, frame: int) -> tuple:
        """What this frame shows. Equal states, equal pictures."""
        raise NotImplementedError

    def image(self, frame: int) -> Image.Image:
        raise NotImplementedError

    def cover(self) -> Image.Image:
        """The last frame: everything in, nothing moving."""
        return self.image(self.frames - 1)

    def runs(self) -> Iterator[tuple[Image.Image, int]]:
        """(picture, frames it stays) from start to end: still stretches are drawn once."""
        start = 0
        state: tuple | None = self._state(0)
        for frame in range(1, self.frames + 1):
            now = self._state(frame) if frame < self.frames else None
            if now != state:
                yield self.image(start), frame - start
                start, state = frame, now

    def preview(self, stale: Callable[[], bool] | None = None) -> bytes | None:
        """The whole clip small (360x640), as a looping animated WebP: what the dialog plays.
        The same pictures as the video, so the preview can't differ from it; while a card
        moves it shows every second picture, which the eye doesn't miss at that size.
        `stale` is asked along the way: once it says yes (a newer choice), the work stops
        and nothing comes back."""
        pictures: list[Image.Image] = []
        stays: list[int] = []
        for i, (picture, count) in enumerate(self.runs()):
            if stale is not None and stale():
                return None
            if count == 1 and i % 2 and pictures:
                stays[-1] += round(1000 / FPS)
                continue
            pictures.append(picture.reduce(3))
            stays.append(round(count * 1000 / FPS))
        out = io.BytesIO()
        pictures[0].save(out, "WEBP", save_all=True, append_images=pictures[1:], duration=stays,
                         loop=0, quality=60, method=0)  # fmt: skip
        return out.getvalue()

    def bgrx(self) -> Iterator[bytes]:
        """Every frame as bytes for the encoder (blue, green, red, spare; top row first)."""
        for picture, count in self.runs():
            data = picture.tobytes("raw", "BGRX")
            for _ in range(count):
                yield data


@dataclass(frozen=True)
class _Unit:
    picture: Image.Image  # RGBA, at most _UNIT_W wide
    top: int  # in the stack
    made: bubbles.Bubble | None = None  # where its bubble and avatar are; None: the part card


class Clip(Frames):
    """`Clip(lines).runs()` gives the pictures in order, each with how many frames it stays."""

    def __init__(
        self,
        lines: list[SnapLine],
        style: Style | None = None,
        bpm: int = 120,
        seconds: int | None = None,
        part: tuple[int, int] | None = None,
        logo: Image.Image | None = None,
        art: Sequence[Image.Image | None] | None = None,
        logo_dark: Image.Image | None = None,
    ) -> None:
        """`logo`, `logo_dark`, `art`: the user's own pictures (#833): the logo on the last
        picture (`picked_logo` says which), a hero's picture as its line's avatar (one entry
        per line; a line without one gets a number or initials, never a face)."""
        if not lines:
            raise ValueError("a clip needs at least one line")
        # More than fit: the last line stays, it is the punchline.
        keep = list(range(len(lines)))
        if len(lines) > MAX_LINES:
            keep = [*keep[: MAX_LINES - 1], keep[-1]]
        self.lines = [lines[i] for i in keep]
        self._art = [art[i] if art and i < len(art) else None for i in keep]
        self.style = style or Style()
        self._logo = None  # the ground is only drawn here when a logo asks what it stands on
        if logo is not None or logo_dark is not None:
            self._logo = picked_logo(logo, logo_dark, self._ground)
        top = SAFE[1] if self._logo is None else below_logo(self._logo[1])  # no line under it
        self._area = (_AREA[0], top, _AREA[2], _AREA[3])
        self.part = part  # (2, 3): the second of three videos (#811)
        self.more = part is not None and part[0] < part[1]  # it ends on "Part 3 ->"
        self.pops, self.frames = plan(len(self.lines) + self.more, bpm, seconds, fast=not part)
        if self.more and len(self.lines) > 0:
            # the card comes once the punchline has landed, and gets its own moment
            pops = list(self.pops)
            pops[-1] = max(pops[-1], pops[-2] + _PUNCH)
            self.pops = tuple(pops)
            self.frames = max(self.frames, pops[-1] + _POP + _HOLD)

    @cached_property
    def _ground(self) -> Image.Image:
        return _blobs(self.style)

    @cached_property
    def _units(self) -> list[_Unit]:
        """Every line as a bubble with its avatar and label, stacked; then the part card."""
        units, top, last = [], 0, len(self.lines) - 1
        # One line alone, at the punchline's biggest and shaken, still fits the room whole
        # (under the tallest logo that leaves 881 px); a longer one ends with an ellipsis.
        room = self._area[3] - self._area[1]
        most = int((room - 2 * (_EDGE + _SHAKE)) / bubbles.PEAK)
        for i, line in enumerate(self.lines):
            named = line.channel != "system" and bool(line.who)
            made = bubbles.bubble(line, self.style, _UNIT_W, punchline=i == last,
                                  avatar=self._art[i] if named else None,
                                  badge=_badge(line.who) if named else "",
                                  max_high=most)  # fmt: skip
            units.append(_Unit(made.picture, top, made))
            top += made.picture.height + _GAP
        if self.more and self.part:
            units.append(_Unit(_next_card(self.part[0] + 1, self.style), top + _GAP))
        return units

    @cached_property
    def _scrolls(self) -> list[int]:
        """How far the stack has moved up once line i is in. The lines so far stand in the
        middle of the room; once they are taller than it the newest one stands at its bottom,
        with room for its pop, and the oldest leave at the top."""
        room = self._area[3] - self._area[1]
        scrolls, last = [], len(self.lines) - 1
        for i, unit in enumerate(self._units):
            high = unit.picture.height
            peak = bubbles.PEAK if i == last else bubbles.POP_PEAK
            spare = _EDGE + math.ceil(high * (peak - 1) / 2) + (_SHAKE if i == last else 0)
            height = unit.top + high
            scrolls.append(max(-((room - height) // 2), height + spare - room))
        return scrolls

    def _state(self, frame: int) -> tuple:
        """What moves in this frame: (lines shown, the newest one's step, ...). Step 0 is the
        frame it appears in; it counts until the pop is over and the stack has stopped moving,
        whichever takes longer. Equal states, equal pictures."""
        shown = sum(1 for pop in self.pops if pop <= frame)
        if not shown:
            return (0, 0) + self._logo_on(frame)
        newest = shown - 1
        steps = max(_PUNCH if newest == len(self.lines) - 1 else _POP, _EASE - 1)
        return (shown, min(frame - self.pops[newest], steps)) + self._logo_on(frame)

    def _logo_on(self, frame: int) -> tuple[()] | tuple[bool]:
        """Part of the state with a logo: it comes with the hold at the end."""
        return () if self._logo is None else (frame >= self.frames - _HOLD,)

    def _scroll(self, shown: int, step: int) -> float:
        """How far up the stack is, `step` frames after the newest of `shown` lines came."""
        newest = shown - 1
        before = self._scrolls[newest - 1] if newest else self._scrolls[0]
        slide = min(1.0, (step + 1) / _EASE)  # it moves from the first frame on
        return before + (self._scrolls[newest] - before) * (1 - (1 - slide) ** 3)

    def _placed(self, frame: int) -> list[tuple[int, Image.Image, int, int]]:
        """The lines in this frame: (which, picture, x, y) inside the area. The stack eases to
        its new place while the newest line pops in, scaled about its own middle (the avatar
        stays on its bubble)."""
        shown, step = self._state(frame)[:2]
        if not shown:
            return []
        newest, last = shown - 1, len(self.lines) - 1
        scroll = self._scroll(shown, step)
        left = (self._area[2] - self._area[0] - _UNIT_W) // 2
        room = self._area[3] - self._area[1]
        placed = []
        for i in range(shown):
            unit = self._units[i]
            picture, x, y = unit.picture, left, round(unit.top - scroll)
            if i == newest:
                size = bubbles.punch(step) if newest == last else bubbles.pop(step)
                if size != 1.0:
                    w = max(1, round(picture.width * size))
                    h = max(1, round(picture.height * size))
                    x += (picture.width - w) // 2
                    y += (picture.height - h) // 2
                    picture = picture.resize((w, h), Image.Resampling.BILINEAR)
                if step < _FADE:  # fades in while it grows
                    alpha = picture.getchannel("A").point(
                        lambda v, a=(step + 1) / (_FADE + 1): int(v * a)
                    )
                    picture = picture.copy()
                    picture.putalpha(alpha)
                if newest == last and step < _PUNCH:  # the punchline shakes, less and less
                    p = step / _PUNCH
                    x += round(_SHAKE * math.sin(p * 6 * math.pi) * (1 - p))
                    y += round(_SHAKE * 0.6 * math.sin(p * 8 * math.pi) * (1 - p))
            if y + picture.height <= 0 or y >= room:
                continue  # scrolled out of view
            placed.append((i, picture, x, y))
        return placed

    def boxes(self, frame: int) -> list[tuple[int, int, int, int]]:
        """Every box drawn in this frame, in the picture's own pixels (for the safe-zone test):
        each line as big as it is right now, cut where it leaves the area."""
        found = []
        area = self._area
        for _, picture, x, y in self._placed(frame):
            found.append((area[0] + x, max(area[1], area[1] + y), area[0] + x + picture.width,
                          min(area[3], area[1] + y + picture.height)))  # fmt: skip
        if self.style.wordmark or self.part:
            found.append(self._foot[1])
        if self._logo is not None and frame >= self.frames - _HOLD:
            found.append(self._logo[1])
        return found

    @cached_property
    def _foot(self) -> tuple[Image.Image, tuple[int, int, int, int]]:
        """ "made with YAPTRACKER", small, centred along the bottom of the safe zone; before it
        which part this is ("Part 1/3"), also with the wordmark off. See-through around the
        letters: the ground's colours go on behind it."""
        style = self.style
        said = f"Part {self.part[0]}/{self.part[1]}" if self.part else ""
        if style.wordmark:
            said += " \u00b7 made with " if said else "made with "
        small, mark = _runs(said, 13, 700, style.font), "YAPTRACKER" if style.wordmark else ""
        font = _font("barlow-condensed-800-italic-latin.woff2", 17)
        lead = sum(f.getlength(piece) for piece, f in small)
        width, height = math.ceil(lead + font.getlength(mark)) + 8, 48
        words, name = Image.new("L", (width, height), 0), Image.new("L", (width, height), 0)
        draw, x = ImageDraw.Draw(words), 0.0
        for piece, f in small:
            draw.text((x, 12), piece, fill=255, font=f)
            x += f.getlength(piece)
        ImageDraw.Draw(name).text((x, 4), mark, fill=255, font=font)
        picture = Image.new("RGBA", (width, height), (0, 0, 0, 0))
        soft = _mix(style.text, style.background, 0.3)
        for mask, colour in ((words, soft), (name, style.accent)):
            layer = Image.new("RGBA", (width, height), colour)
            layer.putalpha(mask)
            picture.alpha_composite(layer)
        left = (SAFE[0] + SAFE[2] - width) // 2
        top = SAFE[3] - height - 4
        return picture, (left, top, left + width, top + height)

    def image(self, frame: int) -> Image.Image:
        """One frame as a picture. The last one is the cover."""
        picture = self._ground.copy()
        frame = min(frame, self.frames - 1)
        here = self._area
        room = here[3] - here[1]
        cut = left = 0  # how far a line is over the area's top, and how much of it is left
        for _, unit, x, y in self._placed(frame):
            if y < 0:
                cut, left = max(cut, -y), max(left, min(room, y + unit.height))
            if y < 0 or y + unit.height > room:  # what leaves the area is cut off
                top = max(0, -y)
                unit = unit.crop((0, top, unit.width, min(unit.height, room - y)))
                y += top
            picture.paste(unit, (here[0] + x, here[1] + y), unit)
        if cut > 0:  # it fades into the ground, no hard edge; the lines under it stay clear
            edge = (here[0], here[1], here[2], here[1] + min(_VEIL, left))
            veil = _veil(edge[2] - edge[0], edge[3] - edge[1], round(8 * min(1.0, cut / _VEILED)))
            picture.paste(self._ground.crop(edge), edge[:2], veil)
        if self._logo is not None and frame >= self.frames - _HOLD:
            small, box = self._logo
            picture.paste(small, box[:2], small)
        if self.style.wordmark or self.part:
            foot, box = self._foot
            picture.paste(foot, box[:2], foot)
        return picture


def _wide(text: str, size: int, weight: int, family: str) -> float:
    return sum(font.getlength(piece) for piece, font in _runs(text, size, weight, family))


def _split(token: str, size: int, weight: int, family: str, width: int) -> list[str]:
    """A word wider than the card ("aaaaaaaa..." for a whole line) in pieces that fit."""
    if _wide(token, size, weight, family) <= width:
        return [token]
    pieces, piece = [], ""
    for ch in token:
        if piece and _wide(piece + ch, size, weight, family) > width:
            pieces.append(piece)
            piece = ""
        piece += ch
    return [*pieces, piece]


def _rows(pieces: list[tuple[str, str, int, int]], width: int, family: str,
          reserve: int = 0) -> list[tuple]:  # fmt: skip
    """Wrap (text, colour, size, weight) pieces into rows of (size, [(x, kind, what, colour,
    font, size)]). "\n" starts a new row of its size.
    `reserve`: room the first row leaves free on the right (a hero's picture)."""
    rows: list[tuple[int, list]] = []
    x = 0.0
    for text, colour, size, weight in pieces:
        if text == "\n" or not rows:
            rows.append((size, []))
            x = 0.0
            if text == "\n":
                continue
        for word in _tokens(text):
            emoji = _emoji_code(word)
            chip = word.strip() == GLYPH or emoji is not None
            room = width - (reserve if len(rows) == 1 else 0)
            parts = [word] if chip else _split(word, size, weight, family, room)
            for part in parts:
                runs = [] if chip else _runs(part, size, weight, family)
                wide = size * 2 + 10 if chip else sum(f.getlength(t) for t, f in runs)
                limit = width - (reserve if len(rows) == 1 else 0)
                if x and x + wide - (0 if chip else runs[-1][1].getlength(" ")) > limit:
                    rows.append((size, []))
                    x = 0.0
                if emoji:
                    rows[-1][1].append((x, "emoji", emoji, colour, None, size))
                elif chip:
                    rows[-1][1].append((x, "glyph", "", colour, None, size))
                step = x
                for piece, font in runs:
                    rows[-1][1].append((step, "text", piece, colour, font, size))
                    step += font.getlength(piece)
                x += wide
    return rows


def _next_card(number: int, style: Style) -> Image.Image:
    """What a part ends on: "PART 2" and an arrow, in the accent colour, as wide as a line may
    be and round like a bubble. It goes on."""
    said = f"PART {number}"
    font = _font("barlow-condensed-800-italic-latin.woff2", 40)
    wide, height, arrow = font.getlength(said), 150, 50
    radius = bubbles.RADIUS if style.rounded else 0
    picture = bubbles.shape((_UNIT_W, height), radius, style.accent, style.accent)
    draw = ImageDraw.Draw(picture)
    ink = _mix(style.background, style.accent, 0.1)
    x = (_UNIT_W - wide - 24 - arrow * 1.7) / 2
    draw.text((x, height / 2), said, fill=ink, font=font, anchor="lm")
    x, mid = x + wide + 24, height / 2
    for n in range(2):  # two chevrons: drawn, the font has no arrow
        left = x + n * arrow * 0.7
        draw.polygon([(left, mid - arrow / 2), (left + arrow * 0.5, mid), (left, mid + arrow / 2),
                      (left + arrow * 0.35, mid + arrow / 2), (left + arrow * 0.85, mid),
                      (left + arrow * 0.35, mid - arrow / 2)], fill=ink)  # fmt: skip
    return picture


def _card(line: SnapLine, style: Style, punchline: bool = False,
          art: Image.Image | None = None) -> Image.Image:  # fmt: skip
    """One line as a card, the look before the bubbles: the hook's redrawn lines still use it
    (`hook_lines`), until the hook gets its bubbles (#844). Who said it (in the channel's
    colour), the text, its translation.
    `art`: the hero's own picture (#833), top right on the first row, which leaves room for it."""
    badge = video_art.fitted(art.convert("RGBA"), _ART_HIGH, _ART_WIDE) if art is not None else None
    colour = getattr(style, line.channel) if line.channel in _CHANNELS else style.text
    soft, faint = _mix(style.text, style.card, 0.25), _mix(style.text, style.card, 0.5)
    inner = _CARD_W - 2 * _PAD
    pieces: list[tuple[str, str, int, int]] = []
    if line.who:
        pieces.append((line.who, colour, _NAME, 800))
        tag = line.channel.upper() if style.channel_labels and line.channel in _CHANNELS else ""
        when = line.time if style.timestamps else ""
        if tag or when:
            pieces.append(("  " + " ".join(t for t in (tag, when) if t), faint, _LABEL, 800))
        pieces.append(("\n", "", _TEXT, 0))
    pieces.append((line.text, colour if line.channel == "system" else style.text, _TEXT, 600))
    if style.translations and line.translation:
        pieces.append(("\n", "", _SMALL, 0))
        pieces.append((line.translation, soft, _SMALL, 400))
    rows = _rows(pieces, inner, style.font, badge.width + 12 if badge is not None else 0)
    height = 2 * _PAD + sum(_ROW.get(size, _ROW[_NAME]) for size, _ in rows) - 8
    picture = Image.new("RGBA", (_CARD_W, height), (0, 0, 0, 0))
    draw = ImageDraw.Draw(picture)
    edge = style.accent if punchline else _mix(style.card, style.text, 0.12)
    draw.rounded_rectangle((0, 0, _CARD_W - 1, height - 1), radius=30 if style.rounded else 0,
                           fill=style.card, outline=edge, width=4 if punchline else 2)  # fmt: skip
    y = _PAD - 6
    for size, items in rows:
        tall = _ROW.get(size, _ROW[_NAME])
        for x, kind, what, fill, font, own in items:
            if kind == "emoji":
                art = _emoji(what, own * 2)
                picture.paste(art, (_PAD + round(x), y + 8), art)
            elif kind == "glyph":  # an emoji or icon OCR couldn't spell: a drawn diamond
                cx, cy, r = _PAD + round(x) + own, y + tall // 2 + 2, own - 6
                draw.polygon([(cx, cy - r), (cx + r, cy), (cx, cy + r), (cx - r, cy)],
                             outline=fill, width=4)  # fmt: skip
            else:
                drop = 16 if own == _LABEL else 0  # the small channel label sits on the name's line
                draw.text((_PAD + x, y + drop), what, fill=fill, font=font)
        y += tall
    if badge is not None:
        top = _PAD - 6 + (_ROW[_NAME] - badge.height) // 2  # on the name's row
        picture.paste(badge, (_CARD_W - _PAD - badge.width, top), badge)
    return picture
