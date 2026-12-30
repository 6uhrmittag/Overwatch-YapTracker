"""Live chat aloud (#982, step 2): new typed lines by others, spoken once.

It looks at the store, never at the reader: lines are stored first and spoken after, so a slow
or dead voice can't touch capture, reading or storing. What is spoken:

- only typed lines (`Message.is_yap`) by others that are new right now. Callouts, system lines
  and flagged lines never; your own lines only with "Read my own lines too" (#1025). A line
  that is read late (the after-match tidy-up, a re-read) is stored with the time it was on
  screen, so it is too old on arrival and stays silent; an AI correction changes a line that
  is there and makes no new one.
- a line waits until it has stopped changing for SETTLE_S (a moment: see there),
  and is read from the store once more when its turn comes: flagged or deleted meanwhile, it
  stays silent. The same words by the same speaker within REPEAT_S are said once.
- the words are made for a voice first (voice/words.py): shorthand spelled out, no emoji, no
  links. With "Read the translation" on, a line's translation is spoken instead when it has
  one; a line that is about to be translated is waited for, TRANSLATION_S at most, and no
  translation is ever asked for here.
- at most MAX_QUEUE lines wait for the voice; one that is older than MAX_AGE_S when its turn
  comes is dropped. A line that is late is worse than a line that is missing. Its turn comes
  HAND_OVER_S before the line before ends: the voice makes it meanwhile (#986).
- Pause and Mute cut the sound at once and forget what was waiting.
- one person has one voice for the whole match (#1077): the name, every line, every hero.
  It is dealt in one place (`_deal`), with their first spoken line, and kept with the match
  (cast.Match) for the last few matches. "Voice fits the hero" counts only when the hero is
  known before that first line, and only while the voices are the PC's.
- with online voices on (#1032, off by default, the user's own OpenRouter key), everybody is
  spoken by a voice at OpenRouter, but for a yapper with a voice picked on their profile.
  What goes out is the name ("Noodle says") and the line's words as the voice gets them, in
  one request (Marv, 2026-12-29, #1077: names may go online), and nothing else. The PC's
  voice is the backup, dealt once per person and match too: it speaks name and line when the
  online voice fails for a line, and for the rest of the match once online voices are paused
  after trouble or the month's cap is reached.

The log has the delay from first seen to first sound for every line, why a person's voice
changed, and per match how many were spoken and dropped, how many people were heard and how
many of them in more than one voice.
"""

import logging
import threading
import time
from collections import Counter, OrderedDict, deque
from collections.abc import Callable
from dataclasses import dataclass

from rapidfuzz import fuzz

from yaptracker import config, glyphs, languages
from yaptracker.voice import heroes, online
from yaptracker.voice.cast import Match, Part
from yaptracker.voice.words import for_voice, no_account, sayable

log = logging.getLogger(__name__)

POLL_S = 0.25
# A line goes to the voice with its first reading: this wait only lets a write that follows at
# once still count, the next reading comes a second or more later. On purpose (#1009): every
# second here is a second the line is heard later. Replay of three recordings of one evening
# (best reading, 79 typed lines): 8 changed after the first reading, 2 of them so that one
# would hear it (one misread word each, put right by the next reading). The 2 s this was until
# then caught such a change only when the reader was faster than every 2 s. The line is read
# from the store once more when its turn comes.
SETTLE_S = 0.5
MAX_QUEUE = 3
MAX_AGE_S = 10.0  # from first seen on screen to its turn
HAND_OVER_S = 2.5  # before a line's end the next one goes to the voice: about one making time
TRANSLATION_S = 3.0  # how long a line waits for its translation, from when it was stored
BATCH = 50
REMEMBER = 5000  # message ids kept: none is taken twice
LOST_S = 45.0  # no word from the voice about a line for this long: it is given up
SAME_S = 1.0  # a line's time moves by milliseconds at most; another line under its id: by more
REPEAT_S = 15.0  # the same speaker, the same words within this: a repeated reading, said once
SAME_TEXT = 90  # rapidfuzz ratio from which two readings are the same line
PIECE = 4  # letters from which the start or end of the line before counts as a piece of it
KNOWN = ("friend", "fun", "neutral")
SAYS = {"en": "{name} says", "de": "{name} sagt"}  # a sound of its own before the line
MATCHES = 4  # whose voices are kept: a line of another match in between deals nothing anew
PC = "pc"  # a voice as (PC, number), next to an online one's (model, voice)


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
    stored_after: float = 0.0  # s from first on screen to that: the reader's part of the wait
    changes: int = 0  # how often it changed while it waited: each one starts SETTLE_S anew
    own: bool = False  # typed by the user ("Read my own lines too", #1025)
    settled: float = 0.0
    translation: str | None = None
    translation_to: str | None = None
    part: Part | None = None  # who spoke it, once it went to the voice
    voice: tuple | None = None  # and in which voice: (PC, number) or (model, online voice)
    why: str = ""  # why that is another voice than their last line had, should it be one


def language(text: str) -> str | None:
    """The language a line clearly is in ("de"), or None: unsure."""
    found = languages.scores(text)
    best, second = sorted(found.values(), reverse=True)[:2]
    if best < languages.EVIDENCE or best == second:
        return None
    return max(found, key=lambda code: found[code]).lower()


def speakable(text: str) -> str:
    """Without icons: a named one is stored as a tag in the text (glyphs.py), others as "◇"."""
    return " ".join(glyphs.unnamed(text).replace(glyphs.GLYPH, " ").split())


def _called(voice: tuple) -> str:
    """A voice for the log: "Voice 3", a character's name, or the online voice's."""
    if voice[0] == PC:
        from yaptracker.voice.service import voice_name

        return voice_name(voice[1])
    offered = online.MODELS.get(voice[0])
    named = offered.voice(voice[1]) if offered is not None else None
    return f"{offered.name} {named.name} (online)" if named is not None else "an online voice"


class LiveVoice:
    def __init__(
        self,
        service,
        store: Callable[[], object],
        paused: Callable[[], bool] = lambda: False,
        now: Callable[[], float] = time.time,
        clock: Callable[[], float] = time.monotonic,
        settle_s: float = SETTLE_S,
        timing: Callable[[int], tuple | None] = lambda message_id: None,
        spend: Callable[[], object | None] = lambda: None,
    ) -> None:
        self._service, self._store, self._paused = service, store, paused
        # Online voices (#1032). spend: the month's AI spending (ai_translate.Spend), shared
        # with the translation; None (--dev, tests): no line goes online.
        self._spend = spend
        self._online: Counter = Counter()  # this match: "asked", "kept", and why the PC spoke
        self._first_sounds: list[float] = []
        self._cost = 0.0  # of this match's online lines
        self._cost_evening = 0.0  # and of all since the app started
        self._timing = timing  # the reader's times for a stored line (#1035), for the log
        self._now, self._clock, self._settle_s = now, clock, settle_s
        self._lock = threading.RLock()
        self._stop = threading.Event()
        self._last: int | None = None  # the newest line looked at
        self._waiting: OrderedDict[int, _Line] = OrderedDict()  # still changing, maybe
        self._ready: deque[_Line] = deque()  # settled, waiting for the voice
        self._job: tuple[int, _Line, float] | None = None  # the line the voice has now
        self._ends: float | None = None  # when that line's sound is over, once it sounds
        self._sounding: int | None = None  # the line counted as spoken last
        self._last_ts: float | None = None  # its time: the same id can be another line later
        self._taken: OrderedDict[int, float] = OrderedDict()  # id -> time: none is taken twice
        self._recent: deque[tuple[int, str, float]] = deque()  # (speaker, text, when) just said
        self._generation = service.generation
        self._was_paused = False
        self._match: int | None = None
        # match id -> who is who in it and which voice each one has (#1077)
        self._matches: OrderedDict[int | None, Match] = OrderedDict()
        self._heroes = heroes.Heroes()  # who plays what, for "Voice fits the hero" (#1050)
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
                self._service.tick()  # common phrases made ahead, outside a match (#1030)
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
            if self._service.generation != self._generation:  # its process was started anew
                self._generation, self._job = self._service.generation, None
                self._sounding = None  # the new process counts its lines from 1 again
            self._take_new(store, quiet=paused or self.muted)
            self._settle(store)
            self._next(store)

    def _forget(self) -> None:
        """Switched off (or no voice): what was said meanwhile stays unsaid."""
        if self._last is not None:
            self._summary()
        self._last, self._job = None, None
        self._waiting.clear()
        self._ready.clear()

    def _take_new(self, store, quiet: bool) -> None:
        if self._last is not None:
            self._look_back(store)
        lines = store.messages_after(self._last, BATCH)
        if self._last is None:  # just switched on: from now on
            self._last, self._last_ts = (lines[-1].id, lines[-1].ts) if lines else (0, None)
            return
        for message in lines:
            self._last, self._last_ts = message.id, message.ts
            taken = self._taken.get(message.id)
            if taken is not None and abs(taken - message.ts) < SAME_S:
                continue
            self._taken[message.id] = message.ts
            if len(self._taken) > REMEMBER:
                self._taken.popitem(last=False)
            self._heroes.note(message)  # callouts and hero switches say who plays what
            if not self._typed_by_others(message):
                continue
            if self._now() - message.ts > MAX_AGE_S:
                # The tidy-up, a re-read, a kept frame of the match before: never spoken later,
                # and no reason to think another match began.
                self._left_out("read late", message.id, message.ts, message.text)
                continue
            if not self._whose(message, store):
                self._left_out("not one of the people to read", message.id, message.ts,
                               message.text, count=False)  # fmt: skip
                continue
            self._in_match(message.match_id)
            if quiet:
                self._counts["muted" if self.muted else "paused"] += 1
            else:
                self._waiting[message.id] = _Line(
                    message.id, message.ts, message.text, self._clock(), message.match_id,
                    message.player_id, message.speaker_raw, arrived=self._clock(),
                    stored_after=self._now() - message.ts, own=message.role == "me",
                )  # fmt: skip

    def _look_back(self, store) -> None:
        """Ids come again: when the newest lines are removed for good (the tidy-up's repeats),
        SQLite gives their ids to the next new lines, and those would never be "after the
        newest line looked at". So that line is checked: gone, or another one now (its time
        differs), and we step back behind it."""
        if not self._last or self._last_ts is None:
            return
        row = store.message(self._last)
        if row is not None and abs(row.ts - self._last_ts) < SAME_S:
            return
        newest = store.messages_after(None)
        self._last = min(self._last - 1, newest[-1].id if newest else 0)
        row = store.message(self._last) if self._last else None
        self._last_ts = row.ts if row is not None else None  # None: nothing to check against

    @staticmethod
    def _typed_by_others(message) -> bool:
        """A typed line for the voice: no callout, no system line, not flagged, and not your
        own unless "Read my own lines too" is on (#1025)."""
        if not message.is_yap or message.flagged:
            return False
        return message.role != "me" or config.read_aloud_own()

    @staticmethod
    def _whose(message, store) -> bool:
        """Read lines from: everybody, or only people I know (a sticker that isn't Nope, or
        notes) and my crew."""
        if config.read_aloud_whose() != "known" or message.role in ("crew", "me"):
            return True
        known = store.sticker(message.player_id) if message.player_id is not None else None
        if known is None or known[0] == "avoid":
            return False
        return known[0] in KNOWN or bool(known[1].strip())

    def _settle(self, store) -> None:
        now = self._clock()
        for line in list(self._waiting.values()):
            fresh = store.message(line.id) if store.is_live(line.id) else None
            if fresh is None or not self._typed_by_others(fresh):
                del self._waiting[line.id]  # deleted, flagged or it turned out to be yours
                self._left_out("gone", line.id, line.seen, line.text)
                continue
            if fresh.text != line.text or fresh.player_id != line.player_id:
                line.text, line.player_id, line.speaker = (
                    fresh.text, fresh.player_id, fresh.speaker_raw,
                )  # fmt: skip
                line.changed = now
                line.changes += 1
            line.own = fresh.role == "me"  # the speaker may have been put right
            line.translation, line.translation_to = fresh.translation, fresh.translation_to
            if now - line.changed >= self._settle_s and not self._awaits_translation(line, now):
                del self._waiting[line.id]
                line.settled = now
                self._ready.append(line)
                if len(self._ready) > MAX_QUEUE:  # the chat is faster than the voice
                    old = self._ready.popleft()
                    self._left_out("skipped, chat too fast", old.id, old.seen, old.text)

    def _awaits_translation(self, line: _Line, now: float) -> bool:
        """The line will most likely get a translation in a moment, and that is what is to be
        read: worth TRANSLATION_S, not more. Nothing is asked for here: only lines the app
        translates by itself anyway."""
        if line.translation or line.own or now - line.arrived >= TRANSLATION_S:
            return False  # an own line is never translated
        if not (config.read_aloud_translation() and config.translate_chat()
                and config.translate_auto()):  # fmt: skip
            return False
        return languages.skip(line.text, config.read_languages()) is None

    def _still_wanted(self, line: _Line, store) -> bool:
        """Its turn has come, seconds after it settled: flagged, deleted or changed meanwhile?
        Read once more, so the voice says what is stored now or nothing."""
        fresh = store.message(line.id) if store.is_live(line.id) else None
        if fresh is None or not self._typed_by_others(fresh) or not self._whose(fresh, store):
            return False
        line.text, line.player_id, line.speaker = fresh.text, fresh.player_id, fresh.speaker_raw
        line.own = fresh.role == "me"
        line.translation, line.translation_to = fresh.translation, fresh.translation_to
        return True

    def _repeat(self, key: int, text: str) -> bool:
        """The same speaker said this a moment ago, or a line this is a piece of: the light
        reader stores repeats and pieces as lines of their own until the tidy-up removes them
        (tidy.py), and nobody wants to hear a line twice."""
        now, said = self._clock(), text.casefold()
        while self._recent and now - self._recent[0][2] > REPEAT_S:
            self._recent.popleft()
        for who, before, _ in self._recent:
            if who != key:
                continue
            piece = len(said) >= PIECE and (before.startswith(said) or before.endswith(said))
            if piece or fuzz.ratio(said, before) >= SAME_TEXT:
                return True
        self._recent.append((key, said, now))
        return False

    def _next(self, store) -> None:
        if self._job is not None:
            if self._ends is not None:
                # It sounds. The next line goes over one making time before its end and not
                # sooner: what is handed over can't be called back, and until then a line can
                # still get too old, be flagged or be put right.
                if self._clock() < self._ends - HAND_OVER_S:
                    return
                self._job = None
            elif self._clock() - self._job[2] < LOST_S:
                return
            else:
                log.warning("voice: no word about line %d for %.0f s: going on",
                            self._job[0], LOST_S)  # fmt: skip
                self._job = None
        while self._ready:
            line = self._ready.popleft()
            if self._now() - line.seen > MAX_AGE_S:
                self._left_out("too late", line.id, line.seen, line.text)
                continue
            if not self._still_wanted(line, store):
                self._left_out("gone", line.id, line.seen, line.text)
                continue
            plain = speakable(line.text)
            cast = self._cast(line.match_id)  # the line's own match, not the newest one
            part = cast.part(line.player_id, line.speaker)
            key = part.key
            lang = language(plain) or self._languages.get(key) or "en"
            self._languages[key] = lang
            self._languages.move_to_end(key)
            if len(self._languages) > REMEMBER:
                self._languages.popitem(last=False)
            said = line.text
            if config.read_aloud_translation() and line.translation:
                said, lang = line.translation, (line.translation_to or lang).lower()
            text = for_voice(said, lang)
            if not text:  # only a kaomoji, an icon, a link, shorthand nobody knows
                self._left_out("nothing to say", line.id, line.seen, line.text)
                continue
            if self._repeat(key, plain):
                self._left_out("repeat", line.id, line.seen, line.text)
                continue
            # your own line needs no name: you just typed it
            names = config.read_aloud_names() and not line.own
            before = ""  # who is talking: its own sound, so the line's sound can be kept
            name = no_account(line.speaker or "", lang)  # a tag's number isn't said (#1096)
            if names and key != self._last_speaker and sayable(name):
                # a name the voice can say; one in another script would only be a noise
                before = SAYS.get(lang, "{name}").format(name=name)
            voice, by, why = self._deal(store, line, part, cast)
            job = self._service.say(text, lang, voice, before, by, who=part.key)
            if job is None:  # the voice just went away
                self._counts["no voice"] += 1
                continue
            # counted as heard once it sounds ("playing"): until then it can still fail
            line.part, line.voice, line.why = part, by or (PC, voice), why
            self._last_speaker = key
            self._job, self._ends = (job, line, self._clock()), None
            return

    def _cast(self, match_id: int | None) -> Match:
        if match_id not in self._matches:
            self._matches[match_id] = Match()
            while len(self._matches) > MATCHES:
                self._matches.popitem(last=False)
        return self._matches[match_id]

    def _deal(self, store, line: _Line, part: Part,
              cast: Match) -> tuple[int, tuple[str, str] | None, str]:  # fmt: skip
        """The one place a voice is dealt (#1077): the PC's voice for this person, (model,
        voice) of their online voice or None (the PC's voice speaks name and line), and why,
        should that be another voice than their last line had.

        Dealt with their first spoken line, and it stays for the match. What can change it:
        a voice picked on the profile (it always wins, and is a PC voice), Settings (a voice
        unticked, online voices switched), and online voices that can't be asked any more
        (paused after trouble, the month's cap): then the backup speaks for the rest of the
        match, one change and no way back."""
        picked = next((voice for voice in map(store.voice_of, sorted(part.ids))
                       if voice is not None), None)  # fmt: skip
        online_on = config.read_aloud_online() and bool(config.openrouter_key())
        why = "changed in Settings"
        if picked is not None:
            part.pc, part.kind = cast.pc.voice(part.key, (), picked), "picked"
            why = "picked on their profile"
        elif part.kind == "hero" and not online_on and config.read_aloud_hero():
            pass  # the character of the hero they had at their first line, whatever they play
        else:
            character = None
            if part.pc is None and not online_on and config.read_aloud_hero():
                # Only a hero known before the first spoken line counts, and never with
                # online voices: a character is a PC voice.
                character = heroes.character(self._heroes.hero(line.speaker, line.match_id))
            if character is not None:
                part.pc, part.kind = character, "hero"
            else:
                part.pc, part.kind = cast.pc.voice(part.key, config.read_aloud_voices()), ""
        if not online_on:  # off, or no key: nothing changes
            return part.pc, None, why
        if part.kind == "picked":
            self._online["a voice of their own"] += 1
            return part.pc, None, why
        if not part.fallen:
            try:
                spend = self._spend()
                if not self._service.online_ok():
                    part.fallen = "online voices paused"
                elif spend is None or spend.used() >= config.ai_cap():
                    part.fallen = "the month's cap"
            except Exception:  # the month's spending can't be read: nothing is sent
                log.exception("voice: can't tell whether a line may go online: the PC's voice")
                self._online["not checked"] += 1
                return part.pc, None, "the month's spending can't be read"
        if part.fallen:
            part.failed = False
            self._online[part.fallen] += 1
            return part.pc, None, part.fallen
        model = config.read_aloud_online_model()
        return part.pc, (model, cast.online.voice(
            part.key, config.read_aloud_online_voices(model))), why  # fmt: skip

    def _spoke(self, part: Part, match_id: int | None, voice: tuple, why: str) -> None:
        """A line of this person sounds. Another voice than their last line had is said in
        the log with its reason, and counted for the match's summary."""
        if part.failed and voice[0] != PC:
            part.failed, why = False, "the online voice is back"
        if part.last is not None and voice != part.last:
            log.info("voice: in match %s a yapper's voice changes from %s to %s: %s", match_id,
                     _called(part.last), _called(voice), why)  # fmt: skip
        part.last = voice
        part.heard.add(voice)

    def _went_online(self, job, how, why, sent, letters, model, voice, first_s, anew) -> None:
        """What became of a line with an online voice (the process says so before it sounds):
        counted for the match's log line, and what it cost goes to the month's spending.
        Sent is billed, also when the answer came too late and the PC's voice spoke."""
        if sent and model in online.MODELS:
            cost = online.cost(model, "x" * int(letters))
            self._cost += cost
            self._cost_evening += cost
            spend = self._spend()
            if spend is not None:
                spend.add(cost)
        self._online[how if how != "failed" else "the online voice failed"] += 1
        if how == "asked":
            self._first_sounds.append(float(first_s))
        if how == "failed" and self._job is not None and self._job[0] == job:
            line = self._job[1]  # the process makes name and line with the backup now
            if line.part is not None and line.part.pc is not None:
                line.part.failed = True
                line.voice, line.why = (PC, line.part.pc), "the online voice failed"
                log.info("voice: in match %s, for line %d the PC's voice speaks name and line: "
                         "the online voice failed (%s); %s is the yapper's backup",
                         line.match_id, job, why, _called(line.voice))  # fmt: skip

    def _left_out(self, why: str, message: int, seen: float, text: str, count=True) -> None:
        """One line stays silent: counted for the match's summary, and said in the log with
        what is needed to find it (#1022). Never its words: the log holds no chat."""
        if count:
            self._counts[why] += 1
        log.info("voice: stored line %d (%d characters) is not spoken: %s, %.1f s after it "
                 "was first seen", message, len(text), why, self._now() - seen)  # fmt: skip

    def _hush(self, why: str) -> None:
        """Silence at once; what waited is forgotten, not spoken later."""
        dropped = len(self._waiting) + len(self._ready)
        if dropped:
            self._counts[why] += dropped
        self._waiting.clear()
        self._ready.clear()
        self._service.hush()

    # The voice's answers (on its thread) ----------------------------------------------------

    def _event(self, kind: str, *details) -> None:
        with self._lock:
            if kind == "online":  # every one, also Settings' "Try it": it is billed all the same
                self._went_online(*details)
                return
            cut = kind == "skipped" and bool(details) and details[0] == self._sounding
            if cut:
                self._sounding = None  # it began and then the sound failed: nobody heard it
                self._counts["spoken"] -= 1
                self._counts["cut"] += 1
            if self._job is None or not details or details[0] != self._job[0]:
                return
            job, line, sent = self._job
            if kind == "playing":
                self._sounding = job
                self._ends = self._clock() + details[4]  # how long it sounds (#986)
                delay = self._now() - line.seen
                self._delays.append(delay)
                self._counts["spoken"] += 1
                if line.part is not None and line.voice is not None:
                    self._spoke(line.part, line.match_id, line.voice, line.why)
                log.info(
                    "voice: line %d sounds %.1f s after it was first seen (stored after %.1f s,"
                    " changed %d times, the last %.1f s later, settled after %.1f s,"
                    " %.1f s in the queue, made in %.1f s)", job, delay, line.stored_after,
                    line.changes, line.changed - line.arrived,
                    delay - (self._clock() - line.settled), sent - line.settled, details[2],
                )  # fmt: skip
                self._log_reader(job, line)
            elif kind == "joined":  # its name sounded first (#1035): now the line's length is known
                self._ends = self._clock() + details[4]
            elif kind == "done":
                self._job = None
            elif kind == "skipped":
                self._job = None
                if not cut:  # counted above already: only its name sounded (#1035)
                    why = details[1] if details[1] in ("nothing to say", "too late") else "cut"
                    self._counts[why] += 1

    def _log_reader(self, job: int, line: _Line) -> None:
        """Where "stored after" went (#1035), from the reader's own times. The frame a line is
        first read in is the newest one when the reader is free again: the line may have been
        on screen since the first frame that waited meanwhile, which "stored after" (counted
        from the frame that was read) doesn't show."""
        times = self._timing(line.id)
        if times is None:
            return
        since, frame, taken, read, stored = times
        log.info(
            "voice: line %d stored after %.1f s: its frame waited %.1f s for the reader "
            "(frames waited since %.1f s before it), OCR %.1f s, storing %.1f s, the voice saw "
            "it %.1f s later; first read %.1f s before the read that stored it", job,
            line.stored_after, taken - frame, frame - since, read - taken, stored - read,
            line.seen + line.stored_after - stored, max(0.0, frame - line.seen),
        )  # fmt: skip

    # Per match -----------------------------------------------------------------------------

    def _in_match(self, match_id: int | None) -> None:
        if match_id != self._match:
            self._summary()
            self._match = match_id  # its voices stay (self._matches): it may go on later

    def _summary(self) -> None:
        if self._counts:
            delays = sorted(self._delays)
            middle = f"{delays[len(delays) // 2]:.1f}" if delays else ""
            typical = f", typically {middle} s after first seen" if delays else ""
            rest = ", ".join(f"{n} {why}" for why, n in sorted(self._counts.items())
                             if why != "spoken")  # fmt: skip
            cast = self._matches.get(self._match)
            people = ""  # the goal: nobody changes their voice (#1077)
            if cast is not None and cast.heard:
                people = f"; {cast.heard} people heard, {cast.changed} changed their voice"
            log.info("voice: match %s: %d spoken%s%s%s; not spoken: %s", self._match,
                     self._counts["spoken"], typical, people, self._online_summary(),
                     rest or "none")  # fmt: skip
        self._counts, self._delays = Counter(), []
        self._online, self._first_sounds, self._cost = Counter(), [], 0.0

    def _online_summary(self) -> str:
        """For the match's log line: how many lines an online voice spoke and how fast, what
        they cost, and why the PC's voice spoke the others. "": online voices weren't in it."""
        if not self._online:
            return ""
        asked, kept = self._online["asked"], self._online["kept"]
        firsts = sorted(self._first_sounds)
        fast = f", first sound typically {firsts[len(firsts) // 2]:.2f} s" if firsts else ""
        again = f" ({kept} of them said before, free)" if kept else ""
        pc = ", ".join(f"{n} {why}" for why, n in sorted(self._online.items())
                       if why not in ("asked", "kept"))  # fmt: skip
        return (f"; online voices: {asked + kept}{again}{fast}, about ${self._cost:.4f} "
                f"(${self._cost_evening:.4f} since the app started); "
                f"the PC's voice instead: {pc or 'none'}")  # fmt: skip
