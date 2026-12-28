"""Online voices (#1032): a line's sound from OpenRouter (`openrouter.ai/api/v1/audio/speech`),
with the user's own key, off by default. Faster and better sounding than the PC's voice, which
needs a second of one core beside the game; the PC's voice stays the fallback for everything.

What goes out (CLAUDE.md, Local-only): the text of the line to be spoken, already spelled out
for a voice (voice/words.py). Never names, pictures or ids; flagged lines and lines with a known
name in them never come here (voice/live.py decides, the PC's voice speaks them). Only providers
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
import threading
import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass

HOST, PATH = "openrouter.ai", "/api/v1/audio/speech"
# As the AI translation's (ai_translate.PROVIDER; a test holds them together).
PROVIDER = {"zdr": True, "data_collection": "deny", "ignore": ["google-vertex"]}
FIRST_S = 1.5  # no first sound by then: the PC's voice takes the line, the answer is thrown away
STALL_S = 5.0  # no more sound for this long in the middle of a line: it ends there, faded out
FRESH_S = 30.0  # a connection that did nothing for this long is opened anew before a line needs it
PIECE = 8192
LOUDEST = 0.9  # as the PC's voice (engine.LOUDEST): every voice is brought to the same loudness
MOST_GAIN = 3.0
NORMAL_SPEED = 1.1  # "normal" in Settings is the PC's voice at 1.1


@dataclass(frozen=True)
class Voice:
    id: str  # what OpenRouter calls it
    name: str  # what Settings calls it
    peak: float  # its loudest sample in the samples of #1036: how much louder it is made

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
            ("Hades", "Hades", 0.85), ("Wade", "Wade", 0.85), ("Vinny", "Vinny", 0.83),
            ("Brick", "Brick", 1.0), ("Morgana", "Morgana", 0.78), ("Chip", "Chip", 0.92),
            ("Pixie", "Pixie", 0.87), ("Snik", "Snik", 0.63),
        )),
        Model("mistralai/voxtral-mini-tts-3-1", "Voxtral", 13.0, None, _voices(
            ("voice_3136", "Low 1", 0.58), ("voice_3140", "Low 2", 0.46),
            ("voice_3133", "Low 3", 0.51), ("voice_3150", "Middle 1", 0.37),
            ("voice_482", "Middle 2", 0.34), ("voice_447", "High 1", 0.37),
            ("voice_478", "High 2", 0.34), ("voice_1787", "High 3", 0.40),
        )),
    )
}  # fmt: skip
DEFAULT_MODEL = "inworld/inworld-tts-2-flash"


def cost(model: str, text: str) -> float:
    """What sending this line costs, in US dollars: the models are priced by the letter."""
    return len(text) * MODELS[model].price / 1e6


def body(model: str, voice: str, text: str, speed: float = NORMAL_SPEED) -> dict:
    """The whole request: the line's text, the voice, the routing. Nothing else."""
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
_STALE = (http.client.RemoteDisconnected, http.client.CannotSendRequest, BrokenPipeError,
          ConnectionResetError, ConnectionAbortedError)  # fmt: skip


def connect(timeout: float):
    """A connection to OpenRouter. Tests put a fake here; conftest blocks the real one."""
    return http.client.HTTPSConnection(HOST, timeout=timeout)


@dataclass
class Answer:
    rate: int
    first_s: float  # from sending to the first piece of sound
    anew: bool  # a connection was opened for this line
    pieces: Iterator[bytes]  # the sound as it arrives; closing it gives the request up


class Speech:
    """One connection, kept open; one line at a time (the voice's making thread asks, the
    sound thread reads the pieces)."""

    def __init__(self, link: Callable | None = None, clock: Callable[[], float] = time.monotonic,
                 first_s: float = FIRST_S) -> None:  # fmt: skip
        self._connect, self._clock, self._first_s = link, clock, first_s
        self._lock = threading.Lock()
        self._link = None
        self._used = 0.0  # when the connection last did something
        self._busy = False  # an answer is still being read from it

    def _open(self):
        return (self._connect or connect)(STALL_S)

    def warm(self) -> None:
        """A match runs: the connection is there before a line needs it, so no line pays for a
        new one. Nothing is sent; an old or closed connection is opened again."""
        with self._lock:
            if self._busy:
                return
            link, old = self._link, self._clock() - self._used > FRESH_S
            if link is not None and not old and getattr(link, "sock", None) is not None:
                return
            self._drop()
            try:
                link = self._open()
                link.connect()
            except OSError:
                return  # offline: the line that comes will say so
            self._link, self._used = link, self._clock()

    def close(self) -> None:
        with self._lock:
            self._drop()

    def _drop(self) -> None:
        link, self._link, self._busy = self._link, None, False
        if link is not None:
            with contextlib.suppress(OSError):
                link.close()

    def ask(self, key: str, model: str, voice: str, text: str,
            speed: float = NORMAL_SPEED) -> Answer:  # fmt: skip
        """Sends the line and comes back with its first sound, FIRST_S later at the latest.
        Raises Failed (in words) or Late; ValueError for a voice the app doesn't offer."""
        payload = json.dumps(body(model, voice, text, speed)).encode("utf-8")
        if not key:
            raise Failed("no OpenRouter key", sent=False)
        box: dict = {}
        done = threading.Event()
        started = self._clock()

        def run() -> None:
            try:
                box["answer"] = self._request(key, payload, started, box)
            except Failed as error:
                box["error"] = error
            except Exception as error:  # the network: a reason in words, never a crash
                box["error"] = Failed(f"can't reach OpenRouter ({type(error).__name__})")
            finally:
                done.set()

        threading.Thread(target=run, name="online voice", daemon=True).start()
        if not done.wait(self._first_s):
            box["late"] = True  # whatever comes now is thrown away
            self.close()  # its read ends, and the next line gets a connection of its own
            raise Late(f"no sound within {self._first_s:g} s")
        if "error" in box:
            raise box["error"]
        return box["answer"]

    def _request(self, key: str, payload: bytes, started: float, box: dict) -> Answer:
        headers = {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}
        for attempt in (1, 2):
            with self._lock:
                if self._busy:  # the line before was cut and is still read: not behind it
                    self._drop()
                anew = self._link is None or getattr(self._link, "sock", None) is None
                if self._link is None:
                    self._link = self._open()
                link, self._busy = self._link, True
            try:
                link.request("POST", PATH, payload, headers)
                reply = link.getresponse()
                break
            except _STALE:
                # The server closed a connection that did nothing for a while: once more on
                # a new one, without a word. It isn't a failure of the voice.
                with self._lock:
                    self._drop()
                if attempt == 2 or anew or box.get("late"):  # given up: never sent twice
                    raise
        if reply.status != 200:
            reply.read()
            with self._lock:
                self._busy, self._used = False, self._clock()
            words = _HTTP.get(reply.status, f"OpenRouter answered {reply.status}")
            raise Failed(words, sent=False)  # refused: nothing was made, nothing is billed
        kind = reply.getheader("Content-Type", "") or ""
        rate = int(kind.split("rate=")[1].split(";")[0]) if "rate=" in kind else 24000
        first = reply.read1(PIECE)
        if not first:
            with self._lock:
                self._drop()
            raise Failed("OpenRouter sent no sound")
        return Answer(rate, self._clock() - started, anew, self._pieces(link, reply, first))

    def _pieces(self, link, reply, first: bytes) -> Iterator[bytes]:
        whole = False
        try:
            yield first
            while piece := reply.read1(PIECE):
                yield piece
            whole = True
        finally:
            with self._lock:
                if self._link is link:
                    if whole:  # read to its end: the connection is good for the next line
                        self._busy, self._used = False, self._clock()
                    else:  # given up in the middle, or broken: not behind what is left
                        self._drop()
