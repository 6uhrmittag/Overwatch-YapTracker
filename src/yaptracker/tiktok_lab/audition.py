"""The audition (#1072): one short line I typed gets an audition. It lies on the desk as a
script, then three of the app's own character voices step into the spotlight and say it, each
in its own colour, each sent off with "Next." The fourth hears "We'll call you." before it can
speak. Then the desk again, so the video loops.

The line is one of mine or my duo's, 2 to 24 letters; the shortest comes first. The characters
are the ones of Read chat aloud (`voice/characters.py`): made on the PC, nobody is imitated.
"""

import math
from collections.abc import Sequence

from PIL import Image, ImageDraw, ImageFilter

from yaptracker import bubbles, video_sound
from yaptracker.clip import HEIGHT, WIDTH, Frames
from yaptracker.tiktok_lab import (
    Film,
    Idea,
    Plan,
    Say,
    Take,
    Voice,
    _draw,
    _words,
    character,
    plain,
)
from yaptracker.tiktok_lab._draw import FPS, MIDDLE
from yaptracker.video_sound import midi, note

HOOK = "Auditions for one Overwatch chat line"
CAPTIONS = ("who gets the part", "the role is still open", "we saw many great voices today")
NOTHING = "No short line of yours or your duo's to audition for that evening."
SHORTEST, LONGEST = 2, 24  # letters
NEXT, CALL = "Next.", "We'll call you."
JUDGE = plain(5)
# (character, colour): three that differ a lot stand next to each other
CAST = ((10, "#7fa8ff"), (11, "#9be564"), (14, "#e3d8ff"), (12, "#ffc24b"),
        (16, "#ff9ecb"), (13, "#ff8a5c"), (15, "#5fe0d0"))  # fmt: skip
_SIGNS = "\u2018\u2019\u201c\u201d\u2026\u2013"
_STAGE, _LIGHT, _PAPER, _INK, _WOOD = "#1d1530", "#4d3d70", "#f6eedb", "#3b2f45", "#8a5a3c"
_DESK, _WALK, _BREATH, _CARD, _OFF = 2.4, 0.55, 0.15, 0.55, 0.3
_CALLED, _AGAIN = 1.2, 1.6  # how long "We'll call you." and the desk at the end stay
_CARD_Y, _BLOB_Y = 560, 1050


def usable(text: str) -> bool:
    """2 to 24 letters that a voice can say and the fonts can draw."""
    return (SHORTEST <= len(text) <= LONGEST and any(c.isalpha() for c in text)
            and bool(_words.spoken(text))
            and all(ord(c) < 0x180 or c in _SIGNS for c in text))  # fmt: skip


def scripts(night) -> list:
    """The evening's lines to audition for, the shortest first, each text once."""
    found: dict[str, object] = {}
    for line in sorted(night.lines(own=True), key=lambda x: (len(x.text), x.speaker, x.ts)):
        if usable(line.text):
            found.setdefault(line.text.casefold(), line)
    return list(found.values())


def cast(pick: int) -> list[tuple[Voice, str]]:
    """Four characters and their colours, others for "Another one"."""
    return [(character(number), colour)
            for number, colour in (CAST[(4 * pick + n) % len(CAST)] for n in range(4))]  # fmt: skip


def plan(night, pick: int) -> Plan | None:
    found = scripts(night)
    if not found:
        return None
    line = found[pick % len(found)]
    four = cast(pick)
    says = [Say(CALL, JUDGE), Say(NEXT, JUDGE), *(Say(line.text, voice) for voice, _ in four[:3])]
    return Plan(HOOK, CAPTIONS[(int(line.ts) + pick) % len(CAPTIONS)], tuple(says),
                lambda takes: film(line, four, takes),
                shown=(f"{line.label}:", *(voice.name for voice, _ in four)),
                score=1.2, mood="chaotic",
                house=tuple(voice.name for voice, _ in four))  # fmt: skip


def _stage() -> Image.Image:
    """The dark stage with a cone of light and its circle on the floor."""
    small = Image.new("L", (WIDTH // 4, HEIGHT // 4))
    draw, x = ImageDraw.Draw(small), MIDDLE // 4
    draw.polygon(((x - 12, 0), (x + 12, 0), (x + 88, 300), (x - 88, 300)), fill=110)
    draw.ellipse((x - 92, 276, x + 92, 324), fill=230)
    light = small.filter(ImageFilter.GaussianBlur(4)).resize((WIDTH, HEIGHT))
    return Image.composite(Image.new("RGB", light.size, _LIGHT),
                           Image.new("RGB", light.size, _STAGE), light)  # fmt: skip


def _paper(rows: Sequence[tuple[str, int, str]], wide: int, colour: str = _PAPER) -> Image.Image:
    """A card with centred display text: (text, size, colour) one under the other."""
    made = [_draw.title(text, size, ink, wide - 80) for text, size, ink in rows]
    high = sum(picture.height + 14 for picture in made) + 66
    out, y = _draw.card((wide, high), 28, colour), 36
    for picture in made:
        out.alpha_composite(picture, ((wide - picture.width) // 2, y))
        y += picture.height + 14
    return out


def _desk() -> Image.Image:
    """The judge's desk: a top, a front and a bell."""
    out = Image.new("RGBA", (_draw.ROOM, 300))  # as wide as the safe zone has room for
    draw = ImageDraw.Draw(out)
    draw.rounded_rectangle((40, 110, 759, 299), 18, fill="#6b442d")
    draw.rounded_rectangle((0, 80, 799, 136), 18, fill=_WOOD)
    draw.pieslice((590, 24, 710, 144), 180, 360, fill="#ffc24b")
    draw.rounded_rectangle((578, 76, 722, 90), 6, fill="#d99a2b")
    draw.ellipse((640, 6, 660, 26), fill="#ffc24b")
    return out


def _blob(colour: str, mouth: float, blink: bool, squash: float) -> Image.Image:
    """An actor: a round body, two eyes and a mouth that opens with the voice."""
    out = Image.new("RGBA", (340, 380))
    draw = ImageDraw.Draw(out)
    top = 40 + 26 * squash
    wide = 130 + 12 * squash
    draw.ellipse((170 - wide, top, 170 + wide, 370), fill=colour)
    draw.rounded_rectangle((170 - wide, (top + 370) / 2, 170 + wide, 374), 60, fill=colour)
    for x in (122, 218):
        if blink:
            draw.line((x - 18, top + 122, x + 18, top + 122), fill=_INK, width=9)
        else:
            draw.ellipse((x - 21, top + 98, x + 21, top + 144), fill="#ffffff")
            draw.ellipse((x - 10, top + 110, x + 12, top + 136), fill=_INK)
    high = 5 + 34 * mouth
    draw.ellipse((170 - 30 - 8 * mouth, top + 196 - high, 170 + 30 + 8 * mouth, top + 196 + high),
                 fill=_INK)  # fmt: skip
    return out


class Try:
    """One actor's turn, in seconds: walks on, speaks (never, for the fourth), gets the card
    and walks off."""

    def __init__(self, start: float, speaks: float | None, carded: float, leaves: float,
                 ends: float) -> None:  # fmt: skip
        self.start, self.speaks, self.carded = start, speaks, carded
        self.leaves, self.ends = leaves, ends


class Audition(Frames):
    def __init__(self, line, four: Sequence[tuple[Voice, str]], tries: Sequence[Try],
                 loud: Sequence[float], seconds: float) -> None:  # fmt: skip
        self.frames, self.tries, self._loud = round(seconds * FPS), list(tries), loud
        self._colours = [colour for _, colour in four]
        self._stage = _stage()
        self._hook = _draw.title(HOOK, 118, "#ffffff", 800)
        self._script = _paper(((f"{line.label}:", 60, "#a06a3f"), (line.text, 104, _INK)), 700)
        self._desk = _desk()
        self._lines = [_draw.title(line.text, 128, colour, 780) for _, colour in four]
        self._names = [_draw.title(voice.name, 58, colour) for voice, colour in four]
        self._next = _paper(((NEXT, 150, _INK),), 480)
        self._call = _paper(((CALL, 128, "#ffffff"),), 720, "#d9483b")

    def _state(self, frame: int) -> tuple:
        return (frame,)  # an actor sways, the script on the desk too

    def behind(self, frame: int) -> Image.Image:
        return self._stage

    def image(self, frame: int) -> Image.Image:
        t, picture = frame / FPS, self._stage.copy()
        now = next((n for n, turn in enumerate(self.tries) if turn.start <= t < turn.ends), None)
        if now is None:
            self._at_the_desk(picture, t if t < self.tries[0].start else t - self.tries[-1].ends)
        else:
            self._turn(picture, now, t, frame)
        return picture

    def _at_the_desk(self, picture: Image.Image, t: float) -> None:
        _draw.put(picture, self._hook, MIDDLE, 430, 1 + 0.012 * math.sin(t * 2))
        _draw.put(picture, self._desk, MIDDLE, 1230)
        turned = self._script.rotate(2.5 * math.sin(t * 1.6), Image.Resampling.BICUBIC, expand=True)
        _draw.put(picture, turned, MIDDLE, 890 + _draw.wobble(t, 2.2, 6))

    def _turn(self, picture: Image.Image, n: int, t: float, frame: int) -> None:
        turn = self.tries[n]
        # The line they audition for stays in sight, small, for whoever joins late or muted.
        _draw.put(picture, self._script, MIDDLE, 222 + self._script.height / 4, 0.5, 0.92)
        on = _draw.ease((t - turn.start) / _WALK)
        off = _draw.ease((t - turn.leaves) / (turn.ends - turn.leaves)) if t > turn.leaves else 0.0
        x = MIDDLE - 220 * (1 - on) + 220 * off
        shown = min(1.0, (t - turn.start) * 6 + 0.1) * (1 - off)
        carded = t >= turn.carded
        speaking = turn.speaks is not None and turn.speaks <= t < turn.carded
        mouth = self._loud[min(frame, len(self._loud) - 1)] if speaking and self._loud else 0.0
        if speaking and not mouth:
            mouth = 0.25 + 0.25 * math.sin(t * 22)  # no voice on this PC: it still talks
        if n == 3 and carded:
            mouth = 0.7  # it had just opened it
        squash = 0.5 + 0.5 * math.sin(t * (9 if t < turn.start + _WALK else 3))
        blob = _blob(self._colours[n], mouth, frame % 80 < 4, squash)
        _draw.put(picture, blob, x, _BLOB_Y, 1.0, shown)
        _draw.put(picture, self._names[n], MIDDLE, 1310, 1.0, shown)
        if speaking:
            size = bubbles.pop(int((t - turn.speaks) * FPS))
            _draw.put(picture, self._lines[n], MIDDLE + _draw.wobble(t, 4, 5), _CARD_Y, size)
        elif carded:
            card, step = (self._call if n == 3 else self._next), int((t - turn.carded) * FPS)
            size = bubbles.punch(step) if n == 3 else bubbles.pop(step)
            shake = 10 * math.sin(t * 80) * max(0.0, 1 - step / 9) if n == 3 else 0.0
            _draw.put(picture, card, MIDDLE + shake, _CARD_Y, size)


def film(line, four: Sequence[tuple[Voice, str]], takes: Sequence[Take]) -> Film:
    call, after, *spoken = takes
    tries, t = [], _DESK
    for take in spoken:
        speaks = t + _WALK + _BREATH
        carded = speaks + take.seconds + _BREATH
        leaves = carded + max(_CARD, after.seconds)
        tries.append(Try(t, speaks, carded, leaves, leaves + _OFF))
        t = leaves + _OFF
    carded = t + _WALK + 0.35
    leaves = carded + max(_CALLED, call.seconds + 0.2)
    tries.append(Try(t, None, carded, leaves, leaves + _OFF))
    seconds = round((leaves + _OFF + _AGAIN) * FPS) / FPS
    mix = video_sound.Mix(seconds)
    for n, turn in enumerate(tries):
        mix.add(turn.start, note(midi((60, 64, 67, 72)[n]), 0.6, "pluck"), 0.4)
        last = n == 3
        mix.add(turn.carded, video_sound.crash() if last else video_sound.pop(), 0.8)
        said = call if last else after
        if said.sound is not None:
            mix.add(turn.carded + 0.05, said.sound, kind="voice")
        if not last and spoken[n].sound is not None:
            mix.add(turn.speaks, spoken[n].sound, kind="voice")
    for bar in range(int(seconds / 4) + 1):
        for tone in ((48, 55, 64), (45, 52, 60))[bar % 2]:
            mix.add(bar * 4, note(midi(tone), 4.4, "pad"), 0.13, "music")
    return Film(Audition(line, four, tries, mix.loudness(FPS), seconds), mix)


IDEA = Idea(
    "audition",
    "The audition",
    "One short line you or your duo typed gets an audition. Three characters try it, one "
    "never gets to. Nothing is sent.",
    plan,
    nothing=NOTHING,
    order=50,
)
