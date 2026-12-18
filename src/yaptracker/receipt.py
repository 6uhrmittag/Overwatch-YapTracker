"""The Yap Receipt (#750): a day in Sessions as a shop receipt, a long thin PNG to share.

The evening is the day Sessions shows (#440, days.py): its matches and their lines, read only.
No name is ever printed and no row counts anything bad (no Nopes, no Report links, #753). Nothing
random and no "now" on it: the same evening always gives the same picture.

Drawn with the Yap snaps' fonts (snaps.py). There is no monospace font bundled, so every row
draws its parts on their own: the count right-aligned, the item and the total in columns.
"""

import time
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from yaptracker import days
from yaptracker.snaps import SCALE, _face, _mix
from yaptracker.yapped import _GG  # YAPPED's gg: gg, ggs, GGWP, ggez as a word

HELLO = ("Hello!", "Hallo!")  # the comms wheel's Hello!, as YAPPED counts it (yapped._hellos)

GROUND, PAPER, INK = "#0d1016", "#f4f0e6", "#1d2330"
WIDTH = 340  # the paper; the picture is SCALE times bigger
MARGIN, PAD = 28, 26
COUNT_W, INDENT = 36, 28  # the count's right edge from the paper's left text edge, an indent


@dataclass(frozen=True)
class Tally:
    """What the evening "bought"."""

    matches: int = 0
    victories: int = 0
    defeats: int = 0
    hellos: int = 0  # my comms wheel Hello!
    gg: int = 0  # my typed lines with a gg
    yaps: int = 0  # every typed line, anybody's
    mine: int = 0  # my typed lines


@dataclass(frozen=True)
class Row:
    """One printed row. kind: title, note, pair, rule, item, total, thanks.
    item: left is the count, right the thing; pair and total: left and right text."""

    kind: str
    left: str = ""
    right: str = ""
    indent: bool = False


def _typed(message) -> bool:
    return message.hero is None and message.channel != "system"


def _hello(message) -> bool:
    return (message.hero is not None and message.channel != "system" and message.role == "me"
            and message.text.startswith(HELLO))  # fmt: skip


def tally(matches: Sequence, messages: Sequence) -> Tally:
    """The evening's numbers from its matches and their lines. A match without a result (or a
    draw) is in the match count only."""
    typed = [m for m in messages if _typed(m)]
    mine = [m for m in typed if m.role == "me"]
    return Tally(
        matches=len(matches),
        victories=sum(1 for m in matches if m.outcome == "victory"),
        defeats=sum(1 for m in matches if m.outcome == "defeat"),
        hellos=sum(1 for m in messages if _hello(m)),
        gg=sum(1 for m in mine if _GG.search(m.text)),
        yaps=len(typed),
        mine=len(mine),
    )


def lines(store, matches: Sequence) -> list:
    """The lines of the evening's matches, as Sessions shows them."""
    return [line for match in matches for line in store.messages(match.id)]


def _clock(ts: float) -> str:
    return time.strftime("%H:%M", time.localtime(ts))


def rows(key: str, matches: Sequence, counted: Tally) -> list[Row]:
    """Everything printed, top to bottom. A row with a count of zero isn't printed."""
    day = days.Day(key, tuple(matches))
    items = (("match", counted.matches, False), ("VICTORY", counted.victories, True),
             ("DEFEAT", counted.defeats, True), ("Hello!", counted.hellos, False),
             ("gg", counted.gg, False))  # fmt: skip
    span = f"{_clock(day.started_at)}\u2013{_clock(day.ended_at)}"
    out = [
        Row("title", "YAPTRACKER"),
        Row("note", "open late, every late"),
        Row("pair", days.title(key, "%a %d %b"), span),
        Row("rule"),
    ]
    out += [Row("item", f"{n:,}", what, indent) for what, n, indent in items if n > 0]
    if counted.yaps or counted.mine:
        out.append(Row("rule"))
    if counted.yaps:
        word = "yap" if counted.yaps == 1 else "yaps"
        out.append(Row("total", "TOTAL", f"{counted.yaps:,} {word}"))
    if counted.mine:
        out.append(Row("pair", "of which yours", f"{counted.mine:,}"))
    out += [Row("rule"), Row("thanks", "THANK YOU FOR YAPPING"),
            Row("note", "no returns after hero select")]  # fmt: skip
    return out


def _fonts(kind: str) -> ImageFont.FreeTypeFont:
    if kind == "title":
        return _face("barlow", 34, 800)
    if kind in ("total", "thanks"):
        return _face("barlow", 22 if kind == "total" else 20, 800)
    if kind == "note":
        return _face("nunito", 14, 600)
    return _face("nunito", 16, 700)


_HEIGHTS = {"title": 46, "note": 22, "pair": 28, "rule": 20, "item": 28, "total": 36, "thanks": 32}


def render(printed: Sequence[Row]) -> Image.Image:
    """The receipt: dark ink on off-white paper, on the app's night ground."""
    s = SCALE
    height = sum(_HEIGHTS[row.kind] for row in printed)
    paper_h = (height + 2 * PAD) * s
    image = Image.new("RGB", ((WIDTH + 2 * MARGIN) * s, paper_h + 2 * MARGIN * s), GROUND)
    draw = ImageDraw.Draw(image)
    left, top = MARGIN * s, MARGIN * s
    draw.rectangle((left, top, left + WIDTH * s, top + paper_h), fill=PAPER)
    x0, x1 = left + PAD * s, left + (WIDTH - PAD) * s
    soft = _mix(INK, PAPER, 0.4)
    y = top + PAD * s
    for row in printed:
        font, h = _fonts(row.kind), _HEIGHTS[row.kind] * s
        if row.kind == "rule":  # a dashed line across
            for x in range(x0, x1, 9 * s):
                draw.line((x, y + h // 2, min(x + 5 * s, x1), y + h // 2), fill=soft, width=s)
        elif row.kind in ("title", "note", "thanks"):
            width = font.getlength(row.left)
            draw.text(((x0 + x1 - width) / 2, y), row.left, font=font,
                      fill=soft if row.kind == "note" else INK)  # fmt: skip
        elif row.kind == "item":
            edge = x0 + (COUNT_W + (INDENT if row.indent else 0)) * s
            draw.text((edge - font.getlength(row.left), y), row.left, font=font, fill=INK)
            draw.text((edge + 8 * s, y), "x", font=font, fill=soft)
            draw.text((edge + 24 * s, y), row.right, font=font, fill=INK)
        else:  # pair, total: one part left, one right
            draw.text((x0, y), row.left, font=font, fill=INK)
            draw.text((x1 - font.getlength(row.right), y), row.right, font=font, fill=INK)
        y += h
    return image


def save(image: Image.Image, folder: Path, key: str) -> Path:
    """Next to the Yap snaps; one file per evening, saving again replaces it."""
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"yap-receipt-{key}.png"
    image.save(path, optimize=True)
    return path
