"""Each chat line once (#18). The chat box shows a line for ~9 s while it scrolls up, and shows
older lines again whenever the chat is opened. Dedup keeps the recent lines in order and says
which lines of a frame are new, and when an earlier line got a better reading.

Matching, checked on real frames (#18):
- A frame's yap lines are aligned with the recent lines in order (longest common subsequence,
  fuzzy), so a misread name ("MoonPebbIe") or one missing line doesn't break it.
- New lines only ever arrive at the bottom: unmatched lines *below* the last match are new;
  unmatched lines above it are older chat (the chat was opened) or misreads, never new.
- Lines fade ~9 s after they appear. An older line only matches next to a matched neighbour,
  so a "gg" typed again later counts again, while a reopened chat full of old lines doesn't.
- The best reading is the one read most often, then the most confident: background text glued
  to a line ("Oops XD EM PORTUGAL") can be read with high confidence once, but not every time.
"""

import itertools
import re
import unicodedata
from collections import Counter
from collections.abc import Iterator
from collections.abc import Set as AbstractSet
from dataclasses import dataclass, field, replace

from rapidfuzz import fuzz

from yaptracker import game_lists
from yaptracker.glyphs import GLYPH, unnamed
from yaptracker.identity import clean
from yaptracker.parser import UNREADABLE, ChatLine
from yaptracker.quality import GOOD

YAP_KINDS = ("message", "comms", "system")
SAME = 85  # fuzzy ratio of "speaker: text" for two readings of the same line
FADE_S = 10.0  # a line is visible for ~9 s after it first appears (measured on real frames)
# After the chat box closes, the history it showed stays up to ~16 s after the last frame with
# its prompt (54 samples, 2026-10-01), then fades (#179).
HISTORY_S = 20.0
KEEP = 40  # recent lines to match against; an open chat box shows about 8
PART_MIN = 4  # letters: a shorter reading isn't taken for the beginning of another line (#432)
# One chat row read differently from one read to the next (#887): a table flip came out as four
# readings too far apart to be one line by their text, and was stored four times. A line is on
# screen for ~9 s, so one first seen this recently is still there; in a box that hasn't
# scrolled, the row at its place is that line. Six seconds, not nine: a line is first read up
# to a read's gap (~3 s) after it appeared, and past its fade the next line may stand in the
# very same spot. Missing a merge leaves a repeat; a wrong one loses a line (#654).
SAME_ROW_S = 6.0
ROW_PLACE = 0.35  # row heights up or down: the same row
ROW_START = 2.0  # row heights left or right: OCR starts a misread row a little off
UNSTORED_S = 60.0  # a row seen-but-not-stored is forgotten after this long out of sight (#425)


# Map text or a nameplate behind the box gets glued to the end of a line: "gg TOURING EM PORTU".
_GLUED = re.compile(r"(?:\s+[A-Z\u00c0-\u00de0-9]{2,}[!.,]*)+$")


def key(line: ChatLine) -> str:
    return (f"{clean(line.speaker)}: {line.text}" if line.speaker else line.text).lower()


# Punctuation OCR adds or drops between readings of one line ("[Name]: : WW!" / "ww", #184).
_PUNCTUATION = re.compile(r"[\s:：;.,!?'\"]+")


_ACCENTS = re.compile(r"[äöüÄÖÜßéèêáàíóúñçÉÈ]")


def _fold(text: str) -> str:
    """For matching only (#293): umlauts and accents to their base letters, ß as the B OCR
    confuses it with, no ◇, punctuation and emoticon noise gone (">:3" vs ".3")."""
    plain = unicodedata.normalize("NFKD", unnamed(text).replace("ß", "b").replace(GLYPH, " "))
    plain = "".join(ch for ch in plain if not unicodedata.combining(ch))
    return re.sub(r"[^\w\s]", " ", plain)


def _accented(text: str) -> bool:
    return bool(_ACCENTS.search(text))


def match_key(line: ChatLine) -> str:
    """key() without glued capitals, as long as some lower-case text is left ("GG WP" stays),
    and without punctuation: readings that differ only in case or punctuation are one line.
    A callout goes by its hero, not its speaker (#290): a hero is on a team once, and a garbled
    name ("MW: Enemy Siera" for "you: Enemy Sierra!") is then the same line."""
    who = line.hero if line.kind == "comms" and line.hero else line.speaker
    return text_key(who, line.text)


def text_key(who: str | None, text: str) -> str:
    """match_key() of a speaker (or callout hero) and a text, also for stored lines (#336)."""
    unglued = _GLUED.sub("", text)
    text = unglued if re.search(r"[a-z]", unglued) else text
    # a name nobody could read is still a name (#686): "?" alone would be taken for punctuation
    who = "unread" if who == UNREADABLE else who
    key = _PUNCTUATION.sub(" ", f"{clean(who) if who else ''} {_fold(text)}")
    return " ".join(key.split()).lower()


# A hero switch as match_key() has it: "name switched to ashe was sierra" (#262).
_SWITCH_KEY = re.compile(r"\bswitched to (.+?) was (.+?)$")


def _switch(k: str) -> tuple[str, str] | None:
    """The two heroes of a hero switch key, as real hero names; None if it isn't one."""
    m = _SWITCH_KEY.search(k)
    if m is None:
        return None
    to, was = game_lists.hero(m[1]), game_lists.hero(m[2])
    return (to, was) if to and was else None


def _similar(a: str, b: str) -> float:
    """Fuzzy ratio of two keys; two hero switches with other heroes are never one line (#571):
    "Bo switched to Ana (was Mercy)" and "Bo switched to Kiriko (was Ana)" score ~90."""
    ratio = fuzz.ratio(a, b)
    if ratio >= SAME and "switched to" in a and "switched to" in b:
        one, other = _switch(a), _switch(b)
        if one and other and one != other:
            return 0.0
    return ratio


def stored_as(k: str, keys: list[str], prefix: bool = False) -> bool:
    """A reading's match_key() is one of these keys (#504): alike as in dedup, or, with
    `prefix`, the start of one with junk glued on ("You endorsed X! NEXT TIER: 4071/50000").
    The caller allows that for three words of text at least, so "Bo: gg" isn't "Bo: gg wp"."""
    return any(_similar(k, s) >= SAME or (prefix and s.startswith(k + " ")) for s in keys)


# A typed line read as its first row, then whole on two rows (#653): this long after it
# was first seen the wrapped reading still completes it.
WRAP_S = 20.0
WRAP_ROWS = 1.5  # a line's box this much higher than its first row: it wraps (as ai_correct)
NEAR_PREFIX = 90  # a longer reading still begins the cut one, a letter read differently (#633)
NEAR_NAME = 70  # a callout's speaker this close to its hero's recent speaker is a misreading


def hero_speaker(line: ChatLine, recent: list["Yap"]) -> str | None:
    """The name a callout's hero had in recent lines, when this line's name is a near miss of
    it (#424): "MoanPabble (Doctrine)" next to "MoonPebble (Doctrine)" lines is MoonPebble.
    One hero is one player in a match. None when the line's name is fine or nothing fits."""
    if line.kind != "comms" or not line.hero or not line.speaker:
        return None
    same_hero = [y.best for y in recent if y.best.kind == "comms" and y.best.hero == line.hero]
    names = Counter(said.speaker for said in same_hero if said.speaker)
    if not names or line.speaker in names:
        return None
    name = names.most_common(1)[0][0]
    return name if fuzz.ratio(line.speaker.lower(), name.lower()) >= NEAR_NAME else None


def _same_speaker(a: str | None, b: str | None) -> bool:
    """Two readings of one name (light OCR: "uwultrar rww", a "]" read as "l")."""
    if not a or not b or UNREADABLE in (a, b):  # (#686: marks fold to nothing, all alike)
        return a == b
    return fuzz.ratio(_folded(clean(a)), _folded(clean(b))) >= NEAR_NAME


def _near(a: str | None, b: str | None) -> bool:
    """Maybe one name: looser than _same_speaker, for three-letter names ("Plp" for "Pip")."""
    if not a or not b:
        return a == b
    return fuzz.ratio(_folded(clean(a)), _folded(clean(b))) >= 60


def _folded(text: str) -> str:
    """Folded, lower-case, single-spaced text: to see whether one reading begins another."""
    return " ".join(_fold(text).lower().split())


def _wraps(line: ChatLine) -> bool:
    """The line covers more than one row (#653): its box higher than its first row."""
    head = line.head or line.box
    return line.box.height > WRAP_ROWS * max(1, head.height)


def _begins(text: str, start: str) -> bool:
    """`text` goes on where `start` stops, also with a letter read differently before the cut
    (#633: "... ascii herz)" begins "... ascil")."""
    if text.startswith(start):
        return True
    return len(start) >= PART_MIN and fuzz.ratio(text[: len(start)], start) >= NEAR_PREFIX


HOLE_HEAD = 8  # letters both readings share before the hole: "lol nice" is no cut reading
HOLE_TAIL = 85  # fuzzy ratio: the end of the cut reading is the end of the whole line


def _holed(short: str, long: str) -> bool:
    """`short` is `long` with a piece missing in the middle (#685): a line that wraps, its
    first row read cut and its second row whole ("hope this roadtri funnn :3" of "hope this
    roadtripp is gonna be funnn :3"). The last letter before the hole is often half a letter.
    Strict, since a wrong match loses a line: a long shared beginning and the same end."""
    words = short.split()
    if long.startswith(short[:-1]):
        return False  # cut at the end, no hole: _part_of's rules ("nice", then "nice shot")
    for n in range(1, len(words)):
        head, tail = " ".join(words[:n])[:-1], " ".join(words[n:])
        if (len(head) >= HOLE_HEAD and len(tail) >= PART_MIN
                and len(head) + len(tail) + 4 <= len(long) and long.startswith(head)
                and fuzz.ratio(long[-len(tail):], tail) >= HOLE_TAIL):  # fmt: skip
            return True
    return False


def outgrows(new: str, ocr: str, stored: str) -> bool:
    """A reading that goes on where OCR's earlier one stopped, or fills its hole, and says
    clearly more than what is stored (#696): the whole of a line an AI correction froze while
    it was still cut. Glued map capitals never make a reading longer."""
    whole, cut = _folded(_GLUED.sub("", new)), _folded(_GLUED.sub("", ocr))
    if len(whole) < len(_folded(stored)) + PART_MIN or len(cut) < PART_MIN:
        return False
    return (len(whole) > len(cut) and _begins(whole, cut)) or _holed(cut, whole)


def marks_name(speaker: str | None) -> bool:
    """A name without a letter or digit (#686): tiny marks OCR reads as "°", "." or not at all
    ("?"), now one way and now the other."""
    if not speaker:
        return False
    return not any(ch.isalnum() for ch in speaker)


def _same_place(a: ChatLine, b: ChatLine) -> bool:
    """Two readings stand in the same row of the box, by their first rows."""
    one, other = a.head or a.box, b.head or b.box
    height = max(1, min(one.height, other.height))
    middle = abs((one.y + one.height / 2) - (other.y + other.height / 2))
    return middle <= ROW_PLACE * height and abs(one.x - other.x) <= ROW_START * height


def _plain(text: str) -> str:
    """The text without its "◇" marks, to compare readings of one line."""
    return " ".join(text.replace(GLYPH, " ").split())


def _stored(line: ChatLine) -> tuple:
    """What a better reading would change in the database. The channel too (#633): a line
    first read before its icon could be told gets its channel from a later reading."""
    return line.kind, line.speaker, line.hero, line.text, line.flagged, line.channel


@dataclass
class Yap:
    """One chat line as it gets stored, with every reading of it."""

    id: int
    first_seen: float
    readings: Counter = field(default_factory=Counter)  # key -> times read
    lines: dict[str, ChatLine] = field(default_factory=dict)  # key -> its most confident read
    match_keys: set[str] = field(default_factory=set)
    after: int | None = None  # read between known lines: the yap right above it (#423)
    last: ChatLine | None = None  # the reading from the newest frame (its box is on that frame)
    cut: str | None = None  # folded text of a cut reading a longer one completed (#587)
    whole: str | None = None  # key() of a reading seen twice later that completes it (#609)
    name: str | None = None  # a name of marks, as first stored: later "[]"/"[°]" readings keep it
    seen: float | None = None  # when it was last read in the live box (#887)

    @property
    def best(self) -> ChatLine:
        """A good reading beats weak ones however often those were read, so a bright frame
        can't flip it back (#195); then the most frequent, then the best scored."""

        good = [k for k in self.readings if self.lines[k].quality >= GOOD]
        # the good reading read most often: what the line says, but for its umlauts
        usual = _folded(self.lines[max(good, key=lambda k: self.readings[k])].text) if good else ""

        def rank(k: str) -> tuple:
            q, text = self.lines[k].quality, self.lines[k].text
            # among good readings the one with umlauts wins, however often the plain one was
            # read: the Latin model only adds them when the line or its picture shows them
            # (#293). Only where it is the usual reading with umlauts ("Gruße" -> "Grüße"): a
            # reader that always has them can also misread a "3" as "ß" once, and that one
            # reading must not beat the many right ones (#631: "glhf <3" kept as "glhif <ß").
            dotted = q >= GOOD and _accented(text) and _folded(text) == usual
            return (q >= GOOD, dotted, self.readings[k], q)

        best = self.lines[max(self.readings, key=rank)]
        start, read = _folded(best.text), self.readings[key(best)]
        # read at least as often: map text glued once to the end ("gg TOURING EM") stays out
        # glued map capitals don't make a reading longer (#172)
        family = {k: line for k, line in self.lines.items()
                  if line.quality >= GOOD and _begins(_folded(line.text), start)
                  and len(_folded(_GLUED.sub("", line.text))) > len(start)}  # fmt: skip
        # A wrapped line split in two by one engine in most frames (#633: Chat-trained on
        # 2026-09-29) is read cut more often than whole: the whole one, going on after the cut
        # with whole words, wins once it was read twice, however often the cut one was.
        longer = [line for k, line in family.items()
                  if (self.readings[k] >= read or self._completes(line)
                      or (self.readings[k] >= 2 and _folded(line.text).startswith(start + " ")))
                  and _folded(line.text).startswith(start)]  # fmt: skip
        if longer:  # light OCR read the beginning first ("so please n"): the whole line (#432)
            best = max(longer, key=lambda line: len(_folded(line.text)))
        elif (
            len(family) > 1
            and sum(self.readings[k] for k in family) >= read
            and any(not _folded(line.text).startswith(start) for line in family.values())
        ):
            # the whole line read in several spellings, together more often than the cut one
            # (#633): the most read of them
            best = family[max(family, key=lambda k: (self.readings[k], len(family[k].text)))]
        whole = self.lines.get(self.whole) if self.whole else None
        if whole is not None and len(_folded(whole.text)) > len(_folded(_GLUED.sub("", best.text))):
            best = whole  # seen twice later, beginning with the cut text (#609): checked there
        # ◇ when at least half of the good readings saw the icon (#402). One reading out of many
        # was enough before (#259), and the map behind a line changes while it's on screen:
        # sooner or later something bright sat right after the text. Icon callouts always
        # carry theirs (parser), so the comms icons that came and went are covered.
        if best.channel == "unknown":  # another reading of the line may know it (#633)
            told = [k for k, line in self.lines.items() if line.channel != "unknown"]
            if told:
                best = replace(
                    best,
                    channel=self.lines[max(told, key=lambda k: self.readings.get(k, 0))].channel,
                )
        plain = _plain(best.text)
        same = [k for k, line in self.lines.items()
                if line.quality >= GOOD and _plain(line.text) == plain] or [key(best)]  # fmt: skip
        marked = [k for k in same if GLYPH in self.lines[k].text]
        if 2 * sum(self.readings[k] for k in marked) >= sum(self.readings[k] for k in same) > 0:
            if GLYPH in best.text or not marked:
                return best
            return replace(best, text=self.lines[marked[0]].text)
        return replace(best, text=plain) if GLYPH in best.text else best

    def _completes(self, line: ChatLine) -> bool:
        """A reading that goes on where the cut one stopped (#587): wins however often the cut
        one was read. Glued map capitals don't make a reading longer."""
        return self.cut is not None and _folded(_GLUED.sub("", line.text)).startswith(
            self.cut + " "
        )

    def total(self) -> int:
        """How often this line was read, all readings together."""
        return sum(self.readings.values())

    @property
    def weak(self) -> bool:
        """No good reading yet: worth reading again while it's on screen (#195)."""
        return self.best.quality < GOOD

    def add(self, line: ChatLine) -> None:
        if self.name is not None and line.speaker != self.name and marks_name(line.speaker):
            line = replace(line, speaker=self.name)  # the same name read the other way (#686)
        k = key(line)
        self.readings[k] += 1
        kept, other = self.lines.get(k), line
        if kept is None or line.quality > kept.quality:
            kept, other = line, kept
        # A line read the moment it is sent can come before its channel icon is there to be
        # told (#633: the chat-trained reader is that quick). The channel a later reading of
        # the same text knows isn't lost to the first one's better score.
        if kept.channel == "unknown" and other is not None and other.channel != "unknown":
            kept = replace(kept, channel=other.channel)
        self.lines[k] = kept
        self.match_keys.add(match_key(line))
        self.last = line

    def shows_best(self) -> bool:
        """The newest reading says what the best one says: this frame's picture of the line is
        the picture of what gets stored (#685). Not `best is last`: the best reading is the
        first of its kind, and the same words read again are another object."""
        last, best = self.last, self.best
        return last is not None and (last.speaker, _plain(last.text)) == (
            best.speaker, _plain(best.text))  # fmt: skip

    def similarity(self, k: str) -> float:
        return max(_similar(k, known) for known in self.match_keys)


class Dedup:
    def __init__(self, keep: int = KEEP, fade_s: float = FADE_S,
                 ids: Iterator[int] | None = None) -> None:  # fmt: skip
        self._keep, self._fade_s = keep, fade_s
        self.recent: list[Yap] = []
        # Shared by a live and a kept stream read side by side (#597): yap ids never clash.
        self.ids = ids if ids is not None else itertools.count(1)
        self._open_until = -1.0  # the history stays on screen for a while after the chat closes
        self.unstored: list[ChatLine] = []  # rows seen twice but never stored, this read (#425)
        self._between_seen: dict[tuple[str, int], int] = {}  # a missed line, read how often
        # key -> (times seen, last seen, first seen)
        self._seen_unstored: dict[str, tuple[int, float, float]] = {}
        # This read's reported rows, by id(): (the known line below it, rows up from that, first
        # seen): where adopt() puts them (#602).
        self._where: dict[int, tuple[Yap, int, float]] = {}
        self._on_screen: set[int] = set()  # the known lines this read matched
        self._read: tuple[float, int] | None = None  # the read before: when, and its rows

    def on_screen(self) -> list[Yap]:
        """The known lines the last read matched."""
        return [yap for yap in self.recent if yap.id in self._on_screen]

    def update(self, ts: float, lines: list[ChatLine]) -> tuple[list[Yap], list[Yap]]:
        """(new, improved): yaps first seen in this frame, and earlier ones read better now."""
        if any(line.kind == "input" for line in lines):
            self._open_until = ts + HISTORY_S
        # Sending a line closes the chat box, but the history it showed fades only later (#179):
        # "[x]: Hello!" from 20 s ago is still the same line, not a new one.
        chat_open = ts <= self._open_until
        lines = [line for line in lines if line.kind in YAP_KINDS]
        pairs = self._align([match_key(line) for line in lines])
        # Three known lines in order, two of them long faded: the opened chat's history, also
        # when its input row wasn't read (light OCR, #432), so they aren't new again.
        faded = sum(1 for _, j in pairs if ts - self.recent[j].first_seen > self._fade_s)
        history = len(pairs) >= 3 and faded >= 2
        pairs = [p for n, p in enumerate(pairs) if self._valid(ts, pairs, n, chat_open or history)]
        steady = self._steady(ts, lines, pairs)  # before the lines get this read's boxes
        self._read = (ts, len(lines))
        improved = []
        for i, j in pairs:
            yap = self.recent[j]
            before = _stored(yap.best)
            yap.add(lines[i])
            yap.seen = ts
            if _stored(yap.best) != before:
                improved.append(yap)
        on_screen = {self.recent[j].id for _, j in pairs}  # before _between moves the indexes
        known = [(i, self.recent[j]) for i, j in pairs]
        self._on_screen = on_screen
        missed = self._between(ts, lines, pairs)
        last = pairs[-1][0] if pairs else -1
        new = []
        for line in lines[last + 1 :]:
            whole = self._part_of(line, ts, on_screen)
            if whole is not None:  # the beginning of a known line, or that line read whole
                if len(_folded(line.text)) > len(_folded(whole.best.text)):
                    before = _stored(whole.best)
                    cut = _folded(whole.best.text)
                    one_row = not _wraps(whole.best)  # before the add: it may be the best now
                    whole.add(line)
                    # read cut again and again, or its wrapped whole (#653): any good whole reading
                    if whole.total() > 3 or (_wraps(line) and one_row):
                        whole.cut = cut
                    if _stored(whole.best) != before and whole not in improved:
                        improved.append(whole)
                continue
            if (twin := self._marks_twin(line, ts, on_screen)) is not None:
                # known as that line from now on; the name it was stored with stays, however
                # often the other reading comes. This row is it: the next one isn't.
                twin.name = twin.best.speaker
                twin.match_keys.add(match_key(line))
                on_screen.add(twin.id)
                continue
            if (holed := self._holed_of(line, ts, on_screen)) is not None:
                # the same line with a hole in one reading (#685): never a second line
                longer = len(_folded(line.text)) > len(_folded(holed.best.text))
                if longer and line.quality >= GOOD:
                    before = _stored(holed.best)
                    holed.add(line)
                    holed.whole = key(line)  # the whole one wins, however often the cut was read
                    if _stored(holed.best) != before and holed not in improved:
                        improved.append(holed)
                elif not longer:
                    # known as this line from now on; the whole reading stays what it says,
                    # however often the holed one is read
                    if holed.whole is None:
                        holed.whole = key(holed.best)
                    holed.match_keys.add(match_key(line))
                continue
            same = self._same_row(line, ts, on_screen, chat_open, steady) if steady else None
            if same is not None:  # that line read another way (#887): never a second line
                before = _stored(same.best)
                same.add(line)
                same.seen = ts
                on_screen.add(same.id)
                if _stored(same.best) != before and same not in improved:
                    improved.append(same)
                continue
            yap = Yap(next(self.ids), ts, seen=ts)
            yap.add(line)
            new.append(yap)
        self.recent = (self.recent + new)[-self._keep :]
        used = {i for i, _ in pairs} | set(range(last + 1, len(lines)))
        used |= {i for i, line in enumerate(lines) if any(line is y.last for _, y in missed)}
        rows = [(i, line) for i, line in enumerate(lines) if i not in used]
        self.unstored = self._unstored(ts, rows, known)
        return [yap for _, yap in missed] + new, improved

    def _steady(self, ts: float, lines: list[ChatLine], pairs: list[tuple[int, int]]) -> int:
        """The box hasn't scrolled since the read before (#887): as many rows as then, and
        every known line of this read stands where it stood. 2: a known line shows it. 1: the
        box holds a single row and nothing else to go by; there the name has to fit too. 0:
        it moved, or a frame in which every line was misread proves nothing. A new line makes
        one row more, or moves the others up in a full box."""
        if self._read is None or ts - self._read[0] > SAME_ROW_S or len(lines) != self._read[1]:
            return 0
        known = [(lines[i], self.recent[j].last) for i, j in pairs]
        if not known:
            return 1 if len(lines) == 1 else 0
        return 2 if all(was is not None and _same_place(line, was) for line, was in known) else 0

    def _same_row(self, line: ChatLine, ts: float, on_screen: AbstractSet[int],
                  chat_open: bool, steady: int = 2) -> "Yap | None":  # fmt: skip
        """The fresh line a new-looking row is another reading of (#887): it stood in this very
        row, isn't on screen anywhere else in this read, and is too young to have faded (in an
        opened chat nothing fades: there, read a moment ago). Only where one of the two readings
        is weak: two good readings that differ are two lines. Call only in a steady box; where
        no other line shows that it stood still (`steady` 1), only by a name that may be the
        same: the weak line may have moved up unread while a new one took its row."""
        for yap in reversed(self.recent):
            said, was = yap.best, yap.last
            if yap.id in on_screen or was is None or said.kind != line.kind:
                continue
            read = yap.seen if yap.seen is not None else yap.first_seen
            there = ts - yap.first_seen <= SAME_ROW_S or (chat_open and ts - read <= SAME_ROW_S)
            if not there or not _same_place(line, was):
                continue
            if steady < 2 and not _near(said.speaker, line.speaker):
                continue
            if line.quality < GOOD or said.quality < GOOD:
                return yap
        return None

    def _unstored(self, ts: float, rows: list[tuple[int, ChatLine]],
                  known: list[tuple[int, Yap]]) -> list[ChatLine]:  # fmt: skip
        """Rows read well that look like no known line, yet weren't stored (#425): above the
        oldest known line of an opened chat box, or between known lines where one was skipped.
        The second time one is seen it's reported, once: the reader stores it with adopt() if
        it isn't in the database either (#602)."""
        self._seen_unstored = {k: v for k, v in self._seen_unstored.items()
                               if ts - v[1] <= UNSTORED_S}  # fmt: skip
        report, self._where = [], {}
        for i, line in rows:
            k = match_key(line)
            if line.quality < GOOD or any(y.similarity(k) >= SAME for y in self.recent):
                continue
            seen, last, first = self._seen_unstored.get(k, (0, None, ts))
            if last == ts:
                continue  # twice in one frame is still one reading (#432)
            self._seen_unstored[k] = (seen + 1, ts, first)
            if seen + 1 == 2:
                report.append(line)
                # only rows below the last known line are new, so every row here has one below
                at, below = next((n, yap) for n, yap in known if n > i)
                self._where[id(line)] = (below, at - i, first)
        return report

    def adopt(self, line: ChatLine) -> tuple[Yap, Yap] | None:
        """A row this read reported becomes a line after all (#602): (it, the known line right
        below it). Only with an older known line than that one: the chat box shows lines without
        holes, so a row above a known line that isn't the known line before it was said between
        the two and missed. Above the oldest line known, it's the history from before anything
        was read (#179): None. It goes into the history above the line below it, so the next
        reads know it; at the time it was first seen, but between its two neighbours' times."""
        where = self._where.pop(id(line), None)
        if where is None or where[0] not in self.recent[1:]:
            return None
        below, up, first = where
        at = self.recent.index(below)
        ts = max(self.recent[at - 1].first_seen, min(first, below.first_seen - 0.001 * up))
        yap = Yap(next(self.ids), ts)
        yap.add(line)
        self.recent.insert(at, yap)
        self._seen_unstored.pop(match_key(line), None)
        return yap, below

    def misread_of(self, line: ChatLine) -> Yap | None:
        """A known line right above the one below this reported row, not matched in this read,
        by a similar name with a similar text (#602): the row may be that line read a little
        wrong ("[Plp]: gg" for "[Pip]: gg" is under the bar for one line, #423), not a lost one."""
        where = self._where.get(id(line))
        if where is None or where[0] not in self.recent:
            return None
        below, up, _ = where
        text = _folded(line.text)
        # Only the known lines where this row stands (#653): `up` rows above the one below, and
        # one more for a row missed in between. The text alone, not the whole key: a long name
        # made "hehe :3" the same speaker's ":(" minutes before (77 of 70).
        above = self.recent[: self.recent.index(below)]
        for yap in list(reversed(above))[: up + 1]:
            if yap.id in self._on_screen:
                break  # on screen as itself: what's above it is no neighbour of this row
            said = yap.best
            if (
                said.kind == line.kind
                and _near(said.speaker, line.speaker)
                and fuzz.ratio(_folded(said.text), text) >= NEAR_NAME
            ):
                return yap
        return None

    def whole_of(self, line: ChatLine) -> Yap | None:
        """The known line a reported row is the whole of (#609): "... half the game, he walls
        me" seen twice in the opened chat for a line stored up to "... half the". Three words of
        the cut text at least, by a similar name; glued map capitals never make a line longer.
        Changes nothing: complete() does."""
        text = _folded(_GLUED.sub("", line.text))
        for yap in reversed(self.recent):
            said = yap.best
            if said.kind != line.kind or not _same_speaker(said.speaker, line.speaker):
                continue
            cut = _folded(_GLUED.sub("", said.text))
            if len(cut.split()) >= 3 and len(text) > len(cut) and text.startswith(cut):
                return yap
            # stored with a hole in it (#685), its whole reading seen above newer lines
            if (said.kind == "message" and _wraps(line) and _wraps(said)
                    and line.quality >= GOOD and _holed(cut, text)):  # fmt: skip
                return yap
        return None

    def complete(self, line: ChatLine, yap: Yap) -> None:
        """The row becomes that line's reading, however often the cut one was read."""
        yap.add(line)
        yap.whole = key(line)
        self._where.pop(id(line), None)
        self._seen_unstored.pop(match_key(line), None)

    def piece_of(self, line: ChatLine) -> Yap | None:
        """A known line by a similar name that starts with this row, or that this row starts
        with (#602): one of the two is a cut reading of the other (#432), not a line of its own.
        Three words at least, so "gg" isn't taken for the start of "gg wp"; the beginning of a
        known line counts from four letters, as for new rows ("so please n", #432)."""
        if (part := self._part_of(line) or self._holed_of(line)) is not None:
            return part
        text = _folded(_GLUED.sub("", line.text))
        for yap in reversed(self.recent):
            said = yap.best
            if said.kind != line.kind or not _same_speaker(said.speaker, line.speaker):
                continue
            short, long = sorted((_folded(_GLUED.sub("", said.text)), text), key=len)
            if len(short.split()) >= 3 and long.startswith(short + " "):
                return yap
        return None

    def _marks_twin(self, line: ChatLine, ts: float,
                    on_screen: AbstractSet[int]) -> "Yap | None":  # fmt: skip
        """A fresh line with the same words whose name is the same unreadable name read the
        other way (#686): a name of tiny marks comes out as "[°]" in one frame and as "[]" in
        the next, and a short line ("gg wp") was stored once by "°" and once by "?". Only a
        name without any letter or digit can be it: "gg" by "?" and "gg" by Bo are two lines.
        The very same words, in the same channel: "<3" and ":3" fold to the same nothing."""
        text, plain = _folded(line.text), _plain(line.text).lower()
        if not text or not marks_name(line.speaker):
            return None
        for yap in reversed(self.recent):
            said = yap.best
            if (yap.id in on_screen or said.kind != line.kind
                    or ts - yap.first_seen > self._fade_s
                    or _plain(said.text).lower() != plain
                    or "unknown" not in (said.channel, line.channel)
                    and said.channel != line.channel):  # fmt: skip
                continue
            names = (said.speaker, line.speaker)
            if UNREADABLE in names and names[0] != names[1] and marks_name(said.speaker):
                return yap
        return None

    def _holed_of(self, line: ChatLine, ts: float | None = None,
                  on_screen: AbstractSet[int] = frozenset()) -> "Yap | None":  # fmt: skip
        """A fresh line by a similar name that is this row with a hole in it, or the other way
        round (#685). Only where both cover two rows: the hole is the end of the first row, so
        the holed reading has its second row too, and a short one-row line typed after a long
        one ("gg wp everyone thanks") is never taken for it. Never a line this read shows as
        itself: two rows of one frame are two lines. With a time, only while the line is on
        screen; without, a row from the opened chat's history, whenever it was said."""
        text = _folded(line.text)
        for yap in reversed(self.recent):
            if yap.id in on_screen:
                continue
            said = yap.best
            # typed chat only: callouts are fixed texts that start and end alike ("Enemy Roadhog
            # at Low Health!" / "... at Critical Health!")
            late = ts is not None and ts - yap.first_seen > FADE_S
            if (line.kind != "message" or said.kind != line.kind or late
                    or not (_wraps(line) and _wraps(said))
                    or not _same_speaker(said.speaker, line.speaker)):  # fmt: skip
                continue
            other = _folded(said.text)
            if _holed(other, text) or _holed(text, other):
                return yap
        return None

    def _part_of(self, line: ChatLine, ts: float | None = None,
                 on_screen: AbstractSet[int] = frozenset()) -> "Yap | None":  # fmt: skip
        """A recent line this row is the beginning of, or whose beginning it is, said by a
        similar name (#432): light OCR read "so please n" and "were in the" off longer lines.
        A longer row completes a known line read at most twice, or a callout read often but
        still fresh and not on screen next to it (#587): its wrapped second row ("charging!
        42%") came into the box seconds after "My ultimate (EMP) is" was read again and again.
        Only callouts: their texts are fixed, so one that starts another is a cut reading; a
        typed "nice" and then "nice shot" are two lines. Glued map text doesn't count."""
        text = _folded(line.text)
        if len(text) < PART_MIN:
            return None
        for yap in reversed(self.recent):
            said = yap.best
            if said.kind != line.kind or not _same_speaker(said.speaker, line.speaker):
                continue
            other = _folded(said.text)
            if len(other) < PART_MIN or other == text:
                continue
            if other.startswith(text):
                return yap
            fresh = (line.kind == "comms" and ts is not None and ts - yap.first_seen <= FADE_S
                     and yap.id not in on_screen
                     and _folded(_GLUED.sub("", line.text)).startswith(other + " "))  # fmt: skip
            wrap = (line.kind == "message" and ts is not None and ts - yap.first_seen <= WRAP_S
                    and yap.id not in on_screen and _wraps(line) and not _wraps(said)
                    and len(other.split()) >= 3
                    and _folded(_GLUED.sub("", line.text)).startswith(other + " "))  # fmt: skip
            if text.startswith(other) and (yap.total() <= 2 or fresh or wrap):
                return yap
        return None

    def _between(self, ts: float, lines: list[ChatLine], pairs: list) -> list[tuple[int, Yap]]:
        """Rows between two known lines that follow each other, matching nothing: lines an
        earlier read missed (#423). Only new rows were the ones below the last known line, so
        "[MoonPebble]: Tracks" and "You endorsed Nibbler!", seen later between two stored lines,
        were never stored. Only good readings that look like no known line count; where known
        lines were skipped in between, a row may be one of them misread, so it doesn't."""
        found: list[tuple[int, Yap]] = []
        for (i0, j0), (i1, j1) in zip(pairs, pairs[1:], strict=False):
            if j1 != j0 + 1:
                continue
            above, below = self.recent[j0], self.recent[j1]
            rows = lines[i0 + 1 : i1]
            for step, line in enumerate(rows, start=1):
                k = match_key(line)
                if line.quality < GOOD or any(y.similarity(k) >= SAME for y in self.recent):
                    continue
                if self._part_of(line) is not None:
                    continue  # a piece of a known line (#432)
                seen = self._between_seen.get((k, above.id), 0) + 1
                self._between_seen[(k, above.id)] = seen
                if seen < 2:
                    continue  # read the same way twice first: never from one reading (#432)
                # between the lines around it, so it sorts where it was said
                gap = below.first_seen - above.first_seen
                at = above.first_seen + gap * step / (len(rows) + 1)
                yap = Yap(next(self.ids), min(ts, at), after=above.id)
                yap.add(line)
                found.append((j0, yap))
        if found:  # into the history at their place, for the next reads
            inserted: dict[int, list[Yap]] = {}
            for j, yap in found:
                inserted.setdefault(j, []).append(yap)
            self.recent = [
                y for j, old in enumerate(self.recent) for y in (old, *inserted.get(j, []))
            ]
        return found

    def _align(self, keys: list[str]) -> list[tuple[int, int]]:
        """Matched (line, recent) index pairs, in order: most matches, then the newest entries,
        then the most similar readings.

        Lines on screen are the most recent ones, so among equally many matches the newest
        entries win, even if an older one was once read a little more exactly (#134). For the
        same entries, similarity decides ("hi" matches "hi", not "o/" by the same speaker).
        """
        n, m = len(keys), len(self.recent)
        score = [[(0, 0, 0.0)] * (m + 1) for _ in range(n + 1)]
        # the score via matching i with j
        diagonal: list[list[tuple[int, int, float] | None]] = [
            [None] * (m + 1) for _ in range(n + 1)
        ]
        for i in range(1, n + 1):
            for j in range(1, m + 1):
                best = max(score[i - 1][j], score[i][j - 1])
                similar = self.recent[j - 1].similarity(keys[i - 1])
                if similar >= SAME:
                    count, newest, total = score[i - 1][j - 1]
                    via = (count + 1, newest + j, total + similar)
                    diagonal[i][j] = via
                    best = max(best, via)
                score[i][j] = best
        # Walking back from the newest entry and matching as soon as it's as good: on a tie the
        # newest entry wins, so "Group up!" said again isn't paired with the old one (#129).
        pairs, i, j = [], n, m
        while i and j:
            if diagonal[i][j] == score[i][j] and score[i - 1][j] == score[i][j]:
                i -= 1  # an earlier row is just as good for this entry: the stored line stays
                # where it was and this row is a repeat below it (#296), not the line itself
            elif diagonal[i][j] == score[i][j]:
                pairs.append((i - 1, j - 1))
                i, j = i - 1, j - 1
            elif score[i][j] == score[i - 1][j]:
                i -= 1
            else:
                j -= 1
        return pairs[::-1]

    def _valid(self, ts: float, pairs: list[tuple[int, int]], n: int, chat_open: bool) -> bool:
        """A faded line can only be on screen again in an opened chat, next to its neighbours."""
        i, j = pairs[n]
        if chat_open or ts - self.recent[j].first_seen <= self._fade_s:
            return True
        neighbours = pairs[max(0, n - 1) : n] + pairs[n + 1 : n + 2]
        return any(abs(i - a) == 1 and 1 <= abs(j - b) <= 2 for a, b in neighbours)
