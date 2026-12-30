"""Subtitles for nobody (#1099, the kittens' idea): two or three chat lines of one match as the
yellow subtitles of a serious, empty film. Black bars, a grey plain, one tiny dot walking;
between the lines "(wind)"; then "The end" and, small, "part 2 tomorrow". The more boring the
evening, the better the film.

Lines as the lab gives them (me, my duo, somebody; never a name or a result), nothing is sent.
"""

import math
from collections.abc import Sequence

from PIL import Image, ImageDraw

from yaptracker import video_sound
from yaptracker.clip import HEIGHT, WIDTH, Frames
from yaptracker.tiktok_lab import Film, Idea, Plan, Say, Take, _draw, _words, character
from yaptracker.tiktok_lab._draw import FPS, MIDDLE
from yaptracker.video_sound import midi, note

HOOK = "Overwatch chat, subtitled like a serious foreign film"
CAPTIONS = ("three stars. nothing happens. perfect.", "cinema", "winner of the grey plain award")
NOTHING = "No two short lines that followed each other in a match that evening."
WIND, END, MORE = "(wind)", "The end", "part 2 tomorrow"
LONGEST, CLOSE, MOST = 40, 60.0, 3  # letters; seconds between two lines; lines in a film
WHISPER = character(14)  # one voice for the whole film: it reads the subtitles, it plays nobody
_YELLOW, _BLACK = "#f5d547", "#000000"
_TOP, _BOTTOM = 500, 1400  # the film's picture between the bars
_HORIZON = 1060
_OPEN, _WIND_S, _STAY, _END_S, _MORE_S = 2.2, 1.5, 0.7, 1.5, 1.8
_SIGNS = "\u2018\u2019\u201c\u201d\u2026\u2013"


def usable(text: str) -> bool:
    return (len(text) <= LONGEST and bool(_words.spoken(text))
            and all(ord(c) < 0x180 or c in _SIGNS for c in text))  # fmt: skip


def scenes(night) -> list[list]:
    """The evening's exchanges: 2 or 3 typed lines that followed each other closely in one
    match, not all by the same speaker. Those with an own line first, then the shortest: the
    less is said, the more serious the film."""
    found: list[list] = []
    for match in night.matches:
        lines, start = night.lines(match=match.id), 0
        while start < len(lines) - 1:
            run = [lines[start]]
            for line in lines[start + 1 : start + MOST]:
                if line.ts - run[-1].ts > CLOSE:
                    break
                run.append(line)
            # Three lines, else the first two of them: a third that can't be shown or said
            # must not cost the pair before it.
            good = next((run[:n] for n in range(len(run), 1, -1) if _film_of(run[:n])), None)
            if good:
                found.append(good)
            start += len(good) if good else 1
    return sorted(found, key=_rank)


def _film_of(run) -> bool:
    return all(usable(line.text) for line in run) and len({line.speaker for line in run}) > 1


def _rank(run) -> tuple:
    return (not any(line.own for line in run), sum(len(line.text) for line in run), run[0].ts)


# Our own words. A subtitle ("me: ...") is one too, as a whole: its line is checked in `says`.
OWN = (HOOK, *CAPTIONS, WIND, END, MORE)


def subtitle(line) -> str:
    return f"{line.who}: {line.text}"


def plan(night, pick: int) -> Plan | None:
    found = scenes(night)
    if not found:
        return None
    run = found[pick % len(found)]
    says = tuple(Say(line.text, WHISPER) for line in run)
    return Plan(HOOK, CAPTIONS[(int(run[0].ts) + pick) % len(CAPTIONS)], says,
                lambda takes: film(run, takes),
                shown=(WIND, END, MORE, *(subtitle(line) for line in run)),
                score=1.1, mood="wholesome", house=(*OWN, *(subtitle(line) for line in run)))  # fmt: skip


def _plain_land() -> Image.Image:
    """Black, and between the bars a grey sky over a grey plain, with one pole far away."""
    out = Image.new("RGB", (WIDTH, HEIGHT), _BLACK)
    draw = ImageDraw.Draw(out)
    for y in range(_TOP, _HORIZON):
        grey = round(150 - 50 * (y - _TOP) / (_HORIZON - _TOP))
        draw.line((0, y, WIDTH, y), fill=(grey, grey, grey + 4))
    for y in range(_HORIZON, _BOTTOM):
        grey = round(58 + 26 * (y - _HORIZON) / (_BOTTOM - _HORIZON))
        draw.line((0, y, WIDTH, y), fill=(grey, grey, grey - 2))
    draw.line((0, _HORIZON, WIDTH, _HORIZON), fill=(44, 44, 44), width=3)
    draw.line((760, _HORIZON - 150, 760, _HORIZON), fill=(40, 40, 40), width=7)
    draw.line((730, _HORIZON - 130, 790, _HORIZON - 130), fill=(40, 40, 40), width=5)
    return out


def _words_on_film(text: str, size: int = 66, colour: str = _YELLOW) -> Image.Image:
    """A subtitle: centred rows with a black edge, as films set them."""
    font = _draw.body(size, 800)
    rows = _draw.wrapped(text, font, 800)
    high = round(size * 1.3)
    out = Image.new("RGBA", (840, high * len(rows) + 16))
    draw = ImageDraw.Draw(out)
    for n, row in enumerate(rows):
        draw.text((420, 8 + n * high + high // 2), row, font=font, fill=colour, anchor="mm",
                  stroke_width=5, stroke_fill=_BLACK)  # fmt: skip
    return out


class Subtitles(Frames):
    """`cues`: (from, to, picture) of every subtitle; `ends`: when the picture goes dark and
    "The end" comes; `more`: when the small line under it does."""

    def __init__(self, run, cues: Sequence[tuple[float, float, str]], ends: float, more: float,
                 seconds: float) -> None:  # fmt: skip
        self.frames = round(seconds * FPS)
        self.ends, self.more = ends, more
        self.cues = [(start, stop, _words_on_film(text)) for start, stop, text in cues]
        self._land = _plain_land()
        self._hook = _draw.title(HOOK, 88, "#ffffff")
        self._end = _draw.title(END, 150, "#ffffff")
        self._more = _words_on_film(MORE, 52, "#b9b9b9")
        self._dark = Image.new("RGB", (WIDTH, _BOTTOM - _TOP), _BLACK)

    def _state(self, frame: int) -> tuple:
        return (frame,)  # the dot never stops walking

    def behind(self, frame: int) -> Image.Image:
        return self._land

    def image(self, frame: int) -> Image.Image:
        t, picture = frame / FPS, self._land.copy()
        draw = ImageDraw.Draw(picture)
        x = 150 + 34 * t  # somebody, far away, walking
        y = _HORIZON + 70 - 4 * abs(math.sin(t * 5.2))
        draw.ellipse((x - 11, y - 48, x + 11, y - 26), fill=(24, 24, 24))
        draw.line((x, y - 26, x, y), fill=(24, 24, 24), width=9)
        _draw.put(picture, self._hook, MIDDLE, 350, 1 + 0.008 * math.sin(t * 1.7))
        for start, stop, words in self.cues:
            if start <= t < stop:
                _draw.put(picture, words, MIDDLE, _BOTTOM - 40 - words.height / 2)
        if t >= self.ends:
            dark = _draw.ease((t - self.ends) / 0.8)
            veil = Image.blend(picture.crop((0, _TOP, WIDTH, _BOTTOM)), self._dark, dark)
            picture.paste(veil, (0, _TOP))
            _draw.put(picture, self._end, MIDDLE, 900 + _draw.wobble(t, 0.9, 5), 1.0, dark)
        if t >= self.more:
            seen = _draw.ease((t - self.more) / 0.4)
            _draw.put(picture, self._more, MIDDLE, 1070 + _draw.wobble(t, 0.9, 5), 1.0, seen)
        return picture


def film(run, takes: Sequence[Take]) -> Film:
    cues, voices, t = [], [], _OPEN
    for n, (line, take) in enumerate(zip(run, takes, strict=True)):
        if n:
            cues.append((t, t + _WIND_S, WIND))
            t += _WIND_S + 0.3
        stay = max(1.8, take.seconds + _STAY)
        cues.append((t, t + stay, subtitle(line)))
        voices.append((t + 0.1, take.sound))
        t += stay + 0.3
    cues.append((t, t + _WIND_S, WIND))
    ends = t + _WIND_S + 0.2
    more = ends + _END_S
    seconds = round((more + _MORE_S) * FPS) / FPS
    mix = video_sound.Mix(seconds)
    for bar in range(int(seconds / 4) + 1):  # one long, cold chord: the wind
        for tone in ((38, 45, 57), (36, 43, 55))[bar % 2]:
            mix.add(bar * 4, note(midi(tone), 4.6, "pad"), 0.16, "music")
    for start, _stop, text in cues:
        if text != WIND:
            mix.add(start, note(midi(81), 1.8, "bell"), 0.18)
    for start, sound in voices:
        if sound is not None:
            mix.add(start, sound, kind="voice")
    mix.add(ends, note(midi(45), 2.4, "bell"), 0.4)
    mix.add(more, note(midi(69), 1.6, "pluck"), 0.3)
    return Film(Subtitles(run, cues, ends, more, seconds), mix)


IDEA = Idea(
    "subtitles",
    "Subtitles for nobody",
    "Two or three chat lines as the subtitles of a very serious, empty film. Nothing is sent.",
    plan,
    nothing=NOTHING,
    order=70,
)
