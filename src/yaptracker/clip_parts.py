"""Cut a long chat into clip parts without cutting a conversation (#807).

Pure: times in, ranges of line indexes out. A part is as long as a clip of that many lines
(`clip.plan`), and never has more lines than a clip shows."""

from __future__ import annotations

from collections.abc import Hashable, Sequence
from itertools import groupby

from yaptracker import clip
from yaptracker.snaps import MAX_LINES  # the most lines one clip shows (same name clip.py uses)

REPLY_S = 3.0  # a line this soon after the one before it is a reply: same block
TARGETS = (15, 30, 60)  # part lengths in seconds the user can pick
_SLACK = 1.25  # a part may run this much over the target
_TINY = 3  # a last part with fewer lines than this is merged into the one before


def _seconds(count: int, bpm: int) -> float:
    """How long a part of this many lines is, with the "Part 2" card it ends on (#811). At a
    pace one can read: a part never speeds up to fit more lines in, as a single clip does."""
    return clip.plan(count + 1, bpm, fast=False)[1] / clip.FPS


def _cut(times: Sequence[float], lo: int, hi: int, target: int, bpm: int,
         cards: int) -> list[range]:  # fmt: skip
    """One block [lo, hi) as pieces that each fit; whole if it does."""
    n = hi - lo
    secs = _seconds(n + cards, bpm)
    if n <= MAX_LINES and secs <= target:
        return [range(lo, hi)]
    gaps = [times[i] - times[i - 1] for i in range(lo + 1, hi)]
    even = n > 1 and max(gaps) == min(gaps)
    if n <= MAX_LINES and secs <= _SLACK * target and (even or n == 1):
        return [range(lo, hi)]  # over, but nothing sensible to cut at
    if n == 1:
        return [range(lo, hi)]
    best = max(gaps)
    mid = (lo + hi) / 2
    at = min((lo + 1 + i for i, g in enumerate(gaps) if g == best), key=lambda k: abs(k - mid))
    return _cut(times, lo, at, target, bpm, cards) + _cut(times, at, hi, target, bpm, cards)


def split(times: Sequence[float], target: int = 30, bpm: int = 120,
          cards: int = 0) -> list[range]:  # fmt: skip
    """Consecutive ranges of line indexes, each one part of a clip.

    `times` are the picked lines' timestamps in seconds, ascending. Replies (lines within
    REPLY_S of the line before) stay with it; a block that can't fit is cut at its biggest gap.
    `cards`: match cards in every part (#817); it is then a part for sure, never one video."""
    count = len(times)
    if count == 0:
        return []
    if not cards and count <= MAX_LINES and clip.plan(count, bpm)[1] / clip.FPS <= target:
        return [range(count)]  # one video, no "Part 2" card to make room for
    pieces: list[range] = []
    start = 0
    for i in range(1, count + 1):
        if i == count or times[i] - times[i - 1] > REPLY_S:
            pieces += _cut(times, start, i, target, bpm, cards)
            start = i
    parts: list[range] = []
    for piece in pieces:
        if parts:
            joined = len(parts[-1]) + len(piece)
            if joined <= MAX_LINES and _seconds(joined + cards, bpm) <= target:
                parts[-1] = range(parts[-1].start, piece.stop)
                continue
        parts.append(piece)
    if len(parts) > 1 and len(parts[-1]) < _TINY:
        joined = len(parts[-2]) + len(parts[-1])
        if joined <= MAX_LINES and _seconds(joined + cards, bpm) <= _SLACK * target:
            parts[-2:] = [range(parts[-2].start, parts[-1].stop)]
    return parts


def split_day(times: Sequence[float], matches: Sequence[Hashable], target: int = 30,
              bpm: int = 120) -> list[range]:  # fmt: skip
    """`split` for a day's matches (#817); `matches` says which match each line is from.

    Each match is cut on its own, so no part runs over into the next match by accident; then
    neighbours share a part while they fit one, with a match card for each match in it."""

    def seconds(part: range) -> float:
        return _seconds(len(part) + len({matches[i] for i in part}), bpm)

    pieces: list[range] = []
    for _, lines in groupby(range(len(times)), key=lambda i: matches[i]):
        own = list(lines)
        pieces += [range(own[0] + p.start, own[0] + p.stop)
                   for p in split([times[i] for i in own], target, bpm, cards=1)]  # fmt: skip
    parts: list[range] = []
    for piece in pieces:
        joined = range(parts[-1].start, piece.stop) if parts else piece
        if parts and len(joined) <= MAX_LINES and seconds(joined) <= target:
            parts[-1] = joined
        else:
            parts.append(piece)
    return parts
