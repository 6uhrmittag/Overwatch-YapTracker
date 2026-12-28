"""An online line on its way to the loudspeaker (#1052): read as it arrives, kept when whole."""

import threading
import time

import numpy as np
import pytest

from yaptracker.voice import arriving
from yaptracker.voice.arriving import Arriving, BrokeOff, Kept, Line, louder

RATE = 24000


def wait_for(done, seconds: float = 5.0) -> None:
    end = time.monotonic() + seconds
    while not done():
        assert time.monotonic() < end, "waited too long"
        time.sleep(0.01)


class Pieces:
    """As online._Pieces: an iterator with `whole` once it is through. gate: each piece waits
    for it."""

    def __init__(self, parts, whole=True, gate=None):
        self._parts, self._whole, self._gate, self.whole = list(parts), whole, gate, False

    def __iter__(self):
        for part in self._parts:
            if self._gate is not None:
                self._gate.wait(30.0)
            yield part
        if not self._whole:  # as online._Pieces: a line that broke off says so
            raise OSError("the connection broke")
        self.whole = True


class Answer:
    def __init__(self, parts, whole=True, gate=None, rate=RATE):
        self.rate, self.pieces, self.closed = rate, Pieces(parts, whole, gate), 0

    def close(self):
        self.closed += 1


def ramp(samples: int) -> bytes:
    return (np.arange(samples) % 2000).astype("<i2").tobytes()


def cut(sound: bytes, sizes) -> list[bytes]:
    parts, at = [], 0
    for size in sizes:
        parts.append(sound[at : at + size])
        at += size
    return [*parts, sound[at:]]


def test_pieces_cut_in_the_middle_of_a_sample_come_out_as_whole_samples():
    """The network cuts where it likes. Half a sample off, the rest of the line is noise."""
    sound = ramp(6000)
    kept = []
    answer = Answer(cut(sound, (1, 3, 4097, 1, 2, 5)))
    line = Arriving(answer, lambda rate, pcm: kept.append((rate, pcm)))
    got = list(line)
    assert all(len(part) % 2 == 0 and part for part in got) and b"".join(got) == sound
    wait_for(lambda: kept)
    assert kept == [(RATE, sound)] and answer.closed and not line.broke
    assert line.seconds() == 6000 / RATE
    assert list(line) == got  # read again (nobody does): the same


def test_a_line_plays_as_far_as_it_is_there_and_waits_for_more():
    gate = threading.Event()
    sound = ramp(3000)
    line = Arriving(Answer(cut(sound, (2000,)), gate=gate))
    assert line.seconds() is None  # not all there yet
    got: list = []
    reader = threading.Thread(target=lambda: got.extend(line), daemon=True)
    reader.start()
    time.sleep(0.05)
    assert got == []
    gate.set()
    reader.join(5.0)
    assert b"".join(got) == sound and line.seconds() == 3000 / RATE


def test_a_line_that_broke_off_or_was_closed_is_never_kept():
    kept = []
    broke = Arriving(Answer([ramp(100)], whole=False), lambda *sound: kept.append(sound))
    got = []
    with pytest.raises(BrokeOff):  # so the sound output ends it in a fade
        for part in broke:
            got.append(part)
    assert b"".join(got) == ramp(100)  # what came is played
    assert broke.broke and kept == [] and broke.seconds() == 100 / RATE
    line = Line(Arriving(Answer([ramp(100)], whole=False)), b"", 1.0, letters=3)
    with pytest.raises(BrokeOff):
        list(line.chunks())
    gate = threading.Event()
    answer = Answer([ramp(100), ramp(100)], gate=gate)
    closed = Arriving(answer, lambda *sound: kept.append(sound))
    closed.close()  # hushed before anything came
    assert list(closed) == [] and answer.closed
    gate.set()
    wait_for(lambda: closed.seconds() is not None)
    assert kept == [] and not closed.broke  # closed on purpose: not broken


def test_a_kept_line_is_there_at_once_and_the_oldest_goes_first():
    kept = Kept(kept_s=1.0, longest_s=0.6)
    first, second = (
        arriving.key_of("m", "Chip", "GG!", 1.1),
        arriving.key_of("m", "Chip", "wp", 1.1),
    )
    assert first == arriving.key_of("m", "Chip", " gg ", 1.1)  # the same words: one sound
    assert (
        first != arriving.key_of("m", "Pixie", "gg", 1.1) != arriving.key_of("n", "Chip", "gg", 1.1)
    )
    kept.put(first, RATE, ramp(RATE // 2))
    kept.put(first, RATE, ramp(10))  # there already: stays
    kept.put(second, RATE, ramp(RATE // 2))
    kept.put(("too", "long"), RATE, ramp(RATE))  # a sentence of its own: not kept
    kept.put(("nothing",), RATE, b"")
    assert kept.get(("too", "long")) is None and kept.get(("nothing",)) is None
    assert kept.get(first) == (RATE, ramp(RATE // 2))  # used now: the other one is the oldest
    kept.put(("third",), RATE, ramp(RATE // 2))
    assert kept.get(second) is None and kept.get(first) and kept.get(("third",))
    line = arriving.kept(RATE, ramp(500))
    assert b"".join(line) == ramp(500)
    wait_for(lambda: line.seconds() is not None)
    assert not line.broke


def test_louder_bends_what_would_go_past_full_scale_and_never_cuts_it_flat():
    quiet = np.array([1000, -2000, 3000], "<i2").tobytes()
    assert np.frombuffer(louder(quiet, 2.0), "<i2").tolist() == [1999, -3999, 5999]  # as it is
    loud = (np.sin(np.arange(2000) / 20) * 20000).astype("<i2").tobytes()
    out = np.frombuffer(louder(loud, 2.5), "<i2").astype(int)  # would be 50000: past 16 bit
    assert np.abs(out).max() <= 32767 and np.abs(out).max() > 30000
    top = out[np.abs(out) > 29000]
    assert len(set(top.tolist())) > 20  # still a curve up there, not one flat value
    assert louder(b"", 2.0) == b""


def test_a_name_goes_in_front_at_the_lines_rate_and_loudness():
    t = np.arange(4410) / 44100
    name = np.sin(2 * np.pi * 440 * t).astype(np.float32)  # 0.1 s of a tone, loudest at 1
    head = np.frombuffer(arriving.name_pcm(name, 44100, RATE, 0.5), "<i2").astype(float)
    spoken, gap = head[:2400], head[2400:]
    assert len(gap) == int(arriving.GAP_S * RATE) and not gap.any()  # the gap behind it
    assert abs(np.abs(spoken).max() / 32767 - 0.5) < 0.03  # half of full scale
    loudest = int(np.abs(np.fft.rfft(spoken)).argmax())
    assert loudest * RATE / len(spoken) == 440.0  # still 440 Hz: as high as before
    assert len(arriving.at_rate(name, 44100, 44100)) == 4410
    assert arriving.name_pcm(name[:0], 44100, RATE, 0.5) == bytes(2 * int(arriving.GAP_S * RATE))


def test_a_line_is_its_name_then_its_sound_and_knows_how_long_it_lasts():
    gate = threading.Event()
    sound = ramp(2400)
    head = bytes(480)
    line = Line(Arriving(Answer([sound], gate=gate)), head, 1.0, letters=10)
    assert line.rate == RATE
    assert line.seconds() == 240 / RATE + 10 * arriving.LETTER_S  # a guess from its letters
    gate.set()
    assert b"".join(line.chunks()) == head + louder(sound, 1.0)
    assert line.seconds() == (240 + 2400) / RATE  # all there: known
    line.close()
