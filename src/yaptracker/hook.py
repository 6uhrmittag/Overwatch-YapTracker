"""The hook at the start of a video (#826, frames #828): 2.5 seconds that say what this is.

Marv, 2026-12-21, after trying a video in TikTok Studio: without context nobody gets what
"you yapped" means, and TikTok decides in the first one or two seconds. So every video
starts with one plain text on top ("this happened in an Overwatch lobby", from
`data/tiktok.json`) and one to three chat lines under it, popping in on the beat: real line
pictures with the names covered (`line_cover.py`) or the redrawn lines. The text stands from
the first frame on: that frame is what a feed shows first.

`Hooked` puts those frames in front of any video and changes nothing else about it: the
video's own frames follow as they are, and its cover stays its last frame.
"""

from collections.abc import Sequence
from functools import cached_property

from PIL import Image, ImageDraw

from yaptracker.clip import FPS, HEIGHT, SAFE, WIDTH, Frames, below_logo, picked_logo
from yaptracker.yapped_clip import _PICTURES
from yaptracker.yapped_share import ACCENT, NIGHT, TEXT, _rgba, _runs, _width, _wrap

SECONDS = 2.5
FRAMES = round(SECONDS * FPS)
MOST = 3  # chat lines in a hook
CHIP = (20, 23, 31)  # the ground a line picture stands on (line_cover's, so its label blends)
_SIZE = 92  # the text, Barlow Condensed
_INNER = (SAFE[0] + 30, SAFE[2] - 30)  # left and right edge of everything drawn
_TOP = SAFE[1] + 70
_GAP, _PAD, _POP = 26, 22, 6  # between lines; around a line picture; frames a pop takes
_FIRST = 10  # the first line's frame: a third of a second after the text
_GROW = 3.0  # a line picture is enlarged at most this much: beyond it the letters go soft
_HIGH = 240  # and no line stands taller than this


def cards(pictures: Sequence[Image.Image]) -> list[Image.Image]:
    """Line pictures as a piece of chat: each on a dark card, all enlarged by the same
    amount (the letters of a 1440p chat are 30 px high, a phone wants about twice that) and
    all as wide as the widest, the lines starting at the left as they do in the game."""
    if not pictures:
        return []
    room = _INNER[1] - _INNER[0] - 2 * _PAD
    grow = min([_GROW, *(room / p.width for p in pictures), *(_HIGH / p.height for p in pictures)])
    sized = [
        p.convert("RGB").resize(
            (max(1, round(p.width * grow)), max(1, round(p.height * grow))),
            Image.Resampling.LANCZOS,
        )
        for p in pictures
    ]
    wide = max(p.width for p in sized) + 2 * _PAD
    made = []
    for picture in sized:
        card = Image.new("RGBA", (wide, picture.height + 2 * _PAD), (0, 0, 0, 0))
        ImageDraw.Draw(card).rounded_rectangle((0, 0, wide - 1, card.height - 1), 20, CHIP)
        card.paste(picture, (_PAD, _PAD))
        made.append(card)
    return made


def framed(picture: Image.Image) -> Image.Image:
    """One line picture on its card."""
    return cards([picture])[0]


class Hooked(Frames):
    """`video` with the hook in front. `lines`: up to three pictures (RGBA), top to bottom:
    `cards()` of line pictures or a clip's own cards. `ground`, `ink`, `accent`: the video's
    colours. `logo`, `logo_dark`: the user's own logo (#833), at the top of the safe zone on every
    hook frame; `clip.picked_logo` says which of the two this ground gets."""

    def __init__(
        self,
        video: Frames,
        text: str,
        lines: Sequence[Image.Image] = (),
        ground: str = NIGHT,
        ink: str = TEXT,
        accent: str = ACCENT,
        bpm: int = 120,
        logo: Image.Image | None = None,
        logo_dark: Image.Image | None = None,
    ) -> None:
        # no bundled font has emoji: they are left out, never drawn as boxes
        self.video, self.text = video, " ".join(_PICTURES.sub(" ", text).split())
        self.ground, self.ink, self.accent = ground, ink, accent
        self.frames = FRAMES + video.frames
        behind = Image.new("RGB", (WIDTH, HEIGHT), ground)
        self._logo = picked_logo(logo, logo_dark, behind)  # the user's own (#833)
        # the text moves down under a logo
        self._top = _TOP if self._logo is None else max(_TOP, below_logo(self._logo[1]))
        self._title, bottom = self._headline()
        self._lines = self._fitted([line.convert("RGBA") for line in lines[:MOST]], bottom)
        beat = round(FPS * 60 / bpm)
        step = min(beat, (FRAMES - FPS - _FIRST) // max(1, len(self._lines)))  # all in, then 1 s
        self._pops = [_FIRST + index * step for index in range(len(self._lines))]

    def _headline(self) -> tuple[Image.Image, int]:
        """The text in capitals, centred, with a short bar under it; and where it ends."""
        wide = _INNER[1] - _INNER[0]
        size = _SIZE
        rows = _wrap(self.text.upper(), "display", size, wide)
        while size > 48 and (len(rows) > 3 or any(_width(r, "display", size) > wide for r in rows)):
            size -= 4
            rows = _wrap(self.text.upper(), "display", size, wide)
        high = round(size * 1.08)
        picture = Image.new("RGBA", (wide, high * len(rows) + 34), (0, 0, 0, 0))
        draw = ImageDraw.Draw(picture)
        for number, row in enumerate(rows):
            x = (wide - _width(row, "display", size)) / 2
            for part, font in _runs(row, "display", size):
                draw.text((x, number * high), part, font=font, fill=_rgba(self.ink))
                x += font.getlength(part)
        draw.rounded_rectangle((wide // 2 - 70, picture.height - 12, wide // 2 + 70,
                                picture.height - 2), 5, _rgba(self.accent))  # fmt: skip
        return picture, self._top + picture.height

    def _fitted(self, lines: list[Image.Image], top: int) -> list[tuple[Image.Image, int, int]]:
        """Each line with where it stands: centred, stacked under the text, inside the zone."""
        wide, room = _INNER[1] - _INNER[0], SAFE[3] - 60 - (top + 60)
        lines = [
            line if line.width <= wide
            else line.resize((wide, max(1, round(line.height * wide / line.width))),
                             Image.Resampling.LANCZOS)
            for line in lines
        ]  # fmt: skip
        while lines and sum(line.height for line in lines) + _GAP * (len(lines) - 1) > room:
            lines.pop()  # too tall together: fewer lines, never smaller ones
        tall = sum(line.height for line in lines) + _GAP * (len(lines) - 1)
        placed, y = [], top + 60 + (room - tall) // 3  # a little above the middle of the room
        for line in lines:
            placed.append((line, _INNER[0] + (wide - line.width) // 2, y))
            y += line.height + _GAP
        return placed

    def _phases(self, frame: int) -> tuple[int, ...]:
        """How far each line's pop is: 0 not there, _POP all in."""
        return tuple(max(0, min(_POP, frame - pop + 1)) for pop in self._pops)

    def _state(self, frame: int) -> tuple:
        if frame >= FRAMES:
            return ("video", self.video._state(frame - FRAMES))
        return ("hook", self._phases(frame))

    @cached_property
    def _base(self) -> Image.Image:
        picture = Image.new("RGB", (WIDTH, HEIGHT), self.ground)
        picture.paste(self._title, (_INNER[0], self._top), self._title)
        if self._logo is not None:
            small, box = self._logo
            picture.paste(small, box[:2], small)
        return picture

    def image(self, frame: int) -> Image.Image:
        if frame >= FRAMES:
            return self.video.image(frame - FRAMES)
        picture = self._base.copy()
        for (line, x, y), phase in zip(self._lines, self._phases(frame), strict=True):
            if not phase:
                continue
            if phase < _POP:  # grows from 88 % and fades in; never bigger than it ends up
                grow = 0.88 + 0.12 * phase / _POP
                small = line.resize((max(1, round(line.width * grow)),
                                     max(1, round(line.height * grow))))  # fmt: skip
                small.putalpha(small.getchannel("A").point(lambda a, p=phase: a * p // _POP))
                picture.paste(small, (x + (line.width - small.width) // 2,
                                      y + (line.height - small.height) // 2), small)  # fmt: skip
            else:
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
        return [title, *logo] + [
            (x, y, x + line.width, y + line.height)
            for (line, x, y), phase in zip(self._lines, self._phases(frame), strict=True)
            if phase
        ]
