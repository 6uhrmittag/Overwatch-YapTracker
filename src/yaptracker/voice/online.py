"""Online voices (#1032): a line's sound from OpenRouter (`openrouter.ai/api/v1/audio/speech`),
with the user's own key, off by default. Faster and better sounding than the PC's voice, which
needs a second of one core beside the game; the PC's voice stays the fallback for everything.

What goes out (CLAUDE.md, Local-only): the name of who speaks and the text of the line to be
spoken, already spelled out for a voice (voice/words.py), as one text (Marv, 2026-12-29, #1077:
names may go online). Never pictures or ids; flagged lines and callouts never come here
(voice/live.py decides). Only providers
that keep nothing (`zdr`) and collect nothing, and not Google Vertex. Checked with requests that
had to be refused (#1036): the routing is applied to speech requests.

Only the models in MODELS can be asked, none of Google's. Raw sound comes back (16 bit, mono,
24 kHz) in pieces, and plays while the rest arrives (voice/stream.py).

Standard library only. Used in the voice's own process; nothing here reads settings or files:
the key and the line come in as arguments.
"""

import contextlib
import http.client
import json
import ssl
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass

HOST, PATH = "openrouter.ai", "/api/v1/audio/speech"
# As the AI translation's (ai_translate.PROVIDER; a test holds them together).
PROVIDER = {"zdr": True, "data_collection": "deny", "ignore": ["google-vertex"]}
FIRST_S = 1.5  # no first sound by then: the PC's voice takes the line, the answer is thrown away
STALL_S = 5.0  # no more sound for this long in the middle of a line: it ends there
FRESH_S = 30.0  # a connection that did nothing for this long isn't trusted: a new one is opened
PIECE = 8192
RATE = 24000  # what both models send
# A voice's loudest sample is brought to this, measured on its three sample lines of #1036. Not
# the PC's voice's 0.9: that one is measured on every line, here a line can be louder than the
# samples were, and what goes past full scale would crackle.
LOUDEST = 0.8
MOST_GAIN = 2.0
NORMAL_SPEED = 1.1  # "normal" in Settings is the PC's voice at 1.1


@dataclass(frozen=True)
class Voice:
    id: str  # what OpenRouter calls it
    name: str  # what Settings calls it
    peak: float  # its loudest sample in its samples of #1036: how much louder it is made

    @property
    def gain(self) -> float:
        return min(MOST_GAIN, LOUDEST / self.peak)


@dataclass(frozen=True)
class Model:
    id: str
    name: str
    price: float  # US dollars for a million letters (2026-12-28)
    speeds: tuple[float, float] | None  # the speeds it takes; None: it has one speed
    voices: tuple[Voice, ...]

    def voice(self, voice_id: str) -> Voice | None:
        return next((voice for voice in self.voices if voice.id == voice_id), None)


def _voices(*rows: tuple[str, str, float]) -> tuple[Voice, ...]:
    return tuple(Voice(*row) for row in rows)


# The lists are here to be changed: a voice is a line. Picked from samples by numbers (pitch,
# brightness, liveliness), from the lowest to the highest; Marv and Void pick by ear (#1032).
# Voxtral's voices have numbers for names, so Settings names them by how high they are.
MODELS = {
    model.id: model
    for model in (
        Model("inworld/inworld-tts-2-flash", "Inworld", 15.0, (0.5, 1.5), _voices(
            ("Hades", "Hades", 0.85), ("Wade", "Wade", 0.95), ("Vinny", "Vinny", 0.78),
            ("Brick", "Brick", 1.0), ("Morgana", "Morgana", 0.75), ("Chip", "Chip", 0.99),
            ("Pixie", "Pixie", 0.99), ("Snik", "Snik", 0.62),
        )),
        Model("mistralai/voxtral-mini-tts-3-1", "Voxtral", 13.0, None, _voices(
            ("voice_3136", "Low 1", 0.65), ("voice_3140", "Low 2", 0.59),
            ("voice_3133", "Low 3", 0.75), ("voice_3150", "Middle 1", 0.55),
            ("voice_482", "Middle 2", 0.45), ("voice_447", "High 1", 0.43),
            ("voice_478", "High 2", 0.43), ("voice_1787", "High 3", 0.52),
        )),
    )
}  # fmt: skip
DEFAULT_MODEL = "inworld/inworld-tts-2-flash"


def cost(model: str, text: str) -> float:
    """What sending this line costs, in US dollars: the models are priced by the letter."""
    return len(text) * MODELS[model].price / 1e6


def body(model: str, voice: str, text: str, speed: float = NORMAL_SPEED) -> dict:
    """The whole request: the line's text, the voice, the routing. Nothing else.
    The speed goes along where a model takes it (tried 2026-12-28: Inworld speaks a line in
    4.6 s at 0.5 and in 1.6 s at 1.5; Voxtral refuses the field)."""
    known = MODELS.get(model)
    if known is None or known.voice(voice) is None:
        raise ValueError(f"not a voice the app offers: {model} {voice}")
    out = {"model": model, "input": text, "voice": voice, "response_format": "pcm",
           "provider": PROVIDER}  # fmt: skip
    pace = round(speed / NORMAL_SPEED, 2)
    if known.speeds is not None and pace != 1.0:
        out["speed"] = min(known.speeds[1], max(known.speeds[0], pace))
    return out


class Failed(Exception):
    """No sound for this line. `sent`: the line went out, so it is billed."""

    def __init__(self, why: str, sent: bool = True) -> None:
        super().__init__(why)
        self.sent = sent


class Late(Failed):
    """No first sound in time."""


_HTTP = {
    401: "OpenRouter didn't accept the key",
    402: "the OpenRouter key has no credit left",
    404: "no provider that keeps nothing offers this voice right now",
    429: "OpenRouter says too many requests",
}


def connect(timeout: float):
    """A connection to OpenRouter. Tests put a fake here; conftest blocks the real one."""
    return http.client.HTTPSConnection(HOST, timeout=timeout)


def _close(*things) -> None:
    for thing in things:
        if thing is not None:
            with contextlib.suppress(Exception):
                thing.close()


def _dropped(link) -> bool:
    """A kept connection the other side has closed meanwhile: asked without waiting, before a
    line is sent into it. A line written into a closed connection seems to go out and is lost,
    and it can't be sent again: it may have arrived.

    Asked by reading: nothing to read means it is open. (Looking only whether the socket has
    something to read would be wrong: after the handshake the server's session tickets wait
    there, and reading takes them in.)"""
    sock = getattr(link, "sock", None)
    if sock is None:
        return True
    try:
        timeout = sock.gettimeout()
        sock.settimeout(0)
    except AttributeError:  # nothing that can be asked (a test's fake): can't tell
        return False
    except (OSError, ValueError):  # closed here already
        return True
    try:
        sock.recv(1)
        return True  # its end, or something nobody asked for
    except (BlockingIOError, ssl.SSLWantReadError, ssl.SSLWantWriteError):
        return False
    except (OSError, ValueError):
        return True
    finally:
        with contextlib.suppress(OSError, ValueError):
            sock.settimeout(timeout)


def _rate(kind: str | None) -> int:
    """The rate of "audio/pcm;rate=24000;channels=1", what both models answer with. Anything
    else (an error inside a 200, another format, two channels) is never played as sound."""
    main, *more = (part.strip() for part in (kind or "").lower().replace(",", ";").split(";"))
    said = dict(part.split("=", 1) for part in more if "=" in part)
    rate = said.get("rate", "24000")
    if main != "audio/pcm" or said.get("channels", "1") != "1" or not rate.isdigit():
        raise Failed("OpenRouter sent no sound")
    if not 8000 <= int(rate) <= 96000:
        raise Failed("OpenRouter sent no sound")
    return int(rate)


class _Pieces:
    """A line's sound as it arrives: an iterator for the thread that plays it. `close` may
    come from any thread and never waits.

    The connection is only ever touched by whoever holds the lock, and every read holds it:
    nothing is closed under a read that waits (that would wait with it), and nothing is shut
    from outside. A read that waits when `close` comes ends by itself, STALL_S later at the
    latest, and then lets the connection go."""

    def __init__(self, speech: "Speech", link, reply, first: bytes) -> None:
        self._speech, self._link, self._reply, self._first = speech, link, reply, first
        self._lock = threading.Lock()
        self._closed = False  # nobody wants the rest
        self._ended = False  # the connection is closed, or kept for the next line: once
        self.whole = False  # read to its end: only then it is a sound to keep

    def __iter__(self) -> "_Pieces":
        return self

    def __next__(self) -> bytes:
        with self._lock:
            if self._ended:
                raise StopIteration
            if self._closed:
                self._end(False)
                raise StopIteration
            if self._first:
                piece, self._first = self._first, b""
                return piece
            try:
                piece = self._reply.read1(PIECE)
            except Exception:  # it broke or stalled: what came is all there is
                self._end(False)
                if self._closed:
                    raise StopIteration from None
                raise  # whoever plays it hears of it, and ends the sound in a fade
            if piece and not self._closed:
                return piece
            # Chunked answers (what OpenRouter sends) break with an error when they are cut;
            # one with a length just ends early, and says how much is missing.
            whole = getattr(self._reply, "length", None) in (0, None)
            self._end(whole and not self._closed)
            if not whole and not self._closed:
                raise Failed("OpenRouter's sound broke off")
            raise StopIteration

    def close(self) -> None:
        self._closed = True
        if self._lock.acquire(blocking=False):  # no read waits: let go of it here
            try:
                if not self._ended:
                    self._end(False)
            finally:
                self._lock.release()

    def _end(self, whole: bool) -> None:
        self._ended, self.whole = True, whole
        if whole:
            self._speech._keep(self._link)  # good for the next line
        else:
            _close(self._reply, self._link)


@dataclass
class Answer:
    rate: int
    first_s: float  # from sending to the first piece of sound
    anew: bool  # a connection was opened for this line
    pieces: _Pieces  # the sound as it arrives; `pieces.whole` once it is through

    def close(self) -> None:
        """Gives the line up, also before its first piece was taken. Every answer is either
        read to its end or closed."""
        self.pieces.close()


class _Asked:
    """One line being asked for: what its own thread and the one that waits for it share."""

    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.done = threading.Event()
        self.result: Answer | Failed | None = None
        self.given_up = False  # the deadline passed: whatever comes is thrown away
        self.sent = False  # the line's text is on its way out: from here on it is billed


class Speech:
    """Asks for a line's sound. Every line has a connection of its own while it is asked for
    and read; one idle connection is kept, so a line doesn't pay for a new one (0.2 s)."""

    def __init__(self, link: Callable | None = None, clock: Callable[[], float] = time.monotonic,
                 first_s: float = FIRST_S) -> None:  # fmt: skip
        self._connect, self._clock, self._first_s = link, clock, first_s
        self._lock = threading.Lock()  # only around the two fields below, never around the net
        self._spare = None  # an open connection nobody uses
        self._since = 0.0  # when it last did something

    def _open(self):
        return (self._connect or connect)(STALL_S)

    def _take(self):
        """The kept connection, if it can be trusted: not one that did nothing for FRESH_S (a
        router may have dropped it without a word, and a line sent into it would be lost)."""
        with self._lock:
            link, self._spare = self._spare, None
            fresh = self._clock() - self._since <= FRESH_S
        if link is not None and (not fresh or _dropped(link)):
            _close(link)
            return None
        return link

    def _keep(self, link) -> None:
        if getattr(link, "sock", None) is not None:  # the server didn't say "close"
            with self._lock:
                if self._spare is None:
                    self._spare, self._since, link = link, self._clock(), None
        _close(link)  # one is kept already, or it is closed anyway

    def warm(self) -> None:
        """A match runs: a connection is there before a line needs it. Nothing is sent. Not
        on a thread a line waits on: connecting can take seconds on a bad network."""
        link = self._take()
        if link is None:
            try:
                link = self._open()
            except OSError:
                return  # offline: the line that comes will say so
            try:
                link.connect()
            except OSError:
                _close(link)
                return
            self._keep(link)
            return
        with self._lock:  # still good: back where it was, its age unchanged
            if self._spare is None:
                self._spare, link = link, None
        _close(link)

    def close(self) -> None:
        with self._lock:
            link, self._spare = self._spare, None
        _close(link)

    def ask(self, key: str, model: str, voice: str, text: str,
            speed: float = NORMAL_SPEED) -> Answer:  # fmt: skip
        """Sends the line and comes back with its first sound, FIRST_S later at the latest.
        Raises Failed (in words) or Late; ValueError for a voice the app doesn't offer."""
        payload = json.dumps(body(model, voice, text, speed)).encode("utf-8")
        if not key:
            raise Failed("no OpenRouter key", sent=False)
        if not key.isascii() or not key.isprintable() or " " in key:
            # pasted with a line break or a letter nobody sees: it can't go into a request
            raise Failed("the OpenRouter key has a character that doesn't belong in it", False)
        asked = _Asked()
        started = self._clock()

        def run() -> None:
            try:
                result = self._request(key, payload, started, asked)
            except Failed as error:
                result = error
            except Exception as error:  # the network: a reason in words, never a crash
                result = Failed(f"can't reach OpenRouter ({type(error).__name__})", asked.sent)
            with asked.lock:
                if asked.given_up:  # too late: thrown away, here, by the thread that has it
                    if isinstance(result, Answer):
                        result.close()
                    return
                asked.result = result
            asked.done.set()

        threading.Thread(target=run, name="online voice", daemon=True).start()
        if not asked.done.wait(self._first_s):
            with asked.lock:  # it may have come this very moment: then it is taken
                if asked.result is None:
                    asked.given_up = True
                    raise Late(f"no sound within {self._first_s:g} s", asked.sent)
        if isinstance(asked.result, Failed):
            raise asked.result
        return asked.result

    def _request(self, key: str, payload: bytes, started: float, asked: _Asked) -> Answer:
        """On the line's own thread, which is the only one that touches its connection until
        the answer is handed over. Nothing here is cut short from outside: a line given up
        ends by itself (the connection's timeout, STALL_S) and cleans up after itself."""
        headers = {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}
        link = self._take()
        kept = link is not None
        while True:
            if link is None:
                link = self._open()
                try:
                    link.connect()  # by itself, so a line given up meanwhile isn't sent
                except BaseException:
                    _close(link)
                    raise
            with asked.lock:
                if asked.given_up:
                    self._keep(link)  # nothing went over it: good for the next line
                    raise Failed("given up", sent=False)
                asked.sent = True  # counted from before it goes out: never billed and missed
            try:
                link.request("POST", PATH, payload, headers)
                break
            except Exception as error:
                asked.sent = False  # it didn't go out whole: nothing was made of it
                _close(link)
                if not kept or not isinstance(error, (OSError, http.client.HTTPException)):
                    raise
                # The server had closed the kept connection: once more on a new one, without
                # a word. Only here, where the line didn't go out. After that it is never
                # sent a second time: it might be made, and billed, twice.
                link, kept = None, False
        reply = None
        try:
            reply = link.getresponse()
            if reply.status != 200:
                words = _HTTP.get(reply.status, f"OpenRouter answered {reply.status}")
                # Refused (4xx): nothing was made. Anything else may have been.
                raise Failed(words, sent=not 400 <= reply.status < 500)
            rate = _rate(reply.getheader("Content-Type", ""))
            first = reply.read1(PIECE)
            if not first:
                raise Failed("OpenRouter sent no sound")
        except BaseException:
            _close(reply, link)
            raise
        return Answer(rate, self._clock() - started, not kept, _Pieces(self, link, reply, first))
