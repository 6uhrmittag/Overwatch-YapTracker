"""Chat drama (#1064): one short exchange of the evening, played as a tiny film. Black
narrator cards with film bars ("Rialto. Sixteen minutes past seven."), every speaker with a
voice of their own, the lines as bubbles, a boom, and a dry last card.

It looks for 3 to 6 typed lines within about 90 seconds, with at least one of yours or your
duo's in it. A table flip or a kaomoji is drawn and moves; no voice tries to say it.
The last card is one of the house's, or (with an OpenRouter key) one small AI request that
gets the place and only your own and your duo's lines of the exchange. It may be dry about the
talk, never about the match or a person; anything else that comes back is thrown away.
"""

import math
import re
import time
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime

from PIL import Image, ImageDraw

from yaptracker import bubbles, video_sound
from yaptracker.clip import HEIGHT, WIDTH, Frames
from yaptracker.silly import slug as silly_slug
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
)  # fmt: skip
from yaptracker.tiktok_lab._draw import FPS, MIDDLE, PASTEL
from yaptracker.ui.components import place_name
from yaptracker.video_sound import midi, note

HOOK = "my Overwatch chat as a drama"
CAPTIONS = ("based on a true chat", "nobody was ready for the ending", "a film in one act")
NOTHING = "No little drama in the chat that evening. It needs 3 lines close together."
WINDOW_S, LEAST, MOST = 90.0, 3, 6
LONGEST_LINE, LONGEST_TALK = 64, 190  # letters: a video stays under 25 s
NARRATOR = Voice("Narrator", ((9, 0.6), (7, 0.4)), pitch=0.93, speed=0.88)
# me, my duo, then each somebody
VOICES = (character(11), plain(2), plain(7), plain(0), plain(5), plain(3), plain(8))
LATER_S = 30.0  # a pause this long inside the talk gets its own card
LATER = "Moments later."
SOMEWHERE = "Somewhere"
ENDINGS = (  # house versions of the last card; {thing} is a word from the talk
    "There was no {thing}.",
    "Nobody mentioned the {thing} again.",
    "The {thing} was never found.",
    "It was a perfectly normal evening.",
    "No further questions were asked.",
)
TASK = (
    "You write the last title card of a tiny mock film made from a few chat lines two friends "
    "typed while playing a video game. One short, dry, deadpan sentence in the past tense, at "
    "most 8 words, like the last card of a documentary: 'There was no cake.' or 'The boat was "
    "never explained.' It is about what was said, taken a little too seriously. Never about "
    "the game, who won, how anybody played, or what kind of person somebody is. No names, no "
    "he or she. Answer with the sentence only."
)
DEMO = "The soup was never explained."
AI_WAIT_S = 12.0
_ONES = ("twelve", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten",
         "eleven")  # fmt: skip
_TENS = {20: "twenty", 30: "thirty", 40: "forty", 50: "fifty"}
_TEENS = ("ten", "eleven", "twelve", "thirteen", "fourteen", "fifteen", "sixteen", "seventeen",
          "eighteen", "nineteen")  # fmt: skip
_DULL = (
    "the and that this with have just what when where your they them then than from here there "
    "about would could should really very much some more been were will dont cant im its thats "
    "youre good game well played thanks thank you hello please sorry okay yeah nice glhf heyo"
)
_BORING = frozenset(_DULL.split())
_DARK, _BAR = "#17101f", 170
_STACK_ROOM = 960  # the bubbles' column, top to bottom
_COLUMN = MIDDLE - _draw.ROOM // 2  # its left edge: the column stands around the middle
_START, _CARD_GAP, _LINE_GAP, _END = 1.3, 0.3, 0.35, 1.4


def number(n: int) -> str:
    if n < 10:
        return _ONES[n] if n else "zero"
    if n < 20:
        return _TEENS[n - 10]
    return _TENS[n // 10 * 10] + (f"-{_ONES[n % 10]}" if n % 10 else "")


def clock(ts: float) -> str:
    """ "Sixteen minutes past seven." as a narrator says the time."""
    at = datetime.fromtimestamp(ts)
    hour, minute = _ONES[at.hour % 12], at.minute
    if minute == 0:
        return f"{hour.capitalize()} o'clock sharp."
    if minute == 30:
        return f"Half past {hour}."
    if minute > 30:
        left, nxt = 60 - minute, _ONES[(at.hour + 1) % 12]
        return f"{_minutes(left)} to {nxt}."
    return f"{_minutes(minute)} past {hour}."


def _minutes(count: int) -> str:
    if count == 15:
        return "A quarter"
    return f"{number(count).capitalize()} minute{'s' * (count > 1)}"


def wordless(text: str) -> bool:
    """A table flip, a kaomoji, an emoticon: nothing a voice could say."""
    return not _words.spoken(text)


def drawn(text: str) -> bool:
    """A table flip or a kaomoji: it gets a little animation. "?" and "..." are wordless too,
    but they are shown as typed, in a bubble nobody reads out."""
    return wordless(text) and bool(text.strip(" ?!.,\u2026\u00bf\u00a1"))


def exchanges(night) -> list[list]:
    """Every short talk of the evening, the best first: 3 to 6 typed lines of one match within
    WINDOW_S, at least one of them mine or my duo's, none too long."""
    found = []
    for match in night.matches:
        lines = [line for line in night.lines(match=match.id) if len(line.text) <= LONGEST_LINE]
        used = -1
        for start in range(len(lines)):
            if start <= used:
                continue
            talk = [lines[start]]
            for line in lines[start + 1 :]:
                letters = sum(len(said.text) for said in talk) + len(line.text)
                if line.ts - talk[0].ts > WINDOW_S or len(talk) == MOST or letters > LONGEST_TALK:
                    break
                talk.append(line)
            own = sum(line.own for line in talk)
            if len(talk) >= LEAST and own:
                used = start + len(talk) - 1
                voices = len({line.speaker for line in talk})
                flip = any(drawn(line.text) for line in talk)
                found.append((own * 2 + min(voices, 3) * 2 + len(talk) + 3 * flip, talk))
    return [talk for _, talk in sorted(found, key=lambda f: -f[0])]


def thing(talk: Sequence) -> str:
    """The word the talk is about: one said in two lines, else its longest one."""
    counts: dict[str, int] = {}
    for line in talk:
        words = set(re.findall(r"[a-z]{4,}", _words.unstretched(line.text).lower()))
        for word in words - _BORING:
            counts[word] = counts.get(word, 0) + 1
    if not counts:
        return ""
    return max(counts, key=lambda word: (counts[word], len(word), word))


def house_ending(talk: Sequence, pick: int) -> str:
    about = thing(talk)
    fitting = [e for e in ENDINGS if about or "{thing}" not in e]
    return fitting[(len(talk) + int(talk[0].ts) + pick) % len(fitting)].format(thing=about)


def tidy(answer: str | None, night) -> str:
    """The AI's card if it may be shown: one short calm sentence without a name; else ""."""
    said = " ".join((answer or "").split()).strip("\"'\u201c\u201d ")
    if not said or len(said) > 60 or len(said.split()) > 10 or "\n" in (answer or "").strip():
        return ""
    if not silly_slug.calm(said) or silly_slug.GENDERED.search(said) or not night.nameless(said):
        return ""
    return said if said[-1] in ".!?" else said + "."


@dataclass(frozen=True)
class Beat:
    kind: str  # "card" (narrator), "line", "flip", "face"
    text: str
    who: str = ""
    speaker: int = 0
    over: str = ""  # with Names on: the name or hero that stands over the bubble


def script(talk: Sequence, place: str, ending: str) -> list[Beat]:
    beats = [Beat("card", f"{place_name(place) if place else SOMEWHERE}. {clock(talk[0].ts)}")]
    for before, line in zip([None, *talk], talk, strict=False):
        if before is not None and line.ts - before.ts >= LATER_S:
            beats.append(Beat("card", LATER))
        if not drawn(line.text):
            beats.append(Beat("line", line.text, line.who, line.speaker, line.over))
        elif "\u253b" in line.text or "\u256f" in line.text:
            beats.append(Beat("flip", line.text, line.who, line.speaker, line.over))
        else:
            beats.append(Beat("face", line.text, line.who, line.speaker, line.over))
    return [*beats, Beat("card", ending)]


def _says(beats: Sequence[Beat]) -> tuple[Say, ...]:
    out = []
    for beat in beats:
        if beat.kind == "card":
            out.append(Say(beat.text, NARRATOR))
        elif beat.kind == "line":
            voice = None if wordless(beat.text) else VOICES[min(beat.speaker, len(VOICES) - 1)]
            out.append(Say(beat.text, voice))
        else:
            out.append(Say("", None))  # drawn, never said; its typed signs aren't shown as text
    return tuple(out)


def plan(night, pick: int) -> Plan | None:
    talks = exchanges(night)
    if not talks:
        return None
    talk = talks[pick % len(talks)]
    place = next((m.map for m in night.matches if m.id == talk[0].match), "")
    about = thing(talk)
    name = f"the {about} incident" if about else "an incident"

    def made(ending: str, finish=None) -> Plan:
        beats = script(talk, place, ending)
        return Plan(HOOK, CAPTIONS[(len(talk) + pick) % len(CAPTIONS)], _says(beats),
                    lambda takes: film(beats, takes, name), shown=(name,),
                    score=2.0 + len(talk) / 3, mood="chaotic", finish=finish)  # fmt: skip

    def finish() -> Plan:
        """The slow part, only when the video is really made: ask the AI for the last card."""
        job = f"tiktok.drama:{night.day}:{int(talk[0].ts)}:{pick}"
        own = night.sendable(list(talk))
        asked = bool(own) and night.ai.ask(job, TASK, {"map": place or None}, own, DEMO)
        waited = time.monotonic() + AI_WAIT_S
        while asked and night.ai.answer(job) is None and time.monotonic() < waited:
            time.sleep(0.2)
        ending = tidy(night.ai.answer(job), night) if asked else ""
        return made(ending or house_ending(talk, pick))

    return made(house_ending(talk, pick), finish)


def _flip_picture(u: float, ink: str, accent: str) -> Image.Image:
    """Somebody throws a table: drawn with lines, because the fonts have no such signs."""
    picture = Image.new("RGBA", (860, 420))
    draw = ImageDraw.Draw(picture)
    # the thrower: a round face, two eyes, a square mouth, arms up
    draw.arc((60, 150, 300, 390), 100, 440, fill=ink, width=10)
    for x in (140, 220):
        draw.ellipse((x - 12, 235, x + 12, 259), fill=ink)
    draw.rectangle((160, 285, 200, 325), outline=ink, width=8)
    lift = 40 * _draw.ease(u * 3)
    draw.line((290, 250, 360, 190 - lift), fill=ink, width=10)
    draw.line((70, 250, 10, 190 - lift), fill=ink, width=10)
    table = Image.new("RGBA", (260, 260))
    pen = ImageDraw.Draw(table)
    pen.line((20, 100, 240, 100), fill=accent, width=16)
    pen.line((60, 100, 60, 180), fill=accent, width=14)
    pen.line((200, 100, 200, 180), fill=accent, width=14)
    table = table.rotate(-360 * _draw.ease(u), resample=Image.Resampling.BICUBIC)
    x = 380 + 300 * _draw.ease(u)
    y = 150 - 150 * math.sin(math.pi * min(1.0, u))
    picture.alpha_composite(table, (round(x), round(max(0, y))))
    return picture


def _face_picture(u: float, ink: str) -> Image.Image:
    """A little face that bounces: a kaomoji nobody could read out."""
    picture = Image.new("RGBA", (320, 260))
    draw = ImageDraw.Draw(picture)
    up = 30 * abs(math.sin(u * math.pi * 2)) * max(0.0, 1 - u / 2)
    draw.arc((40, 40 - up, 280, 250 - up), 20, 160, fill=ink, width=10)
    for x in (110, 210):
        draw.arc((x - 26, 70 - up, x + 26, 122 - up), 200, 340, fill=ink, width=10)
    return picture


class Drama(Frames):
    def __init__(self, beats: Sequence[Beat], starts: Sequence[float], seconds: float,
                 name: str) -> None:  # fmt: skip
        self.beats, self.starts, self.frames = list(beats), list(starts), round(seconds * FPS)
        self._style = PASTEL
        self._ground = _draw.ground(PASTEL, 5)
        self._dark = Image.new("RGB", (WIDTH, HEIGHT), _DARK)
        self._hook = _draw.title(HOOK, 104, PASTEL.text)
        self._name = _draw.title(name, 76, PASTEL.accent)
        self._cards = {n: _draw.title(beat.text, 110, "#ffffff")
                       for n, beat in enumerate(beats) if beat.kind == "card"}  # fmt: skip
        self._bubbles = {n: _draw.bubble(beat.who, beat.text, PASTEL, _draw.ROOM, beat.over)
                         for n, beat in enumerate(beats) if beat.kind == "line"}  # fmt: skip

    def _state(self, frame: int) -> tuple:
        return (frame,)  # a card creeps closer, a bubble sways: never frozen

    def _now(self, t: float) -> int:
        return max((n for n, start in enumerate(self.starts) if start <= t), default=-1)

    def _high(self, n: int) -> int:
        return self._bubbles[n].height if n in self._bubbles else 300

    def image(self, frame: int) -> Image.Image:
        t = frame / FPS
        now = self._now(t)
        if now < 0:  # the hook: the first frame already says what this is
            picture = self._ground.copy()
            _draw.put(picture, self._hook, MIDDLE, 760, 1 + 0.02 * t)
            _draw.put(picture, self._name, MIDDLE, 990, bubbles.pop(int(t * FPS) - 9),
                      1.0 if t > 0.3 else 0.0)  # fmt: skip
            return picture
        since = t - self.starts[now]
        if self.beats[now].kind == "card":
            picture = self._dark.copy()
            _draw.put(picture, self._cards[now], MIDDLE, 880, 1 + 0.03 * since)
            bar = round(_BAR * _draw.ease(since / 0.3))
            draw = ImageDraw.Draw(picture)
            draw.rectangle((0, 0, WIDTH, bar), fill="black")
            draw.rectangle((0, HEIGHT - bar, WIDTH, HEIGHT), fill="black")
            return picture
        picture = self._ground.copy()
        _draw.put(picture, self._name, MIDDLE, 300)
        scene = max((n + 1 for n in range(now) if self.beats[n].kind == "card"), default=0)
        shown = list(range(scene, now + 1))
        while len(shown) > 1 and sum(self._high(n) + 36 for n in shown) - 36 > _STACK_ROOM:
            shown.pop(0)
        y = 880 - (sum(self._high(n) + 36 for n in shown) - 36) / 2
        loud = self.beats[now].kind == "flip" or (
            self.beats[now].kind == "line" and len(self.beats[now].text) > 5
            and self.beats[now].text.lower().count("a") > len(self.beats[now].text) * 0.6
        )  # fmt: skip
        shake = 12 * math.sin(t * 70) * max(0.0, 1 - since * 2) if loud else 0.0
        for n in shown:
            high, age = self._high(n), t - self.starts[n]
            if n in self._bubbles:
                made = self._bubbles[n]
                sway = 3 * math.sin(t * 1.7 + n)
                _draw.put(picture, made, _COLUMN + made.width / 2 + shake + sway, y + high / 2,
                          bubbles.pop(int(age * FPS)))  # fmt: skip
            elif self.beats[n].kind == "flip":
                flying = _flip_picture(min(1.0, age / 0.9), PASTEL.text, PASTEL.accent)
                # its canvas is wider than the room: the thrower left, the table's flight right
                _draw.put(picture, flying, MIDDLE - 45 + shake, y + high / 2)
            else:
                _draw.put(picture, _face_picture(age, PASTEL.text), MIDDLE, y + high / 2)
            y += high + 36
        return picture


def film(beats: Sequence[Beat], takes: Sequence[Take], name: str) -> Film:
    starts, sounds, t = [], [], _START
    for beat, take in zip(beats, takes, strict=True):
        if beat.kind != "card":
            t = math.ceil(t / 0.5) * 0.5  # lines land on the beat
        starts.append(t)
        long = {"flip": 1.0, "face": 0.9}.get(beat.kind, take.seconds)
        sounds.append(take.sound if beat.kind in ("card", "line") else None)
        t += long + (_CARD_GAP if beat.kind == "card" else _LINE_GAP)
    seconds = round((t + _END) * FPS) / FPS
    mix = video_sound.Mix(seconds)
    mix.add(0, video_sound.boom(), 0.7)
    for n, (beat, start, sound) in enumerate(zip(beats, starts, sounds, strict=True)):
        if sound is not None:
            mix.add(start, sound, kind="voice")
        if beat.kind == "card" and n:
            mix.add(start - 0.15, video_sound.boom(), 0.6)
        elif beat.kind == "flip":
            mix.add(start, video_sound.crash(), 0.9)
        elif beat.kind != "card":
            mix.add(start, video_sound.pop(), 0.5)
    for bar in range(int(seconds / 2) + 1):
        for tone in ((45, 52, 60), (41, 48, 57), (43, 50, 59), (40, 47, 56))[bar % 4]:
            mix.add(bar * 2, note(midi(tone), 2.3, "pad"), 0.14, "music")
    for step in range(int(seconds / 0.5)):
        tone = (69, 64, 60, 64)[step % 4] - (0, 4, 2, 5)[(step // 4) % 4]
        mix.add(step * 0.5, note(midi(tone), 0.6, "pluck"), 0.05, "music")
    return Film(Drama(beats, starts, seconds, name), mix)


IDEA = Idea(
    "drama",
    "Chat drama",
    "A short exchange from the chat, played as a tiny film. With an OpenRouter key the AI "
    "writes the last card. It gets the map and your own and your duo's lines of that exchange.",
    plan,
    nothing=NOTHING,
    ai=True,
    order=20,
)
