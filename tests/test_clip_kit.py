"""The post kit (#792): the folder, its four files, no names in it, the two buttons' actions."""

import time
from types import SimpleNamespace

import pytest
from PIL import Image

from tests.test_clip_video import FakeWriter
from yaptracker import clip_kit, paths, tiktok
from yaptracker.clip import Clip
from yaptracker.clip_video import VideoUnavailable
from yaptracker.snaps import SnapLine, snap_lines

NOW = time.mktime((2026, 12, 21, 18, 30, 5, 0, 0, -1))


def clip():
    chat = [SimpleNamespace(channel="match", speaker_raw="NoodleBonk", text="gg NoodleBonk",
                            role=None)]  # fmt: skip
    return Clip(snap_lines(chat), seconds=2)


def test_writes_four_files_into_a_folder_of_date_and_mood(tmp_path):
    kit = clip_kit.export(clip(), "chaotic", ["Tracer"], root=tmp_path, now=NOW, opener=FakeWriter)
    assert kit.folder == tmp_path / "2026-12-21_chaotic-183005"
    assert sorted(p.name for p in kit.folder.iterdir()) == [
        "caption.txt", "cover.jpg", "sounds.txt", "video.mp4",
    ]  # fmt: skip
    with Image.open(kit.cover) as cover:
        assert (cover.format, cover.size) == ("JPEG", (1080, 1920))
    text = kit.caption_file.read_text(encoding="utf-8")
    assert text == kit.caption == tiktok.caption_text("chaotic", ["Tracer"], 0)
    assert 3 <= text.count("#") <= 5
    assert "https://ads.tiktok.com/business/creativecenter" in kit.sounds_file.read_text("utf-8")


def test_a_second_export_in_the_same_second_gets_a_number(tmp_path):
    a = clip_kit.export(clip(), "sus", root=tmp_path, now=NOW, opener=FakeWriter)
    b = clip_kit.export(clip(), "sus", root=tmp_path, now=NOW, opener=FakeWriter)
    c = clip_kit.export(clip(), "sus", root=tmp_path, now=NOW, opener=FakeWriter)
    assert (b.folder.name, c.folder.name) == (a.folder.name + "-2", a.folder.name + "-3")


def test_a_failing_encoder_leaves_no_folder(tmp_path):
    def opener(*args):
        return FakeWriter(*args, fail_at=2)

    with pytest.raises(VideoUnavailable):
        clip_kit.export(clip(), "chaotic", root=tmp_path, now=NOW, opener=opener)
    assert list(tmp_path.iterdir()) == []


def test_no_name_and_no_chat_text_in_the_folder_or_the_texts(tmp_path):
    kit = clip_kit.export(clip(), "toxic-but-funny", root=tmp_path, now=NOW, opener=FakeWriter)
    seen = [
        kit.folder.name,
        kit.caption_file.read_text("utf-8"),
        kit.sounds_file.read_text("utf-8"),
    ]
    for text in seen:
        assert "NoodleBonk" not in text and "gg" not in text


def test_the_default_root_is_videos(monkeypatch, tmp_path):
    monkeypatch.setattr(paths, "videos_dir", lambda: tmp_path / "YapTracker")
    kit = clip_kit.export(clip(), "chaotic", now=NOW, opener=FakeWriter)
    assert kit.folder.parent == tmp_path / "YapTracker"


def test_open_tiktok_opens_the_upload_page():
    heard = []
    clip_kit.open_tiktok(heard.append)
    assert heard == ["https://www.tiktok.com/tiktokstudio/upload"]


def test_show_file_selects_it_in_explorer_on_windows_only(monkeypatch, tmp_path):
    calls = []
    monkeypatch.setattr(clip_kit.sys, "platform", "win32")
    assert clip_kit.show_file(tmp_path / "video.mp4", calls.append) is True
    assert calls == [f'explorer /select,"{tmp_path / "video.mp4"}"']
    monkeypatch.setattr(clip_kit.sys, "platform", "linux")
    assert clip_kit.show_file(tmp_path / "video.mp4", calls.append) is False
    assert len(calls) == 1


def test_a_cover_that_cant_be_saved_leaves_no_folder(tmp_path, monkeypatch):
    def full(self, *args, **kwargs):
        raise OSError("disk full")

    clip = Clip([SnapLine("match", "NoodleBonk", "gg")])
    monkeypatch.setattr(type(clip.cover()), "save", full)
    with pytest.raises(VideoUnavailable, match="disk full"):
        clip_kit.export(clip, "chaotic", root=tmp_path, now=0.0, opener=FakeWriter)
    assert not list(tmp_path.iterdir())


def test_export_parts_with_one_clip_is_a_plain_export(tmp_path):
    kit = clip_kit.export_parts([clip()], "chaotic", root=tmp_path, now=NOW, opener=FakeWriter)
    assert kit.parts == ()
    assert sorted(p.name for p in kit.folder.iterdir()) == [
        "caption.txt", "cover.jpg", "sounds.txt", "video.mp4",
    ]  # fmt: skip


def test_export_parts_numbers_the_files_and_the_captions(tmp_path):
    clips = [clip(), clip(), clip()]
    heard = []
    kit = clip_kit.export_parts(clips, "chaotic", ["Tracer"], root=tmp_path, now=NOW,
                                opener=FakeWriter, progress=heard.append)  # fmt: skip
    assert sorted(p.name for p in kit.folder.iterdir()) == [
        "caption.txt", "part-1.jpg", "part-1.mp4", "part-2.jpg", "part-2.mp4",
        "part-3.jpg", "part-3.mp4", "sounds.txt",
    ]  # fmt: skip
    text = kit.caption_file.read_text("utf-8")
    for n in (1, 2, 3):
        assert f"--- Part {n}/3 ---" in text and f"(Part {n}/3)" in text
    assert len(kit.parts) == 3 and all(p.video.exists() and p.cover.exists() for p in kit.parts)
    assert (kit.video, kit.cover) == (kit.parts[0].video, kit.parts[0].cover)
    assert kit.caption == kit.parts[0].caption and "(Part 1/3)" in kit.caption
    assert kit.videos == kit.parts
    assert heard[-1] == sum(c.frames for c in clips) and heard == sorted(heard)


def test_a_failing_second_part_leaves_no_folder(tmp_path):
    made = []

    def opener(*args):
        made.append(1)
        return FakeWriter(*args, fail_at=2 if len(made) == 2 else None)

    with pytest.raises(VideoUnavailable):
        clip_kit.export_parts([clip(), clip()], "chaotic", root=tmp_path, now=NOW, opener=opener)
    assert list(tmp_path.iterdir()) == []


def test_export_parts_needs_a_clip(tmp_path):
    with pytest.raises(ValueError):
        clip_kit.export_parts([], "chaotic", root=tmp_path)


def test_open_folder_opens_it_in_explorer_on_windows_only(monkeypatch, tmp_path):
    calls = []
    monkeypatch.setattr(clip_kit.sys, "platform", "win32")
    assert clip_kit.open_folder(tmp_path / "video-art", calls.append) is True
    assert calls == [f'explorer "{tmp_path / "video-art"}"']
    monkeypatch.setattr(clip_kit.sys, "platform", "linux")
    assert clip_kit.open_folder(tmp_path / "video-art", calls.append) is False
    assert len(calls) == 1
