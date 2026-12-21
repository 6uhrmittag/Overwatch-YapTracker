"""Windows' own H.264 encoder writes a real clip (#788). Windows only."""

import sys

import pytest

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="Media Foundation needs Windows")

W, H = 1080, 1920


def frame(top: tuple[int, int, int], bottom: tuple[int, int, int]) -> bytes:
    """Top half one colour, bottom half another (blue, green, red)."""
    return (bytes([*top, 0]) * W * (H // 2)) + (bytes([*bottom, 0]) * W * (H // 2))


def test_writes_a_clip_phones_take(tmp_path):
    from yaptracker import mp4
    from yaptracker.clip_video import BITRATE, VideoUnavailable, windows_writer, write_mp4

    try:  # only a missing encoder skips; once it opens, every later failure fails the test
        windows_writer(tmp_path / "probe.mp4", W, H, 30, BITRATE).close()
    except VideoUnavailable as error:  # a Windows Server without the media feature
        pytest.skip(f"no H.264 encoder on this machine: {error}")
    path = tmp_path / "video.mp4"
    red_over_blue = frame((0, 0, 255), (255, 0, 0))
    was = write_mp4(path, (red_over_blue for _ in range(45)), W, H, count=45)
    assert was.codec == "avc1" and was.profile in ("High", "Main")
    assert (was.width, was.height, was.frames) == (W, H, 45)
    assert was.fps == pytest.approx(30, abs=0.1) and was.seconds == pytest.approx(1.5, abs=0.1)
    assert was.faststart and mp4.info(path).order.index("moov") == 1
    assert path.stat().st_size < 2 * 1024 * 1024

    import cv2  # reads it back with Windows' own decoder: right way up, right colours

    video = cv2.VideoCapture(str(path), cv2.CAP_MSMF)
    ok, picture = video.read()
    video.release()
    assert ok and picture.shape[:2] == (H, W)
    blue, green, red = (int(v) for v in picture[200, 540][:3])
    assert red > 200 and blue < 60 and green < 60, "the top half is red"
    blue, green, red = (int(v) for v in picture[1700, 540][:3])
    assert blue > 200 and red < 60 and green < 60, "the bottom half is blue"


def test_a_wrong_sized_frame_is_refused(tmp_path):
    from yaptracker.mf_writer import EncoderError, MfWriter

    try:
        video = MfWriter(tmp_path / "video.mp4", W, H)
    except EncoderError as error:
        pytest.skip(f"no H.264 encoder on this machine: {error}")
    with video, pytest.raises(ValueError, match="bytes"):
        video.write(b"too short")
