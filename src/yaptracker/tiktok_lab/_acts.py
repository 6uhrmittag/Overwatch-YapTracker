"""Which of the slug's clips (`_clips.py`, #1116) plays in a video, and when. No AI and no
chance: a clip is picked by the words of her own sentences, so the same page always gives the
same clips.

The strongest moment of a clip lands just as its sentence ends, and the next sentence waits
until the clip is over. A clip is never cut: what doesn't fit into the video's time plays a bit
faster, and if that isn't enough it is left out.
"""

import math
import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING

from yaptracker.tiktok_lab._clips import Clip, still
from yaptracker.tiktok_lab._draw import FPS

if TYPE_CHECKING:
    from yaptracker.tiktok_lab.slug import _Row

MOST = 3  # clips in one video
SPEEDS = (1.0, 1.15, 1.3)
FADE = 3  # frames of blend between the drawn stage and the clip, in and out
TOP, ROW = 477, 93  # the stage's paper: where its first row starts, and how far they are apart
_LANDS, _NEXT, _CALM, _AFTER = 0.15, 0.1, 0.2, 0.6


@dataclass(frozen=True)
class Act:
    """A clip in the video: which frames of the video it has, and which of its own it shows."""

    row: int  # the sentence it belongs to
    clip: Clip
    first: int  # the video's frame it starts at
    frames: int  # of the video
    start: int  # its own frames that play: from here
    stop: int  # to the one before this
    settled: tuple[int, int]  # she stands still up to the first one, and from the second on
    speed: float

    def shows(self, frame: int) -> bool:
        return self.first <= frame < self.first + self.frames

    def source(self, frame: int) -> int:
        n = frame - self.first
        at = self.start + round(n / FPS * self.speed * self.clip.fps)
        if n < FADE:  # while it fades she stands still: two poses at once look like a ghost
            at = min(at, self.settled[0])
        if n >= self.frames - FADE:
            at = max(at, self.settled[1])
        return min(self.stop - 1, at)

    def strength(self, frame: int) -> float:
        """0..1: how much of the clip is in the picture; below 1 only while it comes or goes."""
        n = frame - self.first
        return min(1.0, (n + 1) / (FADE + 1), (self.frames - n) / (FADE + 1))


def _fits(clip: Clip, sheet: "Sequence[_Row]") -> bool:
    """Nothing in the clip hides or crosses the words. Things that fly over the paper are fine
    over one or two rows."""
    bottom = max(row.top + row.high for row in sheet)
    return bottom <= (TOP + 2 * ROW if clip.over_paper else clip.top)


def _own(rows: "Sequence[_Row]", n: int) -> bool:
    """Her own sentence: not a line she quotes, and not the "a loud one typed:" before it,
    which is about somebody."""
    quoting = n + 1 < len(rows) and rows[n + 1].part.who and rows[n].part.text.endswith(":")
    return not rows[n].part.who and not quoting


def acts(rows: "Sequence[_Row]", clips: Sequence[Clip],
         good: Callable[[Clip], bool] = lambda clip: True) -> list[tuple[int, Clip]]:  # fmt: skip
    """(row, its clip) by words. On a sheet of paper the most matching words win, then the
    more special clip, the one with fewer words of its own (salt before cake, which fits
    whenever she ate something), then the earlier sentence, then the order of clips.json. At
    most one on a sheet, MOST in a video, none twice. `good` is asked last, and only for a clip
    that would play: it reads the whole file."""
    said = {n: set(re.findall(r"\w+", row.part.text.casefold()))
            for n, row in enumerate(rows) if _own(rows, n)}  # fmt: skip
    out: list[tuple[int, Clip]] = []
    for number in dict.fromkeys(row.sheet for row in rows):
        if len(out) == MOST:
            break
        sheet = [row for row in rows if row.sheet == number]
        used = {clip.path for _, clip in out}
        able = [
            (n, clip)
            for n in said
            if rows[n].sheet == number
            for clip in clips
            if said[n] & clip.words and clip.path not in used and _fits(clip, sheet)
        ]
        able.sort(
            key=lambda one: (
                -len(said[one[0]] & one[1].words),
                len(one[1].words),
                one[0],
            )
        )
        best = next((one for one in able if good(one[1])), None)
        if best is not None:
            out.append(best)
    return out


def _calm(rows: "Sequence[_Row]", clips: Sequence[Clip], good: Callable[[Clip], bool]
          ) -> list[tuple[int, Clip]]:  # fmt: skip
    """For a video no clip fits by its words: a calm one after the last sentence, when that
    is her own (never after a line she quotes: it would look like her answer to somebody)."""
    if not _own(rows, len(rows) - 1):
        return []
    clip = next((clip for clip in clips if clip.mood == "calm"), None)
    sheet = [row for row in rows if row.sheet == rows[-1].sheet]
    return [(len(rows) - 1, clip)] if clip and _fits(clip, sheet) and good(clip) else []


def _timed(rows: "Sequence[_Row]", seconds: float, picked: Sequence[tuple[int, Clip]],
           stands: dict[Clip, tuple[int, int] | None], speed: float, calm: bool
           ) -> "tuple[list[_Row], float, list[Act]]":  # fmt: skip
    """The rows moved so that every clip has its time, the new length, and the clips' frames."""
    wanted, moved, made, shift = dict(picked), [], [], 0.0
    for n, row in enumerate(rows):
        row = replace(row, start=row.start + shift, end=row.end + shift)
        moved.append(row)
        clip = wanted.get(n)
        if clip is None:
            continue
        lead, tail = stands[clip] or (0, 0)
        start, stop = max(0, lead - 2), clip.frames - max(0, tail - 2)
        lasts = (stop - start) / clip.fps / speed
        strongest = min(lasts, max(0.0, clip.at - start / clip.fps) / speed)
        begins = row.end + _CALM if calm else max(row.start, row.end + _LANDS - strongest)
        first, frames = math.ceil(begins * FPS - 1e-6), max(1, round(lasts * FPS))
        settled = max(start, lead - 1), clip.frames - max(1, tail)
        made.append(Act(n, clip, first, frames, start, stop, settled, speed))
        over = (first + frames) / FPS
        if n + 1 < len(rows):
            shift = max(shift, over + _NEXT - rows[n + 1].start)
        else:
            shift = max(shift, over + _AFTER - seconds)
    return moved, seconds + shift, made


def act(rows: "Sequence[_Row]", seconds: float, clips: Sequence[Clip], longest: float
        ) -> "tuple[list[_Row], float, list[Act]] | None":  # fmt: skip
    """The video with its clips in it, at most `longest` seconds; None: no clip plays."""
    if not rows or seconds > longest:
        return None
    stands: dict[Clip, tuple[int, int] | None] = {}

    def good(clip: Clip) -> bool:
        if clip not in stands:  # about a second for a whole clip: once for a video
            stands[clip] = still(clip)
        return stands[clip] is not None

    picked = acts(rows, clips, good)
    calm = not picked
    picked = picked or _calm(rows, clips, good)
    while picked:
        for speed in SPEEDS:
            made = _timed(rows, seconds, picked, stands, speed, calm)
            if round(made[1] * FPS) / FPS <= longest:
                return made
        # too long even faster: the least special clip goes, of two alike the later one
        goes = max(range(len(picked)), key=lambda n: (len(picked[n][1].words), n))
        picked = [*picked[:goes], *picked[goes + 1 :]]
    return None
