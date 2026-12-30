"""The slug's acts (#1116): which of the user's clips can be used, and their frames read one at
a time. The clips here are coloured boxes made for the test; no real one is in the repo."""

import json

import pytest
from PIL import Image

from yaptracker import video_art
from yaptracker.tiktok_lab import _clips

GROUND, BOX = (36, 26, 58), (169, 196, 127)
MOVES = (0, 0, 0, 200, 400, 600, 300, 0, 0)  # where the box stands: still for 3, and for the last 2


def picture(x: int, tick: int, size=(720, 1280)) -> Image.Image:
    made = Image.new("RGB", size, GROUND)
    made.paste(BOX, (x, 600, x + 100, 700))
    # a small mark that is elsewhere every time: WebP joins frames that are the same
    made.paste((255, 255, 255), (8 * tick, 0, 8 * tick + 4, 4))
    return made


def webp(path, moves=MOVES, size=(720, 1280)):
    first, *rest = [picture(x, n, size) for n, x in enumerate(moves)]
    first.save(path, "WEBP", save_all=True, append_images=rest, duration=42, lossless=False,
               quality=30, method=0)  # fmt: skip
    with Image.open(path) as made:
        assert getattr(made, "n_frames", 1) == len(moves), "the test's own clip lost frames"
    return path


def entry(file="good.webp", **other) -> dict:
    return {"file": file, "mood": "hungry", "words": ["cake"], "at": 1.5, "top": 990,
            "over_paper": False} | other  # fmt: skip


def listed(root, *entries, **other) -> None:
    whole = {"size": [720, 1280], "fps": 24, "clips": list(entries)} | other
    (root / "clips.json").write_text(json.dumps(whole), encoding="utf-8")


@pytest.fixture(scope="module")
def drawn(tmp_path_factory) -> bytes:
    return webp(tmp_path_factory.mktemp("drawn") / "good.webp").read_bytes()


@pytest.fixture
def root(drawn):
    """The user's folder in the test's data folder, with one good clip in it."""
    root = video_art.folder() / "slug"
    root.mkdir(parents=True)
    (root / "good.webp").write_bytes(drawn)
    return root


@pytest.fixture
def clip(root):
    listed(root, entry())
    return _clips.found()[0]


def names() -> list[str]:
    return [clip.path.name for clip in _clips.found()]


def test_no_folder_or_an_empty_one_is_no_clips():
    assert _clips.found() == ()
    _clips.folder().mkdir(parents=True)
    assert _clips.found() == ()


def test_a_clip_is_found_with_everything_the_list_says(root):
    listed(root, entry(words=["Cake", "MÜDE", "weiß"], over_paper=True))
    (clip,) = _clips.found()
    assert clip.path == root / "good.webp" and clip.words == {"cake", "müde", "weiss"}
    assert (clip.mood, clip.at, clip.top, clip.over_paper) == ("hungry", 1.5, 990, True)
    assert (clip.fps, clip.frames, clip.size) == (24, len(MOVES), (720, 1280))


def test_they_come_in_the_order_of_the_list_and_a_new_file_is_seen(root, drawn):
    listed(root, entry("z.webp"), entry(), entry("a.webp"))
    assert names() == ["good.webp"]
    for name in ("a.webp", "z.webp"):
        (root / name).write_bytes(drawn)
    assert names() == ["z.webp", "good.webp", "a.webp"]


@pytest.mark.parametrize("text", [
    "not json", "", "[]", "3", "null", "{}", "[" * 100_000,
    '{"size": [720, 1280], "fps": 24, "clips": {"file": "good.webp"}}',
])  # fmt: skip
def test_a_broken_list_is_no_clips(root, text):
    (root / "clips.json").write_text(text, encoding="utf-8")
    assert _clips.found() == ()


@pytest.mark.parametrize("wrong", [
    {"size": [1080, 1920]}, {"size": None}, {"fps": 0}, {"fps": 61}, {"fps": "24"},
    {"fps": True}, {"fps": float("nan")}, {"fps": 10**400},
])  # fmt: skip
def test_a_list_for_another_stage_or_speed_is_no_clips(root, wrong):
    listed(root, entry(), **wrong)
    assert _clips.found() == ()


def test_a_list_that_is_not_utf8_is_no_clips(root):
    (root / "clips.json").write_bytes(b"\xff\xfe\xff")
    assert _clips.found() == ()


@pytest.mark.parametrize("wrong", [
    {"file": "../good.webp"}, {"file": "..\\good.webp"}, {"file": "sub/good.webp"},
    {"file": "C:good.webp"}, {"file": "good.png"}, {"file": "missing.webp"}, {"file": None},
    {"file": "nul\0.webp"}, {"mood": 3}, {"words": "cake"}, {"words": ["cake", 3]},
    {"at": -1}, {"at": "1"}, {"at": True}, {"at": float("inf")}, {"at": 10**400},
    {"top": -1}, {"top": 1921},
    {"top": 9.5}, {"top": True}, {"over_paper": 0}, {"over_paper": None},
])  # fmt: skip
def test_a_wrong_entry_is_left_out_and_the_good_one_stays(root, drawn, wrong):
    for path in (root.parent / "good.webp", root / "sub" / "good.webp", root / "good.png"):
        path.parent.mkdir(exist_ok=True)
        path.write_bytes(drawn)
    listed(root, entry(**wrong), entry())
    assert names() == ["good.webp"]


def test_an_entry_that_is_no_entry_or_misses_a_field_is_left_out(root):
    short = entry()
    del short["at"]
    listed(root, "good.webp", None, short, entry())
    assert names() == ["good.webp"]


def test_a_file_that_is_no_clip_is_left_out(root, monkeypatch):
    (root / "noise.webp").write_bytes(b"\x07noise" * 400)
    (root / "empty.webp").write_bytes(b"")
    (root / "folder.webp").mkdir()
    picture(0, 0).save(root / "photo.webp", "WEBP")
    picture(0, 0).save(root / "gif.webp", "GIF", save_all=True, append_images=[picture(300, 1)])
    webp(root / "small.webp", (0, 40), size=(360, 640))
    files = ("noise", "empty", "folder", "photo", "gif", "small", "good")
    listed(root, *(entry(f"{name}.webp") for name in files))
    assert names() == ["good.webp"]
    monkeypatch.setattr(_clips, "MOST_FRAMES", len(MOVES) - 1)
    assert names() == [], "too long to be one of hers"


def test_frames_are_the_same_in_any_order_and_only_one_is_kept(clip):
    fresh = []
    for index in range(clip.frames):
        with Image.open(clip.path) as image:
            image.seek(index)
            fresh.append(image.convert("RGB").tobytes())
    assert len(set(fresh)) == clip.frames
    with _clips.Reader(clip) as reader:
        for index in (*range(clip.frames), 2, 2, 7, 0, 5, 4):
            frame = reader.frame(index)
            assert (frame.mode, frame.size) == ("RGB", (720, 1280))
            assert frame.tobytes() == fresh[index], index
            assert reader.frame(index) is frame, "the same index again costs nothing"
            assert reader._kept == (index, frame)
        assert reader.frame(-3).tobytes() == fresh[0]
        assert reader.frame(999).tobytes() == fresh[-1]
        held = [value for value in vars(reader).values() if isinstance(value, list | dict)]
        assert held == [], "never the whole clip"
    assert reader._kept is None


def test_how_long_she_stands_still(clip, root):
    assert _clips.still(clip) == (3, 2)
    webp(root / "good.webp", (50,) * 6)
    assert _clips.still(_clips.found()[0]) == (0, 0), "nothing moves at all"


def test_a_clip_cut_off_or_damaged_is_no_clip_and_no_error(clip, drawn):
    clip.path.write_bytes(drawn[: len(drawn) // 2])
    assert _clips.still(clip) is None
    clip.path.unlink()
    assert _clips.still(clip) is None


def test_a_frame_damaged_inside_a_whole_file_is_noticed(clip, drawn):
    start = drawn.rindex(b"VP8 ") + 18  # in the last frame, behind its header: the file opens
    clip.path.write_bytes(drawn[:start] + b"\xff" * 20 + drawn[start + 20 :])
    assert names() == ["good.webp"], "only the header is read here"
    assert _clips.still(clip) is None
    with _clips.Reader(clip) as reader:
        assert reader.frame(0).size == (720, 1280)
        with pytest.raises(OSError):
            reader.frame(clip.frames - 1)
        assert reader.frame(0).size == (720, 1280)
