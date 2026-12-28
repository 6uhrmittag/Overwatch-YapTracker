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
import socket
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
    pieces: Iterator[bytes]  # the sound as it arrives
    close: Callable[[], None]  # gives the line up, also before its first piece was taken


class _Line:
    """One line's request and the connection it owns. Nobody else touches that connection
    while the line lives: it goes back to be kept only when its sound was read to the end."""

    def __init__(self, link, kept: bool, given_up: threading.Event) -> None:
        self.link, self.kept = link, kept
        self.sent = False  # the line's text went out: from here on it is billed
        self._given_up = given_up  # late or hushed: whatever comes is thrown away
        self.done = False  # read to its end, or closed

    @property
    def gone(self) -> bool:
        return self._given_up.is_set()

    def give_up(self) -> None:
        """From any thread, without waiting: the socket is shut, so a read that waits on it
        ends at once (closing the connection from another thread would wait for that read).
        Whoever reads closes the connection."""
        self._given_up.set()
        sock = getattr(self.link, "sock", None)
        if sock is not None:
            with contextlib.suppress(OSError):
                sock.shutdown(socket.SHUT_RDWR)

    def end(self) -> None:
        self.done = True
        with contextlib.suppress(OSError):
            self.link.close()


class Speech:
    """Asks for one line at a time or for several: every line has a connection of its own.
    One idle connection is kept for the next line, so a line doesn't pay for a new one."""

    def __init__(self, link: Callable | None = None, clock: Callable[[], float] = time.monotonic,
                 first_s: float = FIRST_S) -> None:  # fmt: skip
        self._connect, self._clock, self._first_s = link, clock, first_s
        self._lock = threading.Lock()  # only around the two fields below, never around the net
        self._spare = None  # an open connection nobody uses
        self._since = 0.0  # when it last did something

    def _open(self):
        return (self._connect or connect)(STALL_S)

    def _take(self):
        with self._lock:
            link, self._spare = self._spare, None
        return link

    def _keep(self, link) -> None:
        with self._lock:
            if self._spare is None:
                self._spare, self._since, link = link, self._clock(), None
        if link is not None:  # one is kept already
            with contextlib.suppress(OSError):
                link.close()

    def warm(self) -> None:
        """A match runs: a connection is there before a line needs it. Nothing is sent; one
        that did nothing for FRESH_S, or that the server closed, is opened again."""
        with self._lock:
            link = self._spare
            fresh = self._clock() - self._since <= FRESH_S
            if link is not None and fresh and getattr(link, "sock", None) is not None:
                return
            self._spare = None
        if link is not None:
            with contextlib.suppress(OSError):
                link.close()
        try:
            link = self._open()
            link.connect()
        except OSError:
            return  # offline: the line that comes will say so
        self._keep(link)

    def close(self) -> None:
        link = self._take()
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
        lines: list[_Line] = []  # the try that runs now is the last one
        given_up = threading.Event()  # set once: nothing of this line is sent after it

        def run() -> None:
            try:
                box["answer"] = self._request(key, payload, started, lines, given_up)
            except Failed as error:
                box["error"] = error
            except Exception as error:  # the network: a reason in words, never a crash
                sent = bool(lines) and lines[-1].sent
                box["error"] = Failed(f"can't reach OpenRouter ({type(error).__name__})", sent)
            finally:
                done.set()

        threading.Thread(target=run, name="online voice", daemon=True).start()
        if not done.wait(self._first_s):
            given_up.set()
            for line in list(lines):
                line.give_up()  # its thread ends by itself and closes its connection
            raise Late(f"no sound within {self._first_s:g} s", bool(lines) and lines[-1].sent)
        if "error" in box:
            raise box["error"]
        return box["answer"]

    def _request(self, key: str, payload: bytes, started: float, lines: list,
                 given_up: threading.Event) -> Answer:  # fmt: skip
        headers = {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}
        for attempt in (1, 2):
            link = self._take() if attempt == 1 else None
            line = _Line(link or self._open(), link is not None, given_up)
            lines.append(line)
            try:
                if getattr(line.link, "sock", None) is None:
                    line.link.connect()  # by itself, so a line given up meanwhile isn't sent
                if line.gone:
                    raise Failed("given up", sent=False)
                line.link.request("POST", PATH, payload, headers)
                line.sent = True
                reply = line.link.getresponse()
                break
            except _STALE:
                # The server closed a connection that did nothing for a while: once more on
                # a new one, without a word. It isn't a failure of the voice.
                line.end()
                if not line.kept or line.gone:
                    raise
            except BaseException:
                line.end()
                raise
        try:
            if reply.status != 200:
                reply.read()
                words = _HTTP.get(reply.status, f"OpenRouter answered {reply.status}")
                raise Failed(words, sent=False)  # refused: nothing was made, nothing is billed
            kind = (reply.getheader("Content-Type", "") or "").lower()
            if not kind.startswith("audio/"):  # an error in a 200: never played as sound
                raise Failed("OpenRouter sent no sound")
            first = reply.read1(PIECE)
            if not first or line.gone:
                raise Failed("OpenRouter sent no sound")
        except BaseException:
            line.end()
            raise
        pieces = self._pieces(line, reply, first)

        def close() -> None:
            if not line.done:
                line.give_up()
                line.end()

        return Answer(_rate(kind), self._clock() - started, not line.kept, pieces, close)

    def _pieces(self, line: _Line, reply, first: bytes) -> Iterator[bytes]:
        whole = False
        try:
            yield first
            while piece := reply.read1(PIECE):
                yield piece
            whole = not line.gone
        finally:
            if line.done:
                pass  # closed before its end
            elif whole:  # read to its end: the connection is good for the next line
                line.done = True
                self._keep(line.link)
            else:  # given up in the middle, or broken
                line.end()


def _rate(kind: str) -> int:
    """The sound's rate from "audio/pcm;rate=24000;channels=1"; 24000 when it isn't said."""
    digits = ""
    for letter in kind.partition("rate=")[2]:
        if not letter.isdigit():
            break
        digits += letter
    return int(digits) if digits and 8000 <= int(digits) <= 96000 else 24000
