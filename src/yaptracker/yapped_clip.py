"""YAPPED as a video (#791, #806): the show's best slides in about a minute, drawn with Pillow.

The same format as a yap clip (1080x1920, everything inside `clip.SAFE`), and the same doors
(`clip.Frames`), so the encoder, the preview and the post kit take it as it is. One slide every
four seconds: a few words above, the headline with its number counting up, the silly line. Then
the yapper card, the encore's line, and the share picture as the last frame and the cover.

A video is public, the show is not. So `best_of` leaves out what the show may say and a video
may not: no other player's name, no note, nobody's chat line. The word of the year is the one
that is nobody's name, as on the share picture. The encore is the kept one (the AI's or the
house version, #705's rule); nothing is asked here. No NiceGUI in this file.

The user's own logo (#852, `video_art.py`) stands big on top of a video's first card and of
the share picture, and small in the footer of every slide between, left of "made with
YAPTRACKER" (#876: in the top corner it ran into the story bars).
"""

import math
import re
from collections.abc import Iterable
from dataclasses import dataclass
from functools import cached_property, lru_cache
from typing import Protocol

from PIL import Image, ImageDraw

from yaptracker import snaps, video_art, yapped_ai, yapped_cards, yapped_share
from yaptracker.clip import (
    FPS,
    HEIGHT,
    LOGO_HIGH,
    LOGO_WIDE,
    SAFE,
    WIDTH,
    Frames,
    _back,
    logo_for,
)
from yaptracker.yapped import Yapped
from yaptracker.yapped_ai import Encore
from yaptracker.yapped_share import NIGHT, SOFT, TEXT, _rgba, _runs, _width, _wrap

BEAT = FPS // 2  # 120 beats a minute, like a yap clip
SECONDS = 60  # what the best-of aims for
COUNT = "{n}"  # where a slide's number stands (ui/yapped_show.COUNT)
# The show's colours (ui/static/yapped.css): a glow top left, another bottom right.
MOODS = {
    "orange": ("#ff9c2a", "#ffc83d"), "pink": ("#ff8fc7", "#b98cff"),
    "purple": ("#b98cff", "#6f7bff"), "cyan": ("#00c1ff", "#3dd6c3"),
    "green": ("#7ce38b", "#00c1ff"), "yellow": ("#ffc83d", "#ff9c2a"),
    "red": ("#ff5c66", "#ff9c2a"), "indigo": ("#6f7bff", "#b98cff"),
    "grey": ("#7d8699", "#343c4d"),
}  # fmt: skip
# Everything is centred on the middle of the picture (Marv, 2026-12-30: on the safe zone's
# middle, 40 px to the left, the logo and the headlines look pushed aside). The zone leaves
# room for TikTok's buttons on the right, so what is centred may be `_ROOM` wide at most.
_CX = WIDTH // 2
_ROOM = 2 * (SAFE[2] - _CX)
_W = 740  # a text block; with the pop's overshoot still inside the zone
_MIDDLE = 850  # where a slide's stack is centred
_GAP = 34
# one bar a slide, like a story; as far left of the middle as right of it
_BARS = (2 * _CX - (SAFE[2] - 20), SAFE[1] + 8, SAFE[2] - 20, SAFE[1] + 16)
_FOOT_Y = SAFE[3] - 50
_MARK_TOP = _BARS[3] + 12  # the user's big logo: under the story bars
_SMALL_HIGH, _SMALL_WIDE = 60, 150  # the box the small one, in the footer, is fitted into
_FOOT_GAP = 16  # between the footer's logo and its text
_FOOT_UNDER = 6  # under the footer's logo, to the safe zone's bottom
_SMALL_TOP = SAFE[3] - _FOOT_UNDER - _SMALL_HIGH  # where the footer starts with a logo in it
_UNDER = 16  # between a logo and what stands under it
_COUNT_FRAMES = 14  # a number counts up this long: longer and no frame could be reused
_ENTER = 8  # frames a text takes to come in
_RISE = 28  # pixels a rising text starts under its place
_PICTURES = re.compile("[\u2190-\u2bff\ufe0f\U0001f000-\U0001faff]")  # emoji: no font here has them


def _kept(ch: str) -> str:
    """An emoji with a bundled picture stays as a word of its own; any other is dropped."""
    if not _PICTURES.match(ch):
        return ch
    return f" {ch} " if f"{ord(ch):x}" in snaps._bundled() else ""


def plain(text: str) -> str:
    """The text with the bundled emoji kept and the others dropped: no font here draws them."""
    return " ".join("".join(_kept(ch) for ch in text).split())


def _code(word: str) -> str | None:
    """The picture's name when the word is one bundled emoji."""
    return snaps._emoji_code(word) if _PICTURES.match(word[:1]) else None


def _wide(text: str, family: str, size: int) -> int:
    """The text's width; an emoji word is a square `size` wide."""
    words = text.split()
    total = sum(size if _code(word) else _width(word, family, size) for word in words)
    return round(total + _width(" ", family, size) * max(0, len(words) - 1))


def _wrapped(text: str, family: str, size: int, width: int) -> list[str]:
    """`yapped_share._wrap`, with `_wide`."""
    lines: list[str] = []
    for word in text.split():
        longer = f"{lines[-1]} {word}" if lines else word
        if lines and _wide(longer, family, size) <= width:
            lines[-1] = longer
        elif lines and _code(word) and " " in lines[-1]:
            # an emoji never stands on a row by itself: the word before it comes along
            lines[-1], before = lines[-1].rsplit(" ", 1)
            lines.append(f"{before} {word}")
        else:
            lines.append(word)
    return lines


class Shown(Protocol):
    """A slide of the show, as far as a video needs it (ui/yapped_show.Slide)."""

    @property
    def key(self) -> str: ...
    @property
    def big(self) -> str: ...
    @property
    def line(self) -> str: ...
    @property
    def kicker(self) -> str: ...
    @property
    def small(self) -> str: ...
    @property
    def count(self) -> int | None: ...
    @property
    def mood(self) -> str: ...
    @property
    def shake(self) -> bool: ...


@dataclass(frozen=True, eq=False)
class Scene:
    """A few seconds of the video: texts, or the yapper card, or a picture."""

    big: str = ""
    line: str = ""
    kicker: str = ""
    small: str = ""
    count: int | None = None
    mood: str = "orange"
    shake: bool = False
    beats: int = 8
    card: yapped_cards.Card | None = None  # the yapper card: `line` is what it says
    picture: Image.Image | None = None  # shown whole (the share picture)


# Which slides a minute has room for, the best first. Not in here, never in a video:
# first_and_last (chat lines), and the three endings, which get scenes of their own.
_BEST = ("opener", "total_yaps", "word_of_year", "top_percent", "win_vs_yap", "yap_clock",
         "main_hero", "chattiest_match", "crew_chemistry", "bestie_podium", "nope_wall",
         "hello_counter", "map_of_yaps", "look_whos_back", "languages", "endorse_ledger",
         "switch_aholics")  # fmt: skip
WORD_TIMES = 10  # as the show: a word written less often is no word of the year


def _ending(y: Yapped, encore: Encore, crew: str | None) -> list[Scene]:
    """The card, the encore's line, the share picture."""
    card = yapped_cards.of(y)
    # Of the encore only its one line: that is what was checked for names when it was kept.
    # The award under it is the house one, made of numbers (an AI's could hold a name).
    return [
        Scene(kicker="Your yapper card", big="You are\u2026", line=card.says(y), mood=card.mood,
              shake=True, beats=12, card=card),
        Scene(kicker="Play of the year", big=f"\u201c{encore.tagline}\u201d", mood=card.mood,
              line=": ".join(yapped_ai.template(y).awards[0]), beats=10),
        Scene(mood=card.mood, beats=10, picture=yapped_share.render(y, crew, encore.tagline)),
    ]  # fmt: skip


def _scene(slide: Shown, y: Yapped) -> Scene | None:
    """A slide's words as a scene; None when a video has no room for what it says."""
    if slide.key == "word_of_year":  # the show's word may be a name: here the one that is nobody's
        if not y.share_word or y.share_word[1] < WORD_TIMES:
            return None
        return Scene(big=y.share_word[0], kicker="Your word of the year",
                     line="You wrote it {n} times. Nobody asked.", count=y.share_word[1],
                     mood=slide.mood)  # fmt: skip
    kicker = (
        f"Chat lines I typed in Overwatch in {y.year}"
        if slide.key == "total_yaps"
        else slide.kicker
    )
    return Scene(plain(slide.big), plain(slide.line), plain(kicker), plain(slide.small),
                 slide.count, slide.mood, slide.shake)  # fmt: skip


def best_of(slides: Iterable[Shown], y: Yapped, encore: Encore,
            crew: str | None = None, seconds: int = SECONDS) -> list[Scene]:  # fmt: skip
    """The video's scenes from the show's slides. Only a slide's words are taken, never its
    picture (podium names, notes, chat lines). Build the slides without the crew's name unless
    it may show; `crew` is for the share picture, with the same rule."""
    ending = _ending(y, encore, crew)
    room = (seconds * FPS - sum(s.beats for s in ending) * BEAT) // (8 * BEAT)
    wanted = {s.key: s for s in slides if s.key in _BEST}
    keep = set(sorted(wanted, key=_BEST.index)[: max(1, room)])
    scenes = [_scene(slide, y) for key, slide in wanted.items() if key in keep]  # show order
    return [*(scene for scene in scenes if scene), *ending]


# One part per chapter (#816): every slide the year has, none dropped for time.
CHAPTERS = (
    ("You", ("opener", "total_yaps", "top_percent", "word_of_year", "yap_clock")),
    ("Your habits", ("hello_counter", "main_hero", "map_of_yaps", "win_vs_yap",
                     "crew_chemistry")),
    ("Your people", ("bestie_podium", "look_whos_back", "languages", "nope_wall",
                     "chattiest_match", "endorse_ledger", "switch_aholics")),
)  # fmt: skip
FINALE = "The finale"


def chapters(slides: Iterable[Shown], y: Yapped, encore: Encore,
             crew: str | None = None) -> list[list[Scene]]:  # fmt: skip
    """The show as parts, with the same name rules as `best_of`. A chapter with a single
    slide goes in front of the next one; each part but the last ends on the next part's card."""
    shown = {s.key: s for s in slides}
    parts: list[tuple[str, list[Scene]]] = []
    carried: list[Scene] = []
    for title, keys in CHAPTERS:
        made = [_scene(shown[key], y) for key in keys if key in shown]
        scenes = [*carried, *(scene for scene in made if scene)]
        if len(scenes) < 2:
            carried = scenes
            continue
        parts.append((title, scenes))
        carried = []
    parts.append((FINALE, [*carried, *_ending(y, encore, crew)]))
    for n, (_, scenes) in enumerate(parts[:-1], 2):
        scenes.append(Scene(kicker="Next", big=f"Part {n}", line=parts[n - 1][0],
                            mood=scenes[-1].mood, beats=4))  # fmt: skip
    return [scenes for _, scenes in parts]


@lru_cache(maxsize=16)
def _ground(mood: str) -> Image.Image:
    """Night with the mood's two glows, as the show's stage has them."""
    first, second = MOODS.get(mood, MOODS["orange"])
    glows = ((13, 15, 120, _rgba(first)[:3], 0.5), (99, 184, 135, _rgba(second)[:3], 0.42))
    small = Image.new("RGB", (WIDTH // 10, HEIGHT // 10))
    night, dots = _rgba(NIGHT)[:3], []
    for y in range(small.height):
        for x in range(small.width):
            r, g, b = (float(v) for v in night)
            for gx, gy, radius, (cr, cg, cb), strength in glows:
                k = max(0.0, 1 - math.hypot(x - gx, y - gy) / radius) * strength
                r, g, b = r + (cr - r) * k, g + (cg - g) * k, b + (cb - b) * k
            dots.append((round(r), round(g), round(b)))
    small.putdata(dots)
    return small.resize((WIDTH, HEIGHT), Image.Resampling.BICUBIC).convert("RGBA")


def _size(text: str, family: str, size: int, rows: int, least: int) -> int:
    """The size at which the text has at most `rows` rows and no word is wider than a block."""

    def fits() -> bool:
        return len(_wrapped(text, family, size, _W)) <= rows and all(
            _wide(word, family, size) <= _W for word in text.split()
        )

    while size > least and not fits():
        size -= 4
    return size


def _draw_text(rows: tuple[str, ...], family: str, size: int, fill: str, hot: str = "",
          hot_fill: str = "") -> Image.Image:  # fmt: skip
    """Centred rows of text, `_W` wide. `hot`: the number, in its own colour."""
    step = round(size * 1.14)
    picture = Image.new("RGBA", (_W, step * len(rows) + size // 4), (0, 0, 0, 0))
    draw = ImageDraw.Draw(picture)
    for n, row in enumerate(rows):
        before, found, after = row.partition(hot) if hot else (row, "", "")
        x = (_W - _wide(row, family, size)) / 2
        for piece, colour in ((before, fill), (found, hot_fill), (after, fill)):
            for part in re.split(f"({_PICTURES.pattern})", piece):
                code = _code(part)
                if code:  # a picture, on the capitals' line
                    face = snaps._emoji(code, round(size * 0.9))
                    picture.alpha_composite(face, (round(x), n * step + round(size * 0.18)))
                    x += size
                    continue
                for text, font in _runs(part, family, size):
                    draw.text((x, n * step), text, font=font, fill=colour)
                    x += font.getlength(text)
    return picture


_text = lru_cache(maxsize=128)(_draw_text)  # the texts that stand; a number counting up is not kept


@lru_cache(maxsize=4)
def _card(card: yapped_cards.Card, says: str) -> Image.Image:
    """The yapper card as on the share picture: its emoji, its name, what it says."""
    picture = Image.new("RGBA", (_W, 620), (0, 0, 0, 0))
    draw = ImageDraw.Draw(picture)
    draw.rounded_rectangle((0, 14, _W - 1, 619), 44, fill=_rgba("#05070a"))
    draw.rounded_rectangle((0, 0, _W - 1, 605), 44, fill=_rgba(card.colour))
    emoji = yapped_share._EMOJI / f"{ord(card.emoji[0]):x}.png"
    if emoji.exists():
        with Image.open(emoji) as file:
            face = file.convert("RGBA").resize((180, 180), Image.Resampling.LANCZOS)
        picture.alpha_composite(face, (_W // 2 - 90, 40))
    inner = _W - 80

    def centred(top: int, text: str, family: str, size: int, fill: str) -> None:
        x = (_W - _width(text, family, size)) / 2
        for part, font in _runs(text, family, size):
            draw.text((x, top), part, font=font, fill=fill)
            x += font.getlength(part)

    name = card.name.upper()
    centred(245, name, "display", yapped_share._fit(name, "display", 104, inner), NIGHT)
    size = 40
    while size > 26 and len(_wrap(says, "bold", size, inner)) > 3:
        size -= 2
    for n, row in enumerate(_wrap(says, "bold", size, inner)[:3]):
        centred(400 + n * round(size * 1.3), row, "bold", size, "#1a1f29")
    return picture


@dataclass(frozen=True)
class _Item:
    """Something a scene shows: when it comes, how, where, and what it looks like."""

    at: int  # the frame of its scene it comes in on
    how: str  # "rise" or "pop"
    top: int
    height: int
    rows: tuple[str, ...] = ()
    family: str = "bold"
    size: int = 0
    fill: str = TEXT
    count: int | None = None  # counts up to this where a row has COUNT
    picture: Image.Image | None = None


_Mark = tuple[Image.Image, tuple[int, int, int, int]]  # the logo as drawn, and its box


def _total(found: list[tuple[int, str, dict]]) -> int:
    """How tall a stack is."""
    return sum(height for height, _, _ in found) + _GAP * (len(found) - 1)


def _stacked(found: list[tuple[int, str, dict]], top: int) -> list[_Item]:
    items = []
    for height, how, more in found:
        items.append(_Item(how=how, top=top, height=height, **more))
        top += height + _GAP
    return items


class YappedClip(Frames):
    """`YappedClip(best_of(...))`: the scenes one after the other. `logo`, `logo_dark`: the
    user's own (#852), as `video_art.boxed` loads them; `clip.logo_for` says which of the two
    a scene's ground gets."""

    def __init__(self, scenes: list[Scene], year: int = 0,
                 part: tuple[int, int] | None = None, logo: Image.Image | None = None,
                 logo_dark: Image.Image | None = None) -> None:  # fmt: skip
        if not scenes:
            raise ValueError("a video needs at least one scene")
        self.scenes, self.year, self.part = scenes, year, part
        self.logo, self.logo_dark = logo, logo_dark
        self.starts = [sum(s.beats for s in scenes[:n]) * BEAT for n in range(len(scenes))]
        self.frames = sum(s.beats for s in scenes) * BEAT

    def _where(self, frame: int) -> tuple[int, int]:
        """(scene, frame within it)."""
        frame = min(max(frame, 0), self.frames - 1)
        index = max(n for n, start in enumerate(self.starts) if start <= frame)
        return index, frame - self.starts[index]

    def _mark(self, scene: Scene) -> _Mark | None:
        """The big logo as it would stand on this scene, and its box: centred under the story
        bars. None without a logo."""
        if not self._has_logo:
            return None
        left = _CX - LOGO_WIDE // 2
        behind = (left, _MARK_TOP, left + LOGO_WIDE, _MARK_TOP + LOGO_HIGH)
        chosen = logo_for(self.logo, self.logo_dark, _ground(scene.mood), behind)
        assert chosen is not None
        drawn = video_art.fitted(chosen.convert("RGBA"), LOGO_HIGH, LOGO_WIDE, grow=True)
        x = _CX - drawn.width // 2
        return drawn, (x, _MARK_TOP, x + drawn.width, _MARK_TOP + drawn.height)

    @cached_property
    def _layout(self) -> list[tuple[_Mark | None, list[_Item]]]:
        return [self._laid_out(index) for index in range(len(self.scenes))]

    @property
    def _marks(self) -> list[_Mark | None]:
        return [mark for mark, _ in self._layout]

    @property
    def _items(self) -> list[list[_Item]]:
        return [items for _, items in self._layout]

    def _laid_out(self, index: int) -> tuple[_Mark | None, list[_Item]]:
        """The scene's big logo and its stack, top to bottom, centred on the middle of the
        safe zone. Only the first card and the share picture get the big logo, and the stack
        stands clear of it; a first card with no room under it is laid out as the slides
        between are: no logo on top, the small one in the footer (`_feet`), the stack clear
        of it, with a smaller headline if it must. No room for that either: as without a
        logo, and none in the footer."""
        scene = self.scenes[index]
        if scene.picture is not None:  # as wide as the zone, or as the room under the logo
            mark = self._mark(scene)
            room = SAFE[1] if mark is None else mark[1][3] + _UNDER
            wide = min(_ROOM,
                       (SAFE[3] - room) * scene.picture.width // scene.picture.height)  # fmt: skip
            fitted = scene.picture.convert("RGBA").resize(
                (wide, round(scene.picture.height * wide / scene.picture.width)),
                Image.Resampling.LANCZOS,
            )
            corners = Image.new("L", fitted.size, 0)
            ImageDraw.Draw(corners).rounded_rectangle((0, 0, *fitted.size), 40, fill=255)
            fitted.putalpha(corners)
            top = (room + SAFE[3] - fitted.height) // 2
            return mark, [_Item(0, "pop", top, fitted.height, picture=fitted)]
        mark = self._mark(scene) if index == 0 else None
        if mark is not None:
            under = mark[1][3] + _UNDER
            most = 150  # the headline's size; smaller only where the logo leaves too little room
            while True:
                found = self._stack(scene, most)
                total = _total(found)
                # a text rises into place from below: the last one must not cross the footer
                limit = _FOOT_Y - (0 if "picture" in found[-1][2] else _RISE)
                if total <= limit - under or most <= 64:
                    break
                most -= 8
            if total <= limit - under:
                top = (under + _FOOT_Y - total) // 2
                return mark, _stacked(found, max(under, min(top, limit - total)))
        most = 150
        while self._has_logo:  # the footer starts higher with a logo in it
            found = self._stack(scene, most)
            total = _total(found)
            limit = _SMALL_TOP - (0 if "picture" in found[-1][2] else _RISE)
            if total <= limit - _MARK_TOP:  # a tall stack moves up, clear of it
                top = _MIDDLE - total // 2
                return None, _stacked(found, max(_MARK_TOP, min(top, limit - total)))
            if most <= 64:  # no room for a logo anywhere: as without one (`_feet`)
                break
            most -= 8  # a smaller headline, as under the big logo
        found = self._stack(scene, 150)
        return None, _stacked(found, _MIDDLE - _total(found) // 2)

    def _stack(self, scene: Scene, most: int) -> list[tuple[int, str, dict]]:
        """What a scene of texts or the card shows: (height, how it comes, the rest)."""
        accent = MOODS.get(scene.mood, MOODS["orange"])[0]
        found: list[tuple[int, str, dict]] = []

        def text(at: int, how: str, said: str, family: str, size: int, fill: str) -> None:
            final = said.replace(COUNT, f"{scene.count:,}") if scene.count is not None else said
            rows = tuple(_wrapped(final, family, size, _W))
            if scene.count is not None and COUNT in said:  # wrapped as the final number is
                rows = _marked(rows, said, f"{scene.count:,}")
            height = round(size * 1.14) * len(rows) + size // 4
            found.append((height, how, {"at": at, "rows": rows, "family": family, "size": size,
                                        "fill": fill, "count": scene.count}))  # fmt: skip

        if scene.kicker:
            text(0, "rise", _upper(scene.kicker), "display", 60, accent)
        if scene.big:
            big = _upper(scene.big)
            final = big.replace(COUNT, f"{scene.count:,}") if scene.count is not None else big
            rows = 2 if scene.card else 4
            # a number comes in with the kicker (#884): no frame of its slide is without it
            number = COUNT in scene.big or re.search(r"\d ?%", scene.big) is not None
            text(0 if number else BEAT if scene.kicker else 4, "pop", big, "display",
                 _size(final, "display", most, rows, 64), TEXT)  # fmt: skip
        if scene.card is not None:
            found.append((620, "pop", {"at": 4 * BEAT, "picture": _card(scene.card, scene.line)}))
        else:
            if scene.line:
                text(3 * BEAT, "rise", scene.line, "bold", 52, SOFT)
            if scene.small:
                text(3 * BEAT + 6, "rise", scene.small, "body", 36, "#8a93a8")
        return found

    def _shown(self, frame: int) -> list[tuple]:
        """Every item in this frame: (item, its rows now, scale in 1/100, see-through in 1/20,
        x shift, y shift)."""
        index, t = self._where(frame)
        scene, shown = self.scenes[index], []
        landed = max((i.at for i in self._items[index] if i.how == "pop"), default=0) + _ENTER
        shake = 0
        if scene.shake and 0 <= t - landed < 10:
            shake = round(12 * (1 - (t - landed) / 10) * math.cos((t - landed) * 2.4))
        for n, item in enumerate(self._items[index]):
            age = t - item.at
            if age < 0:
                continue
            p = min(1.0, (age + 1) / _ENTER)
            rows = item.rows
            if item.count is not None and any(COUNT in row for row in rows):
                up = min(1.0, (age + 1) / _COUNT_FRAMES)
                now = f"{round(item.count * (1 - (1 - up) ** 3)):,}"
                rows = tuple(row.replace(COUNT, now) for row in rows) + (now,)
            if item.how == "pop":
                from_ = 0.9 if item.picture is not None and item.size == 0 and not rows else 0.6
                grown = _back(p) if from_ < 0.9 else 1 - (1 - p) ** 3
                shown.append((n, rows, round(100 * (from_ + (1 - from_) * grown)),
                              min(20, round(40 * p)), shake, 0))  # fmt: skip
            else:
                shown.append((n, rows, 100, round(20 * p), shake, round(_RISE * (1 - p) ** 2)))
        return shown

    def _state(self, frame: int) -> tuple:
        return (self._where(frame)[0], tuple(self._shown(frame)))

    def _sprite(self, index: int, n: int, rows: tuple[str, ...]) -> Image.Image:
        item = self._items[index][n]
        if item.picture is not None:
            return item.picture
        hot = ""
        if item.count is not None and len(rows) > len(item.rows):  # the number, last
            *said, hot = rows
            rows = tuple(said)
        accent = MOODS.get(self.scenes[index].mood, MOODS["orange"])[0]
        counting = bool(hot) and hot != f"{item.count:,}"  # 14 big pictures a number: not kept
        draw = _draw_text if counting else _text
        return draw(rows, item.family, item.size, item.fill, hot, accent)

    def _placed(self, frame: int) -> list[tuple[Image.Image, int, int, int]]:
        """(picture, left, top, see-through in 1/20) for every item, as drawn."""
        index = self._where(frame)[0]
        placed = []
        for n, rows, scale, alpha, dx, dy in self._shown(frame):
            item, sprite = self._items[index][n], self._sprite(index, n, rows)
            if scale != 100:
                sprite = sprite.resize((max(1, sprite.width * scale // 100),
                                        max(1, sprite.height * scale // 100)),
                                       Image.Resampling.BILINEAR)  # fmt: skip
            left = _CX - sprite.width // 2 + dx
            top = item.top + (item.height - sprite.height) // 2 + dy
            placed.append((sprite, left, top, alpha))
        return placed

    def boxes(self, frame: int) -> list[tuple[int, int, int, int]]:
        """Every box drawn in this frame (for the safe-zone test); `logo_boxes` are among
        them."""
        index = self._where(frame)[0]
        found = [(left, top, left + sprite.width, top + sprite.height)
                 for sprite, left, top, _ in self._placed(frame)]  # fmt: skip
        return [*found, _BARS, *self.logo_boxes(frame), *(box for _, box in self._feet[index][:1])]

    def logo_boxes(self, frame: int) -> list[tuple[int, int, int, int]]:
        """Where the user's logo stands in this frame: big on top, or small in the footer."""
        index = self._where(frame)[0]
        mark = self._marks[index]
        return [*([mark[1]] if mark else []), *(box for _, box in self._feet[index][1:])]

    @property
    def _has_logo(self) -> bool:
        return self.logo is not None or self.logo_dark is not None

    @cached_property
    def _said(self) -> Image.Image:
        """The footer's words, cut to what is written: its box is no wider than its letters."""
        said = f"YAPPED {self.year} \u00b7 " if self.year else ""
        said += f"Part {self.part[0]}/{self.part[1]} \u00b7 " if self.part else ""
        said += "made with YAPTRACKER"
        picture = _text((said,), "display", 30, "#8a93a8")
        return picture.crop(picture.getbbox())

    @cached_property
    def _feet(self) -> list[list[_Mark]]:
        """Every scene's footer: its words and, on a scene without the big logo, the small
        logo left of them (#876), the two centred together; each with its box. The share
        picture has a footer of its own: none here."""
        feet: list[list[_Mark]] = []
        for scene, (mark, items) in zip(self.scenes, self._layout, strict=True):
            if scene.picture is not None:
                feet.append([])
                continue
            said = self._said
            low = max(item.top + item.height + (_RISE if item.picture is None else 0)
                      for item in items)  # fmt: skip
            # no small logo next to the big one, and none under a slide too tall for it
            if mark is not None or not self._has_logo or low > _SMALL_TOP:
                left = _CX - said.width // 2
                feet.append([(said, (left, _FOOT_Y, left + said.width, _FOOT_Y + said.height))])
                continue
            bottom = SAFE[3] - _FOOT_UNDER
            # which of the two logos: by the ground about where it will stand
            about = (_CX - (_SMALL_WIDE + _FOOT_GAP + said.width) // 2, bottom - _SMALL_HIGH,
                     _CX - (_FOOT_GAP + said.width - _SMALL_WIDE) // 2, bottom)  # fmt: skip
            chosen = logo_for(self.logo, self.logo_dark, _ground(scene.mood), about)
            assert chosen is not None
            small = video_art.fitted(chosen.convert("RGBA"), _SMALL_HIGH, _SMALL_WIDE, grow=False)
            left = _CX - (small.width + _FOOT_GAP + said.width) // 2
            top = bottom - _SMALL_HIGH + (_SMALL_HIGH - small.height) // 2
            x, y = left + small.width + _FOOT_GAP, bottom - (_SMALL_HIGH + said.height) // 2
            feet.append([(said, (x, y, x + said.width, y + said.height)),
                         (small, (left, top, left + small.width, top + small.height))])  # fmt: skip
        return feet

    @lru_cache(maxsize=4)  # noqa: B019 - a clip lives as long as its dialog
    def _stage(self, index: int) -> Image.Image:
        """The scene's ground with what never moves: the story bars, the footer, the logo."""
        stage = _ground(self.scenes[index].mood).copy()
        draw = ImageDraw.Draw(stage, "RGBA")
        left, top, right, bottom = _BARS
        count, gap = len(self.scenes), 8
        wide = (right - left - gap * (count - 1)) / count
        for n in range(count):
            x = left + n * (wide + gap)
            draw.rounded_rectangle((x, top, x + wide, bottom), 4,
                                   fill=_rgba("#ffffff", 0.9 if n <= index else 0.25))  # fmt: skip
        mark = self._marks[index]
        for picture, box in (*self._feet[index], *([mark] if mark else [])):
            stage.alpha_composite(picture, box[:2])
        return stage

    def image(self, frame: int) -> Image.Image:
        picture = self._stage(self._where(frame)[0]).copy()
        for sprite, left, top, alpha in self._placed(frame):
            if alpha < 20:
                sprite = sprite.copy()
                sprite.putalpha(sprite.getchannel("A").point(lambda v, a=alpha: v * a // 20))
            picture.alpha_composite(sprite, (left, top))
        return picture.convert("RGB")


def _upper(text: str) -> str:
    """IN CAPITALS, but for the number's mark."""
    return text.replace(COUNT, "\x00").upper().replace("\x00", COUNT)


def _marked(rows: tuple[str, ...], said: str, number: str) -> tuple[str, ...]:
    """The wrapped rows with the number swapped back for the mark it counts up at: the same
    word as in `said`, so another equal number in the text stays."""
    at = next(n for n, word in enumerate(said.split()) if COUNT in word)
    out, seen = [], 0
    for row in rows:
        words = row.split()
        if seen <= at < seen + len(words):
            words[at - seen] = words[at - seen].replace(number, COUNT, 1)
        seen += len(words)
        out.append(" ".join(words))
    return tuple(out)


def forget() -> None:
    """Let go of every picture kept for speed (#822): grounds, texts, cards. The dialog calls
    it when it closes; a video takes a few hundred MB of them, and the app runs for days."""
    for kept in (_text, _ground, _card, YappedClip._stage):
        kept.cache_clear()
