"""No answer (#1070): a line I typed sits there alone while a timer runs up to the real wait.
A dust ball rolls by, a bell counts the minutes, then the answer pops in and the timer starts
again under it.

It takes the longest wait of the evening between two typed lines that follow each other in one
match, the first one mine (or my duo's), the second anybody else's. Only the clock is told:
nothing about why nobody typed. The wait is the one between the lines `night` shows.
"""

import math
import random
from collections.abc import Sequence
from functools import lru_cache

from PIL import Image, ImageDraw

from yaptracker import bubbles, video_sound
from yaptracker.clip import Frames
from yaptracker.snaps import _font
from yaptracker.tiktok_lab import Film, Idea, Plan, Say, Take, _draw, _words, plain
from yaptracker.tiktok_lab._draw import FPS, MIDDLE, NIGHT
from yaptracker.video_sound import midi, note

CAPTIONS = ("i can wait", "still here", "take your time")
NOTHING = "No line that evening waited 45 seconds or more and then got an answer."
LEAST_S = 45
LONGEST_LINE = 50  # letters
_HIGHEST = 350  # a bubble
MINE, THEIRS = plain(3), plain(7)
_START, _HOLD, _END = 0.9, 0.4, 2.4  # the bubble pops in; before the timer runs; the new timer
_WAIT = (5.4, 7.0)  # how long the timer runs in the video, whatever the real wait
_MOST_BELLS = 20
_SIGNS = "\u2018\u2019\u201c\u201d\u2026\u2013"
_FLOOR = 1350  # what the dust ball rolls on


def sayable(text: str) -> bool:
    """A voice can say it and the fonts can draw it: no table flip, no icon mark."""
    return bool(_words.spoken(text)) and all(ord(c) < 0x180 or c in _SIGNS for c in text)


def waits(night) -> list[tuple]:
    """(my line, the answer), the longest wait first; my lines before my duo's. Only a wait
    in which really nothing was typed and nothing went unrecorded (`night.quiet`): a line the
    videos never show (flagged, deleted, with a name) was an answer too."""
    found = []
    for match in night.matches:
        lines = night.lines(match=match.id)
        for line, answer in zip(lines, lines[1:], strict=False):
            if (line.own and answer.speaker != line.speaker and answer.ts - line.ts >= LEAST_S
                    and all(sayable(x.text) and len(x.text) <= LONGEST_LINE
                            for x in (line, answer))
                    and night.quiet(line.ts, answer.ts)):  # fmt: skip
                found.append((line, answer))
    return sorted(found, key=lambda pair: (pair[0].speaker, pair[0].ts - pair[1].ts))


def length(seconds: int) -> str:
    """ "80" -> "over 1 minute": whole minutes that really passed, never rounded up, and
    "over" when the timer will show more (1:20 under a hook saying "1 minute" looked wrong)."""
    if seconds < 60:
        return f"{seconds} second{'s' * (seconds != 1)}"
    count = seconds // 60
    return f"{'over ' * (seconds % 60 > 0)}{count} minute{'s' * (count != 1)}"


def clock(seconds: float) -> str:
    return f"{int(seconds) // 60}:{int(seconds) % 60:02d}"


def plan(night, pick: int) -> Plan | None:
    found = waits(night)
    if not found:
        return None
    line, answer = found[pick % len(found)]
    waited = int(answer.ts - line.ts)
    who = "I" if line.who == "me" else "My duo"
    hook = f"{who} typed this in Overwatch. The answer took {length(waited)}."
    says = (Say(line.text, MINE), Say(answer.text, THEIRS))
    return Plan(hook, CAPTIONS[(int(line.ts) + pick) % len(CAPTIONS)], says,
                lambda takes: film(hook, line, answer, waited, takes),
                score=1.1 + min(waited / 1000, 0.3), mood="chaotic")  # fmt: skip


def _low(made: Image.Image) -> Image.Image:
    """A bubble with many rows, made smaller so both fit over the timer."""
    size = min(1.0, _HIGHEST / made.height)
    return made if size == 1 else made.resize((round(made.width * size), _HIGHEST),
                                              Image.Resampling.LANCZOS)  # fmt: skip


@lru_cache(maxsize=1)
def _dust() -> Image.Image:
    """A ball of dust: loops of thread, the same every time."""
    rng, size = random.Random(7), 170
    picture = Image.new("RGBA", (size, size))
    draw = ImageDraw.Draw(picture)
    for _ in range(46):
        wide, high = rng.uniform(40, 130), rng.uniform(40, 130)
        x, y = rng.uniform(12, size - 12 - wide), rng.uniform(12, size - 12 - high)
        start = rng.uniform(0, 360)
        shade = rng.choice(("#b9a58a", "#8f7f6c", "#d6c6ab", "#75685a"))
        draw.arc((x, y, x + wide, y + high), start, start + rng.uniform(120, 300), shade, 4)
    return picture


def _digits(text: str, colour: str, size: int = 230) -> Image.Image:
    """The timer, every digit in a place of its own so nothing jumps."""
    font = _font("barlow-condensed-800-italic-latin.woff2", size // 2)
    cells = [size * (0.3 if sign == ":" else 0.48) for sign in text]
    picture = Image.new("RGBA", (round(sum(cells)) + 40, size + 20))
    draw, x = ImageDraw.Draw(picture), 20.0
    for sign, wide in zip(text, cells, strict=True):
        draw.text((x + wide / 2, size / 2 + 10), sign, fill=colour, font=font, anchor="mm")
        x += wide
    return picture


class NoAnswer(Frames):
    def __init__(self, hook: str, line, answer, waited: int, at: Sequence[float],
                 seconds: float) -> None:  # fmt: skip
        self.frames, self.waited = round(seconds * FPS), waited
        self.runs_at, self.answered = at
        self._ground = _draw.ground(NIGHT, 3)
        self._hook = _draw.title(hook, 100, NIGHT.text)
        self._line, self._answer = (_low(_draw.bubble(x.who, x.text, NIGHT, _draw.ROOM, x.over))
                                    for x in (line, answer))  # fmt: skip

    def _state(self, frame: int) -> tuple:
        return (frame,)  # it breathes all the time

    def behind(self, frame: int) -> Image.Image:
        return self._ground

    def shows(self, t: float) -> str:
        """What the timer says at `t`; "" before it runs."""
        if t < self.runs_at:
            return ""
        if t >= self.answered:
            return clock(t - self.answered)
        return clock(self.waited * (t - self.runs_at) / (self.answered - self.runs_at))

    def image(self, frame: int) -> Image.Image:
        t, picture = frame / FPS, self._ground.copy()
        breath, sway = 1 + 0.012 * math.sin(t * 2.1), _draw.wobble(t, 1.1, 6)
        over = _draw.ease((t - self.answered) / 0.35) if t >= self.answered else 0.0
        _draw.put(picture, self._hook, MIDDLE, 420, breath, 1 - over)
        if t >= _START:
            size = bubbles.pop(int((t - _START) * FPS)) * breath
            _draw.put(picture, self._line, MIDDLE + sway, 815 - 415 * over, size)
        if t >= self.answered:
            size = bubbles.pop(int((t - self.answered) * FPS)) * breath
            _draw.put(picture, self._answer, MIDDLE - sway, 800, size)
        if says := self.shows(t):
            colour = NIGHT.accent if t < self.answered else NIGHT.text
            _draw.put(picture, _digits(says, colour), MIDDLE, 1130 + 20 * over, breath)
        self._roll(picture, t)
        return picture

    def _roll(self, picture: Image.Image, t: float) -> None:
        """The dust ball, from one side to the other while nobody types."""
        way = (t - self.runs_at) / (self.answered - self.runs_at)
        if not 0 < way < 1:
            return
        left, right = _draw.MIDDLE - 330, _draw.MIDDLE + 330
        x = left + (right - left) * way
        hop = 46 * abs(math.sin(way * math.pi * 5)) * (1 - 0.5 * way)
        ball = _dust().rotate(-way * 900, Image.Resampling.BICUBIC)
        shown = min(1.0, way * 10, (1 - way) * 10)
        _draw.put(picture, ball, x, _FLOOR - hop, 1.0, shown)


def bells(waited: int) -> list[int]:
    """The seconds of the real wait a bell rings at: every full minute, every 10 seconds of a
    short one; fewer when the wait is very long."""
    step = 60 if waited >= 120 else 10
    step *= max(1, math.ceil(waited / step / _MOST_BELLS))
    return list(range(step, waited + 1, step))


def film(hook: str, line, answer, waited: int, takes: Sequence[Take]) -> Film:
    runs_at = _START + takes[0].seconds + _HOLD
    wait = min(_WAIT[1], max(_WAIT[0], 5.0 + waited / 120))
    answered = math.ceil((runs_at + wait) * FPS) / FPS
    seconds = round((answered + max(_END, takes[1].seconds + 1.2)) * FPS) / FPS
    mix = video_sound.Mix(seconds)
    mix.add(_START, video_sound.pop(), 0.8)
    mix.add(answered, video_sound.pop(), 1.0)
    for at, take in ((_START + 0.1, takes[0]), (answered + 0.15, takes[1])):
        if take.sound is not None:
            mix.add(at, take.sound, kind="voice")
    for n, second in enumerate(bells(waited)):
        tone = (76, 79, 74, 72)[n % 4]
        mix.add(runs_at + (answered - runs_at) * second / waited, note(midi(tone), 1.4), 0.3)
    for tick in range(int((answered - runs_at) / 0.5)):
        mix.add(runs_at + tick * 0.5, note(midi(88 - 5 * (tick % 2)), 0.12, "pluck"), 0.1, "music")
    for n, start in enumerate(range(0, int(seconds) + 1, 4)):
        for tone in ((45, 52), (43, 50))[n % 2]:
            mix.add(start, note(midi(tone), 4.4, "pad"), 0.16, "music")
    return Film(NoAnswer(hook, line, answer, waited, (runs_at, answered), seconds), mix)


IDEA = Idea(
    "noanswer",
    "No answer",
    "A line you or your duo typed waits alone while a timer runs. Then the answer pops in. "
    "Nothing is sent.",
    plan,
    nothing=NOTHING,
    order=30,
)
