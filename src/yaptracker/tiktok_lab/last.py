"""The last thing typed (#1064, the kittens' idea): the clock runs up to the moment of the
evening's last line you typed, the line pops in and is read, and then "and the first thing
was" shows how the evening began. One evening, two lines, two times: it works on the most
boring evening there is, and the end leads back to the start.

Only own lines (pick 0: mine; "Another one": my duo's), never a result, nothing is sent.
"""

import math
from collections.abc import Sequence
from datetime import datetime

from PIL import Image

from yaptracker import bubbles, video_sound
from yaptracker.clip import Frames
from yaptracker.tiktok_lab import Film, Idea, Plan, Say, Take, _draw, _night, _words, plain
from yaptracker.tiktok_lab._draw import FPS, MIDDLE, NIGHT
from yaptracker.video_sound import midi, note

NOTHING = "Fewer than two typed lines of yours that evening. It needs a first and a last one."
FIRST = "and the first thing was"
CAPTIONS = ("how it ended vs how it started", "the evening in two lines", "famous last words")
LONGEST = 36  # letters: both bubbles and both times fit the screen
VOICE = {"me": plain(4), "my duo": plain(6)}
_ROLL_S, _POP, _GAP, _END = 1.4, 1.7, 0.9, 2.4
SHORTEST = 9.0  # seconds: two tiny lines still make a video
_ORANGE, _BLUE = NIGHT.accent, NIGHT.team


def at(ts: float) -> str:
    return datetime.fromtimestamp(ts).strftime("%H:%M")


def pair(night, who: str) -> tuple | None:
    """(the last line, the first line) this speaker typed that evening, when both can be shown
    and said and they are two different lines."""
    mine = [line for line in night.lines(own=True) if line.who == who]
    lines = [line for line in mine if len(line.text) <= LONGEST and _words.spoken(line.text)]
    if len(lines) < 2 or lines[0].text.casefold() == lines[-1].text.casefold():
        return None
    return lines[-1], lines[0]


def plan(night, pick: int) -> Plan | None:
    found = [made for who in (_night.ME, _night.DUO) if (made := pair(night, who))]
    if not found:
        return None
    last, first = found[pick % len(found)]
    when = "tonight" if night.day == _night.today(datetime.now().timestamp()) else "that night"
    whose = "I" if last.who == _night.ME else "my duo"
    hook = f"the last thing {whose} typed in Overwatch {when}"
    voice = VOICE[last.who]
    says = (Say(last.text, voice), Say(first.text, voice))
    return Plan(hook, CAPTIONS[(int(last.ts) + pick) % len(CAPTIONS)], says,
                lambda takes: film(hook, last, first, takes),
                shown=(FIRST, at(last.ts), at(first.ts)), score=1.2, mood="wholesome")  # fmt: skip


class Last(Frames):
    def __init__(self, hook: str, last, first, times: Sequence[float], seconds: float) -> None:
        self.frames = round(seconds * FPS)
        self.pop_last, self.label_at, self.pop_first = times
        self._last_ts, self._from = last.ts, first.ts
        self._ground = _draw.ground(NIGHT, 7)
        self._hook = _draw.title(hook, 86, "#ffffff")  # two rows in the room there is
        self._label = _draw.title(FIRST, 72, _BLUE)
        self._first_time = _draw.title(at(first.ts), 110, _BLUE)
        self._bubble = _draw.bubble(last.who, last.text, NIGHT, _draw.ROOM, last.over,
                                    big=len(last.text) < 16)  # fmt: skip
        self._first = _draw.bubble(first.who, first.text, NIGHT, _draw.ROOM, first.over)

    def _state(self, frame: int) -> tuple:
        return (frame,)  # the clock breathes, the bubbles sway

    def image(self, frame: int) -> Image.Image:
        t = frame / FPS
        picture = self._ground.copy()
        _draw.put(picture, self._hook, MIDDLE, 330)
        rolled = _draw.ease(t / _ROLL_S)  # the evening runs by, from its first line to its last
        shown = at(self._from + (self._last_ts - self._from) * rolled)
        breath = 1 + 0.012 * math.sin(t * 2.2)
        _draw.put(picture, _draw.title(shown, 200, _ORANGE), MIDDLE, 540, breath)
        if t >= self.pop_last:
            size = bubbles.punch(int((t - self.pop_last) * FPS))
            _draw.put(picture, self._bubble, MIDDLE + _draw.wobble(t, 1.1, 5), 760, size)
        if t >= self.label_at:
            seen = _draw.ease((t - self.label_at) / 0.3)
            _draw.put(picture, self._label, MIDDLE, 950, 1.0, seen)
        if t >= self.pop_first:
            size = bubbles.pop(int((t - self.pop_first) * FPS))
            _draw.put(picture, self._first_time, MIDDLE, 1050, size)
            below = 1130 + self._first.height / 2  # under its time, however many rows it has
            _draw.put(picture, self._first, MIDDLE + _draw.wobble(t + 2, 1.1, 5), below, size)
        return picture


def film(hook: str, last, first, takes: Sequence[Take]) -> Film:
    pop_last = _POP
    label_at = pop_last + takes[0].seconds + _GAP
    pop_first = label_at + 0.7
    seconds = round(max(SHORTEST, pop_first + takes[1].seconds + _END) * FPS) / FPS
    mix = video_sound.Mix(seconds)
    for step in range(8):  # the clock ticks faster and higher as the evening runs by
        when = _ROLL_S * _draw.ease(step / 8) * 0.9
        mix.add(when, note(midi(60 + step * 2), 0.25, "pluck"), 0.3)
    mix.add(pop_last, note(midi(84), 1.6, "bell"), 0.5)
    mix.add(pop_last, video_sound.pop(), 0.5)
    mix.add(pop_first, video_sound.pop(), 0.5)
    mix.add(pop_first, note(midi(72), 1.4, "bell"), 0.4)
    for start, sound in ((pop_last + 0.15, takes[0].sound), (pop_first + 0.15, takes[1].sound)):
        if sound is not None:
            mix.add(start, sound, kind="voice")
    for bar in range(int(seconds / 2.4) + 1):
        for tone in ((48, 55, 64), (45, 52, 60))[bar % 2]:
            mix.add(bar * 2.4, note(midi(tone), 2.8, "pad"), 0.12, "music")
    return Film(Last(hook, last, first, (pop_last, label_at, pop_first), seconds), mix)


IDEA = Idea(
    "last",
    "The last thing typed",
    "The last line you typed that evening, then the first one. Nothing is sent.",
    plan,
    nothing=NOTHING,
    order=60,
)
