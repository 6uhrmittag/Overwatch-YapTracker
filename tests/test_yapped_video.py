"""YAPPED as a video (#791): the button on the share slide, the dialog, the post kit. A
made-up year only."""

import asyncio
import time
from dataclasses import replace

import pytest
from nicegui.testing import User, user_simulation
from PIL import Image

from tests.test_clip_video import FakeWriter
from yaptracker import chat_colours, clip_kit, config, hook_lines, line_cover, paths, tiktok
from yaptracker.clip import SAFE
from yaptracker.clip_video import VideoUnavailable
from yaptracker.store.repo import Store
from yaptracker.ui import clip_dialog, yapped_demo, yapped_show, yapped_slides, yapped_video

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
    assert (
        "#gamingrecap" in text
        and "#overwatch2" in text
        and len(tiktok.hashtags(tiktok.YAPPED)) <= 5
    )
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


@pytest.fixture
def laughed_at(tmp_path, monkeypatch):
    """A database with a line of mine from a match with a heart, and no OCR."""
    store = Store.open(tmp_path / "yaptracker.db", tmp_path / "backups")
    now = time.mktime((YEAR.year, 11, 20, 21, 0, 0, 0, 0, -1))
    session = store.start_session(now)
    match = store.start_match(session, now, "heroselect", "push", "esperanca")
    for at, who, text, role in ((1, "Marv", "who gave the tank a keyboard", "me"),
                                (4, "Wobble", "LOL", None)):  # fmt: skip
        store.add_message(ts=now + at, channel="team", text=text, speaker_raw=who,
                          match_id=match, role=role)  # fmt: skip
    store.set_loved(match, now)  # one "lol" alone makes no favourite (#876)
    store.close()
    read: list = []
    monkeypatch.setattr(hook_lines, "database", lambda: tmp_path / "yaptracker.db")
    monkeypatch.setattr(hook_lines.runtime, "pictures", type("Pictures", (), {"path": None})())
    monkeypatch.setattr(line_cover, "reader", lambda name: read.append(name))
    return read


async def test_make_a_video_from_the_share_slide(videos, monkeypatch, laughed_at):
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
        await user.should_see("62 seconds.")  # the best-of and its hook

        user.find(marker="yapped-video-make").click()
        await user.should_see("Your clip is ready", retries=600)
        hooked, mood = made[0]
        assert "Overwatch" in hooked.text  # it starts with the hook (#826)
        # the year's chat lines, counted, and one big bubble: no kept encore here, so my own
        # most loved line, in its channel's colour; read from the database only (#876)
        (line,) = hooked.lines
        assert (line.line.who, line.line.text) == ("Me", "who gave the tank a keyboard")
        assert hooked.number == (2, "chat lines") and hooked._big
        assert hooked.style.team == chat_colours.current()["team"]
        assert len(hooked._units) == 1 and laughed_at == []
        clip = hooked.video
        assert mood == tiktok.YAPPED and yapped_demo.CREW not in said(clip)
        (folder,) = videos.iterdir()
        assert "yapped" in folder.name
        assert {f.name for f in folder.iterdir()} == {"video.mp4", "cover.jpg", "caption.txt",
                                                      "sounds.txt"}  # fmt: skip
        assert "#gamingrecap" in (folder / "caption.txt").read_text(encoding="utf-8")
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

    monkeypatch.setattr(yapped_video.Hooked, "preview", broken)  # what the dialog plays
    async with user_simulation(root=page()) as user:
        await user.open("/")
        user.find(marker="yapped-share-video").click()
        await user.should_see("No preview: font file gone", retries=300)


def test_chapters_keep_every_slide_and_the_same_name_rules():
    best, parts = yapped_video.clips(YEAR, EXTRAS), yapped_video.clips(YEAR, EXTRAS, parts=True)
    assert len(best) == 1 and best[0].part is None
    assert [clip.part for clip in parts] == [(1, 4), (2, 4), (3, 4), (4, 4)]
    everything = " ".join(said(clip) for clip in parts)
    for words in ("Hello!", "reunion", "PART 2", "PART 4", "The finale"):  # none dropped for time
        assert words.upper() in everything.upper(), words
    assert "PART 5" not in everything.upper() and parts[-1].scenes[-1].picture is not None
    for secret in ("PixelPanda", "SaltShaker", yapped_demo.CREW, "who took my healthpack"):
        assert secret not in everything
    left, top, right, bottom = SAFE
    for clip in parts:
        assert clip.seconds <= 60
        for frame in range(0, clip.frames, 3):
            for box in clip.boxes(frame):
                assert left <= box[0] < box[2] <= right and top <= box[1] < box[3] <= bottom


def test_a_thin_year_has_no_chapters_to_choose():
    fresh = replace(YEAR, played_matches=3, my_typed=4)
    (only,) = yapped_video.clips(fresh, EXTRAS, parts=True)
    assert only.part is None and only.scenes[-1].picture is not None


async def test_chapters_make_numbered_files(videos, monkeypatch):
    real = clip_kit.export_parts
    monkeypatch.setattr(yapped_video.clip_kit, "export_parts",
                        lambda clips, *a, **k: real(clips, *a, opener=FakeWriter, **k))  # fmt: skip
    async with user_simulation(root=page()) as user:
        await user.open("/")
        user.find(marker="yapped-share-video").click()
        await user.should_see("Best of, 60 s")
        user.find(marker="yapped-video-parts").click()
        await user.should_see("This is part 1.", retries=300)
        user.find(marker="yapped-video-make").click()
        await user.should_see("Your clip is ready: 4 parts", retries=600)
        (folder,) = videos.iterdir()
        assert sorted(f.name for f in folder.glob("part-*.mp4")) == [
            "part-1.mp4", "part-2.mp4", "part-3.mp4", "part-4.mp4"]  # fmt: skip
        assert "(Part 4/4)" in (folder / "caption.txt").read_text(encoding="utf-8")


def test_pictures_are_let_go_and_a_counting_number_is_never_kept():
    import time

    from yaptracker import yapped_clip

    # A dialog test before this one may still be drawing its preview in a worker thread, into
    # the same caches (seen in CI, #843): wait until that is over, don't count its texts.
    for _ in range(40):
        yapped_clip.forget()
        clip = yapped_clip.YappedClip([yapped_clip.Scene(big="You yapped {n} times.", count=3337)])
        list(clip.runs())
        texts, grounds = yapped_clip._text.cache_info(), yapped_clip._ground.cache_info()
        if texts.currsize <= 2 and grounds.currsize == 1:  # the ground too (#870)
            break
        time.sleep(0.5)
    assert yapped_clip._text.cache_info().currsize <= 2  # the standing text, not its 14 steps
    assert yapped_clip._ground.cache_info().currsize == 1
    yapped_clip.forget()
    for kept in (yapped_clip._text, yapped_clip._ground, yapped_clip.YappedClip._stage):
        assert kept.cache_info().currsize == 0


async def test_nothing_is_drawn_during_a_match(videos, monkeypatch):
    playing = {"on": True}
    monkeypatch.setattr(yapped_video, "in_match", lambda: playing["on"])
    async with user_simulation(root=page()) as user:
        await user.open("/")
        user.find(marker="yapped-share-video").click()
        await user.should_see(yapped_video.IN_MATCH, retries=100)
        (preview,) = user.find(marker="yapped-video-preview").elements
        user.find(marker="yapped-video-make").click()
        await user.should_see(yapped_video.IN_MATCH)
        assert not preview.source and not videos.exists()
        playing["on"] = False  # the match is over: the preview comes by itself
        await wait_for(lambda: str(preview.source).startswith("data:image/webp"), "the preview")


async def test_the_hook_can_be_switched_off(videos, monkeypatch):
    made: list = []

    def export(clip, mood, **more):
        made.append((clip, mood))
        return REAL_EXPORT(clip, mood, opener=FakeWriter, **more)

    monkeypatch.setattr(yapped_video.clip_kit, "export", export)
    async with user_simulation(root=page()) as user:
        await user.open("/")
        user.find(marker="yapped-share-video").click()
        await user.should_see("62 seconds.", retries=300)
        (said,) = user.find(marker="yapped-video-hook-text").elements
        assert "Overwatch" in said.text and "{" not in said.text
        user.find(marker="yapped-video-hook").click()  # off
        await user.should_see("60 seconds.", retries=300)
        await user.should_not_see(marker="yapped-video-hook-another")
        user.find(marker="yapped-video-make").click()
        await user.should_see("Your clip is ready", retries=600)
        assert isinstance(made[0][0], yapped_video.YappedClip)


def put_logo(name: str = "logo.png") -> None:
    folder = paths.data_dir() / "video-art"
    folder.mkdir(parents=True, exist_ok=True)
    Image.new("RGBA", (1200, 623), (255, 0, 255, 255)).save(folder / name)


async def test_the_logo_switch_shows_with_a_file_and_is_remembered(videos, monkeypatch):
    put_logo()
    made: list = []

    def export(clip, mood, **more):
        made.append(clip)
        return REAL_EXPORT(clip, mood, opener=FakeWriter, **more)

    monkeypatch.setattr(yapped_video.clip_kit, "export", export)
    async with user_simulation(root=page()) as user:
        for on in (True, False):
            await user.open("/")
            user.find(marker="yapped-share-video").click()
            (switch,) = user.find(marker="yapped-video-logo").elements
            assert switch.props["aria-checked"] == "true"  # on once a file exists
            if not on:
                user.find(marker="yapped-video-logo").click()
                assert config.clip_choices()["logo"] is False
            user.find(marker="yapped-video-make").click()
            await user.should_see("Your clip is ready", retries=600)
            hooked = made.pop()
            assert (hooked.video.logo is not None) is on and (hooked._logo is not None) is on
        assert clip_dialog._choices()["logo"] is False  # the clip dialog's choice too
        await user.open("/")
        user.find(marker="yapped-share-video").click()
        (switch,) = user.find(marker="yapped-video-logo").elements
        assert switch.props["aria-checked"] == "false"


async def test_a_logo_put_into_the_folder_brings_the_switch(videos):
    async with user_simulation(root=page()) as user:
        await user.open("/")
        user.find(marker="yapped-share-video").click()
        await user.should_see(marker="yapped-video-hook")
        await user.should_not_see(marker="yapped-video-logo")
        put_logo("logo-dark.png")  # the one for light grounds alone is a logo too
        await user.should_see(marker="yapped-video-logo", retries=300)
