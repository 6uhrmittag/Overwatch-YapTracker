"""Online voices (#1032, #1048): what is asked of OpenRouter, over a fake connection."""

import http.client
import json
import socket
import threading
import time

import pytest

from yaptracker import ai_translate
from yaptracker.voice import online
from yaptracker.voice.online import DEFAULT_MODEL, MODELS, Failed, Late, Speech

VOXTRAL = "mistralai/voxtral-mini-tts-3-1"
SOUND = b"\x01\x00" * 100 + b"\x02\x00" * 100


def wait_for(done, seconds: float = 5.0) -> None:
    end = time.monotonic() + seconds
    while not done():
        assert time.monotonic() < end, "waited too long"
        time.sleep(0.01)


class Reply:
    """An answer as http.client gives it. Nothing ends a read that waits but the wait's own
    end: as with the real one, closing from another thread would wait with it."""

    def __init__(self, status=200, pieces=(b"\x01\x00" * 100, b"\x02\x00" * 100), wait=0.0,
                 kind="audio/pcm;rate=24000;channels=1", length=None, error=None):  # fmt: skip
        self.status, self._pieces, self._wait, self._kind = status, list(pieces), wait, kind
        self.length, self._error = length, error  # length None: chunked, as OpenRouter sends
        self.go = threading.Event()  # set: a read that waits goes on
        self.reading = threading.Event()  # a read began
        self.inside = False  # a read waits right now
        self.closed = False

    def getheader(self, name, default=None):
        return self._kind if name == "Content-Type" else default

    def read1(self, size):
        assert not self.closed, "read after it was closed"
        self.inside = True
        self.reading.set()
        self.go.wait(self._wait)
        self.inside = False
        if not self._pieces and self._error is not None:
            raise self._error
        return self._pieces.pop(0) if self._pieces else b""

    def close(self):
        self.under_a_read = self.inside  # the real one would wait with that read
        self.closed = True


class Link:
    """A connection: answers with the replies it was given, in order. An exception instead of
    a reply: sending fails. ("sent", exception): it goes out, then the answer fails."""

    made: list["Link"] = []

    def __init__(self, replies, slow=False):
        self.replies, self.sent, self.sock, self.closed = list(replies), [], None, False
        self._reply = None
        self.connected = threading.Event()  # slow: connecting waits until this is set
        if not slow:
            self.connected.set()

    def connect(self):
        assert self.connected.wait(30.0)
        self.sock = object()

    def request(self, method, path, body, headers):
        assert self.sock is not None, "sent over a connection that isn't open"
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        self.sent.append((method, path, json.loads(body), headers))
        self._reply = reply

    def getresponse(self):
        if isinstance(self._reply, tuple):
            raise self._reply[1]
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


def say(voice, text="gg"):
    return voice.ask("k", DEFAULT_MODEL, "Chip", text)


def test_only_the_listed_models_and_none_of_googles():
    assert set(MODELS) == {"inworld/inworld-tts-2-flash", VOXTRAL} and DEFAULT_MODEL in MODELS
    assert not any("google" in model or "gemini" in model for model in MODELS)
    for model in MODELS.values():
        assert len(model.voices) >= 8 and len({voice.id for voice in model.voices}) == 8
        assert all(0.8 <= voice.gain <= online.MOST_GAIN for voice in model.voices)
        assert all(voice.gain * voice.peak <= 0.81 for voice in model.voices)  # room to spare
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
    assert answer.rate == 24000 and answer.anew and not answer.pieces.whole
    assert b"".join(answer.pieces) == SOUND and answer.pieces.whole


def test_the_speed_goes_along_only_where_a_model_takes_it():
    assert online.body(DEFAULT_MODEL, "Chip", "gg", 1.3)["speed"] == 1.18
    assert online.body(DEFAULT_MODEL, "Chip", "gg", 9.0)["speed"] == 1.5
    assert "speed" not in online.body(DEFAULT_MODEL, "Chip", "gg", 1.1)  # normal: not said
    assert "speed" not in online.body(VOXTRAL, "voice_482", "gg", 1.3)  # it refuses the field


def test_a_line_costs_its_letters():
    assert online.cost(DEFAULT_MODEL, "x" * 100) == pytest.approx(0.0015)  # $15 a million
    assert online.cost(VOXTRAL, "x" * 100) == pytest.approx(0.0013)


def test_one_connection_is_kept_for_the_next_line():
    link = Link([Reply(), Reply()])
    voice = speech(link)
    first = say(voice, "one")
    assert first.anew and b"".join(first.pieces) == SOUND
    second = say(voice, "two")
    assert not second.anew and b"".join(second.pieces) == SOUND and len(Link.made) == 1
    assert [sent[2]["input"] for sent in link.sent] == ["one", "two"] and not link.closed


def test_a_kept_connection_the_server_closed_is_opened_again_without_a_word():
    first, second = Link([Reply(), BrokenPipeError("gone")]), Link([Reply()])
    voice = speech(first, second)
    b"".join(say(voice, "one").pieces)
    again = say(voice, "two")  # sending failed: nothing went out, so once more on a new one
    assert again.anew and b"".join(again.pieces) == SOUND and first.closed
    assert [sent[2]["input"] for sent in first.sent + second.sent] == ["one", "two"]  # once each


def test_a_line_that_went_out_is_never_sent_a_second_time():
    """The answer fails after the line was sent: it may have been made, and it is billed. A
    second send could be billed twice (the review's finding)."""
    gone = ("sent", http.client.RemoteDisconnected("no answer"))
    first, second = Link([Reply(), gone]), Link([Reply()])
    voice = speech(first, second)
    b"".join(say(voice, "one").pieces)
    with pytest.raises(Failed) as failed:
        say(voice, "two")
    assert failed.value.sent and "can't reach OpenRouter" in str(failed.value)
    assert first.closed and len(Link.made) == 1 and second.sent == []
    with pytest.raises(Failed) as failed:  # a new connection that can't send: not sent, not twice
        speech(Link([OSError("reset")]), Link([Reply()])).ask("k", DEFAULT_MODEL, "Chip", "gg")
    assert not failed.value.sent and len(Link.made) == 1


def test_a_connection_is_warm_before_a_line_needs_it_and_an_old_one_isnt_trusted():
    now = [0.0]
    link, later, last = Link([Reply()]), Link([Reply()]), Link([Reply()])
    voice = speech(link, later, last, clock=lambda: now[0])
    voice.warm()
    assert link.sock is not None and not link.sent  # opened, nothing sent
    answer = say(voice)
    assert not answer.anew and b"".join(answer.pieces)
    voice.warm()
    assert len(Link.made) == 1  # still fresh
    now[0] += online.FRESH_S + 1
    voice.warm()
    assert len(Link.made) == 2 and link.closed  # did nothing for too long: a new one
    now[0] += online.FRESH_S + 1  # and no warm() in between: a line doesn't trust it either
    answer = say(voice)
    assert answer.anew and later.closed and later.sent == [] and b"".join(answer.pieces)
    voice.close()
    assert last.closed


def test_no_first_sound_in_time_gives_the_line_up_and_throws_the_answer_away():
    slow_reply = Reply(wait=30.0)
    slow = Link([slow_reply])
    voice = speech(slow, Link([Reply()]), first_s=0.2)
    with pytest.raises(Late) as late:
        say(voice)
    wait_for(lambda: slow_reply.inside)  # nobody waited for the read: it still waits
    assert late.value.sent and len(slow.sent) == 1  # it went out: it is billed
    assert not slow.closed  # its own thread lets go of it, when its read is over
    assert b"".join(say(voice, "next").pieces) == SOUND and len(Link.made) == 2
    slow_reply.go.set()  # the late answer arrives: thrown away
    wait_for(lambda: slow.closed and slow_reply.closed)
    assert not slow_reply.under_a_read


def test_a_line_given_up_while_it_connects_is_never_sent_and_its_connection_is_kept():
    slow = Link([Reply()], slow=True)
    voice = speech(slow, first_s=0.1)
    with pytest.raises(Late) as late:
        say(voice, "too late")
    assert not late.value.sent and slow.sock is None  # still connecting
    slow.connected.set()
    wait_for(lambda: voice._spare is slow)  # nothing went over it: kept for the next line
    assert slow.sent == [] and not slow.closed
    voice._first_s = 30.0
    answer = say(voice, "next")
    assert not answer.anew and b"".join(answer.pieces) == SOUND
    assert [sent[2]["input"] for sent in slow.sent] == ["next"]


def test_what_went_wrong_is_said_in_words_and_only_a_refused_line_costs_nothing():
    for status, words, sent in ((401, "didn't accept the key", False), (402, "no credit", False),
                                (404, "keeps nothing", False), (429, "too many", False),
                                (500, "500", True), (504, "504", True)):  # fmt: skip
        link = Link([Reply(status=status)])
        with pytest.raises(Failed) as failed:
            say(speech(link))
        assert words in str(failed.value) and failed.value.sent is sent and link.closed

    class Offline(Link):
        def connect(self):
            raise OSError("no network")

    with pytest.raises(Failed) as failed:
        say(speech(Offline([])))
    assert "can't reach OpenRouter" in str(failed.value)
    assert not failed.value.sent  # it never left the PC: the month's spending stays as it is
    with pytest.raises(Failed) as failed:
        Speech().ask("", DEFAULT_MODEL, "Chip", "gg")
    assert not failed.value.sent  # no key: nothing was sent


def test_only_raw_mono_sound_is_ever_played():
    """An error inside a 200, another format, two channels: noise in the headset otherwise."""
    for kind in ("application/json", "", "audio/mpeg", "audio/wav",
                 "audio/pcm;rate=24000;channels=2", "audio/pcm;rate=fast"):  # fmt: skip
        link = Link([Reply(kind=kind)])
        with pytest.raises(Failed) as failed:
            say(speech(link))
        assert "no sound" in str(failed.value) and failed.value.sent and link.closed
    assert online._rate("audio/pcm;rate=24000;channels=1") == 24000
    assert online._rate("Audio/PCM; bitrate=384000; rate=22050, channels=1") == 22050
    assert online._rate("audio/pcm") == 24000
    link = Link([Reply(pieces=[])])
    with pytest.raises(Failed):  # a 200 with nothing in it
        say(speech(link))
    assert link.closed


def test_a_line_given_up_in_the_middle_is_closed_and_not_kept():
    first, second = Link([Reply(pieces=[b"\x01\x00"] * 50)]), Link([Reply()])
    voice = speech(first, second)
    answer = say(voice, "a long line")
    next(answer.pieces)
    answer.close()  # muted in the middle
    assert first.closed and not answer.pieces.whole and list(answer.pieces) == []
    assert say(voice, "next").anew and len(Link.made) == 2


def test_a_line_given_up_before_its_first_piece_was_taken_frees_its_connection():
    link = Link([Reply()])
    voice = speech(link, Link([Reply()]))
    answer = say(voice, "hushed before it sounded")
    answer.pieces.close()  # as the sound output does it (stream._Feed), on an iterator not begun
    assert link.closed and list(answer.pieces) == []
    answer.close()  # twice is fine
    voice.warm()  # and a new one is there for the next line
    assert len(Link.made) == 2 and not say(voice, "next").anew


def test_closing_never_waits_for_a_read_and_the_reader_lets_go_afterwards():
    reply = Reply(pieces=[b"\x01\x00" * 10, b"\x02\x00" * 10, b"\x03\x00" * 10], wait=30.0)
    reply.go.set()  # the first piece comes at once
    link = Link([reply])
    voice = speech(link, Link([Reply()]))
    answer = say(voice)
    reply.go.clear()
    reply.reading.clear()
    got: list = []
    reader = threading.Thread(target=lambda: got.extend(answer.pieces), daemon=True)
    reader.start()
    wait_for(reply.reading.is_set)  # it waits for the second piece
    answer.close()  # from another thread, as a hush does: it comes back while the read waits
    assert reply.inside and not link.closed and not reply.closed  # nothing closed under it
    reply.go.set()  # the read comes back
    reader.join(5.0)
    assert not reader.is_alive() and got == [b"\x01\x00" * 10]  # the rest is thrown away
    assert link.closed and reply.closed and not answer.pieces.whole
    assert not reply.under_a_read
    assert say(voice, "next").anew  # it was not kept


def test_a_line_that_broke_off_says_so_is_not_whole_and_its_connection_isnt_kept():
    """Whoever plays it must hear of it: the sound output ends a broken line in a fade."""
    cut = Link([Reply(length=4000)])  # an answer with a length that ended early
    broke = Link([Reply(error=http.client.IncompleteRead(b""))])  # a chunked one, cut
    voice = speech(cut, broke, Link([Reply()]))
    for link, error in ((cut, Failed), (broke, http.client.IncompleteRead)):
        answer = say(voice)
        got = []
        with pytest.raises(error):
            for piece in answer.pieces:
                got.append(piece)
        assert b"".join(got) == SOUND  # what came is played
        assert not answer.pieces.whole and link.closed  # but it is no sound to keep
        assert list(answer.pieces) == []  # and it is over
    assert say(voice).anew and len(Link.made) == 3


def test_a_kept_connection_the_server_dropped_is_noticed_before_a_line_goes_into_it():
    """A line written into a closed connection seems to go out, and only the answer fails:
    then it counts as sent and can't be sent again (the third review's finding)."""
    ours, theirs = socket.socketpair()
    try:
        first, second = Link([Reply(), Reply()]), Link([Reply()])
        voice = speech(first, second)
        b"".join(say(voice, "one").pieces)
        first.sock = ours  # a real socket, so it can be asked
        answer = say(voice, "two")  # still open on both sides: used again
        assert not answer.anew and b"".join(answer.pieces) == SOUND
        first.sock = ours
        theirs.close()  # the server lets go of it while nothing happens
        answer = say(voice, "three")
        assert answer.anew and first.closed and b"".join(answer.pieces) == SOUND
        assert [sent[2]["input"] for sent in first.sent] == ["one", "two"]
        assert [sent[2]["input"] for sent in second.sent] == ["three"]  # sent once, and spoken
    finally:
        ours.close()
        theirs.close()
    assert online._dropped(Link([]))  # never opened
    ours.close()
    link = Link([])
    link.sock = ours
    assert online._dropped(link)  # closed on our side


def test_a_key_that_cant_go_into_a_request_never_counts_as_sent():
    for key in ("sk-with\u200ba-hidden-letter", "sk-line\nbreak", "sk with a space", "sk-ü"):
        link = Link([Reply()])
        with pytest.raises(Failed) as failed:
            speech(link).ask(key, DEFAULT_MODEL, "Chip", "gg")
        assert not failed.value.sent and "key" in str(failed.value) and Link.made == []

    class Picky(Link):  # whatever else a request can't take: not sent, and the link is closed
        def request(self, *args):
            raise ValueError("Invalid header value")

    link = Picky([Reply()])
    with pytest.raises(Failed) as failed:
        say(speech(link))
    assert not failed.value.sent and link.closed


def test_two_lines_at_once_each_have_their_own_connection():
    """The next line is asked for while this one still arrives."""
    first, second = Link([Reply(), Reply()]), Link([Reply()])
    voice = speech(first, second)
    one = say(voice, "one")
    two = say(voice, "two")  # "one" isn't read yet
    assert two.anew and not first.closed
    assert b"".join(one.pieces) == b"".join(two.pieces) == SOUND
    three = say(voice, "three")  # on the one that was kept
    assert not three.anew and b"".join(three.pieces) and len(Link.made) == 2
    assert second.closed  # only one idle connection is kept


def test_no_test_can_reach_openrouter():
    with pytest.raises(Failed):  # the real connection is blocked for every test (conftest)
        Speech().ask("k", DEFAULT_MODEL, "Chip", "gg")
