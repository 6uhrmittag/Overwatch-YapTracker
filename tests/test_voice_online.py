"""Online voices (#1032, #1048): what is asked of OpenRouter, over a fake connection."""

import http.client
import json
import threading
import time

import pytest

from yaptracker import ai_translate
from yaptracker.voice import online
from yaptracker.voice.online import DEFAULT_MODEL, MODELS, Failed, Late, Speech

VOXTRAL = "mistralai/voxtral-mini-tts-3-1"


def wait_for(done, seconds: float = 5.0) -> None:
    end = time.monotonic() + seconds
    while not done():
        assert time.monotonic() < end, "waited too long"
        time.sleep(0.01)


class Reply:
    def __init__(self, status=200, pieces=(b"\x01\x00" * 100, b"\x02\x00" * 100), wait=0.0,
                 kind="audio/pcm;rate=24000;channels=1"):  # fmt: skip
        self.status, self._pieces, self._wait, self._kind = status, list(pieces), wait, kind
        self.shut = threading.Event()

    def getheader(self, name, default=None):
        return self._kind if name == "Content-Type" else default

    def read1(self, size):
        if self.shut.wait(self._wait):  # only a shut socket ends a read that waits
            raise OSError("the socket was shut")
        return self._pieces.pop(0) if self._pieces else b""

    def read(self):
        return b'{"error": {"message": "no"}}'


class Sock:
    def __init__(self, link):
        self._link = link

    def shutdown(self, how):
        self._link.shut = True
        if self._link._reply is not None:
            self._link._reply.shut.set()


class Link:
    """A connection: answers with the replies it was given, in order. Like http.client's:
    closing it doesn't end a read that waits, shutting its socket does."""

    made: list["Link"] = []

    def __init__(self, replies):
        self.replies, self.sent, self.sock, self.closed = list(replies), [], None, False
        self._reply, self.shut = None, False

    def connect(self):
        self.sock = Sock(self)

    def request(self, method, path, body, headers):
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            self.sock = None
            raise reply
        self.sent.append((method, path, json.loads(body), headers))
        self._reply = reply

    def getresponse(self):
        return self._reply

    def close(self):
        self.closed, self.sock = True, None


def speech(*links, **more):
    """A Speech whose connections are these, one after the other."""
    waiting = list(links)
    Link.made = []

    def connect(timeout):
        Link.made.append(waiting.pop(0))
        return Link.made[-1]

    return Speech(connect, **more)


def test_only_the_listed_models_and_none_of_googles():
    assert set(MODELS) == {"inworld/inworld-tts-2-flash", VOXTRAL} and DEFAULT_MODEL in MODELS
    assert not any("google" in model or "gemini" in model for model in MODELS)
    for model in MODELS.values():
        assert len(model.voices) >= 8 and len({voice.id for voice in model.voices}) == 8
        assert all(0.9 <= voice.gain <= online.MOST_GAIN for voice in model.voices)
    for model, voice in (("google/gemini-2.5-flash-tts", "Kore"), (DEFAULT_MODEL, "Nobody")):
        with pytest.raises(ValueError):
            online.body(model, voice, "gg")


def test_a_request_is_the_lines_text_the_voice_and_the_routing_and_nothing_else():
    assert online.PROVIDER == ai_translate.PROVIDER  # no data kept, none collected, no Vertex
    link = Link([Reply()])
    answer = speech(link).ask("sk-test", DEFAULT_MODEL, "Chip", "good game", 1.1)
    ((method, path, body, headers),) = link.sent
    assert (method, path) == ("POST", "/api/v1/audio/speech") and online.HOST == "openrouter.ai"
    assert body == {"model": DEFAULT_MODEL, "input": "good game", "voice": "Chip",
                    "response_format": "pcm", "provider": online.PROVIDER}  # fmt: skip
    assert headers == {"Authorization": "Bearer sk-test", "Content-Type": "application/json"}
    assert answer.rate == 24000 and answer.anew
    assert b"".join(answer.pieces) == b"\x01\x00" * 100 + b"\x02\x00" * 100


def test_the_speed_goes_along_only_where_a_model_takes_it():
    assert online.body(DEFAULT_MODEL, "Chip", "gg", 1.3)["speed"] == 1.18
    assert online.body(DEFAULT_MODEL, "Chip", "gg", 9.0)["speed"] == 1.5
    assert "speed" not in online.body(VOXTRAL, "voice_482", "gg", 1.3)


def test_a_line_costs_its_letters():
    assert online.cost(DEFAULT_MODEL, "x" * 100) == pytest.approx(0.0015)  # $15 a million
    assert online.cost(VOXTRAL, "x" * 100) == pytest.approx(0.0013)


def test_one_connection_is_kept_and_a_stale_one_is_opened_again_without_a_word():
    first = Link([Reply(), http.client.RemoteDisconnected("gone")])
    second = Link([Reply()])
    voice = speech(first, second)
    b"".join(voice.ask("k", DEFAULT_MODEL, "Chip", "one").pieces)
    again = voice.ask("k", DEFAULT_MODEL, "Chip", "two")  # the server had closed it meanwhile
    assert again.anew and b"".join(again.pieces) and len(Link.made) == 2
    assert [sent[2]["input"] for sent in first.sent + second.sent] == ["one", "two"]  # once each
    third = voice.ask("k", DEFAULT_MODEL, "Chip", "three") if second.replies else None
    assert third is None


def test_a_connection_is_warm_before_a_line_needs_it():
    now = [0.0]
    link, later = Link([Reply()]), Link([Reply()])
    voice = speech(link, later, clock=lambda: now[0])
    voice.warm()
    assert link.sock is not None and not link.sent  # opened, nothing sent
    answer = voice.ask("k", DEFAULT_MODEL, "Chip", "gg")
    assert not answer.anew and b"".join(answer.pieces)
    voice.warm()
    assert len(Link.made) == 1  # still fresh
    now[0] += online.FRESH_S + 1
    voice.warm()
    assert len(Link.made) == 2 and link.closed  # did nothing for too long: a new one


def test_no_first_sound_in_time_gives_the_line_up_and_throws_the_answer_away():
    slow = Link([Reply(wait=5.0)])
    voice = speech(slow, Link([Reply()]), first_s=0.2)
    began = time.monotonic()
    with pytest.raises(Late) as late:
        voice.ask("k", DEFAULT_MODEL, "Chip", "gg")
    assert time.monotonic() - began < 2.0 and late.value.sent  # it went out: it is billed
    assert slow.shut and len(slow.sent) == 1
    wait_for(lambda: slow.closed)  # its own thread closes it, nobody waits for that
    assert b"".join(voice.ask("k", DEFAULT_MODEL, "Chip", "next").pieces)  # on a new connection


def test_what_went_wrong_is_said_in_words_and_a_refused_line_costs_nothing():
    for status, words in ((401, "didn't accept the key"), (402, "no credit"), (500, "500")):
        with pytest.raises(Failed) as failed:
            speech(Link([Reply(status=status)])).ask("k", DEFAULT_MODEL, "Chip", "gg")
        assert words in str(failed.value) and not failed.value.sent
    with pytest.raises(Failed) as failed:
        speech(Link([OSError("no network")])).ask("k", DEFAULT_MODEL, "Chip", "gg")
    assert "can't reach OpenRouter" in str(failed.value)
    assert not failed.value.sent  # it never left the PC: the month's spending stays as it is
    for kind in ("application/json", ""):  # an error inside a 200 is never played as sound
        with pytest.raises(Failed) as failed:
            speech(Link([Reply(kind=kind)])).ask("k", DEFAULT_MODEL, "Chip", "gg")
        assert "no sound" in str(failed.value)
    assert online._rate("audio/pcm;rate=22050,channels=1") == 22050
    assert online._rate("audio/pcm") == 24000 and online._rate("audio/pcm;rate=x") == 24000
    with pytest.raises(Failed) as failed:
        Speech().ask("", DEFAULT_MODEL, "Chip", "gg")
    assert not failed.value.sent  # no key: nothing was sent


def test_a_line_given_up_in_the_middle_never_leaves_the_next_one_behind_it():
    first, second = Link([Reply(pieces=[b"\x01\x00"] * 50)]), Link([Reply()])
    voice = speech(first, second)
    pieces = voice.ask("k", DEFAULT_MODEL, "Chip", "a long line").pieces
    next(pieces)
    pieces.close()  # muted in the middle
    assert first.closed
    assert b"".join(voice.ask("k", DEFAULT_MODEL, "Chip", "next").pieces) and len(Link.made) == 2


def test_two_lines_at_once_each_have_their_own_connection():
    """The next line is asked for while this one still arrives (the review's finding: it cut
    the line before)."""
    first, second = Link([Reply(), Reply()]), Link([Reply()])
    voice = speech(first, second)
    one = voice.ask("k", DEFAULT_MODEL, "Chip", "one")
    two = voice.ask("k", DEFAULT_MODEL, "Chip", "two")  # "one" isn't read yet
    assert two.anew and not first.closed
    assert b"".join(one.pieces) == b"".join(two.pieces) != b""
    three = voice.ask("k", DEFAULT_MODEL, "Chip", "three")  # on the one that was kept
    assert not three.anew and b"".join(three.pieces) and len(Link.made) == 2
    assert second.closed  # only one idle connection is kept


def test_a_line_given_up_before_its_first_piece_was_taken_frees_its_connection():
    link = Link([Reply()])
    voice = speech(link, Link([Reply()]))
    answer = voice.ask("k", DEFAULT_MODEL, "Chip", "hushed before it sounded")
    answer.close()
    assert link.closed and link.shut
    voice.warm()  # and a new one is there for the next line
    assert len(Link.made) == 2 and not voice.ask("k", DEFAULT_MODEL, "Chip", "next").anew


def test_a_line_given_up_while_it_connects_is_never_sent():
    class SlowLink(Link):
        def connect(self):
            time.sleep(0.5)
            super().connect()

    slow = SlowLink([Reply()])
    with pytest.raises(Late) as late:
        speech(slow, first_s=0.1).ask("k", DEFAULT_MODEL, "Chip", "gg")
    assert not late.value.sent
    wait_for(lambda: slow.closed)
    assert slow.sent == []


def test_no_test_can_reach_openrouter():
    with pytest.raises(Failed):  # the real connection is blocked for every test (conftest)
        Speech().ask("k", DEFAULT_MODEL, "Chip", "gg")
