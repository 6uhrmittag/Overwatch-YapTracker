"""YAPPED as a video (#791): the button on the share slide, the dialog, the post kit. A
made-up year only."""

import asyncio
import time
from dataclasses import replace

import pytest
from nicegui.testing import User, user_simulation

from tests.test_clip_video import FakeWriter
from yaptracker import clip_kit, paths, tiktok
from yaptracker.clip_video import VideoUnavailable
from yaptracker.ui import yapped_demo, yapped_show, yapped_slides, yapped_video

YEAR = yapped_demo.year()
EXTRAS = yapped_demo.extras()
REAL_EXPORT = clip_kit.export


def said(clip) -> str:
    return " ".join(f"{s.kicker} {s.big} {s.line}" for s in clip.scenes)


def test_the_video_hides_the_crew_until_asked_and_uses_the_kept_encore():
    hidden, named = yapped_video.clip(YEAR, EXTRAS), yapped_video.clip(YEAR, EXTRAS, hide=False)
    assert yapped_demo.CREW not in said(hidden) and "YOUR CREW" in said(hidden).upper()
    assert yapped_demo.CREW in said(named)
    assert EXTRAS.finale.encore.tagline in said(hidden)  # the one on the encore slide: no request
    for clip in (hidden, named):
        assert "PixelPanda" not in said(clip) and "who took my healthpack" not in said(clip)
    alone = yapped_video.clip(replace(YEAR, crew_typed=0), EXTRAS, hide=False)
    assert yapped_demo.CREW not in said(alone)  # no crew this year: no name to show


def test_yapped_has_its_own_caption_and_is_no_mood_to_pick():
    assert tiktok.YAPPED not in tiktok.moods()
    text = tiktok.caption_text(tiktok.YAPPED)
    assert "#yapped" in text and "#overwatch2" in text and len(tiktok.hashtags(tiktok.YAPPED)) <= 5
    assert tiktok.caption(tiktok.YAPPED) != tiktok.caption(tiktok.DEFAULT_MOOD)
    assert "award show" in tiktok.sounds_text(tiktok.YAPPED)


@pytest.fixture
def videos(tmp_path, monkeypatch):
    monkeypatch.setattr(paths, "videos_dir", lambda: tmp_path / "Videos")
    monkeypatch.setattr(clip_kit, "open_tiktok", lambda: None)
    monkeypatch.setattr(clip_kit, "show_file", lambda path: False)
    return tmp_path / "Videos"


def page():
    def build():
        yapped_show.show(yapped_slides.build(YEAR, EXTRAS), yapped_slides.title(YEAR))

    return build


async def wait_for(check, what: str, seconds: float = 60.0) -> None:
    end = time.monotonic() + seconds
    while not check():
        assert time.monotonic() < end, f"waited {seconds} s for {what}"
        await asyncio.sleep(0.05)


async def test_make_a_video_from_the_share_slide(videos, monkeypatch):
    made: list = []

    def export(clip, mood, **more):
        made.append((clip, mood))
        return REAL_EXPORT(clip, mood, opener=FakeWriter, **more)

    monkeypatch.setattr(yapped_video.clip_kit, "export", export)
    async with user_simulation(root=page()) as user:
        user: User
        await user.open("/")
        user.find(marker="yapped-share-video").click()
        await user.should_see("YAPPED 2026, the video")
        (hide,) = user.find(marker="yapped-video-hide").elements
        assert hide.props["aria-checked"] == "true"  # a public place: names start hidden
        (preview,) = user.find(marker="yapped-video-preview").elements
        await wait_for(lambda: preview.source.startswith("data:image/webp;base64,"), "preview")
        await user.should_see("60 seconds.")

        user.find(marker="yapped-video-make").click()
        await user.should_see("Your clip is ready", retries=600)
        clip, mood = made[0]
        assert mood == tiktok.YAPPED and yapped_demo.CREW not in said(clip)
        (folder,) = videos.iterdir()
        assert "yapped" in folder.name
        assert {f.name for f in folder.iterdir()} == {"video.mp4", "cover.jpg", "caption.txt",
                                                      "sounds.txt"}  # fmt: skip
        assert "#yapped" in (folder / "caption.txt").read_text(encoding="utf-8")
        for marker in ("clip-copy", "clip-tiktok", "clip-show"):
            await user.should_see(marker=marker)


async def test_a_failed_video_says_why_and_can_be_tried_again(videos, monkeypatch):
    def export(clip, mood, **more):
        raise VideoUnavailable("Videos are made by Windows' own encoder: this needs Windows.")

    monkeypatch.setattr(yapped_video.clip_kit, "export", export)
    async with user_simulation(root=page()) as user:
        await user.open("/")
        user.find(marker="yapped-share-video").click()
        user.find(marker="yapped-video-make").click()
        await user.should_see("this needs Windows", retries=300)
        await user.should_see("Try again")


def test_an_ai_award_never_gets_into_the_video():
    """Only the encore's one line was checked for names when it was kept."""
    from yaptracker.yapped_ai import Finale

    leaky = replace(yapped_demo._AI, awards=(("Best Duo", "Biscuit carried again."),))
    clip = yapped_video.clip(YEAR, replace(EXTRAS, finale=Finale(leaky)))
    assert "Biscuit" not in said(clip) and leaky.tagline in said(clip)


async def test_a_preview_that_fails_says_so(videos, monkeypatch):
    def broken(*args, **kwargs):
        raise OSError("font file gone")

    monkeypatch.setattr(yapped_video, "clip", broken)
    async with user_simulation(root=page()) as user:
        await user.open("/")
        user.find(marker="yapped-share-video").click()
        await user.should_see("No preview: font file gone", retries=300)
