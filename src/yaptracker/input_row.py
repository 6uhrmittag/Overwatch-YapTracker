"""The chat's input line (#254): while the chat box is open, what you type sits under the chat in
a light rectangular frame. It's found by that frame, not by OCR'd text, and never stored: a
half-typed, unsent line ("[Mateh] hi: there") must not become a message or a player.

Every size is a share of the frame's own width (#759): how high the frame sits in the chat box,
and how much of the box it takes, depends on how the user calibrated it.
"""

import statistics
from collections.abc import Callable

import numpy as np

from yaptracker.capture.source import Region
from yaptracker.ocr.engine import OcrLine

EDGE_RUN = 0.35  # a frame edge is a light run this share of the box wide; text never is
EDGE_ROWS = 0.012  # an edge is a few rows thin (a bright wall behind the chat is a block)
# The frame's height as a share of its width: 0.104-0.107 beside a prompt, 0.087 without one.
HEIGHT = (0.08, 0.125)
# ...and in chat rows: 1.51-1.87. With the mouse over a chat line the game draws a light frame
# around that line too, but a tight one: at most 1.38 rows (a wrapped line's is over HEIGHT).
ROWS = 1.45
SAME_X = 0.02  # both edges start and end at the same x, but for the round corners
SIDE = 0.8  # share of the rows between the edges with a light left and right side
DARK = 90  # the field is dark inside; two edges of a white floor behind closed chat aren't


def _light(image: np.ndarray) -> np.ndarray:
    """Light grey to white, like the frame: bright in every channel, hardly coloured."""
    pixels = image.astype(np.int16)
    low, high = pixels.min(axis=2), pixels.max(axis=2)
    return (low >= 150) & (high - low <= 40)


def _edges(light: np.ndarray, least: float) -> list[tuple[int, int, int, int]]:
    """Thin light lines at least that long: (first row, last row, left, right)."""
    open_, done = [], []  # an edge grows while the next row has a run over the same columns
    for y in np.flatnonzero(light.sum(axis=1) >= least):
        steps = np.diff(np.pad(light[y].astype(np.int8), 1))
        starts, ends = np.flatnonzero(steps == 1), np.flatnonzero(steps == -1) - 1
        grown = []
        for x0, x1 in zip(starts, ends, strict=True):
            if x1 - x0 + 1 < least:
                continue
            above = [e for e in open_ if e[1] == y - 1 and e[2] <= x1 and x0 <= e[3]]
            first = min([y, *(e[0] for e in above)])
            left = min([x0, *(e[2] for e in above)])
            right = max([x1, *(e[3] for e in above)])
            grown.append((first, y, left, right))
            open_ = [e for e in open_ if e not in above]
        done += open_
        open_ = grown
    return [e for e in done + open_ if e[1] - e[0] + 1 <= max(3, EDGE_ROWS * (e[3] - e[2]))]


def _is_field(image: np.ndarray, light: np.ndarray, upper: tuple, lower: tuple) -> bool:
    """The two edges are one frame: as long as each other, joined by its sides, dark inside."""
    top, bottom, left, right = upper[0], lower[1], upper[2], upper[3]
    wide = right - left + 1
    same = max(3, SAME_X * wide)
    if not HEIGHT[0] * wide <= bottom - top <= HEIGHT[1] * wide:
        return False
    if abs(lower[2] - left) > same or abs(lower[3] - right) > same:
        return False
    between = light[upper[1] + 1 : lower[0]]
    reach = int(same) + 1
    sides = (between[:, max(0, left - reach) : left + reach],
             between[:, right - reach + 1 : right + reach + 1])  # fmt: skip
    if any(side.any(axis=1).mean() < SIDE for side in sides):
        return False
    quarter = (bottom - top) // 4
    inside = image[top + quarter : bottom - quarter, left + reach : right - reach]
    return bool(np.median(inside.min(axis=2)) < DARK)  # typed letters are few: it's the ground


def input_band(image: np.ndarray, row_height: float = 0) -> tuple[int, int] | None:
    """(top, bottom) rows of the open chat's input field in a chat-box image, or None.
    row_height: the chat rows' own, to tell the field from the frame around a hovered line."""
    light = _light(image)
    edges = sorted(_edges(light, EDGE_RUN * image.shape[1]))
    for n, upper in enumerate(edges):
        for lower in edges[n + 1 :]:
            tall = lower[1] - upper[0] >= ROWS * row_height
            if tall and _is_field(image, light, upper, lower):
                return int(upper[0]), int(lower[1])
    return None


def in_field(image: np.ndarray, lines: list[OcrLine]) -> Callable[[Region], bool]:
    """Whether an OCR row is the input row: the field and the [Match] prompt beside it."""
    if not lines:
        return lambda box: False
    band = input_band(image, statistics.median(line.box.height for line in lines))
    if band is None:
        return lambda box: False
    top, bottom = band
    return lambda box: top <= box.y + box.height / 2 <= bottom
