"""AI correction (#637): a doubtful chat line is re-read from its picture by a vision model.

What is sent: the line picture only (one chat row as #120 keeps it: icon, name, text), nothing
else from the screen, no DB data (Marv, 2026-11-26: names may go along in the picture). With the
user's own OpenRouter key, through the same routing as AI translation: zero data retention, no
data collection, never Google Vertex (#583). Off without a key; spends from the same monthly cap.

The #637 spike (200 hard lines): Claude Haiku 5.5 fixed 24 stored lines and broke 2, about
$0.00005 a line and ~1 s; Sonnet 5.5 is the fallback (more accurate, 26x the price, must think
a little). The cheap vision models broke as many lines as they fixed, so none of them.

This module asks and answers; the reader decides which lines to send (`triggers`) and stores
the answer as a second reading, never over a hand edit.
"""

import base64
import http.client
import json
import logging
import re
import threading
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass, field

import cv2
from rapidfuzz import fuzz

from yaptracker import ai_translate, glyphs, icons, images
from yaptracker.ai_translate import PROVIDER, URL, Spend
from yaptracker.capture.source import Region
from yaptracker.days import day_of
from yaptracker.dedup import _folded, _same_speaker
from yaptracker.glyphs import GLYPH
from yaptracker.identity import clean
from yaptracker.ocr.engine import OcrLine
from yaptracker.parser import _TRAILING_GLYPH, UNREADABLE
from yaptracker.parser import parse as parse_chat
from yaptracker.quality import _chat_character

log = logging.getLogger(__name__)

MODEL = "anthropic/claude-haiku-5.5"
FALLBACK = "anthropic/claude-sonnet-5.5"
THINKS = {FALLBACK}  # its endpoint refuses "no reasoning" (the spike: 400)
TIMEOUT_S = 8.0  # the spike: 2 s at most for Haiku, 5.5 s for Sonnet
EVENING_LIMIT = 300  # lines a night at most (#637); the monthly cap is the other brake
PROMPT = (
    "This picture is one row of Overwatch's in-game text chat. Transcribe it exactly, "
    "character by character: brackets, colons, punctuation, capitals, umlauts and ß as shown. "
    "Names and slang are spelled unusually on purpose: never correct spelling, never complete "
    "or translate anything. Leave out the small channel icon at the very start of the row. "
    "Where the row shows an emoji or a game icon, write ◇ in its place. "
    'Answer with JSON only: {"text": "<the row>", "icons": ["<what each ◇ shows, 1-3 words>"]}'
)


@dataclass
class Correction:
    row: str | None = None  # the whole row as the model read it ("[Name]: text")
    icons: list[str] = field(default_factory=list)  # what each ◇ shows, in words
    model: str | None = None
    error: str | None = None  # why there is none: ai_translate's messages


def request(key: str, model: str, png: bytes) -> urllib.request.Request:
    picture = "data:image/png;base64," + base64.b64encode(png).decode("ascii")
    body = {
        "model": model,
        "messages": [
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": PROMPT},
                    {"type": "image_url", "image_url": {"url": picture}},
                ],
            }
        ],  # fmt: skip
        "provider": PROVIDER,
        "usage": {"include": True},
        "temperature": 0,
        "max_tokens": 1300 if model in THINKS else 300,  # thinking counts against it
        "reasoning": ai_translate.LITTLE_THINKING if model in THINKS else ai_translate.NO_THINKING,
    }
    return urllib.request.Request(
        URL,
        data=json.dumps(body).encode("utf-8"),
        method="POST",
        headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json",
                 "X-Title": "YapTracker"},
    )  # fmt: skip


def parse(content: str) -> tuple[str, list[str]]:
    """(row, icons) from the answer: its first JSON object (Haiku sometimes adds a remark after
    it), the channel icon some models write as a leading ◇ taken off."""
    if not isinstance(content, str) or "{" not in content:
        raise ValueError("no JSON in the answer")
    found, _ = json.JSONDecoder().raw_decode(content[content.find("{") :])
    row = found.get("text")
    if not isinstance(row, str) or not row.strip():
        raise ValueError("an answer without text")
    row = " ".join(row.lstrip(GLYPH + " ").split())
    if not row:  # only the channel icon: nothing read
        raise ValueError("an answer without text")
    icons = found.get("icons") or []
    icons = [icons] if isinstance(icons, str) else icons if isinstance(icons, list) else []
    return row, [str(icon) for icon in icons if isinstance(icon, (str, int))]


class Corrector:
    """Asks on the caller's thread (the reader's own correction thread, never capture or OCR).
    Default model first, the fallback when it fails; one request at a time, so the cap and the
    evening's limit are checked and counted together."""

    def __init__(self, key: Callable[[], str], cap: Callable[[], float], spend: Spend,
                 limit: Callable[[], int] = lambda: EVENING_LIMIT,
                 send: Callable[..., dict] = ai_translate._open,
                 clock: Callable[[], float] = time.time) -> None:  # fmt: skip
        self._key, self._cap, self.spend, self._limit = key, cap, spend, limit
        self._send, self._clock = send, clock
        self._sending = threading.Lock()
        self.evening: str | None = None
        self.sent_tonight = 0  # lines sent this evening, for Settings and the limit

    def correct(self, png: bytes) -> Correction:
        key = (self._key() or "").strip()
        if not key:
            return Correction(error=ai_translate.NO_KEY)
        with self._sending:
            tonight = day_of(self._clock())
            if tonight != self.evening:
                self.evening, self.sent_tonight = tonight, 0
            if self.sent_tonight >= self._limit():
                return Correction(error=f"Tonight's {self._limit()} lines are corrected: no more.")
            cap = self._cap()
            if self.spend.used() >= cap:
                return Correction(error=ai_translate.capped(cap))
            got = self._ask(key, MODEL, png)
            if got.error is not None and got.error not in _FINAL:
                if self.spend.used() >= cap:  # the first answer may have used the rest
                    return Correction(error=ai_translate.capped(cap))
                got = self._ask(key, FALLBACK, png)
            if got.error != ai_translate.OFFLINE:  # what reached OpenRouter counts (and costs)
                self.sent_tonight += 1
            return got

    def _ask(self, key: str, model: str, png: bytes) -> Correction:
        timeout = ai_translate.THINKING_TIMEOUT_S if model in THINKS else TIMEOUT_S
        try:
            answer = self._send(request(key, model, png), timeout)
            self.spend.add(float((answer.get("usage") or {}).get("cost") or 0.0))
            row, named = parse(answer["choices"][0]["message"]["content"])
        except urllib.error.HTTPError as error:
            log.info("correct: OpenRouter said %s (%s)", error.code, model)
            return Correction(error=ai_translate._HTTP.get(error.code, ai_translate.FAILED))
        except (urllib.error.URLError, TimeoutError, OSError,
                http.client.HTTPException) as error:  # fmt: skip
            log.info("correct: OpenRouter not reached (%s)", type(error).__name__)
            if isinstance(error, TimeoutError) or "timed out" in str(error):
                self.spend.add(COST_GUESS.get(model, ai_translate.UNKNOWN_COST))  # billed anyway
                return Correction(error=TIMED_OUT)
            return Correction(error=ai_translate.OFFLINE)
        except (ValueError, KeyError, IndexError, TypeError, AttributeError) as error:
            log.info("correct: odd answer from %s (%s)", model, type(error).__name__)
            return Correction(error=ai_translate.FAILED)
        return Correction(row=row, icons=named, model=model)


TIMED_OUT = "The AI took too long with this line."
COST_GUESS = {MODEL: 0.0001, FALLBACK: 0.0026}  # US dollars: twice what a line cost in the spike
# Asking the fallback won't help: the key, the credit, the network is the problem, not the model.
_FINAL = {ai_translate.WRONG_KEY, ai_translate.NO_CREDIT, ai_translate.OFFLINE}


# --- which lines are worth it (#637) -------------------------------------------------------
# Not OCR's confidence: the POC showed RapidOCR confidently wrong (85 of 10,776 lines < 0.9).
NEAR_NAME = 80  # fuzzy ratio to a known name, but not the name itself
SHORT = 3  # characters of text
_UMLAUT = re.compile(r"[äöüßÄÖÜ]")


def triggers(text: str, speaker: str | None, channel: str, *, readings_disagree: bool,
             wrapped: bool, known_names: list[str], edited_speakers: set[str],
             looks_german: Callable[[str], bool]) -> set[str]:  # fmt: skip
    """Why this stored line is doubtful, by #637's triggers; empty: not worth sending."""
    why = set()
    if readings_disagree:
        why.add("readings disagree")
    if speaker:
        name = speaker.lower()
        near = [n for n in known_names if n != name and fuzz.ratio(name, n) >= NEAR_NAME]
        if near and name not in known_names:
            why.add("name near-miss")
        if name in edited_speakers:
            why.add("speaker edited lately")
    if GLYPH in text or "[icon:" in text:
        why.add("icon")
    if channel != "system":
        if _UMLAUT.search(text) or looks_german(text):
            why.add("German")
        if len(text.strip()) <= SHORT:
            why.add("very short")
        if mostly_symbols(text):
            why.add("symbols")  # a kaomoji: the reader lacks most of its characters (#893)
    if wrapped:
        why.add("wrapped")
    return why


# --- never a worse reading than OCR's (#685) ------------------------------------------------
# The AI reads one picture; OCR read the line many times. Where the AI's answer loses something
# OCR had, OCR's stays: refusing a good correction costs nothing, taking a bad one loses chat.
PIECE = 2  # digits: OCR's reading of a character it doesn't know is a letter or this short
SAME_WORD = 70  # fuzzy ratio: the AI's word is OCR's word, a letter or two read differently
_WORD = re.compile(r"[^\W_]+")
_REPEAT = re.compile(r"(.)\1+")
_LONG_RUN = re.compile(r"(.)\1\1")  # "nooooo", "funnn": letters repeated on purpose
_NAMED_ICON = re.compile(r"\[icon:[a-z0-9-]+\]")  # as glyphs: a "◇" icons.py knew (#121)
_SECOND_SPEAKER = re.compile(r"\[[^\[\]]{0,30}\]\s*[:：]")  # "[Name]:" inside a text


def mostly_symbols(text: str) -> bool:
    """More marks than letters and digits: a kaomoji or an emoticon ("(*", "*__*", "(I)" for a
    table flip), icons not counted (#887). The AI can't know what such a line says: it made
    "(*_^)" of an OCR "(*". OCR's text stays, and the line's picture shows what was typed."""
    shown = [ch for ch in glyphs.unnamed(text).replace(GLYPH, "") if not ch.isspace()]
    return 2 * sum(ch.isalnum() for ch in shown) < len(shown)


SYMBOLS = "symbols"


def beyond_ocr(text: str) -> bool:
    """The text has characters the chat reader can't write (#893): Japanese letters, box
    drawing, the pieces of a kaomoji. An answer with them didn't come from guessing at OCR's
    reading: they are in the picture."""
    return any(not (ch.isspace() or _chat_character(ch)) for ch in text)


def symbols(ocr: str, ai: str) -> str | None:
    """Why OCR's text stays: both readings are a kaomoji, and not the same one (#887). Words
    where OCR read marks, or an icon it read as a mark, are still taken: those the AI can
    read. So is a kaomoji with characters OCR can't write (#893): only one OCR could have
    read itself is a guess ("(*_^)" for an OCR "(*")."""
    return SYMBOLS if mostly_symbols(ocr) and mostly_symbols(ai) and not beyond_ocr(ai) else None


def two_lines(text: str) -> bool:
    """Another speaker's row glued onto this line (#686): never sent as one line."""
    return _SECOND_SPEAKER.search(glyphs.unnamed(text)) is not None  # not "[icon:heal]: x"


def _near(word: str, words: list[str]) -> bool:
    return any(fuzz.ratio(word, other) >= SAME_WORD for other in words)


def _split(letter: str, word: str) -> bool:
    """The letter stands in more than one place of the word: "nooocooc" for "noooooo"."""
    return len(re.findall(re.escape(letter) + "+", word)) > 1


def _runs(text: str) -> list[int]:
    return [len(m.group(0)) for m in re.finditer(r"(.)\1*", text)]


def worse_text(ocr: str, ai: str) -> str | None:
    """Why the AI's text is worse than OCR's; None when it may be taken. Nothing OCR read is
    taken for map text glued on or an icon read as a letter here: "GG WP" at the end of a line
    looks just like it, and keeping OCR's reading loses nothing."""
    if len(_NAMED_ICON.findall(ocr)) > glyphs.unnamed(ai).count(GLYPH):
        return "loses an icon OCR knew"  # a bare ◇ may go: bright map is often read as one
    had, got = _WORD.findall(_folded(ocr)), _WORD.findall(_folded(ai))
    # Where the AI read characters OCR can't write, OCR's single letters and digits are what
    # it made of them, not words (#893: "I 5 *_*13" for a kaomoji). At most as many as the
    # AI has such characters and icons: "gg" and "wp" are words, and one heart hides no three.
    unknown = sum(not (ch.isspace() or _chat_character(ch)) or ch == GLYPH
                  for ch in glyphs.unnamed(ai))  # fmt: skip
    pieces = [w for w in had if w not in got and (len(w) == 1 or (len(w) <= PIECE and w.isdigit()))]
    if beyond_ocr(ai) and len(pieces) <= unknown:
        had = [w for w in had if w not in pieces]
    whole, read = "".join(had), "".join(got)
    if len(read) < len(whole) and whole.startswith(read):
        return "cut: the end OCR read is missing"
    if len(got) < len(had):
        lost = [w for w in had if w not in got and not _near(w, got)]
        new = [w for w in got if w not in had and not _near(w, had)]
        if len(lost) > len(new):  # fewer words and little new: dropped, not read differently
            return "drops words OCR read"
    # The same letters, repeated differently: "helo" -> "hello" is a fix; a run made shorter
    # ("roadtripp" -> "roadtrip") or a long one changed ("heiiii") is spelling.
    same_letters = _REPEAT.sub(r"\1", whole) == _REPEAT.sub(r"\1", read)
    if whole != read and same_letters and any(
            now < was or (was >= 3 and now != was)
            for was, now in zip(_runs(whole), _runs(read), strict=True)):  # fmt: skip
        return "only repeated letters differ: spelling is never fixed"
    if len(got) == len(had):
        for was, now in zip(had, got, strict=True):
            if was != now and fuzz.ratio(was, now) >= SAME_WORD and any(
                    _split(letter, now) and not _split(letter, was)
                    for letter in {m.group(1) for m in _LONG_RUN.finditer(was)}):  # fmt: skip
                return "garbles a run of letters"
    return None


@dataclass(frozen=True)
class Names:
    """The names a corrected speaker is checked against, lower case: the own and crew names as
    set in Settings and the names worth trusting (`Store.trusted_names` and the spellings
    OCR read on a few lines, `Store.names_read_often`; not every name: OCR's misreading is a
    player or an alias itself by the time the AI answers). `role` says
    who is me or crew, misread a little too."""

    own: frozenset[str] = frozenset()
    trusted: frozenset[str] = frozenset()
    role: Callable[[str | None], object] = lambda name: None


def name_to_keep(ocr: str | None, ai: str | None, names: Names) -> str | None:
    """Why OCR's name stays; None when the AI's may be taken. The AI's name only replaces
    OCR's when it is exactly a name we trust and OCR's isn't: it never makes a new player
    (#685: one fancy name read four ways became four players, an own name got two letters
    more)."""
    if not ocr or not ai or ai == ocr:
        return None
    if UNREADABLE in (ocr, ai):
        # a name of tiny marks (#686): the AI guessed "°" for it, another mark every time, and
        # an answer without a name is no reason to take a name OCR read away
        return "a name nobody can read stays as OCR has it"
    was, now = clean(ocr).lower(), clean(ai).lower()
    if was == now:
        return None  # capitals only: the same player
    if was in names.own:
        return "an own or crew name is never changed"
    if now in names.own and names.role(ocr):
        return None  # a misread own or crew name, however often OCR read it that way
    if was in names.trusted:
        return "OCR read a player we know"
    if now in names.own or now in names.trusted:
        return None
    if names.role(ocr):  # only its exact spelling may replace a misread own or crew name
        return "an own or crew name is never changed"
    return "the AI's name is no player we know"


@dataclass
class Judged:
    """What of the AI's row is stored (#685). `skip`: why nothing of it is."""

    speaker: str | None = None
    text: str = ""
    refused: list[tuple[str, str]] = field(default_factory=list)  # (name | text, why)
    skip: str | None = None


def judged(row: str, ocr_speaker: str | None, ocr_text: str, system: bool,
           names: Callable[[], Names] = Names,
           named: Callable[[str], str] = lambda text: text) -> Judged:  # fmt: skip
    """The AI's row against OCR's reading, name and text apart: a good text may come with a
    broken name. The worker stores it, the eval (`tools/correct_eval.py`) counts it.
    `names` is only asked when the names differ; `named` writes a known icon's name for "◇"."""
    parsed = parse_chat([OcrLine(row, 1.0, Region(0, 0, 1, 1))])
    if not parsed:
        return Judged(skip="nothing readable in the answer")
    line = parsed[0]
    if bool(line.speaker) != bool(ocr_speaker):
        # The AI and OCR disagree on whether the row has a name ("Pip: hi" without the
        # brackets): name and text would come apart. OCR's reading stays.
        return Judged(skip="the name doesn't line up")
    if two_lines(line.text) and not two_lines(ocr_text):
        return Judged(skip="another speaker's row in the answer")  # the picture showed two
    got = Judged(line.speaker or ocr_speaker)
    if got.speaker != ocr_speaker and (
            why := name_to_keep(ocr_speaker, got.speaker, names())) is not None:  # fmt: skip
        got.refused.append(("name", why))
        got.speaker = ocr_speaker
    said = line.text
    if system and line.kind == "message" and line.speaker:
        # A system line the parser doesn't know by its words ("[Name] will be avoided ...")
        # reads as chat by Name; stored, it has the name in its text (channels.assign).
        said = f"[{got.speaker}] {_TRAILING_GLYPH.sub('', said)}"
    got.text = named(said) if said.strip() else ocr_text
    differs = glyphs.unnamed(got.text) != glyphs.unnamed(ocr_text)
    why = (symbols(ocr_text, got.text) or worse_text(ocr_text, got.text)) if differs else None
    if why is not None:
        got.refused.append(("text", why))
        got.text = ocr_text
    if system and got.refused:
        # A system line carries its name in its text: half an answer would leave the two
        # saying different names. All of it or none.
        return Judged(skip=f"system line, {got.refused[0][1]}")
    return got


# --- the worker: behind storing, never in the reader's way (#637) -------------------------
# A stored line is sent once it has settled (#685): this long without a change to it. Sent
# 1 s after the first reading, the AI got lines still being read, a cut first row among them.
# Longer than the reader's widest gap in a match (3 s when the CPU is busy, plus the read).
SETTLE_S = 4.0
QUEUE_MAX = 60  # lines waiting at most; a flood drops the oldest (they stay as OCR read them)
SUMMARY_EVERY = 20  # lines sent between two summary lines in the log
REPEAT_S = 20.0  # a row read as a line said this shortly before is that line again (#691)
REPEAT_LETTERS, REPEAT_WORDS = 12, 3  # from this length on it can't be a second "gg" by chance
SENDS = 3  # requests for one line at most: a line that keeps changing is left to OCR (#696)


@dataclass
class Waiting:
    message_id: int
    ts: float
    why: frozenset[str]
    since: float


class Worker:
    """Its own thread: takes doubtful stored lines, sends their picture, stores the AI's reading
    as a second reading. Capture and the reader only append to the queue and never wait.

    `relink(speaker, ts)` gives the player for a corrected name; `saved(message_id)` tells the
    UI; `label(entry)` keeps the correction for training (#608)."""

    def __init__(self, corrector: Corrector, store, picture: Callable[[int, float], object],
                 relink: Callable[[str | None, float], int | None],
                 saved: Callable[[int], None] = lambda message_id: None,
                 label: Callable[[dict], None] = lambda entry: None,
                 enabled: Callable[[], bool] = lambda: True,
                 orphan: Callable[[int], None] = lambda player_id: None,
                 heard: Callable[[int | None, int | None], object] = lambda pid, match: None,
                 names: Callable[[], Names] = Names,
                 clock: Callable[[], float] = time.monotonic) -> None:  # fmt: skip
        self._corrector, self._store, self._picture = corrector, store, picture
        self._relink, self._saved, self._label = relink, saved, label
        self._enabled, self._clock = enabled, clock
        self._orphan, self._heard, self._names = orphan, heard, names
        self._lock = threading.Lock()
        self._queue: list[Waiting] = []
        self._wake = threading.Event()
        self._stop = threading.Event()
        self.counts: dict[str, int] = {}  # trigger -> lines sent this run, for the log
        self.corrected = 0  # lines whose reading the AI changed this run
        self.refused = 0  # answers (text or name) kept out because they were worse (#685)
        self._asked: set[int] = set()  # each line goes to the AI once a run, whatever comes back
        self._again: set[int] = set()  # ...and once more when OCR outgrew the correction (#696)
        self._flying: int | None = None  # the line whose picture is at the AI right now
        self._held = False  # the reader said "not now" for it meanwhile: its answer is stale
        self._after: tuple[float, frozenset[str]] | None = None  # ...and then "now" again
        self._sends: dict[int, int] = {}  # requests per line this run: never more than SENDS
        self._thread: threading.Thread | None = None

    @property
    def sent_tonight(self) -> int:
        """Lines looked at this evening (0 once the evening is over, before the next one)."""
        c = self._corrector
        return c.sent_tonight if c.evening == day_of(c._clock()) else 0

    def submit(self, message_id: int, ts: float, why: set[str]) -> None:
        """Called with every change to a stored line: it waits anew (#685), with the newest
        reading's reasons. No reason any more: it leaves the queue."""
        if not self._enabled():
            return
        with self._lock:
            if message_id in self._asked:
                if message_id == self._flying:
                    if not why:  # its picture is no longer the stored reading's (#696)
                        self._held, self._after = True, None
                    elif self._held:  # the picture is the stored reading's again: afterwards
                        self._after = (ts, frozenset(why))
                return
            waiting = [w for w in self._queue if w.message_id != message_id]
            if not why and len(waiting) == len(self._queue):
                return
            if why:
                waiting.append(Waiting(message_id, ts, frozenset(why), self._clock()))
            self._queue = waiting[-QUEUE_MAX:]
        self._wake.set()

    def forget(self, message_id: int) -> None:
        """OCR read a corrected line longer than the reading the AI saw, and it is OCR's line
        again (#696): it may be sent once more, with the picture of the whole reading."""
        with self._lock:
            if message_id not in self._again:
                self._again.add(message_id)
                self._asked.discard(message_id)

    def start(self) -> None:
        self._thread = threading.Thread(target=self._run, name="ai correct", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._wake.set()

    def _next(self) -> Waiting | None:
        with self._lock:
            if not self._enabled():  # switched off (or the key gone): nothing more goes out
                self._queue.clear()
                return None
            now = self._clock()
            for n, waiting in enumerate(self._queue):
                if now - waiting.since >= SETTLE_S:
                    # asked from here on: a change while it is on its way isn't queued twice,
                    # and a "not now" before the request has left already counts
                    self._asked.add(waiting.message_id)
                    self._flying, self._held, self._after = waiting.message_id, False, None
                    return self._queue.pop(n)
            return None

    def _run(self) -> None:
        while not self._stop.is_set():
            waiting = self._next()
            if waiting is None:
                self._wake.wait(SETTLE_S / 4)
                self._wake.clear()
                continue
            try:
                self.handle(waiting)
            except Exception:  # one odd line must not end the corrections for the evening
                log.exception("correct: line %s", waiting.message_id)

    def _refuse(self, message_id: int, part: str, why: str) -> None:
        self.refused += 1
        log.info("correct: line %s keeps OCR's %s (%s)", message_id, part, why)

    def handle(self, waiting: Waiting) -> None:
        """One line: ask, compare, store. Public for the tests (no thread there)."""
        with self._lock:
            if self._flying != waiting.message_id:  # not through _next: the tests
                self._flying, self._held, self._after = waiting.message_id, False, None
        try:
            self._handle(waiting)
        finally:
            with self._lock:
                self._flying = None

    def _repeats(self, message, speaker: str | None, text: str) -> bool:
        """The AI reads this row as a line the same speaker typed seconds before (#691): the row
        is that line read once more as it faded ("hor nooooooc" for "honey is not vegan
        noooo"), and writing the AI's text into it would make the line stand twice. OCR's
        reading stays. Where OCR read nonsense and the line is long enough not to be a second
        "gg" by chance, the row is hidden (as Delete does, said in the log); a row OCR nearly
        read right may be the same words typed twice and stays as it is.
        Typed chat only: a callout said twice is two callouts, and so are system lines."""

        def words(of: str) -> str:  # repeated letters as one: nobody counts 14 o's
            return _REPEAT.sub(r"\1", _folded(of))

        said = words(text)
        if (
            message.hero or message.channel == "system" or not said or said == words(message.text)
        ):  # the name or an icon changed, not the words
            return False
        for other in self._store.lines_since(message.ts - REPEAT_S):
            same = (
                other.speaker_raw == speaker
                or _same_speaker(other.speaker_raw, speaker)
                or (other.player_id is not None and other.player_id == message.player_id)
            )
            texts = [other.text] + ([other.original_text] if other.original_text else [])
            if (other.id == message.id or other.ts > message.ts or not same or other.hero
                    or other.match_id != message.match_id or other.channel != message.channel
                    or said not in map(words, texts)
                    or not self._store.is_live(other.id)):  # fmt: skip
                continue
            self.refused += 1
            letters = len(said.replace(" ", ""))
            nonsense = fuzz.ratio(words(message.text), said) < SAME_WORD
            now = self._store.message(message.id)
            untouched = now is not None and now.edited_at is None and (
                now.speaker_raw, now.text) == (message.speaker_raw, message.text)  # fmt: skip
            if (untouched and nonsense and letters >= REPEAT_LETTERS
                    and len(said.split()) >= REPEAT_WORDS):  # fmt: skip
                self._store.delete_message(message.id, time.time())
                if message.player_id is not None and message.player_id != other.player_id:
                    self._store.set_message_player(message.id, None)
                    self._orphan(message.player_id)  # the player only its misread name made
                log.info("correct: line %s hidden: the AI reads it as line %s once more",
                         message.id, other.id)  # fmt: skip
                self._saved(message.id)
            else:
                log.info("correct: line %s keeps OCR's text (it would repeat line %s)",
                         message.id, other.id)  # fmt: skip
            return True
        return False

    def _ask(self, message_id: int, png: bytes) -> Correction | None:
        """The AI's answer for the line, or None when it isn't asked or its answer is stale:
        the reader said "not now" (the kept picture shows an older reading, #696) since the
        line was taken from the queue. Then the line is free to be queued again, and it is, when
        the reader has already said "now" once more. Never more than SENDS requests a line."""
        with self._lock:
            self._asked.add(message_id)
            go = not self._held and self._sends.get(message_id, 0) < SENDS
            if go:
                self._sends[message_id] = self._sends.get(message_id, 0) + 1
        got = self._corrector.correct(png) if go else None
        with self._lock:
            held, again = self._held, self._after
            if held:
                self._asked.discard(message_id)
        if not held:
            return got
        if got is not None:
            log.info("correct: line %s read anew while the AI looked: its answer is dropped",
                     message_id)  # fmt: skip
        if again is not None:  # it waits its turn again
            self.submit(message_id, *again)
        return None

    def _handle(self, waiting: Waiting) -> None:
        if not self._enabled():
            return
        message = self._store.message(waiting.message_id)
        if message is None or message.edited_at is not None or message.ai_corrected_at:
            return  # gone, fixed by hand meanwhile, or done
        if not self._store.is_live(message.id):
            return  # deleted: its picture goes nowhere any more
        if two_lines(message.text):
            log.info("correct: line %s not sent, two speakers in it", message.id)
            with self._lock:
                self._asked.discard(message.id)  # a clean reading later may still be sent
            return
        path = self._picture(message.id, message.ts)
        picture = images.read(path) if path is not None else None
        if picture is None:
            return
        ok, png = cv2.imencode(".png", picture)
        if not ok:
            return
        got = self._ask(message.id, png.tobytes())
        if got is None:
            return
        if got.row is None:
            log.info("correct: line %s not corrected (%s)", message.id, got.error)
            return
        for trigger in waiting.why:  # what was really sent, for the evening's log
            self.counts[trigger] = self.counts.get(trigger, 0) + 1
        found = judged(got.row, message.speaker_raw, message.text, message.channel == "system",
                       self._names, lambda text: icons.name(text, picture))  # fmt: skip
        if found.skip is not None:
            log.info("correct: line %s skipped, %s", message.id, found.skip)
            return
        for part, why in found.refused:
            self._refuse(message.id, part, why)
        speaker, text = found.speaker, found.text
        if (speaker, glyphs.unnamed(text)) == (message.speaker_raw, glyphs.unnamed(message.text)):
            return  # the AI read what OCR read: nothing to change
        if self._repeats(message, speaker, text):
            return
        if not self._store.ai_correct_message(message.id, text=text, speaker_raw=speaker,
                                              has_glyphs=glyphs.has_glyphs(text),
                                              ts=time.time(),
                                              was=(message.speaker_raw, message.text)):  # fmt: skip
            # fixed by hand, or read anew by OCR, while the AI was reading: the new reading
            # waits its turn, with the reasons this one had (a hand edit is never sent)
            now = self._store.message(message.id)
            if now is None or now.edited_at is not None or not self._store.is_live(message.id):
                return  # fixed by hand or deleted: never sent again
            with self._lock:
                self._asked.discard(message.id)
            self.submit(message.id, waiting.ts, set(waiting.why))
            return
        if speaker != message.speaker_raw and message.channel != "system":
            player = self._relink(speaker, message.ts)
            self._store.set_message_player(message.id, player)
            if message.player_id is not None and message.player_id != player:
                self._orphan(message.player_id)  # the player only OCR's misread made
            self._heard(player, message.match_id)  # maybe a familiar face after all
        self.corrected += 1
        if sum(self.counts.values()) % SUMMARY_EVERY == 0:
            log.info("correct: %d lines changed this run; sent by trigger: %s", self.corrected,
                     ", ".join(f"{k} {v}" for k, v in sorted(self.counts.items())))  # fmt: skip
        log.info("correct: line %s corrected by %s (%s)", message.id, got.model,
                 ", ".join(sorted(waiting.why)))  # fmt: skip
        if ("text", SYMBOLS) not in found.refused:  # OCR's kaomoji is no text to learn from
            self._label({"id": message.id, "ts": message.ts, "speaker": speaker, "text": text,
                         "ocr_speaker": message.speaker_raw, "ocr_text": message.text,
                         "icons": got.icons, "model": got.model, "source": "ai"})  # fmt: skip
        self._saved(message.id)


# --- from the reader's line to the triggers (#637) -----------------------------------------
EDITED_DAYS = 7  # a speaker whose line was fixed by hand this recently is worth a second look
REFRESH_S = 60.0  # known names and edited speakers are looked up again this often
WRAPPED = 1.5  # a line's box this much higher than its first row: it wraps


class Doubt:
    """Why a stored line is doubtful, from the reader's yap. Known names and recently edited
    speakers come from the store, kept for a minute (the reader's thread mustn't query often)."""

    def __init__(self, store, looks_german: Callable[[str], bool],
                 clock: Callable[[], float] = time.time) -> None:  # fmt: skip
        self._store, self._looks_german, self._clock = store, looks_german, clock
        self._names: list[str] = []
        self._edited: set[str] = set()
        self._at = float("-inf")

    def _fresh(self) -> None:
        now = self._clock()
        if now - self._at >= REFRESH_S:
            self._names = sorted(name.lower() for name in self._store.trusted_names())
            self._edited = self._store.edited_speakers(now - EDITED_DAYS * 86_400)
            self._at = now

    def why(self, yap) -> set[str]:
        from yaptracker.dedup import _folded
        from yaptracker.quality import GOOD

        self._fresh()
        line = yap.best
        good = {_folded(r.text) for r in yap.lines.values() if r.quality >= GOOD}
        head = line.head or line.box
        return triggers(
            line.text, line.speaker if line.channel != "system" else None, line.channel,
            readings_disagree=len(good) > 1,
            wrapped=line.box.height > WRAPPED * max(1, head.height),
            known_names=self._names, edited_speakers=self._edited,
            looks_german=self._looks_german,
        )  # fmt: skip


def save_label(folder, entry: dict) -> None:
    """A correction (the AI's or a hand edit) as a training label for our own OCR (#608, #624):
    data/labels/<yyyy-mm>.jsonl, local only like the line pictures."""
    try:
        folder.mkdir(parents=True, exist_ok=True)
        month = time.strftime("%Y-%m", time.localtime(entry.get("ts") or time.time()))
        with (folder / f"{month}.jsonl").open("a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")
    except OSError as error:  # a lost label is no reason to lose the correction
        log.warning("correct: label not saved (%s)", type(error).__name__)
