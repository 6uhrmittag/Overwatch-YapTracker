"""The MP4 check and the index move (#788), on a tiny hand-made MP4."""

import struct

import pytest

from yaptracker import mp4


def box(kind: bytes, *parts: bytes) -> bytes:
    body = b"".join(parts)
    return struct.pack(">I4s", 8 + len(body), kind) + body


def fake_mp4(
    frames: int = 30,
    width: int = 1080,
    height: int = 1920,
    fps: int = 30,
    profile: int = 100,
    index_first: bool = False,
    pictures: bytes = b"PICTURES",
    sound_s: float = 0.0,
) -> bytes:
    """ftyp, the pictures, the index: the order Windows' encoder writes. `sound_s`: a second
    track, sound of that length."""
    ftyp = box(b"ftyp", b"isom", bytes(4), b"isomavc1")
    spot = len(ftyp) + 8  # where the pictures start
    avcc = box(b"avcC", bytes([1, profile, 0, 40]))
    entry = box(b"avc1", bytes(24), struct.pack(">HH", width, height), bytes(50), avcc)
    stbl = box(
        b"stbl",
        box(b"stsd", bytes(4), struct.pack(">I", 1), entry),
        box(b"stts", bytes(4), struct.pack(">III", 1, frames, 1000)),
        box(b"stco", bytes(4), struct.pack(">II", 1, spot)),
    )
    mdia = box(
        b"mdia",
        box(b"mdhd", bytes(12), struct.pack(">II", fps * 1000, frames * 1000), bytes(4)),
        box(b"hdlr", bytes(8), b"vide", bytes(13)),
        box(b"minf", stbl),
    )
    heard = box(
        b"mdia",
        box(b"mdhd", bytes(12), struct.pack(">II", 44100, int(sound_s * 44100)), bytes(4)),
        box(b"hdlr", bytes(8), b"soun", bytes(13)),
        box(
            b"minf",
            box(
                b"stbl",
                box(b"stts", bytes(4), struct.pack(">III", 1, int(sound_s * 44100 / 1024), 1024)),
                box(b"stco", bytes(4), struct.pack(">II", 1, spot)),
            ),
        ),
    )
    moov = box(b"moov", box(b"trak", mdia), *([box(b"trak", heard)] if sound_s else []))
    mdat = box(b"mdat", pictures)
    if index_first:
        return ftyp + moov + mdat
    return ftyp + mdat + moov


def chunk_offset(data: bytes) -> int:
    return struct.unpack_from(">I", data, data.index(b"stco") + 12)[0]


def test_reads_what_a_phone_needs(tmp_path):
    path = tmp_path / "clip.mp4"
    path.write_bytes(fake_mp4(frames=450))
    was = mp4.info(path)
    assert (was.codec, was.profile, was.width, was.height) == ("avc1", "High", 1080, 1920)
    assert (was.frames, was.fps, was.seconds, was.audio) == (450, 30.0, 15.0, False)
    assert was.order == ("ftyp", "mdat", "moov") and not was.faststart


def test_names_the_other_profiles(tmp_path):
    path = tmp_path / "clip.mp4"
    path.write_bytes(fake_mp4(profile=66))
    assert mp4.info(path).profile == "Baseline"
    path.write_bytes(fake_mp4(profile=77))
    assert mp4.info(path).profile == "Main"


def test_index_moves_to_the_front_and_still_points_at_the_pictures(tmp_path):
    path = tmp_path / "clip.mp4"
    path.write_bytes(fake_mp4())
    assert mp4.faststart(path) is True
    data = path.read_bytes()
    assert mp4.info(path).order == ("ftyp", "moov", "mdat") and mp4.info(path).faststart
    assert data[chunk_offset(data) :].startswith(b"PICTURES")
    assert mp4.info(path).frames == 30
    assert not list(tmp_path.glob("*.part"))


def test_index_already_in_front_is_left_alone(tmp_path):
    path = tmp_path / "clip.mp4"
    path.write_bytes(fake_mp4(index_first=True))
    before = path.read_bytes()
    assert mp4.faststart(path) is False
    assert path.read_bytes() == before


CUT_OFF = [fake_mp4()[:n] for n in (40, 90, 150, 200, 260)] + [fake_mp4(index_first=True)[:120]]


@pytest.mark.parametrize(
    "junk",
    [b"", b"not a video at all", struct.pack(">I4s", 999, b"ftyp"), struct.pack(">I4s", 1, b"ftyp"),
     *CUT_OFF],
)  # fmt: skip
def test_not_an_mp4_says_so(tmp_path, junk):
    path = tmp_path / "clip.mp4"
    path.write_bytes(junk)
    with pytest.raises(ValueError, match="not an MP4"):
        mp4.info(path)
    with pytest.raises(ValueError, match="not an MP4"):
        mp4.faststart(path)


def test_a_failed_move_leaves_the_file_as_it_was(tmp_path, monkeypatch):
    path = tmp_path / "clip.mp4"
    path.write_bytes(fake_mp4())
    before = path.read_bytes()

    def held(self, target):
        raise PermissionError("in use")

    monkeypatch.setattr(mp4.time, "sleep", lambda s: None)
    monkeypatch.setattr(type(path), "replace", held)
    with pytest.raises(PermissionError):
        mp4.faststart(path)
    assert path.read_bytes() == before and list(tmp_path.iterdir()) == [path]


def test_a_file_held_for_a_moment_is_tried_again(tmp_path, monkeypatch):
    path = tmp_path / "clip.mp4"
    path.write_bytes(fake_mp4())
    real, tries = type(path).replace, []

    def held_once(self, target):
        tries.append(1)
        if len(tries) == 1:
            raise PermissionError("in use")
        return real(self, target)

    monkeypatch.setattr(mp4.time, "sleep", lambda s: None)
    monkeypatch.setattr(type(path), "replace", held_once)
    assert mp4.faststart(path) is True and mp4.info(path).faststart


def test_reads_how_long_the_sound_is(tmp_path):
    path = tmp_path / "clip.mp4"
    path.write_bytes(fake_mp4(frames=60, sound_s=2.0))
    was = mp4.info(path)
    assert was.audio and was.audio_seconds == pytest.approx(2.0, abs=0.03)
    assert (was.frames, was.seconds, was.codec) == (60, 2.0, "avc1"), "the pictures as before"
    path.write_bytes(fake_mp4(frames=60))
    assert mp4.info(path).audio_seconds == 0


def test_the_index_move_keeps_both_tracks(tmp_path):
    path = tmp_path / "clip.mp4"
    path.write_bytes(fake_mp4(frames=60, sound_s=2.0))
    assert mp4.faststart(path)
    was = mp4.info(path)
    assert was.faststart and was.audio and was.audio_seconds == pytest.approx(2.0, abs=0.03)
