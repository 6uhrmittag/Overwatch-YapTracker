"""Names covered in a line picture (#827), for the hook at the start of a video (#826).

A line picture (#120) shows a chat line as it stood on the screen, with the speaker's name
and maybe more names in its text. A video is public: of the picture only the line itself is
shown, the speaker's name is cut out and a label in our own font stands in its place
("Player 1", or the hero when that is known), and a known name inside the text gets an
opaque box. No blur: a blurred short name can still be read.

Sure or not at all. The picture is read again with a box for every character; that reading
must be the stored line, letter for letter, or the picture isn't used (a hand-edited line, a
wrapped row that wasn't found, an icon read as a letter: all out). The covered picture is
then read once more, and no hidden name may still stand in it. Only typed lines
("[Name]: text"); the redrawn line stands in for everything else.

The boxes say roughly where a letter is, no more (#845). So where the text starts after the
speaker's colon is found in the pixels, and a later "row" that doesn't look like a wrapped
one (a game tile under the chat, read as a digit) means no picture.

What it can't know: a nickname in the text that nobody ever had as a name.
"""

import re
from collections.abc import Callable, Collection

import numpy as np
from PIL import Image, ImageDraw
from rapidfuzz import fuzz

from yaptracker.capture.source import Region
from yaptracker.ocr import engine as ocr
from yaptracker.ocr.engine import CharLine
from yaptracker.parser import GLYPH, UNREADABLE
from yaptracker.yapped_share import ACCENT, _font

Read = Callable[[np.ndarray], list[CharLine]]  # a BGR picture in, its texts out
SAME = 85  # the covered picture read again: this close (0-100) to what should be left
CHIP = (20, 23, 31)  # the label's ground and a covered name's box
# How far (in usual letters) a box may stand from its letter where a name is to be covered:
# a name's box reaches one letter past its boxes, and from about 1.3 a letter of it shows.
DRIFT = 0.8
_REPORT = re.compile(r"\[Report\]\s*$")
_SPACES = re.compile(r"\s+")


def _rows(found: list[CharLine]) -> list[list[CharLine]]:
    """The texts as rows, top to bottom, each left to right."""
    rows: list[tuple[float, float, list[CharLine]]] = []
    boxed = [line for line in found if any(not c.isspace() for c, _ in line.chars)]
    for line in sorted(boxed, key=lambda f: min(r.y for _, r in f.chars)):
        top = min(r.y for _, r in line.chars)
        bottom = max(r.y + r.height for _, r in line.chars)
        middle = (top + bottom) / 2
        if rows and rows[-1][0] <= middle <= rows[-1][1]:
            rows[-1][2].append(line)
        else:
            rows.append((top, bottom, [line]))
    return [sorted(row, key=lambda f: f.chars[0][1].x) for _, _, row in rows]


def _flat(found: list[CharLine]) -> list[CharLine]:
    """The texts in reading order, also those without boxes."""
    return [line for row in _rows(found) for line in row] + [f for f in found if not f.chars]


def _named(name: str) -> re.Pattern[str]:
    return re.compile(rf"(?<!\w){re.escape(name)}(?!\w)", re.IGNORECASE)


def _reads(found: list[CharLine], names: Collection[str], kept: str = "") -> bool:
    """Does a hidden name still stand in this reading? `kept`: the speaker whose "[Name]"
    starts the line and may show; a known name that is only a piece of it is no hidden
    name there (behind it every name counts)."""
    spaced = " ".join(line.text for line in _flat(found))
    if kept:
        spaced = re.sub(
            rf"^[^\[]{{0,3}}\[?\s*{re.escape(kept)}\s*\]", "", spaced, flags=re.IGNORECASE
        )
    joined = _SPACES.sub("", spaced).casefold()
    return any(
        _named(name).search(spaced) or (len(name) >= 4 and name.casefold() in joined)
        for name in names
        if name
    )


def _off(pixels: np.ndarray, colour: np.ndarray) -> np.ndarray:
    """How far each pixel is from a colour."""
    return np.linalg.norm(pixels.astype(float) - colour, axis=-1)


def _ground(pixels: np.ndarray) -> tuple[np.ndarray, float]:
    """A row's ground colour, and how far its brightest letters stand from it."""
    ground = np.median(pixels.reshape(-1, 3), axis=0)
    return ground, float(np.percentile(_off(pixels, ground), 98))


def _spans(filled: np.ndarray) -> list[tuple[int, int]]:
    """The unbroken stretches of True, as (start, end past it)."""
    edges = np.flatnonzero(np.diff(np.concatenate(([False], filled, [False])).astype(int)))
    return [(int(a), int(b)) for a, b in zip(edges[::2], edges[1::2], strict=True)]


def _letters(picture: np.ndarray, band: tuple, own: list[Region], part: float = 70) -> np.ndarray:
    """The band (the whole width of the picture) with True where a pixel has the letters'
    colour. Measured by their colour, not against the ground: the chat is see-through, and
    the game behind it is as far from the ground as any letter. `part`: the letters' colour
    is taken from what is lighter than this many percent of what stands out."""
    top, bottom, left, right = band
    row = picture[top:bottom].astype(float)
    ground, _ = _ground(row[:, left:right])
    boxes = np.concatenate([
        row[:, region.x : region.x + region.width].reshape(-1, 3) for region in own
    ])  # fmt: skip
    far = _off(boxes, ground)
    lit = boxes[far > max(30.0, 0.2 * np.percentile(far, 98))]
    if not len(lit):
        return np.zeros(row.shape[:2], bool)
    # The letters are the light part of what stands out: their outline is dark, and on a
    # light ground it stands out further than they do.
    light = lit.sum(axis=1)
    colour = np.median(lit[light >= np.percentile(light, part)], axis=0)
    near = max(45.0, min(90.0, 0.35 * float(np.linalg.norm(colour - ground))))
    return _off(row, colour) < near


def _colon(
    ink: np.ndarray, colon: Region, wide: int, icon_first: bool, icons_only: bool
) -> tuple[int, int, int] | None:
    """The speaker's colon in the pixels of the letters' colour, as (start, end past it, the
    space behind it): a tall "]", then two small dots one above the other (near the colon's
    box), then a clear space. None when it isn't sure. `icon_first`: the text starts with
    an icon, so the next letter may be far; `icons_only`: it has no letter at all."""
    high = len(ink)
    found = _spans(ink.any(axis=0))
    for number in range(1, len(found)):
        before, (start, end) = found[number - 1], found[number]
        dots = _spans(ink[:, start:end].any(axis=1))
        bracket = np.flatnonzero(ink[:, before[0] : before[1]].any(axis=1))
        after = found[number + 1][0] if number + 1 < len(found) else None
        gap = ink.shape[1] - end if after is None else after - end
        if (
            end - start <= 0.6 * wide
            and len(dots) == 2
            and dots[1][0] - dots[0][1] >= 2
            and all(b - a <= 0.3 * high for a, b in dots)
            and bracket[-1] - bracket[0] >= 0.5 * high
            and abs((start + end) / 2 - (colon.x + colon.width / 2)) <= 1.5 * wide
            and gap >= 0.35 * wide
            and (icons_only or (after is not None and (icon_first or gap <= 2 * wide)))
        ):
            return start, end, gap
    return None


def _text_start(
    ink: np.ndarray, colon: Region, wide: int, icon_first: bool, icons_only: bool
) -> int | None:
    """Where the first row is cut after "[Name]:", or None when that isn't sure. The cut is
    in the space behind the colon, close to it, so an icon that starts the text stays."""
    found = _colon(ink, colon, wide, icon_first, icons_only)
    if found is None:
        return None
    _, end, gap = found
    return end + max(1, min(gap // 2, round(0.3 * wide)))


def _on_a_word(filled: np.ndarray, x0: int, x1: int, wide: int) -> bool:
    """Do these boxes' edges stand where a word of the pixels starts and ends? A word ends
    where a space's worth of columns has no ink."""
    words: list[list[int]] = []
    for start, end in _spans(filled):
        if words and start - words[-1][1] < max(6, round(0.5 * wide)):
            words[-1][1] = end
        else:
            words.append([start, end])
    off = DRIFT * wide
    return any(abs(start - x0) <= off and abs(end - x1) <= off for start, end in words)


def _light(picture: np.ndarray, band: tuple, own: list[Region]) -> int:
    """1: the row's letters are lighter than its ground, -1: darker, 0: none to be seen."""
    top, bottom, left, right = band
    ground, contrast = _ground(picture[top:bottom, left:right])
    boxes = np.concatenate([
        picture[top:bottom, region.x : region.x + region.width].reshape(-1, 3) for region in own
    ]).astype(float)  # fmt: skip
    lit = boxes[_off(boxes, ground) > max(40.0, 0.45 * contrast)]
    return int(np.sign(np.median(lit, axis=0).sum() - ground.sum())) if len(lit) else 0


def _wrapped(picture: np.ndarray, rows: list[list[Region]], bands: list[tuple], wide: int) -> bool:
    """Does every later row look like the first line wrapped on: letters of about the same
    size, starting under the row before it (not left of the line, not past that row's end),
    on the same kind of ground, light on dark (or dark on light) as the first?"""
    size = float(np.median([region.height for region in rows[0]]))
    start = min(region.x for region in rows[0])
    top, bottom, left, right = bands[0]
    ground, contrast = _ground(picture[top:bottom, left:right])
    light = _light(picture, bands[0], rows[0])
    for before, own, band in zip(rows, rows[1:], bands[1:], strict=False):
        top, bottom, left, right = band
        if abs(float(np.median([region.height for region in own])) - size) > 0.25 * size:
            return False
        first = min(region.x for region in own)
        if first < start - wide or first >= max(region.x + region.width for region in before):
            return False
        other = np.median(picture[top:bottom, left:right].reshape(-1, 3), axis=0)
        if _off(other, ground) > max(70.0, 0.25 * contrast):  # see-through: rows differ
            return False
        if _light(picture, band, own) != light:
            return False
    return True


def _row_end(picture: np.ndarray, band: tuple, own: list[Region], wide: int) -> int | None:
    """Where a row is cut on the right, or None when its text can't be cut off cleanly. Never
    inside the text: the pixels of the letters' colour are followed to where they stop (a
    box may stand a letter left of its letter), and the cut is just behind, so what else
    stands there (a game badge) is left out. Something of the letters' colour running on
    from the last letter: no clean cut."""
    top, bottom, _, _ = band
    last = max(own, key=lambda r: r.x + r.width)
    tail = sorted(own, key=lambda r: r.x)[-4:]
    # also by the lightest pixels alone: on a light ground the first colour can be the
    # letters' tinted edge, and then a thin stroke's white fill is missed and cut off
    ink = _letters(picture, band, tail) | _letters(picture, band, tail, 90)
    columns = np.flatnonzero(ink.sum(axis=0) >= 2)
    near = columns[(columns >= last.x - wide) & (columns < last.x + last.width)]
    if not len(near):
        return None
    end = int(near[-1])
    for column in columns[columns > end]:
        if column - end > wide:  # more than a letter away: not this word any more
            break
        end = int(column)
    if end >= last.x + last.width + 2 * wide:
        return None
    return min(picture.shape[1], end + 1 + max(3, (bottom - top) // 14))


def _to_gap(filled: np.ndarray, edge: int, step: int, most: int) -> int | None:
    """A covered box's edge moved outward (step -1 or 1) to a column without ink, so no
    letter beside it shows in part. None: none within `most` columns or in the picture."""
    for column in range(edge, edge + step * (most + 1), step):
        if not 0 <= column < len(filled):
            return column - step if column == edge else None
        if not filled[column]:
            return column
    return None


def cover(  # noqa: C901, PLR0912, PLR0915 - one pass, top to bottom
    picture: np.ndarray,
    speaker: str,
    text: str,
    names: Collection[str],
    label: str | None,
    read: Read,
    badge: Image.Image | None = None,
) -> Image.Image | None:
    """The line cut out of its picture with every name in `names` gone, or None when that
    isn't sure. `label`: what stands where the speaker's name was; None keeps the speaker
    (me, my crew), who then must not be in `names`. `badge`: the user's own hero picture (#833),
    drawn in the label's chip after the second reading, which never sees it. Blocks (two
    readings)."""
    hidden = {name.casefold() for name in names if name}
    if not speaker or speaker == UNREADABLE or _SPACES.search(speaker):
        return None
    if label is None and speaker.casefold() in hidden:
        return None
    found = read(picture)
    if any(line.text.strip() and not line.chars for line in found):
        return None  # something was read without a box for its letters
    rows = _rows(found)
    if not rows:
        return None
    chars: list[tuple[str, Region, int]] = []  # every letter read, with the row it stands on
    for number, row in enumerate(rows):
        for line in row:
            if "".join(c for c, _ in line.chars) != line.text:
                return None
            chars.extend((c, region, number) for c, region in line.chars if not c.isspace())
    # The stored line says where the names are: a reading may lose a space between two
    # words, the stored text has them. Letter for letter the two must be the same.
    stored = _REPORT.sub("", f"[{speaker}]: {text}")
    at: dict[int, int] = {}  # a letter of the stored line -> the letter read
    for index, char in enumerate(stored):
        if not char.isspace() and char != GLYPH:
            at[index] = len(at)
    if "".join(c for c, _, _ in chars) != "".join(stored[index] for index in at):
        return None
    colon_at = len(speaker) + 2  # "[", the name, "]", then the colon
    if len(chars) <= colon_at or chars[colon_at][2] != 0:
        return None
    colon = chars[colon_at][1]

    wide = sorted(region.width for _, region, _ in chars)[len(chars) // 2]  # a usual letter
    bands = []  # each row: top, bottom, left, right
    letters = [[region for _, region, n in chars if n == number] for number in range(len(rows))]
    for own in letters:
        tall = max(region.height for region in own)
        bands.append((
            max(0, min(region.y for region in own) - tall // 8),
            min(picture.shape[0], max(region.y + region.height for region in own) + tall // 8),
            max(0, min(region.x for region in own) - wide // 2),
            min(picture.shape[1], max(region.x + region.width for region in own) + wide // 2),
        ))  # fmt: skip

    margins = [max(r.height for r in own) // 8 for own in letters]  # above and below a row
    for number in range(1, len(bands)):
        if bands[number - 1][1] - bands[number][0] > margins[number - 1] + margins[number]:
            return None  # the boxes of two rows overlap: what is whose isn't sure
    if not _wrapped(picture, letters, bands, wide):
        return None
    icons = len(stored.rstrip()) - len(stored.rstrip().rstrip(GLYPH + " "))
    for number in range(len(bands) - (1 if icons else 0)):
        top, bottom, left, _ = bands[number]
        end = _row_end(picture, bands[number], letters[number], wide)
        if end is None:
            return None
        bands[number] = (top, bottom, left, end)
    if icons:  # an emoji after the last word: no letter marks it, so the row goes on for it
        top, bottom, left, right = bands[-1]  # (an icon is up to two row heights wide, #128)
        more = 2 * (bottom - top) * stored.rstrip()[-icons:].count(GLYPH)
        bands[-1] = (top, bottom, left, min(picture.shape[1], right + more))

    image = Image.fromarray(np.ascontiguousarray(picture[:, :, ::-1]))
    draw = ImageDraw.Draw(image)
    gone: set[int] = set()  # the letters read that are no longer to be seen
    matches = [m for name in hidden for m in _named(name).finditer(stored, colon_at + 1)]
    named = [[at[index] for index in range(*m.span()) if index in at] for m in matches]
    covered = {index for span in named for index in span}
    gone.update(covered)

    # The colon in the pixels, by the letters of "]:" and what follows, not a name's (they
    # may have another colour): where the first row is cut, and how far the boxes stand
    # from their letters.
    after_colon = None  # where the first row's text starts
    if label is not None or covered:
        top, bottom, _, right = bands[0]
        plain = [chars[colon_at - 1], chars[colon_at]] + [
            c for index, c in enumerate(chars[colon_at + 1 :], colon_at + 1) if index not in covered
        ]
        ink = _letters(picture, bands[0], [region for _, region, n in plain if n == 0])[:, :right]
        said_text = text.strip()
        how = said_text.startswith(GLYPH), not said_text.strip(GLYPH + " ")
        found_colon = _colon(ink, colon, wide, *how)
        after_colon = _text_start(ink, colon, wide, *how)
        if found_colon is None or after_colon is None:
            return None
        start, end, _ = found_colon
        if covered and abs((start + end) / 2 - (colon.x + colon.width / 2)) > DRIFT * wide:
            return None  # the boxes stand beside their letters: a name's would too

    words = [w for w in re.finditer(r"\S+", stored) if w.start() > colon_at]
    for number, (top, bottom, row_left, _) in enumerate(bands):
        boxes = []  # each covered word on this row: its letters' boxes from, to; is it first
        row_start = min(i for i, (_, _, n) in enumerate(chars) if n == number and i > colon_at
                        ) if number else colon_at + 1  # fmt: skip
        for word in words:
            if not any(m.start() < word.end() and word.start() < m.end() for m in matches):
                continue
            mine = [at[i] for i in range(*word.span()) if i in at and chars[at[i]][2] == number]
            if mine:
                regions = [chars[i][1] for i in mine]
                boxes.append((
                    min(r.x for r in regions),
                    max(r.x + r.width for r in regions),
                    min(mine) == row_start and not (number == 0 and text.strip()[:1] == GLYPH),
                    regions,
                ))  # fmt: skip
        if not boxes:
            continue
        others = [r for i, (_, r, n) in enumerate(chars) if n == number and i not in covered]
        for first_x, end_x, leads, regions in boxes:
            ink = _letters(picture, bands[number], others or letters[number])
            ink = (ink | _letters(picture, bands[number], regions)).any(axis=0)
            if not _on_a_word(ink, first_x, end_x, wide):
                return None
            # at least a letter wider on each side, then to a gap; the row's first word from
            # where the row's text is cut, whatever its boxes say
            x0 = _to_gap(ink, max(0, first_x - wide), -1, 8 * wide)
            x1 = _to_gap(ink, min(picture.shape[1] - 1, end_x + wide), 1, 8 * wide)
            if leads:
                cut = row_left if number else after_colon
                x0 = cut if x0 is None or cut is None else min(x0, cut)
            if x0 is None or x1 is None:
                return None
            draw.rectangle((x0, top, x1, bottom), fill=CHIP)
            gone.update(
                i for i, (_, r, n) in enumerate(chars)
                if n == number and x0 <= r.x and r.x + r.width <= x1 + 1
            )  # fmt: skip

    if label is None:
        after_colon = None  # the speaker stays
    elif after_colon is not None:  # painted, not only cropped: a later row may reach up
        top, bottom, _, _ = bands[0]
        draw.rectangle((0, top, after_colon - 1, bottom - 1), fill=CHIP)

    if gone.issuperset(range(colon_at + 1, len(chars))) and GLYPH not in stored:
        return None  # nothing but covered names: a picture of nothing

    # The speaker isn't covered but left out: the first row starts after the colon (found
    # in the pixels, `_text_start`), and the colon is ours.
    top, bottom, left, right = bands[0]
    high = bottom - top
    font = _font("bold", max(8, round(high * 0.6)))
    said = None if label is None else f"{label}:"
    if said is None or badge is None:
        badge = None
    else:  # about the height of the label's letters, aspect kept
        small = max(1, round(high * 0.7))
        badge = badge.convert("RGBA").resize(
            (max(1, round(badge.width * small / badge.height)), small), Image.Resampling.LANCZOS
        )
    room = 0 if badge is None else badge.width + high // 4
    chip = 0 if said is None else round(font.getlength(said)) + high // 2 + room
    if said is not None:
        gone.update(range(colon_at + 1))
    first = image.crop((left if after_colon is None else after_colon, top, right, bottom))
    rest = [image.crop((b[2], b[0], b[3], b[1])) for b in bands[1:]]
    out = Image.new(
        "RGB",
        (max([chip + first.width, *(r.width for r in rest)]), high + sum(r.height for r in rest)),
        CHIP,
    )
    out.paste(first, (chip, 0))
    y = high
    for row_picture in rest:
        out.paste(row_picture, (0, y))
        y += row_picture.height

    # Read it once more. No hidden name may stand in it, and what is left of the line must
    # be read again: a reading that finds nothing can't say that a name is gone.
    again = read(np.ascontiguousarray(np.asarray(out)[:, :, ::-1]))
    if said is None:
        shows = _reads(again, hidden, speaker)
    else:
        shows = _reads(again, hidden | {speaker.casefold()})
    if shows:
        return None
    left_over = "".join(c for index, (c, _, _) in enumerate(chars) if index not in gone)
    seen = _SPACES.sub("", "".join(line.text for line in _flat(again)))
    if left_over and fuzz.ratio(left_over, seen) < SAME:
        return None
    if said is not None:  # what is left of "]:" reads first: more of it than the text has
        wanted = _SPACES.sub("", text).replace(GLYPH, "")
        if len(seen) - len(seen.lstrip(":]")) > len(wanted) - len(wanted.lstrip(":]")):
            return None
    if said is not None:
        if badge is not None:
            out.paste(badge, (high // 4, (high - badge.height) // 2), badge)
        ImageDraw.Draw(out).text((high // 4 + room, high // 2), said, font=font, fill=ACCENT,
                                 anchor="lm")  # fmt: skip
    return out


def reader(name: str, scale: float = 1.0) -> Read | None:
    """How line pictures are read with this OCR engine, or None when it gives no box for
    each letter (Windows' own OCR) or can't start. 1x: a line picture's letters are big
    enough (58 of 62 real typed lines came through at 2x, 59 at 1x, in half the time).
    Loads the engine into this process: never while a match runs."""
    try:
        engine = ocr.get(name)
    except Exception:  # no model, no language: the redrawn line stands in
        return None
    chars = getattr(engine, "read_chars", None)
    return None if chars is None else lambda picture: chars(picture, scale)
