"""Slug diary, read aloud (#1064): the slug from the Silly Lab (#912) reads one or two pages of
her diary. Paper with lines, the words appear as she says them, the line she quotes pops in as
a bubble, her mouth follows her voice, she blinks and sways. A series: every video says which
page of her diary it is, and older evenings can be picked.

No AI request here: she reads what she wrote that evening (`slug.json`). A page is only used
when every line it quotes is one the lab may show (`night.lines`: no names, no flagged or
deleted line, no Nope player). Her voice is `SLUG`, always; the pick under More is remembered.
"""

import math
import re
from collections.abc import Sequence
from dataclasses import dataclass

from PIL import Image, ImageDraw

from yaptracker import bubbles, video_sound
from yaptracker.clip import HEIGHT, WIDTH, Frames
from yaptracker.tiktok_lab import SLUG, Film, Idea, Plan, Say, Take, Voice, _draw, _state, character
from yaptracker.tiktok_lab._draw import FPS, MIDDLE, NIGHT
from yaptracker.video_sound import midi, note

HOOK = "a slug lives in my Overwatch chat log"
SUB = "she writes a diary"
CAPTIONS = (
    "a slug lives in my overwatch chat log and she has opinions",
    "the slug read the chat again",
    "nobody asked the slug. the slug answered anyway",
)
NOTHING = "she has written nothing tonight."
LONGEST_S, ROOM_S = 20.0, 16.5  # a video; what the pages may take of it
VOICES: dict[str, Voice] = {  # under More; "Slug" is hers
    "Slug": SLUG,
    "Softer": Voice("Softer", ((2, 0.6), (4, 0.4)), pitch=1.06, speed=0.9),
    "Tiny": Voice("Tiny", ((4, 0.6), (2, 0.4)), pitch=1.22, speed=0.98),
    "Healer": character(16),
    "Ghost": character(14),
}
CHOICE = "slug_voice"
TRY_IT = "dear diary. i ate a leaf. it was a good leaf."
_QUOTE = re.compile(r"[\"\u201c]([^\"\u201c\u201d]+)[\"\u201d]")
_MARKS = re.compile(r"[\"\u201c\u201d]")
_SENTENCE = re.compile(r"(?<=[.!?])\s+")
_PAPER, _LINE, _MARGIN, _INK, _GREEN = "#f6eedb", "#d9cdb0", "#e7a6b0", "#4a3b52", "#a9c47f"
_SHEET = (_draw.EDGE, 800)  # as wide as the safe zone lets it be around the middle
_ROW, _TOP, _LEFT, _TEXT_ROOM = 88, 60, 140, 610
_BUBBLE = 0.78  # a quote's bubble on the paper
_START, _GAP, _PAGE_GAP, _END = 1.0, 0.32, 0.8, 1.6
_MELODY = (72, 76, 79, 76, 74, 77, 81, 77, 71, 74, 79, 74, 72, 76, 79, 84)
_CHORDS = ((48, 55, 64), (53, 57, 65), (55, 59, 62), (48, 55, 64))
_BEAT = 0.6


def voice() -> Voice:
    """Hers, or the one picked under More."""
    return VOICES.get(_state.choice(CHOICE, "Slug"), SLUG)


@dataclass(frozen=True)
class Part:
    text: str
    who: str = ""  # "" she says it herself; else whose line she quotes: "me", "my duo", "somebody"
    label: str = ""  # what she calls them: "the big one"
    page: int = 0  # the page's number in her diary
    first: bool = False  # the first part of a page


def _who(lead: str) -> str:
    low = lead.lower()
    if "other big one" in low:
        return "my duo"
    return "me" if "big one" in low else "somebody"


def parts(text: str, page: int) -> list[Part]:
    """A page as she reads it: her own sentences, and each quoted line as a part of its own,
    with "... typed:" before it."""
    found, at = [], 0
    for quote in _QUOTE.finditer(text):
        before = text[at : quote.start()].strip()
        sentences = [s for s in _SENTENCE.split(before) if s.strip(" .,")]
        lead = sentences.pop() if sentences and not re.search(r"[.!?]$", sentences[-1]) else ""
        found += [Part(sentence.strip(), page=page) for sentence in sentences]
        if lead:
            found.append(Part(lead.strip(" ,:") + ":", page=page))
        label = re.sub(r"\s*typed$", "", lead.strip(" ,:"), flags=re.IGNORECASE)
        label = re.sub(r"^(later|then|and|but)[, ]+", "", label, flags=re.IGNORECASE)
        found.append(Part(quote.group(1).strip(), _who(lead), label if lead else "", page))
        at = quote.end()
    rest = text[at:].lstrip(" .,;:")
    found += [Part(s.strip(), page=page) for s in _SENTENCE.split(rest) if s.strip(" .,")]
    if found:
        found[0] = Part(found[0].text, found[0].who, found[0].label, page, first=True)
    return found


def _plain(text: str) -> str:
    """A line as it is compared: small letters, single spaces, no dots at its end."""
    return " ".join(text.casefold().split()).rstrip(".\u2026 ")


def usable(page: dict, night) -> list[Part] | None:
    """The page's parts, or None when it may not be in a video: a name in it, or a quoted line
    the lab doesn't show (flagged, deleted, with a name, a Nope player's, about the result)."""
    text = str(page.get("text") or "")
    if not text.strip() or not night.names_nobody_here(text):
        return None
    if _MARKS.sub("", _QUOTE.sub("", text)) != _QUOTE.sub("", text):
        return None  # a quote mark without its partner: a page cut inside a quoted line
    made = parts(text, int(page.get("page") or 0))
    shown = {_plain(line.text) for line in night.lines(match=page.get("match"))}
    for part in made:
        if part.who and (not _plain(part.text) or _plain(part.text) not in shown):
            return None  # she quotes the whole line; a part of another line proves nothing
    return made or None


def _seconds(made: Sequence[Part]) -> float:
    return sum(0.35 + 0.075 * len(part.text) + _GAP for part in made)


def _cut(made: list[Part], room: float) -> list[Part]:
    """A long page loses sentences from its end, never the line she quotes or what she makes
    of it (the sentence after it)."""
    keep = max((n + 2 for n, part in enumerate(made) if part.who), default=2)
    while len(made) > keep and _seconds(made) > room:
        made = made[:-1]
    return made


def plan(night, pick: int) -> Plan | None:
    pages = [made for page in night.slug_pages() if (made := usable(page, night))]
    if not pages:
        return None
    # pages that quote somebody first; `pick` takes the next one
    pages.sort(key=lambda made: not any(part.who for part in made))
    first = _cut(pages[pick % len(pages)], ROOM_S)
    script = list(first)
    for other in pages[pick % len(pages) + 1 :] + pages[: pick % len(pages)]:
        if _seconds(script) + _seconds(other) <= ROOM_S and len(script) + len(other) <= 9:
            script += other
            break
    spoken = voice()
    says = tuple(Say(part.text, spoken) for part in script)
    numbers = sorted({part.page for part in script})
    sub = f"{SUB} \u00b7 page {' and '.join(str(n) for n in numbers)}"
    quoting = any(part.who for part in script)
    return Plan(HOOK, CAPTIONS[(numbers[0] + pick) % len(CAPTIONS)], says,
                lambda takes: film(script, takes, sub),
                shown=(sub, *(part.label for part in script if part.label)),
                score=3.0 if quoting else 1.5, mood="wholesome")  # fmt: skip


@dataclass(frozen=True)
class _Row:
    part: Part
    start: float
    end: float
    sheet: int  # which sheet of paper it is on
    top: int  # on its sheet
    high: int
    rows: tuple[str, ...] = ()
    bubble: Image.Image | None = None


def _laid_out(script: Sequence[Part], takes: Sequence[Take]) -> tuple[list[_Row], float]:
    """Where and when every part appears. A new page of her diary, or a full sheet, starts a
    new sheet of paper."""
    font = _draw.body(58)
    rows: list[_Row] = []
    t, sheet, top = _START, 0, _TOP
    for n, (part, take) in enumerate(zip(script, takes, strict=True)):
        if part.who:
            picture = _draw.bubble(part.who, part.text, NIGHT, _draw.ROOM, part.label,
                                   big=len(part.text) < 20)  # fmt: skip
            size = (round(picture.width * _BUBBLE), round(picture.height * _BUBBLE))
            picture = picture.resize(size, Image.Resampling.LANCZOS)
            high, lines = picture.height + 18, ()
        else:
            lines = tuple(_draw.wrapped(part.text, font, _TEXT_ROOM))
            picture, high = None, _ROW * len(lines)
        if n and (part.first or top + high > _SHEET[1] - 30):
            t += _PAGE_GAP - _GAP if part.first else 0
            sheet, top = sheet + 1, _TOP
        rows.append(_Row(part, t, t + take.seconds, sheet, top, high, lines, picture))
        top += high
        t += take.seconds + _GAP
    return rows, t - _GAP + _END


def slug_picture(mouth: float = 0.0, blink: bool = False, size: int = 6) -> Image.Image:
    """Her, drawn: the Silly Lab's slug (silly/slug.py) with a mouth that opens."""
    k = size * 2

    def at(points):
        return [(x * k + k, y * k + 5.5 * k) for x, y in points]

    def curve(start, control, end, steps=24):
        return [tuple((1 - u) ** 2 * start[i] + 2 * u * (1 - u) * control[i] + u * u * end[i]
                      for i in (0, 1)) for u in (n / steps for n in range(steps + 1))]  # fmt: skip

    picture = Image.new("RGBA", (76 * k, 42 * k))
    draw = ImageDraw.Draw(picture)
    for stalk in (((58, 7), (55, -2)), ((64, 7), (69, -2))):
        line = at(stalk)
        draw.line(line, fill=_GREEN, width=round(2.4 * k))
        x, y = line[-1]
        top = math.ceil(y - 2.6 * k)  # rounded up: the eye keeps the shape it had
        draw.ellipse((x - 2.6 * k, top, x + 2.6 * k, y + 2.6 * k), fill=_GREEN)
        if blink:
            draw.line((x - 1.6 * k, y, x + 1.6 * k, y), fill="#26301a", width=max(1, k // 2))
        else:
            draw.ellipse((x - 1.5 * k, y - 1.5 * k, x + 1.5 * k, y + 1.5 * k), fill="#26301a")
            draw.ellipse((x, y - 1.1 * k, x + 0.9 * k, y - 0.2 * k), fill="white")
    body = [*curve((2, 31), (14, 12), (36, 13)), *curve((36, 13), (48, 14), (51, 9)),
            *curve((51, 9), (57, 2), (65, 8)), *curve((65, 8), (72, 15), (66, 24)),
            *curve((66, 24), (62, 31), (50, 31))]  # fmt: skip
    draw.polygon(at(body), fill=_GREEN)
    draw.line(at(curve((14, 27), (28, 18), (44, 21))), fill="#7f9a58", width=3 * k, joint="curve")
    x, y, open_ = 63 * k, 22.5 * k, (0.7 + 2.6 * max(0.0, min(1.0, mouth))) * k
    draw.ellipse((x - 2.6 * k, y - open_, x + 2.6 * k, y + open_), fill="#4a2f3a")
    draw.ellipse((55 * k, 20 * k, 58.5 * k, 22.5 * k), fill=_MARGIN)
    return picture.resize((picture.width // 2, picture.height // 2), Image.Resampling.LANCZOS)


class Diary(Frames):
    def __init__(self, rows: list[_Row], seconds: float, sub: str, mouth: list[float]) -> None:
        self.rows, self.frames = rows, round(seconds * FPS)
        self._mouth = mouth
        self._hook = _draw.title(HOOK, 94, "#ffffff")  # two rows in the room there is
        self._sub = _draw.title(sub, 64, _GREEN)
        self._ground = _draw.ground(NIGHT, 3)
        self._font = _draw.body(58)
        self._small = _draw.body(34, 700)
        self._slugs: dict[tuple[int, bool], Image.Image] = {}

    def _state(self, frame: int) -> tuple:
        return (frame,)  # she sways all the time

    def _paper(self, sheet: int, t: float) -> Image.Image:
        paper = _draw.card(_SHEET, 36, _PAPER)
        draw = ImageDraw.Draw(paper)
        for y in range(150, _SHEET[1] - 10, 92):
            draw.line((50, y, _SHEET[0] - 50, y), fill=_LINE, width=3)
        draw.line((110, 20, 110, _SHEET[1] - 20), fill=_MARGIN, width=3)
        mine = [row for row in self.rows if row.sheet == sheet]
        number = f"page {mine[0].part.page}" if mine and mine[0].part.page else ""
        draw.text((_SHEET[0] - 40 - self._small.getlength(number), 16), number, font=self._small,
                  fill="#b9a98c")  # fmt: skip
        for row in mine:
            if t < row.start:
                break
            if row.bubble is not None:
                size = bubbles.pop(int((t - row.start) * FPS))
                grown = row.bubble if size == 1 else row.bubble.resize(
                    (round(row.bubble.width * size), round(row.bubble.height * size)))  # fmt: skip
                left = 125 + (row.bubble.width - grown.width) // 2
                paper.alpha_composite(
                    grown, (left, row.top + (row.bubble.height - grown.height) // 2)
                )
                continue
            said = min(1.0, (t - row.start) / max(0.2, row.end - row.start))
            letters = math.ceil(len(row.part.text) * said)
            for n, words in enumerate(row.rows):
                at = (_LEFT, row.top + n * _ROW)
                draw.text(at, words[:letters], font=self._font, fill=_INK)
                letters = max(0, letters - len(words) - 1)
        return paper

    def image(self, frame: int) -> Image.Image:
        t = frame / FPS
        picture = self._ground.copy()
        _draw.put(picture, self._hook, MIDDLE, 330)
        _draw.put(picture, self._sub, MIDDLE, 480)
        now = max((row for row in self.rows if row.start <= t), key=lambda row: row.start,
                  default=self.rows[0])  # fmt: skip
        first = next(row for row in self.rows if row.sheet == now.sheet)
        since = t - (first.start - 0.35 if now.sheet else 0.0)
        slide = 1000 * (1 - _draw.ease(since / 0.5)) if since < 0.5 else 0
        _draw.put(picture, self._paper(now.sheet, t), MIDDLE, 950 + slide)
        mouth = self._mouth[frame] if frame < len(self._mouth) else 0.0
        key = (round(mouth * 6), (t % 2.7) < 0.12)
        if key not in self._slugs:
            self._slugs[key] = slug_picture(key[0] / 6, key[1])
        _draw.put(picture, self._slugs[key], 640 + _draw.wobble(t), 1362 - 8 * mouth)
        return picture


def film(script: Sequence[Part], takes: Sequence[Take], sub: str) -> Film:
    rows, seconds = _laid_out(script, takes)
    seconds = round(seconds * FPS) / FPS
    mix = video_sound.Mix(seconds)
    for row, take in zip(rows, takes, strict=True):
        if take.sound is not None:
            mix.add(row.start, take.sound, kind="voice")
        if row.part.who:
            mix.add(row.start, video_sound.pop(), 0.35)
    for beat in range(int(seconds / _BEAT)):  # a lullaby, plucked
        mix.add(beat * _BEAT, note(midi(_MELODY[beat % 16]), 0.9, "pluck"), 0.13, "music")
    for bar in range(int(seconds / (4 * _BEAT)) + 1):
        for tone in _CHORDS[bar % 4]:
            mix.add(bar * 4 * _BEAT, note(midi(tone), 2.6, "pad"), 0.10, "music")
    return Film(Diary(rows, seconds, sub, mix.loudness(FPS)), mix)


def more(ui) -> None:
    """Under More: her voice. "Slug" is hers; another pick is remembered for all her videos."""
    from yaptracker.tiktok_lab import _voice_try

    _voice_try.chooser(ui, VOICES, CHOICE, "Slug", TRY_IT, "Her voice")


IDEA = Idea(
    "slug",
    "Slug diary, read aloud",
    "The slug reads a page of her diary. Needs the Slug diary (Experimental) to have written "
    "one that evening. Nothing is sent.",
    plan,
    nothing=NOTHING,
    order=10,
    more=more,
    labels=False,
)
assert WIDTH == 1080 and HEIGHT == 1920
