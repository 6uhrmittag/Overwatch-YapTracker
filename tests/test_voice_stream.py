"""Sound that plays while it still arrives (#1041), against a fake of Windows' waveOut."""

import ctypes
import threading
import time

import numpy as np
import pytest

from yaptracker.voice.stream import BLOCK_S, START_S, WHDR_DONE, SilentOutput, WaveOut, louder

RATE = 8000


class FakeMm:
    """Takes blocks and is "done" with each one when it would have played."""

    def __init__(self):
        self.written: list[tuple[float, bytes]] = []  # (when, block)
        self.opens = self.closes = self.resets = self.unprepared = 0
        self.unplugged = False
        self._free_at = 0.0
        self._pending = []
        self._lock = threading.Lock()

    def waveOutOpen(self, handle, mapper, form, *rest):  # noqa: N802 (Windows' names)
        handle._obj.value = 7
        self.opens += 1
        self.rate = form._obj.nSamplesPerSec
        return 0

    def waveOutPrepareHeader(self, handle, header, size):  # noqa: N802
        return 0

    def waveOutWrite(self, handle, header, size):  # noqa: N802
        if self.unplugged:
            return 11
        header = header._obj
        block = ctypes.string_at(header.lpData, header.dwBufferLength)
        now = time.monotonic()
        with self._lock:
            self.written.append((now, block))
            self._free_at = max(self._free_at, now) + len(block) / 2 / self.rate
            timer = threading.Timer(self._free_at - now, self._done, (header,))
            self._pending.append(header)
        timer.daemon = True
        timer.start()
        return 0

    def _done(self, header):
        header.dwFlags |= WHDR_DONE

    def waveOutUnprepareHeader(self, handle, header, size):  # noqa: N802
        self.unprepared += 1
        return 0

    def waveOutReset(self, handle):  # noqa: N802
        self.resets += 1
        with self._lock:
            for header in self._pending:
                header.dwFlags |= WHDR_DONE
            self._free_at = 0.0
        return 0

    def waveOutClose(self, handle):  # noqa: N802
        self.closes += 1
        return 0

    def sound(self) -> bytes:
        return b"".join(block for _, block in self.written)


def tone(seconds: float, level: int = 1000) -> bytes:
    return np.full(int(seconds * RATE), level, "<i2").tobytes()


def pieces(sound: bytes, size: int = 333, wait=None):
    """The sound in pieces of an odd size; wait: {bytes sent: seconds to wait there}."""
    wait = dict(wait or {})
    for at in range(0, len(sound), size):
        for mark in [mark for mark in wait if mark <= at]:
            time.sleep(wait.pop(mark))
        yield sound[at : at + size]


def last_sample(block: bytes) -> int:
    return int(np.frombuffer(block, "<i2")[-1])


def test_every_sample_plays_in_order_and_the_output_stays_open():
    mm = FakeMm()
    out = WaveOut(mm)
    sound = tone(0.5)
    played = out.play(pieces(sound + b"\x01"), RATE)  # half a sample at the end is dropped
    assert mm.sound() == sound and played.whole and played.dry == 0 and not played.error
    assert played.seconds == 0.5 and mm.unprepared == len(mm.written)
    out.play(pieces(tone(0.2)), RATE)
    assert mm.opens == 1 and mm.closes == 0  # opening it costs up to half a second
    out.play(pieces(tone(0.2)), RATE * 2)  # another rate: another output, and both stay
    assert mm.opens == 2 and mm.closes == 0
    out.close()
    assert mm.closes == 2


def test_nothing_plays_before_enough_sound_is_there():
    mm = FakeMm()
    began = time.monotonic()
    few = int(0.05 * RATE) * 2  # less than START_S: the sound waits for more
    WaveOut(mm).play(pieces(tone(0.4), size=few, wait={few: 0.4}), RATE)
    assert mm.written[0][0] - began >= 0.4 and mm.sound() == tone(0.4)
    assert START_S > 0.05


def test_sound_that_runs_dry_fades_out_and_in_again():
    mm = FakeMm()
    sound = tone(0.6)
    half = len(sound) // 2
    played = WaveOut(mm).play(pieces(sound, size=half, wait={half: 0.8}), RATE)
    assert played.whole and played.dry == 1 and len(mm.sound()) == len(sound)
    gap = max(range(1, len(mm.written)), key=lambda i: mm.written[i][0] - mm.written[i - 1][0])
    before, after = mm.written[gap - 1][1], mm.written[gap][1]
    assert last_sample(before) == 0 and int(np.frombuffer(after, "<i2")[0]) == 0  # no click
    assert last_sample(after) == 1000 and last_sample(mm.written[0][1]) == 1000
    # the fade was handed over while the block before it still played, not after the silence
    assert mm.written[gap - 1][0] - mm.written[gap - 2][0] < 0.3


def test_after_a_dry_spell_a_slow_stream_doesnt_pulse():
    """Pieces that come one block at a time, as fast as speech: the sound waits for a little
    of it again and then stays ahead (the review's finding: every block faded in and out)."""
    block = int(BLOCK_S * RATE) * 2

    def slow():
        yield tone(0.3)
        time.sleep(0.7)
        for _ in range(12):
            yield tone(BLOCK_S)
            time.sleep(BLOCK_S)

    mm = FakeMm()
    played = WaveOut(mm).play(slow(), RATE)
    assert played.whole and len(mm.sound()) == len(tone(0.3)) + 12 * block
    starts_quiet = [b for _, b in mm.written if int(np.frombuffer(b, "<i2")[0]) == 0]
    assert played.dry == 1 and len(starts_quiet) == 1


def test_an_output_that_went_away_is_opened_anew_for_the_next_line():
    mm = FakeMm()
    out = WaveOut(mm)
    mm.unplugged = True
    with pytest.raises(OSError):
        out.play(pieces(tone(0.3)), RATE)
    assert mm.closes == 1
    mm.unplugged = False
    assert out.play(pieces(tone(0.3)), RATE).whole and mm.opens == 2


def test_a_stopped_line_is_not_read_to_its_end():
    ended = threading.Event()

    def endless():
        try:
            while True:
                yield tone(0.05)
                time.sleep(0.02)
        finally:
            ended.set()

    out = WaveOut(FakeMm())
    threading.Timer(0.3, out.stop).start()
    out.play(endless(), RATE)
    assert ended.wait(5)  # the reading thread ends, and the source is closed


def test_stop_is_silent_at_once_and_windows_lets_go_of_every_block():
    mm = FakeMm()
    out = WaveOut(mm)
    threading.Timer(0.3, out.stop).start()
    began = time.monotonic()
    played = out.play(pieces(tone(5.0)), RATE)
    assert time.monotonic() - began < 2.0 and not played.whole
    assert mm.resets == 1 and mm.unprepared == len(mm.written)


def test_pieces_that_break_off_end_in_a_fade_and_say_why():
    def broken():
        yield tone(0.3)
        raise ConnectionResetError("the line went away")

    mm = FakeMm()
    played = WaveOut(mm).play(broken(), RATE)
    assert not played.whole and "ConnectionResetError" in played.error
    assert last_sample(mm.written[-1][1]) == 0 and len(mm.sound()) == len(tone(0.3))
    block = int(BLOCK_S * RATE) * 2
    assert len(mm.written[-1][1]) >= block // 2  # never a fade over a last few samples only


def test_the_volume_is_in_the_samples_and_never_past_16_bit():
    assert np.frombuffer(louder(tone(0.01), 0.5), "<i2")[0] == 500
    assert np.frombuffer(louder(tone(0.01, 30000), 2.0), "<i2")[0] == 32767
    mm = FakeMm()
    WaveOut(mm).play(pieces(tone(0.2)), RATE, gain=0.5)
    assert mm.sound() == tone(0.2, 500)


def test_without_a_loudspeaker_a_line_still_takes_its_time_and_stops():
    out = SilentOutput(seconds=5.0)
    assert out.play(pieces(tone(0.1)), RATE).whole
    threading.Timer(0.1, out.stop).start()
    began = time.monotonic()
    played = out.play(pieces(tone(3.0)), RATE)
    assert not played.whole and played.seconds == 3.0 and time.monotonic() - began < 2.0


def test_lines_at_two_rates_keep_an_output_each_and_say_when_they_began_and_ended():
    """#1078: the PC's voice and the online ones differ in rate. Opening an output takes up
    to half a second beside a match, so each rate keeps its own."""
    mm = FakeMm()
    out = WaveOut(mm)
    before = time.monotonic()
    first = out.play([tone(0.2)], RATE)
    assert first.whole and before <= first.started < first.ended
    assert first.ended - first.started >= 0.15  # over when Windows is done, not sooner
    out.play([tone(0.1)], 2 * RATE)
    out.play([tone(0.1)], RATE)
    out.play([tone(0.1)], 2 * RATE)
    assert mm.opens == 2 and mm.closes == 0
    out.close()
    assert mm.closes == 2
    silent = SilentOutput(seconds=0.05).play([tone(1.0)], RATE)
    assert silent.started <= silent.ended and silent.whole


def test_a_sound_windows_never_finishes_is_given_up_and_the_next_line_plays(monkeypatch):
    """#1078: the output went away in the middle and Windows never calls the blocks done.
    The sound thread must not wait for good (PlaySound's player gave up too, #1011)."""
    from yaptracker.voice import stream

    monkeypatch.setattr(stream, "LATE_S", 0.3)
    mm = FakeMm()
    mm._done = lambda header: None  # never done
    out = WaveOut(mm)
    began = time.monotonic()
    with pytest.raises(OSError, match="never finished"):
        out.play([tone(0.2)], RATE)
    assert 0.4 <= time.monotonic() - began < 10.0  # its length and LATE_S, not for ever
    assert mm.closes == 1 and mm.resets >= 1  # let go of: the next line opens it anew
    del mm._done
    assert out.play([tone(0.1)], RATE).whole and mm.opens == 2
