"""Frames to a checked MP4 (#788), with a fake encoder: the real one needs Windows."""

import sys

import pytest

from tests.test_mp4 import fake_mp4
from yaptracker import clip_video
from yaptracker.clip_video import VideoUnavailable, write_mp4


class FakeWriter:
    """Counts the frames and writes a tiny MP4 with the index at the end, like Windows."""

    def __init__(self, path, width, height, fps, bitrate, fail_at=None, pictures=b"PICTURES"):
        self.path, self.shape, self.fps, self.bitrate = path, (width, height), fps, bitrate
        self.frames, self.fail_at, self.pictures, self.abandoned = 0, fail_at, pictures, False
        path.write_bytes(b"half")

    def write(self, frame):
        if self.frames == self.fail_at:
            raise OSError("disk full")
        self.frames += 1

    def close(self):
        self.path.write_bytes(fake_mp4(self.frames, *self.shape, self.fps, pictures=self.pictures))

    def abandon(self):
        self.abandoned = True


def test_writes_checks_and_puts_the_index_first(tmp_path):
    heard = []
    path = tmp_path / "new folder" / "video.mp4"
    was = write_mp4(path, (b"f" for _ in range(90)), 1080, 1920, opener=FakeWriter,
                    progress=heard.append)  # fmt: skip
    assert (was.frames, was.fps, was.width, was.height) == (90, 30.0, 1080, 1920)
    assert was.faststart and heard == list(range(1, 91))


def test_asks_for_thirty_frames_and_eight_megabits(tmp_path):
    made = []

    def opener(*args):
        made.append(FakeWriter(*args))
        return made[0]

    write_mp4(tmp_path / "video.mp4", [b"f"], 1080, 1920, opener=opener)
    assert (made[0].fps, made[0].bitrate) == (30, 8_000_000)


def test_a_failed_frame_leaves_no_file_and_says_why(tmp_path):
    made = []

    def opener(*args):
        made.append(FakeWriter(*args, fail_at=3))
        return made[0]

    path = tmp_path / "video.mp4"
    with pytest.raises(VideoUnavailable, match="disk full"):
        write_mp4(path, (b"f" for _ in range(10)), 1080, 1920, opener=opener)
    assert not path.exists() and made[0].abandoned and not list(tmp_path.iterdir())


def test_a_failed_try_keeps_the_video_that_was_there(tmp_path):
    path = tmp_path / "video.mp4"
    path.write_bytes(b"the good one")
    with pytest.raises(VideoUnavailable, match="disk full"):
        write_mp4(path, (b"f" for _ in range(10)), 1080, 1920,
                  opener=lambda *a: FakeWriter(*a, fail_at=3))  # fmt: skip
    assert path.read_bytes() == b"the good one" and len(list(tmp_path.iterdir())) == 1


def test_an_encoder_that_writes_rubbish_says_so_and_leaves_nothing(tmp_path):
    class Rubbish(FakeWriter):
        def close(self):
            self.path.write_bytes(fake_mp4()[:60])  # cut off

    with pytest.raises(VideoUnavailable, match="not an MP4"):
        write_mp4(tmp_path / "video.mp4", [b"f"], 1080, 1920, opener=Rubbish)
    assert not list(tmp_path.iterdir())


def test_a_long_clip_asks_for_less_so_it_stays_under_fifty_megabytes(tmp_path):
    made = []

    def opener(*args):
        made.append(FakeWriter(*args))
        return made[-1]

    write_mp4(tmp_path / "a.mp4", [b"f"], 1080, 1920, opener=opener, count=30 * 30)
    write_mp4(tmp_path / "b.mp4", [b"f"], 1080, 1920, opener=opener, count=60 * 30)
    assert made[0].bitrate == 8_000_000
    assert made[1].bitrate * 60 / 8 < 50 * 1024 * 1024 and made[1].bitrate > 6_000_000


def test_over_fifty_megabytes_is_refused(tmp_path, monkeypatch):
    monkeypatch.setattr(clip_video, "MAX_BYTES", 100)
    path = tmp_path / "video.mp4"
    with pytest.raises(VideoUnavailable, match="50 MB"):
        write_mp4(path, [b"f"], 1080, 1920,
                  opener=lambda *a: FakeWriter(*a, pictures=bytes(200)))  # fmt: skip
    assert not path.exists()


@pytest.mark.skipif(sys.platform == "win32", reason="on Windows the real encoder opens")
def test_without_windows_it_says_so(tmp_path):
    with pytest.raises(VideoUnavailable, match="needs Windows"):
        write_mp4(tmp_path / "video.mp4", [b"f"], 1080, 1920)
    assert not (tmp_path / "video.mp4").exists()


class SoundWriter(FakeWriter):
    """A fake that takes sound too, as the real one does when asked."""

    def __init__(self, *args, sound=False):
        super().__init__(*args)
        self.with_sound, self.pieces, self.order = sound, [], []

    def write(self, frame):
        super().write(frame)
        self.order.append("frame")

    def sound(self, pcm):
        self.pieces.append(pcm)
        self.order.append("sound")

    def close(self):
        self.path.write_bytes(fake_mp4(self.frames, *self.shape, self.fps,
                                       sound_s=len(b"".join(self.pieces)) / 176_400))  # fmt: skip


def test_sound_goes_in_piece_by_piece_and_is_as_long_as_the_pictures(tmp_path):
    made = []

    def opener(*args, **more):
        made.append(SoundWriter(*args, **more))
        return made[0]

    short = bytes(range(200)) * 882  # one second of "sound", the video is two
    was = write_mp4(tmp_path / "video.mp4", (b"f" for _ in range(60)), 1080, 1920, opener=opener,
                    count=60, sound=short)  # fmt: skip
    writer = made[0]
    assert writer.with_sound and writer.order == ["frame", "sound"] * 60
    assert {len(piece) for piece in writer.pieces} == {1470 * 4}
    whole = b"".join(writer.pieces)
    assert whole[: len(short)] == short and not any(whole[len(short) :]), "then silence"
    assert was.audio and abs(was.audio_seconds - was.seconds) < 0.1


def test_sound_that_is_too_long_is_cut_at_the_last_picture(tmp_path):
    made = []

    def opener(*args, **more):
        made.append(SoundWriter(*args, **more))
        return made[0]

    write_mp4(tmp_path / "video.mp4", [b"f"] * 3, 1080, 1920, opener=opener, sound=b"\1" * 176_400)
    assert len(b"".join(made[0].pieces)) == 3 * 1470 * 4


def test_without_sound_the_opener_is_asked_as_before(tmp_path):
    asked = []

    def opener(*args, **more):
        asked.append(more)
        return FakeWriter(*args)

    was = write_mp4(tmp_path / "video.mp4", [b"f"], 1080, 1920, opener=opener)
    assert asked == [{}] and not was.audio


def test_a_long_video_with_sound_leaves_room_for_it(tmp_path):
    made = []

    def opener(*args, **more):
        made.append(SoundWriter(*args, **more))
        return made[-1]

    frames = 30 * 120
    write_mp4(tmp_path / "a.mp4", (b"f" for _ in range(frames)), 1080, 1920, opener=opener,
              count=frames, sound=b"")  # fmt: skip
    write_mp4(tmp_path / "b.mp4", (b"f" for _ in range(frames)), 1080, 1920, opener=FakeWriter,
              count=frames)  # fmt: skip
    silent = int(clip_video.MAX_BYTES * 8 * 0.9 * 30 / frames)
    assert made[0].bitrate == silent - clip_video.SOUND_BYTES * 8
