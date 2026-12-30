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
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from functools import cached_property, lru_cache

from PIL import Image, ImageDraw, ImageStat

from yaptracker import bubbles, video_art
from yaptracker.line_cover import CHIP
from yaptracker.snaps import MAX_LINES, SnapLine, Style, _font, _mix, _runs

WIDTH, HEIGHT, FPS = 1080, 1920, 30
# Free of every app's buttons and captions: the overlap of TikTok's, Reels' and Shorts' safe zones.
SAFE = (60, 210, 940, 1540)
# Where what is centred stands (a logo, a headline, a number, the footer): the safe zone,
# made as narrow on the left as TikTok's buttons make it on the right, so its middle is the
# picture's (Marv, 2026-12-30: centred in the safe zone, 40 px to the left, the logo and the
# headlines look pushed aside). The chat bubbles keep the whole safe zone: they are a
# column that starts on the left, and 80 px less would cost every line a tenth of its room.
ZONE = (WIDTH - SAFE[2], SAFE[1], SAFE[2], SAFE[3])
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
LOGO_HIGH, LOGO_WIDE = 230, 440  # the box the user's logo (#833) is fitted into (#840)
_LOGO_TOP, _LOGO_GAP = 8, 16  # above the logo (from the safe zone's top) and under it
# frames: a line's pop, the punchline's, the hold at the end
_POP, _PUNCH, _HOLD = bubbles.POP, bubbles.PUNCH, FPS
# the receipt (#845): the real line picture, ~0.3 s before the punchline; under 4 frames: none
_RECEIPT, _RECEIPT_MIN = 9, 4
_RECEIPT_PAD, _RECEIPT_RADIUS, _RECEIPT_HIGH, _RECEIPT_GROW = 22, 20, 240, 3
_RECEIPT_IN = (0.92, 0.97)  # its quick pop-in
_LINE_MAX = 2 * FPS  # no line waits longer than this for the next one, at any tempo


def placed_logo(logo: Image.Image) -> tuple[Image.Image, tuple[int, int, int, int]]:
    """The user's logo as it is drawn (resized, aspect kept) and its box: centred, at the top of
    the safe zone. The hook and a clip's last picture put it in the same place."""
    small = video_art.fitted(logo.convert("RGBA"), LOGO_HIGH, LOGO_WIDE, grow=True)
    left, top = (ZONE[0] + ZONE[2] - small.width) // 2, SAFE[1] + _LOGO_TOP
    return small, (left, top, left + small.width, top + small.height)


def picked_logo(
    logo: Image.Image | None, logo_dark: Image.Image | None, ground: Image.Image
) -> tuple[Image.Image, tuple[int, int, int, int]] | None:
    """Which of the user's logos goes on this ground, placed (#840): `logo_dark` where the ground
    behind the logo box is light, else `logo`; with only one of them, that one. None without one.
    `ground`: the whole picture as rendered, before anything stands on the logo's place."""
    left, top = (ZONE[0] + ZONE[2] - LOGO_WIDE) // 2, SAFE[1] + _LOGO_TOP
    chosen = logo_for(logo, logo_dark, ground, (left, top, left + LOGO_WIDE, top + LOGO_HIGH))
    return None if chosen is None else placed_logo(chosen)


def logo_for(
    logo: Image.Image | None,
    logo_dark: Image.Image | None,
    ground: Image.Image,
    behind: tuple[int, int, int, int],
) -> Image.Image | None:
    """`logo_dark` where the ground in `behind` is light (mean luminance over 0.5), else
    `logo`; with only one of them, that one."""
    if logo is None or logo_dark is None:
        return logo or logo_dark
    light = ImageStat.Stat(ground.crop(behind).convert("L")).mean[0] / 255 > 0.5
    return logo_dark if light else logo


def below_logo(box: tuple[int, int, int, int]) -> int:
    """Where the room under a placed logo starts."""
    return box[3] + _LOGO_GAP


def plan(count: int, bpm: int = 120, seconds: int | None = None, fast: bool = True,
         waits: Sequence[int] | None = None) -> tuple[tuple[int, ...], int]:  # fmt: skip
    """When each line pops in (frame numbers) and how many frames the clip has.

    As long as the lines need: 7 to 20 s where that works, never under 3 s. 15 or 30 s: the lines
    spread over it (2 s a line at most), and the end holds for the rest. `fast`: over 20 s the
    lines come twice as fast; a part of several (#790) doesn't, there are more parts instead.
    `waits` (#1133): frames each line needs before the next one may come (a voice reads it);
    the lines after it come that much later, and the clip is as much longer."""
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
    if waits:
        late = 0
        moved: list[int] = []
        for i, pop in enumerate(pops):
            if i and waits[i - 1] > pop + late - moved[-1]:
                late = moved[-1] + waits[i - 1] - pop
            moved.append(pop + late)
        pops = tuple(moved)
        total = max(total + late, pops[-1] + waits[count - 1] + _HOLD // 2)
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


def bubbled(line: SnapLine, style: Style, avatar: Image.Image | None = None,
            badge: str | None = None, punchline: bool = False,
            max_high: int | None = None, colour: str | None = None) -> bubbles.Bubble:  # fmt: skip
    """A chat line as the videos draw it (a clip's lines, the hook's): its bubble, who said it
    above, and the avatar: `avatar` (the user's own hero picture) or a circle with `badge`,
    which is `_badge(line.who)` unless the caller knows better (the number of a player shown
    under their hero's name). A system line has nobody: no label, no avatar."""
    named = line.channel != "system" and bool(line.who)
    said = _badge(line.who) if badge is None else badge
    return bubbles.bubble(line, style, _UNIT_W, punchline=punchline,
                          avatar=avatar if named else None, badge=said if named else "",
                          max_high=max_high, colour=colour)  # fmt: skip


def popped(picture: Image.Image, size: float, step: int) -> tuple[Image.Image, int, int]:
    """A line `step` frames into its pop, `size` times as big (`bubbles.pop`), fading in over
    the first frames; and how far its corner moves so that its middle stays where it is."""
    dx = dy = 0
    if size != 1.0:
        w = max(1, round(picture.width * size))
        h = max(1, round(picture.height * size))
        dx, dy = (picture.width - w) // 2, (picture.height - h) // 2
        picture = picture.resize((w, h), Image.Resampling.BILINEAR)
    if step < _FADE:  # fades in while it grows
        alpha = picture.getchannel("A").point(lambda v, a=(step + 1) / (_FADE + 1): int(v * a))
        picture = picture.copy()
        picture.putalpha(alpha)
    return picture, dx, dy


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
    made: bubbles.Bubble | None = None  # where its bubble and avatar are; None: a card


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
        receipt: Image.Image | None = None,
        cards: Mapping[int, str] | None = None,
        waits: Sequence[int] | None = None,
        voiced: bool = False,
    ) -> None:
        """`logo`, `logo_dark`, `art`: the user's own pictures (#833): the logo on the last
        picture (`picked_logo` says which), a hero's picture as its line's avatar (one entry
        per line; a line without one gets a number or initials, never a face). `receipt`: the
        punchline's real picture, names covered (`hook_lines.receipt`), flashed just before
        its bubble pops. `cards`: the match cards of a day (#817), {index of the line it
        stands before: its text}; each pops in on a beat of its own, as a line does.
        `waits` (#1133): frames each line needs before the next thing pops in, one entry per
        line that is shown (`self.lines`; a voice reads it: `clip_voice`). `voiced`: a voice
        sounds in this video, so its footer says "AI voice", whatever else it says."""
        if not lines:
            raise ValueError("a clip needs at least one line")
        # More than fit: the last line stays, it is the punchline.
        keep = list(range(len(lines)))
        if len(lines) > MAX_LINES:
            keep = [*keep[: MAX_LINES - 1], keep[-1]]
        self.lines = [lines[i] for i in keep]
        self._art = [art[i] if art and i < len(art) else None for i in keep]
        self._cards = {at: cards[i] for at, i in enumerate(keep) if cards and i in cards}
        self.style = style or Style()
        self._logo = None  # the ground is only drawn here when a logo asks what it stands on
        if logo is not None or logo_dark is not None:
            self._logo = picked_logo(logo, logo_dark, self._ground)
        top = SAFE[1] if self._logo is None else below_logo(self._logo[1])  # no line under it
        self._area = (_AREA[0], top, _AREA[2], _AREA[3])
        self.part = part  # (2, 3): the second of three videos (#811)
        self.more = part is not None and part[0] < part[1]  # it ends on "Part 3 ->"
        # the punchline among all that pops in; only a part card comes after it
        self._last = len(self.lines) + len(self._cards) - 1
        self.voiced = voiced
        needs: list[int] = []  # per thing that pops in: a card before its line, the part card
        for at in range(len(keep)):
            needs += [0] * (at in self._cards) + [waits[at] if waits and at < len(waits) else 0]
        needs += [0] * self.more
        self.pops, self.frames = plan(self._last + 1 + self.more, bpm, seconds, fast=not part,
                                      waits=needs if any(needs) else None)  # fmt: skip
        # the frame each line pops in at (a card pops in before its line)
        self.said = tuple(self.pops[at + sum(c <= at for c in self._cards)]
                          for at in range(len(self.lines)))  # fmt: skip
        if self.more and len(self.lines) > 0:
            # the card comes once the punchline has landed, and gets its own moment
            pops = list(self.pops)
            pops[-1] = max(pops[-1], pops[-2] + _PUNCH)
            self.pops = tuple(pops)
            self.frames = max(self.frames, pops[-1] + _POP + _HOLD)
        last = self._last
        gap = self.pops[last] - (self.pops[last - 1] if last else 0)
        flash = min(_RECEIPT, gap)
        self.receipt = receipt if flash >= _RECEIPT_MIN else None
        self._flash = range(self.pops[last] - flash, self.pops[last])  # the frames it shows

    @cached_property
    def _ground(self) -> Image.Image:
        return _blobs(self.style)

    @cached_property
    def _units(self) -> list[_Unit]:
        """Every line as a bubble with its avatar and label, stacked, each match card before
        its match's first line; then the part card."""
        units: list[_Unit] = []
        top, last = 0, len(self.lines) - 1  # which line, not which unit
        # One line alone, at the punchline's biggest and shaken, still fits the room whole
        # (under the tallest logo that leaves 881 px); a longer one ends with an ellipsis.
        room = self._area[3] - self._area[1]
        most = int((room - 2 * (_EDGE + _SHAKE)) / bubbles.PEAK)
        for i, line in enumerate(self.lines):
            if i in self._cards:
                top += _GAP if units else 0  # more room over a new match
                units.append(_Unit(_match_card(self._cards[i], self.style), top))
                top += units[-1].picture.height + _GAP
            made = bubbled(line, self.style, self._art[i], punchline=i == last, max_high=most)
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
        scrolls, last = [], self._last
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
        extra = self._logo_on(frame) + self._receipt_on(frame)
        if not shown:
            return (0, 0) + extra
        newest = shown - 1
        steps = max(_PUNCH if newest == self._last else _POP, _EASE - 1)
        return (shown, min(frame - self.pops[newest], steps)) + extra

    def _logo_on(self, frame: int) -> tuple[()] | tuple[bool]:
        """Part of the state with a logo: it comes with the hold at the end."""
        return () if self._logo is None else (frame >= self.frames - _HOLD,)

    def _receipt_phase(self, frame: int) -> int | None:
        """How many frames the receipt has been showing, or None: not in this frame."""
        if self.receipt is None or frame not in self._flash:
            return None
        return frame - self._flash.start

    def _receipt_on(self, frame: int) -> tuple[()] | tuple[tuple[str, int]]:
        """Part of the state while the receipt shows: it counts until the stack has made
        room and stands still."""
        phase = self._receipt_phase(frame)
        if phase is None:
            return ()
        return (("receipt", min(phase, self._making_room - 1)),)

    @property
    def _making_room(self) -> int:
        """Frames the stack takes to move up for the receipt."""
        return min(_EASE, len(self._flash))

    @cached_property
    def _receipt_card(self) -> tuple[Image.Image, tuple[int, int, int, int]]:
        """The receipt on its dark card, and its box: centred, where the punchline's unit
        will stand, so the bubble lands where the receipt was."""
        assert self.receipt is not None
        picture = self.receipt.convert("RGBA")
        pad, area, last = _RECEIPT_PAD, self._area, self._last
        scale = min(_RECEIPT_GROW, (_UNIT_W - 2 * pad) / picture.width,
                    _RECEIPT_HIGH / picture.height)  # fmt: skip
        size = (max(1, int(picture.width * scale)), max(1, int(picture.height * scale)))
        picture = picture.resize(size, Image.Resampling.LANCZOS)
        ground = f"#{bytes(CHIP).hex()}"
        edge = _mix(self.style.text, ground, 0.75)  # the ground is nearly as dark: a soft rim
        card = bubbles.shape((size[0] + 2 * pad, size[1] + 2 * pad), _RECEIPT_RADIUS, ground, edge)
        card.alpha_composite(picture, (pad, pad))
        unit = self._units[last]
        middle = area[1] + round(unit.top - self._scrolls[last]) + unit.picture.height // 2
        left = (area[0] + area[2] - card.width) // 2
        top = max(area[1], min(area[3] - card.height, middle - card.height // 2))
        return card, (left, top, left + card.width, top + card.height)

    def _scroll(self, shown: int, step: int) -> float:
        """How far up the stack is, `step` frames after the newest of `shown` lines came."""
        newest = shown - 1
        if self.receipt is not None and newest == self._last:
            return self._scrolls[newest]  # the stack made room while the receipt showed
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
        newest, last = shown - 1, self._last
        scroll = self._scroll(shown, step)
        phase = self._receipt_phase(frame)
        if phase is not None:  # the lines move up first: the receipt's place is free
            slide = min(1.0, (phase + 1) / self._making_room)
            scroll += (self._scrolls[last] - scroll) * (1 - (1 - slide) ** 3)
        left = (self._area[2] - self._area[0] - _UNIT_W) // 2
        room = self._area[3] - self._area[1]
        placed = []
        for i in range(shown):
            unit = self._units[i]
            picture, x, y = unit.picture, left, round(unit.top - scroll)
            if i == newest:
                size = bubbles.punch(step) if newest == last else bubbles.pop(step)
                picture, dx, dy = popped(picture, size, step)
                x, y = x + dx, y + dy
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
        if self._receipt_phase(frame) is not None:
            found.append(self._receipt_card[1])
        if self.style.wordmark or self.part or self.voiced:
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
        if self.voiced:  # always, when a voice sounds: the voice model's licence asks for it
            said += " \u00b7 AI voice" if said else "AI voice"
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
        left = (ZONE[0] + ZONE[2] - width) // 2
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
        phase = self._receipt_phase(frame)
        if phase is not None:
            card, box = self._receipt_card
            size = _RECEIPT_IN[phase] if phase < len(_RECEIPT_IN) else 1.0
            card, dx, dy = popped(card, size, phase)
            picture.paste(card, (box[0] + dx, box[1] + dy), card)
        if self._logo is not None and frame >= self.frames - _HOLD:
            small, box = self._logo
            picture.paste(small, box[:2], small)
        if self.style.wordmark or self.part or self.voiced:
            foot, box = self._foot
            picture.paste(foot, box[:2], foot)
        return picture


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


def _match_card(said: str, style: Style) -> Image.Image:
    """Which match the lines under it are from (#817): as wide as the part card, but low and in
    the card's colour with the accent as its outline, so "PART 2" stays the loudest."""
    high, room, px = 80, _UNIT_W - 60, bubbles.LABEL
    text = said = said.upper()
    while (ink := bubbles._inked(text, px, style.text))[0].width > room:
        said = said[:-1].rstrip(" \u00b7")
        text = said + bubbles.ELLIPSIS
    picture = bubbles.shape((_UNIT_W, high), high // 2 if style.rounded else 0, style.card,
                            style.accent)  # fmt: skip
    letters, base = ink
    capital = bubbles._inked("H", px, style.text)[0].height  # centred by its capitals (#729)
    picture.alpha_composite(letters, ((_UNIT_W - letters.width) // 2,
                                      (high + capital) // 2 - base))  # fmt: skip
    return picture
