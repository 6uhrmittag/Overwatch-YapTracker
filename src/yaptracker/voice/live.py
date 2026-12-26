"""Live chat aloud (#982, step 2): new typed lines by others, spoken once.

It looks at the store, never at the reader: lines are stored first and spoken after, so a slow
or dead voice can't touch capture, reading or storing. What is spoken:

- only typed lines (`Message.is_yap`) by others that are new right now. Callouts, system lines,
  your own lines and flagged lines never. A line that is read late (the after-match tidy-up, a
  re-read) is stored with the time it was on screen, so it is too old on arrival and stays
  silent; an AI correction changes a line that is there and makes no new one.
- a line waits until it has stopped changing for SETTLE_S (the reader still completes it).
- the words are made for a voice first (voice/words.py): shorthand spelled out, no emoji, no
  links. With "Read the translation" on, a line's translation is spoken instead when it has
  one; a line that is about to be translated is waited for, TRANSLATION_S at most, and no
  translation is ever asked for here.
- at most MAX_QUEUE lines wait for the voice; one that is older than MAX_AGE_S when its turn
  comes is dropped. A line that is late is worse than a line that is missing. Its turn comes
  when the line before starts to sound: the voice makes it meanwhile (#986).
- Pause and Mute cut the sound at once and forget what was waiting.

The log has the delay from first seen to first sound for every line, and per match how many
were spoken and dropped.
"""

import logging
import threading
import time
from collections import Counter, OrderedDict, deque
from collections.abc import Callable
from dataclasses import dataclass

from yaptracker import config, languages
from yaptracker.voice.cast import Cast, key_of
from yaptracker.voice.words import for_voice

log = logging.getLogger(__name__)

POLL_S = 0.25
SETTLE_S = 2.0  # unchanged this long: the reader is done with the line
MAX_QUEUE = 3
MAX_AGE_S = 10.0  # from first seen on screen to its turn
TRANSLATION_S = 3.0  # how long a line waits for its translation, from when it was stored
BATCH = 50
REMEMBER = 5000  # spoken message ids kept: none is spoken twice
LOST_S = 45.0  # no word from the voice about a line for this long: it is given up
GLYPH = "\u25c7"
KNOWN = ("friend", "fun", "neutral")
SAYS = {"en": "{name} says: {text}", "de": "{name} sagt: {text}"}


@dataclass
class _Line:
    id: int
    seen: float  # when it was first on screen (wall clock, as stored)
    text: str
    changed: float  # when its text last changed for us (monotonic)
    match_id: int | None
    player_id: int | None
    speaker: str | None
    arrived: float = 0.0  # when we first saw it in the store (monotonic)
    settled: float = 0.0
    translation: str | None = None
    translation_to: str | None = None


def language(text: str) -> str | None:
    """The language a line clearly is in ("de"), or None: unsure."""
    found = languages.scores(text)
    best, second = sorted(found.values(), reverse=True)[:2]
    if best < languages.EVIDENCE or best == second:
        return None
    return max(found, key=lambda code: found[code]).lower()


def speakable(text: str) -> str:
    return " ".join(text.replace(GLYPH, " ").split())


class LiveVoice:
    def __init__(
        self,
        service,
        store: Callable[[], object],
        paused: Callable[[], bool] = lambda: False,
        now: Callable[[], float] = time.time,
        clock: Callable[[], float] = time.monotonic,
        settle_s: float = SETTLE_S,
    ) -> None:
        self._service, self._store, self._paused = service, store, paused
        self._now, self._clock, self._settle_s = now, clock, settle_s
        self._lock = threading.RLock()
        self._stop = threading.Event()
        self._last: int | None = None  # the newest line looked at
        self._waiting: OrderedDict[int, _Line] = OrderedDict()  # still changing, maybe
        self._ready: deque[_Line] = deque()  # settled, waiting for the voice
        self._job: tuple[int, _Line, float] | None = None  # the line the voice has now
        self._spoken: OrderedDict[int, None] = OrderedDict()
        self._was_paused = False
        self._match: int | None = None
        self._cast = Cast()
        self._counts: Counter = Counter()
        self._delays: list[float] = []
        self._languages: OrderedDict[int, str] = OrderedDict()  # a speaker's last clear one
        self._last_speaker: int | None = None
        self.muted = False
        service.listeners.append(self._event)

    # From outside --------------------------------------------------------------------------

    def start(self) -> None:
        threading.Thread(target=self._run, name="read aloud", daemon=True).start()

    def stop(self) -> None:
        self._stop.set()

    def mute(self, on: bool | None = None) -> bool:
        """Mute on or off (None: the other one). On: silence at once."""
        with self._lock:
            self.muted = (not self.muted) if on is None else on
            if self.muted:
                self._hush("muted")
            log.info("voice: %s", "muted" if self.muted else "mute is off")
            return self.muted

    def _run(self) -> None:
        while not self._stop.wait(POLL_S):
            try:
                self.step()
            except Exception:  # never takes the app down; tried again in a moment
                log.exception("voice: looking at new lines failed")
        with self._lock:
            self._summary()  # the evening's last match

    # One look ------------------------------------------------------------------------------

    def step(self) -> None:
        store = self._store()
        with self._lock:
            if store is None or not config.read_aloud() or not self._service.running:
                self._forget()
                return
            paused = self._paused()
            if paused and not self._was_paused:
                self._hush("paused")
            self._was_paused = paused
            self._take_new(store, quiet=paused or self.muted)
            self._settle(store)
            self._next()

    def _forget(self) -> None:
        """Switched off (or no voice): what was said meanwhile stays unsaid."""
        if self._last is not None:
            self._summary()
        self._last, self._job = None, None
        self._waiting.clear()
        self._ready.clear()

    def _take_new(self, store, quiet: bool) -> None:
        lines = store.messages_after(self._last, BATCH)
        if self._last is None:  # just switched on: from now on
            self._last = lines[-1].id if lines else 0
            return
        for message in lines:
            self._last = message.id
            if message.id in self._spoken or not self._wanted(message, store):
                continue
            self._in_match(message.match_id)
            if self._now() - message.ts > MAX_AGE_S:
                self._counts["read late"] += 1  # the tidy-up, a re-read: never spoken later
            elif quiet:
                self._counts["muted" if self.muted else "paused"] += 1
            else:
                self._waiting[message.id] = _Line(
                    message.id, message.ts, message.text, self._clock(), message.match_id,
                    message.player_id, message.speaker_raw, arrived=self._clock(),
                )  # fmt: skip

    def _wanted(self, message, store) -> bool:
        if not message.is_yap or message.role == "me" or message.flagged:
            return False
        if config.read_aloud_whose() == "known" and message.role != "crew":
            player = store.player(message.player_id) if message.player_id is not None else None
            if player is None or not (player.verdict in KNOWN or (player.notes or "").strip()):
                return False
        return True

    def _settle(self, store) -> None:
        now = self._clock()
        for line in list(self._waiting.values()):
            fresh = store.message(line.id) if store.is_live(line.id) else None
            if fresh is None or not self._wanted(fresh, store):
                del self._waiting[line.id]  # deleted, flagged or it became somebody else's
                self._counts["gone"] += 1
                continue
            if fresh.text != line.text or fresh.player_id != line.player_id:
                line.text, line.player_id, line.speaker = (
                    fresh.text, fresh.player_id, fresh.speaker_raw,
                )  # fmt: skip
                line.changed = now
            line.translation, line.translation_to = fresh.translation, fresh.translation_to
            if now - line.changed >= self._settle_s and not self._awaits_translation(line, now):
                del self._waiting[line.id]
                line.settled = now
                self._ready.append(line)
                if len(self._ready) > MAX_QUEUE:  # the chat is faster than the voice
                    self._ready.popleft()
                    self._counts["skipped, chat too fast"] += 1

    def _awaits_translation(self, line: _Line, now: float) -> bool:
        """The line will most likely get a translation in a moment, and that is what is to be
        read: worth TRANSLATION_S, not more. Nothing is asked for here: only lines the app
        translates by itself anyway."""
        if line.translation or now - line.arrived >= TRANSLATION_S:
            return False
        if not (config.read_aloud_translation() and config.translate_chat()
                and config.translate_auto()):  # fmt: skip
            return False
        return languages.skip(line.text, config.read_languages()) is None

    def _next(self) -> None:
        if self._job is not None:
            if self._clock() - self._job[2] < LOST_S:
                return
            log.warning("voice: no word about line %d for %.0f s: going on", self._job[0], LOST_S)
            self._job = None
        while self._ready:
            line = self._ready.popleft()
            if self._now() - line.seen > MAX_AGE_S:
                self._counts["too late"] += 1
                continue
            key = key_of(line.player_id, line.speaker)
            lang = language(speakable(line.text)) or self._languages.get(key) or "en"
            self._languages[key] = lang
            self._languages.move_to_end(key)
            if len(self._languages) > REMEMBER:
                self._languages.popitem(last=False)
            said = line.text
            if config.read_aloud_translation() and line.translation:
                said, lang = line.translation, (line.translation_to or lang).lower()
            text = for_voice(said, lang)
            self._spoken[line.id] = None
            if len(self._spoken) > REMEMBER:
                self._spoken.popitem(last=False)
            if not text:  # only a kaomoji, a link, shorthand nobody knows
                self._counts["nothing to say"] += 1
                continue
            if config.read_aloud_names() and key != self._last_speaker and line.speaker:
                text = SAYS.get(lang, "{name}: {text}").format(name=line.speaker, text=text)
            store = self._store()
            picked = None
            if store is not None and line.player_id is not None:
                picked = store.voice_of(line.player_id)  # chosen on their profile
            voice = self._cast.voice(key, config.read_aloud_voices(), picked)
            job = self._service.say(text, lang, voice)
            if job is None:  # the voice just went away
                self._counts["no voice"] += 1
                continue
            self._last_speaker = key
            self._job = (job, line, self._clock())
            return

    def _hush(self, why: str) -> None:
        """Silence at once; what waited is forgotten, not spoken later."""
        dropped = len(self._waiting) + len(self._ready)
        if dropped:
            self._counts[why] += dropped
        for line in (*self._waiting.values(), *self._ready):
            self._spoken[line.id] = None
        self._waiting.clear()
        self._ready.clear()
        self._service.hush()

    # The voice's answers (on its thread) ----------------------------------------------------

    def _event(self, kind: str, *details) -> None:
        with self._lock:
            if self._job is None or not details or details[0] != self._job[0]:
                return
            job, line, sent = self._job
            if kind == "playing":
                self._job = None  # the next line may be made while this one sounds (#986)
                delay = self._now() - line.seen
                self._delays.append(delay)
                self._counts["spoken"] += 1
                log.info(
                    "voice: line %d sounds %.1f s after it was first seen (settled after %.1f s,"
                    " %.1f s in the queue, made in %.1f s)", job, delay,
                    delay - (self._clock() - line.settled), sent - line.settled, details[2],
                )  # fmt: skip
            elif kind == "done":
                self._job = None
            elif kind == "skipped":
                self._job = None
                self._counts["nothing to say" if details[1] == "nothing to say" else "cut"] += 1

    # Per match -----------------------------------------------------------------------------

    def _in_match(self, match_id: int | None) -> None:
        if match_id != self._match:
            self._summary()
            self._match, self._cast = match_id, Cast()

    def _summary(self) -> None:
        if self._counts:
            delays = sorted(self._delays)
            middle = f"{delays[len(delays) // 2]:.1f}" if delays else ""
            typical = f", typically {middle} s after first seen" if delays else ""
            rest = ", ".join(f"{n} {why}" for why, n in sorted(self._counts.items())
                             if why != "spoken")  # fmt: skip
            log.info("voice: match %s: %d spoken%s; not spoken: %s", self._match,
                     self._counts["spoken"], typical, rest or "none")  # fmt: skip
        self._counts, self._delays = Counter(), []
