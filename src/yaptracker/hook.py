"""The hook at the start of a video (#826, frames #828): 2.5 seconds that say what this is.

Marv, 2026-12-21, after trying a video in TikTok Studio: without context nobody gets what
"you yapped" means, and TikTok decides in the first one or two seconds. So every video
starts with one plain text on top ("this happened in an Overwatch lobby", from
`data/tiktok.json`) and one to three chat lines under it, popping in on the beat. The lines
are big bubbles like a clip's (#844), on the same ground: redrawn text, never the raw line
pictures, which looked like a collage next to our own lettering. The text stands from the
first frame on: that frame is what a feed shows first.

YAPPED's hook is another one (#876): under the text the year's number of chat lines logged,
counting up, and with a kept encore one big bubble, its play of the year (#884).

`Hooked` puts those frames in front of any video and changes nothing else about it: the
video's own frames follow as they are, and its cover stays its last frame.
"""

import math
from collections.abc import Sequence
from dataclasses import dataclass
from functools import cached_property

from PIL import Image, ImageDraw

from yaptracker import bubbles
from yaptracker.clip import (
    FPS,
    SAFE,
    WIDTH,
    ZONE,
    Frames,
    _blobs,
    below_logo,
    bubbled,
    picked_logo,
    popped,
)
from yaptracker.snaps import SnapLine, Style
from yaptracker.yapped_clip import _PICTURES
from yaptracker.yapped_share import ACCENT, NIGHT, TEXT, _rgba, _runs, _width, _wrap

SECONDS = 2.5
FRAMES = round(SECONDS * FPS)
MOST = 3  # chat lines in a hook
YAPPED_NIGHT = Style(background=NIGHT, text=TEXT, accent=ACCENT)  # YAPPED's hook: its colours
_SIZE = 92  # the text, Barlow Condensed
_INNER = (ZONE[0] + 30, ZONE[2] - 30)  # left and right edge of the text
_TOP = SAFE[1] + 70
_GAP = 24  # between two lines, as in a clip
_MARGIN = 32  # the least room over and under the lines: a pop's peak fits in it, a punch's too
# a line cut short keeps two rows of text (its bubble is this high); else: one line fewer
_TWO_ROWS = 2 * bubbles.PAD_Y + 2 * bubbles._PITCH[bubbles.TEXT]
_FIRST = 10  # the first line's frame: a third of a second after the text
_COUNT = 24  # frames the number counts up: the first one already shows a good part of it
# the number and the words under it ("CHAT LINES"), Barlow Condensed; the second pair: when
# the line under them would else lose its end
_NUMBERS = ((190, 60), (130, 46))


@dataclass(frozen=True)
class HookLine:
    """A chat line of a hook. `avatar`: the user's own hero picture, when the line's hero is
    known and they have one. `badge`: what stands in the avatar without a picture, when that
    isn't what the name gives ("2" for the player shown as "Mercy"); None: `clip._badge`.
    `colour`: for a bubble that is nobody's chat line, instead of its channel's."""

    line: SnapLine
    avatar: Image.Image | None = None
    badge: str | None = None
    colour: str | None = None


class Hooked(Frames):
    """`video` with the hook in front. `lines`: up to three chat lines, top to bottom (more
    than the room holds: the last ones are left out). `style`: the video's look; its ground
    is the clip's own (`clip._blobs`), so hook and clip are one picture. Without one:
    YAPPED's night. `logo`, `logo_dark`: the user's own logo (#833), at the top of the safe
    zone on every hook frame; `clip.picked_logo` says which of the two this ground gets.
    `number`: (9731, "chat lines logged in 2026"), counting up under the text, and the lines
    under it (#876).
    `big`: the lines are punchlines, bigger and landing harder; meant for a single one."""

    def __init__(
        self,
        video: Frames,
        text: str,
        lines: Sequence[HookLine] = (),
        style: Style | None = None,
        bpm: int = 120,
        logo: Image.Image | None = None,
        logo_dark: Image.Image | None = None,
        number: tuple[int, str] | None = None,
        big: bool = False,
    ) -> None:
        # no bundled font has emoji: they are left out, never drawn as boxes
        self.video, self.text = video, " ".join(_PICTURES.sub(" ", text).split())
        self.style = style or YAPPED_NIGHT
        self.frames = FRAMES + video.frames
        self._ground = _blobs(self.style)  # shared: never drawn on
        self._logo = picked_logo(logo, logo_dark, self._ground)  # the user's own (#833)
        # the text moves down under a logo
        self._top = _TOP if self._logo is None else max(_TOP, below_logo(self._logo[1]))
        self.number, self._big = number, big
        self._title, bottom = self._headline()
        self._pop, self._grown = (
            (bubbles.PUNCH, bubbles.punch) if big else (bubbles.POP, bubbles.pop)
        )
        self._counted: tuple[int, int, int, int] | None = None  # the number's box
        wanted, under = list(lines[:MOST]), bottom
        # Big beats a big number, whole beats big: punchline size under the big number, under
        # the smaller one, then the usual size under each; only then a line loses its end.
        sizes = _NUMBERS if number is not None else _NUMBERS[:1]
        tries = [(px, large) for large in ((True, False) if big else (False,)) for px in sizes]
        for self._sizes, self._large in tries:
            self._tight = False
            if number is not None:
                wide = max(self._numbered(frame).width for frame in range(_COUNT))
                left, high = (ZONE[0] + ZONE[2] - wide) // 2, self._numbered(_COUNT).height
                self._counted = (left, bottom + 8, left + wide, bottom + 8 + high)
                under = self._counted[3]
            self.lines, self._units = self._stacked(wanted, under)
            if not self._tight:
                break  # every line whole, at the size tried
        beat = round(FPS * 60 / bpm)
        first = _FIRST if number is None else _COUNT + 4  # the number first, then the line
        step = min(beat, (FRAMES - FPS - first) // max(1, len(self._units)))  # all in, then 1 s
        self._pops = [first + index * step for index in range(len(self._units))]

    def _headline(self) -> tuple[Image.Image, int]:
        """The text in capitals, centred, with a short bar under it; and where it ends."""
        wide = _INNER[1] - _INNER[0]
        size = _SIZE
        rows = _wrap(self.text.upper(), "display", size, wide)
        most = 3 if self.number is None else 2  # the number needs a row's room
        while size > 48 and (
            len(rows) > most or any(_width(r, "display", size) > wide for r in rows)
        ):
            size -= 4
            rows = _wrap(self.text.upper(), "display", size, wide)
        high = round(size * 1.08)
        picture = Image.new("RGBA", (wide, high * len(rows) + 34), (0, 0, 0, 0))
        draw = ImageDraw.Draw(picture)
        for number, row in enumerate(rows):
            x = (wide - _width(row, "display", size)) / 2
            for part, font in _runs(row, "display", size):
                draw.text((x, number * high), part, font=font, fill=_rgba(self.style.text))
                x += font.getlength(part)
        draw.rounded_rectangle((wide // 2 - 70, picture.height - 12, wide // 2 + 70,
                                picture.height - 2), 5, _rgba(self.style.accent))  # fmt: skip
        return picture, self._top + picture.height

    def _now(self, frame: int) -> int:
        """The number in this frame: fast at first, and all of it after `_COUNT` frames."""
        assert self.number is not None
        up = min(1.0, (frame + 1) / _COUNT)
        return round(self.number[0] * (1 - (1 - up) ** 3))

    def _numbered(self, frame: int) -> Image.Image:
        """The number as it stands in this frame, in the accent colour, and its words under
        it. As wide as what is written: the caller centres it."""
        assert self.number is not None
        said, words = f"{self._now(frame):,}", self.number[1].upper()
        px, small = self._sizes
        wide = math.ceil(max(_width(said, "display", px), _width(words, "display", small)))
        down = round(px * 1.1)  # below the comma of "9,732": it touched the words (#884)
        picture = Image.new("RGBA", (wide + 24, down + round(small * 1.3)), (0, 0, 0, 0))
        draw = ImageDraw.Draw(picture)
        for text, size, top, fill in ((said, px, 0, self.style.accent),
                                      (words, small, down, self.style.text)):  # fmt: skip
            x = (picture.width - _width(text, "display", size)) / 2
            for part, font in _runs(text, "display", size):
                draw.text((x, top), part, font=font, fill=_rgba(fill))
                x += font.getlength(part)
        return picture

    def _fitted(self, lines: list[HookLine], room: int) -> list[bubbles.Bubble] | None:
        """The lines as bubbles that are together no taller than `room`. Too tall: the long
        ones are cut short (they end in "…") and share what the short ones leave. None: not
        even so, without cutting one down to a single row."""
        style = self.style
        free = room - _GAP * (len(lines) - 1)
        made = [bubbled(line.line, style, line.avatar, line.badge, self._large,
                        colour=line.colour) for line in lines]  # fmt: skip
        highs = [unit.picture.height for unit in made]
        if sum(highs) <= free:
            return made
        self._tight = True  # not as asked for: smaller text, a cut or a line fewer
        most = free // len(lines)
        for _ in lines:  # a line under its share leaves the rest to the others
            short = [high for high in highs if high <= most]
            most = (free - sum(short)) // (len(highs) - len(short))
        fitted = []
        for line, unit in zip(lines, made, strict=True):
            if unit.picture.height > most:
                try:
                    unit = bubbled(line.line, style, line.avatar, line.badge, False, most,
                                   line.colour)  # fmt: skip
                except ValueError:  # no room for even one row
                    return None
                # measured on the bubble itself: a label with an accent ("LÚCIO") is higher
                if unit.bubble[3] - unit.bubble[1] < _TWO_ROWS and len(lines) > 1:
                    return None
            fitted.append(unit)
        return fitted

    def _stacked(
        self, lines: list[HookLine], top: int
    ) -> tuple[list[HookLine], list[tuple[bubbles.Bubble, int, int]]]:
        """The lines that are shown, and each one's bubble with where it stands: one under the
        other from one left edge, together around the picture's middle (Marv, 2026-12-30) and
        in the middle of the room between the text and the safe zone's bottom. Fewer lines,
        never smaller text."""
        room = SAFE[3] - top
        made = None
        while lines and (made := self._fitted(lines, room - 2 * _MARGIN)) is None:
            lines = lines[:-1]
        if not lines or made is None:
            return [], []
        tall = sum(unit.picture.height for unit in made) + _GAP * (len(made) - 1)
        # Together around the picture's middle, like the text above them; a wide one as far
        # right as its pop (it grows around its own middle) leaves it inside the safe zone.
        wide = max(unit.picture.width for unit in made)
        grown = math.ceil(wide * (bubbles.PEAK - 1) / 2) + 1
        left = max(SAFE[0] + grown, min((WIDTH - wide) // 2, SAFE[2] - wide - grown))
        y = top + (room - tall) // 2
        placed = []
        for unit in made:
            placed.append((unit, left, y))
            y += unit.picture.height + _GAP
        return lines, placed

    def _steps(self, frame: int) -> tuple[int, ...]:
        """How far each line's pop is: -1 not there yet, 0 the frame it appears in, up to
        `bubbles.POP` (a big one: `PUNCH`), where it stands."""
        return tuple(max(-1, min(self._pop, frame - pop)) for pop in self._pops)

    def _state(self, frame: int) -> tuple:
        if frame >= FRAMES:
            return ("video", self.video._state(frame - FRAMES))
        return ("hook", self._steps(frame), self._now(frame) if self.number else 0)

    @cached_property
    def _base(self) -> Image.Image:
        picture = self._ground.copy()
        picture.paste(self._title, (_INNER[0], self._top), self._title)
        if self._logo is not None:
            small, box = self._logo
            picture.paste(small, box[:2], small)
        return picture

    def _placed(self, frame: int) -> list[tuple[Image.Image, int, int]]:
        """The lines in this frame, as big as they are right now: (picture, x, y)."""
        placed = []
        for (unit, x, y), step in zip(self._units, self._steps(frame), strict=True):
            if step < 0:
                continue
            picture, dx, dy = popped(unit.picture, self._grown(step), step)
            placed.append((picture, x + dx, y + dy))
        return placed

    def image(self, frame: int) -> Image.Image:
        if frame >= FRAMES:
            return self.video.image(frame - FRAMES)
        picture = self._base.copy()
        if self._counted is not None:
            count = self._numbered(frame)
            left = (self._counted[0] + self._counted[2] - count.width) // 2
            picture.paste(count, (left, self._counted[1]), count)
        for line, x, y in self._placed(frame):
            picture.paste(line, (x, y), line)
        return picture

    def cover(self) -> Image.Image:
        return self.video.cover()

    def boxes(self, frame: int) -> list[tuple[int, int, int, int]]:
        """Every box drawn in this frame (for the safe-zone test)."""
        if frame >= FRAMES:
            return self.video.boxes(frame - FRAMES)  # type: ignore[attr-defined, no-any-return]
        left, top = _INNER[0], self._top
        title = (left, top, left + self._title.width, top + self._title.height)
        logo = [self._logo[1]] if self._logo is not None else []
        logo += [self._counted] if self._counted is not None else []
        return [title, *logo] + [
            (x, y, x + line.width, y + line.height) for line, x, y in self._placed(frame)
        ]
