"""The yap clip dialog (#789): preview, three choices, the rest under More, then the done screen."""

import time

import pytest
from nicegui.testing import User, user_simulation

from tests.test_clip_video import FakeWriter
from yaptracker import clip_kit, config, hook_lines, line_cover, paths, runtime
from yaptracker.clip_video import VideoUnavailable
from yaptracker.store.repo import Store
from yaptracker.ui import clip_dialog, shell


@pytest.fixture
async def user():
    async with user_simulation(root=shell.root) as user:
        yield user


@pytest.fixture
def store(tmp_path, monkeypatch):
    config.save_setup_state("done")
    store = Store.open(tmp_path / "yaptracker.db", tmp_path / "backups")
    monkeypatch.setattr(runtime, "store", store)
    monkeypatch.setattr(paths, "videos_dir", lambda: tmp_path / "Videos")
    monkeypatch.setattr(clip_kit, "open_tiktok", lambda: None)
    monkeypatch.setattr(clip_kit, "show_file", lambda path: False)
    yield store
    store.close()


REAL_EXPORT = clip_kit.export


def fake_export(made: list):
    def export(clip, mood, heroes=(), pick=0, **kwargs):
        made.append((clip, mood, list(heroes), pick))
        return REAL_EXPORT(clip, mood, heroes, pick, opener=FakeWriter, **kwargs)

    return export


async def open_match(user, store, loved=False):
    now = time.time()
    session = store.start_session(now - 600)
    match = store.start_match(session, now - 600, "heroselect", "push", "esperanca")
    ids = [
        store.add_message(
            ts=now - 500 + i, channel="match", text=text, speaker_raw=who, match_id=match
        )  # fmt: skip
        for i, (who, text) in enumerate([("NoodleBonk", "gg ez"), ("gremlin.exe", "lol what")])
    ]
    if loved:
        store.set_loved(match, now)
    await user.open("/")
    user.find(marker="nav-sessions").click()
    user.find(marker="day").click()
    user.find(marker=f"match-{match}").click()
    return ids


async def open_clip(user, store, monkeypatch, made):
    monkeypatch.setattr(clip_dialog.clip_kit, "export", fake_export(made))
    ids = await open_match(user, store)
    user.find(marker="snap-start").click()
    for line in ids:
        user.find(marker=f"line-{line}").click()
    user.find(marker="snap-make").click()
    await user.should_see(marker="snap-video")
    user.find(marker="snap-video").click()
    await user.should_see(marker="clip-preview")


def preview_source(user) -> str:
    (preview,) = user.find(marker="clip-preview").elements
    return preview.source


async def wait_for(check, what: str, seconds: float = 20.0) -> None:
    import asyncio

    end = time.monotonic() + seconds
    while not check():
        assert time.monotonic() < end, f"waited {seconds} s for {what}"
        await asyncio.sleep(0.05)


async def test_video_from_a_snap_plays_at_once_with_names_hidden(user: User, store, monkeypatch):
    made: list = []
    read: list = []  # the hook's lines are drawn text: no OCR engine is loaded for them (#844)
    monkeypatch.setattr(runtime, "pictures", type("Pictures", (), {"path": None})())
    monkeypatch.setattr(line_cover, "reader", lambda name: read.append(name))
    await open_clip(user, store, monkeypatch, made)
    await user.should_see("Your yap clip")
    await wait_for(lambda: preview_source(user).startswith("data:image/webp;base64,"), "preview")
    for marker in ("clip-lengths", "clip-moods", "clip-hide"):  # the three choices in view
        await user.should_see(marker=marker)
    (more,) = user.find(marker="clip-more-box").elements
    assert "yt-hidden" in more.classes  # the rest waits under More
    (hide,) = user.find(marker="clip-hide").elements
    assert hide.props["aria-checked"] == "true"  # public place: names start hidden
    await user.should_see("Caption: ")

    user.find(marker="clip-make").click()
    await user.should_see("Your clip is ready", retries=300)
    hooked, mood, _, _ = made[0]
    assert "Overwatch" in hooked.text  # it starts with the hook (#826)
    clip = hooked.video
    assert [line.who for line in clip.lines] == ["Player 1", "Player 2"]
    # the hook: the clip's first lines as bubbles, named and looking as in the clip
    assert [line.line for line in hooked.lines] == clip.lines
    assert len(hooked._units) == 2 and hooked.style == clip.style
    assert read == []
    assert mood == "chaotic"
    (folder,) = (paths.videos_dir()).iterdir()
    assert {f.name for f in folder.iterdir()} == {"video.mp4", "cover.jpg", "caption.txt",
                                                  "sounds.txt"}  # fmt: skip
    for marker in ("clip-copy", "clip-tiktok", "clip-show"):
        await user.should_see(marker=marker)
    await user.should_not_see(marker="clip-make")


async def test_choices_are_remembered_but_hide_names_is_not(user: User, store, monkeypatch):
    made: list = []
    await open_clip(user, store, monkeypatch, made)
    user.find(marker="clip-length-15").click()
    user.find(marker="clip-more").click()
    user.find(marker="clip-beat-140").click()
    user.find(marker="clip-look-pastel").click()
    user.find(marker="clip-wordmark").click()  # off
    user.find(marker="clip-hide").click()  # names shown, this once
    user.find(marker="clip-mood-sus").click()
    assert config.clip_choices() == {"seconds": 15, "bpm": 140, "preset": "pastel",
                                     "wordmark": False, "hook": True, "logo": True,
                                     "receipt": False, "voice": False}  # fmt: skip
    user.find(marker="clip-make").click()
    await user.should_see("Your clip is ready", retries=300)
    hooked, mood, _, _ = made[0]
    clip = hooked.video
    assert hooked.frames == clip.frames + 75
    assert (clip.frames, mood, clip.style.wordmark) == (15 * 30, "sus", False)
    assert [line.who for line in clip.lines] == ["NoodleBonk", "gremlin.exe"]
    assert [line.line.who for line in hooked.lines] == ["NoodleBonk", "gremlin.exe"]  # as shown
    assert hooked.style == clip.style  # the pastel look, on the clip's own ground
    assert hooked._ground.tobytes() == clip._ground.tobytes()
    assert clip_dialog._choices()["seconds"] == 15
    assert "hide" not in config.clip_choices()


def test_odd_saved_choices_fall_back(tmp_path):
    config.save_clip_choices({"seconds": 99, "bpm": "fast", "preset": "neon", "wordmark": "no"})
    assert clip_dialog._choices() == {"seconds": None, "bpm": 120, "preset": None,
                                      "wordmark": True, "hook": True, "logo": True,
                                      "receipt": False, "voice": False}  # fmt: skip


async def test_a_failed_video_says_why_and_can_be_tried_again(user: User, store, monkeypatch):
    def broken(*args, **kwargs):
        raise VideoUnavailable("Windows couldn't start its video encoder: nope.")

    await open_clip(user, store, monkeypatch, [])
    monkeypatch.setattr(clip_dialog.clip_kit, "export", broken)
    user.find(marker="clip-make").click()
    await user.should_see("Windows couldn't start its video encoder: nope.", retries=300)
    await user.should_see("Try again")


async def test_make_a_video_shows_on_a_loved_match_only(user: User, store, monkeypatch):
    monkeypatch.setattr(clip_dialog.clip_kit, "export", fake_export([]))
    ids = await open_match(user, store, loved=True)
    (start,) = user.find(marker="video-start").elements
    assert "yt-hidden" not in start.classes
    user.find(marker="video-start").click()
    await user.should_see("Click the lines you want in the video.")
    user.find(marker=f"line-{ids[0]}").click()
    await user.should_see("Make the video")
    user.find(marker="snap-make").click()
    await user.should_see("Your yap clip")  # straight to the clip, no snap in between
    user.find("Close").click()
    user.find(marker="heart").click()  # not loved any more
    assert "yt-hidden" in start.classes


async def test_an_unexpected_error_doesnt_leave_the_dialog_stuck(user: User, store, monkeypatch):
    def broken(*args, **kwargs):
        raise KeyError("surprise")

    await open_clip(user, store, monkeypatch, [])
    monkeypatch.setattr(clip_dialog.clip_kit, "export", broken)
    user.find(marker="clip-make").click()
    await user.should_see("That didn't work", retries=300)
    await user.should_see("Try again")


async def test_choices_clicked_while_the_video_is_made_dont_count(user: User, store, monkeypatch):
    import threading

    go, made = threading.Event(), []

    def slow(clip, mood, heroes=(), pick=0, **kwargs):
        made.append(clip)
        go.wait(20)
        raise VideoUnavailable("nope.")

    await open_clip(user, store, monkeypatch, [])
    monkeypatch.setattr(clip_dialog.clip_kit, "export", slow)
    user.find(marker="clip-hide").click()  # names shown
    user.find(marker="clip-make").click()
    await wait_for(lambda: made, "the export to start")
    user.find(marker="clip-hide").click()  # too late: this video is already being made
    user.find(marker="clip-length-30").click()
    (hide,) = user.find(marker="clip-hide").elements
    assert hide.props["aria-checked"] == "false"  # the switch shows what is true
    go.set()
    await user.should_see("nope.", retries=300)
    assert config.clip_choices().get("seconds") is None
    go.set()
    user.find(marker="clip-make").click()  # Try again: still with names shown, as the switch says
    await wait_for(lambda: len(made) == 2, "the second try")
    assert [line.who for line in made[1].video.lines] == ["NoodleBonk", "gremlin.exe"]
    await user.should_see("nope.", retries=300)  # and a late preview doesn't wipe the reason


async def test_a_whole_match_becomes_parts(user: User, store, monkeypatch):
    """All lines of a loved match: more than one video holds, so parts with numbered files."""
    now = time.time()
    session = store.start_session(now - 3000)
    match = store.start_match(session, now - 3000, "heroselect", "push", "esperanca")
    ids = [
        store.add_message(ts=now - 2900 + i * 20, channel="match", text=f"yap number {i}",
                          speaker_raw="NoodleBonk" if i % 2 else "gremlin.exe", match_id=match)
        for i in range(45)
    ]  # fmt: skip
    store.set_loved(match, now)
    config.save_clip_choices({"receipt": True})
    asked = fake_receipts(monkeypatch, paths.data_dir())
    real = clip_kit.export_parts
    exported: list = []

    def export_parts(clips, *args, **kwargs):
        exported.extend(clips)
        return real(clips, *args, opener=FakeWriter, **kwargs)

    monkeypatch.setattr(clip_dialog.clip_kit, "export_parts", export_parts)
    await user.open("/")
    user.find(marker="nav-sessions").click()
    user.find(marker="day").click()
    user.find(marker=f"match-{match}").click()
    user.find(marker="video-start").click()
    await user.should_see("0 of 80 picked")
    await user.should_see("Over 20 lines become parts.")
    user.find(marker="snap-all").click()
    await user.should_see(f"{len(ids)} of 80 picked")
    user.find(marker="snap-make").click()
    await user.should_see("Your yap clip")
    await user.should_see("This is part 1.", retries=300)
    asked["match"] = True  # a match starts: the video still has what the preview had
    user.find(marker="clip-make").click()
    await user.should_see("Your clip is ready: ", retries=600)
    (folder,) = paths.videos_dir().iterdir()
    videos = sorted(f.name for f in folder.glob("part-*.mp4"))
    assert len(videos) >= 3 and videos[0] == "part-1.mp4"
    # each part's receipt is its own last line, numbered as in the bubbles, read once
    covered = asked["covered"]
    assert len(covered) == len(videos) and covered[-1] == ("yap number 44", "Player 1")
    proofs = [getattr(part, "video", part).receipt for part in exported]  # part 1 has the hook
    assert len(proofs) == len(videos)
    assert all(a is b for a, b in zip(proofs, asked["pictures"], strict=True))
    assert all(label == f"Player {1 + int(text.split()[-1]) % 2}" for text, label in covered)
    said = (folder / "caption.txt").read_text(encoding="utf-8")
    assert f"(Part 1/{len(videos)})" in said and f"(Part {len(videos)}/{len(videos)})" in said
    await user.should_see(marker="clip-part-1")


async def test_all_lines_is_only_offered_for_a_video(user: User, store, monkeypatch):
    await open_match(user, store, loved=True)
    user.find(marker="snap-start").click()
    (everything,) = user.find(marker="snap-all").elements
    assert "yt-hidden" in everything.classes
    await user.should_see("0 of 20 picked")


def test_sixty_seconds_is_no_choice_any_more():
    """It cut parts exactly as 30 s does (#820): a saved one falls back to Auto."""
    config.save_clip_choices({"seconds": 60})
    assert clip_dialog._choices()["seconds"] is None and 60 not in clip_dialog._LENGTHS


async def test_the_hook_has_another_text_and_an_off_switch(user: User, store, monkeypatch):
    made: list = []
    await open_clip(user, store, monkeypatch, made)
    user.find(marker="clip-more").click()
    (said,) = user.find(marker="clip-hook-text").elements
    first = said.text
    assert first.startswith("Hook: ") and "Overwatch" in first
    user.find(marker="clip-hook-another").click()
    (said,) = user.find(marker="clip-hook-text").elements
    assert said.text != first and "Overwatch" in said.text
    await user.should_see("8 seconds.", retries=300)  # 5.5 s of clip and its hook

    user.find(marker="clip-hook").click()  # off
    await user.should_not_see(marker="clip-hook-another")
    await user.should_see("6 seconds.", retries=300)
    assert config.clip_choices()["hook"] is False
    user.find(marker="clip-make").click()
    await user.should_see("Your clip is ready", retries=300)
    clip, _, _, _ = made[0]
    assert isinstance(clip, clip_dialog.Clip)  # the video as it was before hooks
    assert clip_dialog._choices()["hook"] is False  # remembered


async def test_the_art_folder_button_opens_the_folder_and_there_is_no_logo_switch_without_a_file(
    user: User, store, monkeypatch
):
    opened: list = []
    monkeypatch.setattr(clip_dialog.clip_kit, "open_folder", lambda path: opened.append(path))
    await open_clip(user, store, monkeypatch, [])
    user.find(marker="clip-more").click()
    await user.should_see("Put your own logo.png and hero pictures here.")
    await user.should_see("logo-dark.png is used on light backgrounds.")
    await user.should_not_see(marker="clip-logo")
    user.find(marker="clip-art-folder").click()
    assert opened == [paths.data_dir() / "video-art"]
    assert (paths.data_dir() / "video-art" / "heroes").is_dir()


async def test_the_logo_switch_shows_with_a_file_and_is_remembered(user: User, store, monkeypatch):
    from PIL import Image

    (paths.data_dir() / "video-art").mkdir(parents=True)
    Image.new("RGBA", (300, 80), (255, 0, 255, 255)).save(paths.data_dir() / "video-art/logo.png")
    made: list = []
    await open_clip(user, store, monkeypatch, made)
    user.find(marker="clip-more").click()
    (switch,) = user.find(marker="clip-logo").elements
    assert switch.props["aria-checked"] == "true"  # on once a file exists
    user.find(marker="clip-make").click()
    await user.should_see("Your clip is ready", retries=300)
    hooked, _, _, _ = made[0]
    assert hooked.video._logo is not None and hooked._logo is not None
    assert clip_dialog._choices()["logo"] is True

    made.clear()
    await open_clip(user, store, monkeypatch, made)
    user.find(marker="clip-more").click()
    user.find(marker="clip-logo").click()  # off
    assert config.clip_choices()["logo"] is False
    user.find(marker="clip-make").click()
    await user.should_see("Your clip is ready", retries=300)
    hooked, _, _, _ = made[0]
    assert hooked.video._logo is None and hooked._logo is None
    assert clip_dialog._choices()["logo"] is False


async def test_a_logo_put_into_the_folder_while_the_dialog_is_open_shows_up(
    user: User, store, monkeypatch
):
    from PIL import Image

    made: list = []
    await open_clip(user, store, monkeypatch, made)
    user.find(marker="clip-more").click()
    await user.should_not_see(marker="clip-logo")
    folder = paths.data_dir() / "video-art"
    folder.mkdir(parents=True, exist_ok=True)
    Image.new("RGBA", (300, 80), (255, 0, 255, 255)).save(folder / "logo.png")
    await user.should_see(marker="clip-logo", retries=300)  # the switch, without reopening
    user.find(marker="clip-make").click()
    await user.should_see("Your clip is ready", retries=300)
    assert made[0][0].video._logo is not None


async def test_a_dark_logo_alone_brings_the_switch_and_is_drawn(user: User, store, monkeypatch):
    from PIL import Image

    made: list = []
    await open_clip(user, store, monkeypatch, made)
    user.find(marker="clip-more").click()
    await user.should_not_see(marker="clip-logo")
    folder = paths.data_dir() / "video-art"
    folder.mkdir(parents=True, exist_ok=True)
    Image.new("RGBA", (1200, 623), (255, 0, 255, 255)).save(folder / "logo-dark.png")
    await user.should_see(marker="clip-logo", retries=300)
    user.find(marker="clip-make").click()
    await user.should_see("Your clip is ready", retries=300)
    hooked, _, _, _ = made[0]
    for video in (hooked, hooked.video):  # the one file there, on the night ground too
        small, box = video._logo
        assert small.size == (440, 228) and small.getpixel((220, 114)) == (255, 0, 255, 255)


def fake_receipts(monkeypatch, tmp_path, sure=True) -> dict:
    """Line pictures without an OCR engine: `receipt()` runs, the cover is made up."""
    from PIL import Image

    asked: dict = {"sources": 0, "covered": [], "pictures": [], "match": False}

    def sources():
        asked["sources"] += 1
        if asked["match"]:  # none while a match runs
            return None
        names = frozenset({"noodlebonk", "gremlin.exe"})
        return hook_lines.Sources(
            tmp_path, lambda picture: [], lambda i, ts: tmp_path, names, frozenset()
        )

    def cover(picture, speaker, text, names, label, read, badge=None):
        asked["covered"].append((text, label))
        asked["names"] = set(names)
        asked["pictures"].append(Image.new("RGB", (400, 40), (0, 255, 0)) if sure else None)
        return asked["pictures"][-1]

    monkeypatch.setattr(hook_lines, "sources", sources)
    monkeypatch.setattr(hook_lines.images, "read", lambda path: object())
    monkeypatch.setattr(line_cover, "cover", cover)
    return asked


async def made_clip(user, made):
    made.clear()
    user.find(marker="clip-make").click()
    await user.should_see("Your clip is ready", retries=300)
    return made[0][0].video  # behind the hook


async def redrawn(user, marker: str) -> None:
    """Click, and wait until the preview that follows is on screen."""
    await wait_for(lambda: preview_source(user).startswith("data:"), "a preview")
    before = preview_source(user)
    user.find(marker=marker).click()
    await wait_for(lambda: preview_source(user) != before, "the next preview")


async def test_without_the_receipt_switch_no_line_picture_is_touched(
    user: User, store, monkeypatch, tmp_path
):
    asked = fake_receipts(monkeypatch, tmp_path)
    made: list = []
    await open_clip(user, store, monkeypatch, made)
    user.find(marker="clip-more").click()
    (switch,) = user.find(marker="clip-receipt").elements
    assert switch.props["aria-checked"] == "false"  # off by default
    assert (await made_clip(user, made)).receipt is None
    assert asked["sources"] == 0 and asked["covered"] == []


async def test_the_receipt_switch_puts_the_picture_into_the_clip(
    user: User, store, monkeypatch, tmp_path
):
    asked = fake_receipts(monkeypatch, tmp_path)
    made: list = []
    await open_clip(user, store, monkeypatch, made)
    user.find(marker="clip-more").click()
    await user.should_see("Flash the real chat line before the last bubble. Names stay covered.")
    await redrawn(user, "clip-receipt")
    assert config.clip_choices()["receipt"] is True  # remembered
    assert clip_dialog._choices()["receipt"] is True
    clip = await made_clip(user, made)
    assert clip.receipt is not None and clip.receipt.size == (400, 40)
    assert asked["covered"] == [("lol what", "Player 2")]  # read once, preview and video
    await user.should_not_see(marker="clip-receipt-none")


async def test_a_line_that_cant_be_covered_says_so_and_the_clip_is_as_ever(
    user: User, store, monkeypatch, tmp_path
):
    fake_receipts(monkeypatch, tmp_path, sure=False)
    made: list = []
    await open_clip(user, store, monkeypatch, made)
    user.find(marker="clip-more").click()
    await user.should_not_see(marker="clip-receipt-none")
    user.find(marker="clip-receipt").click()
    await user.should_see(marker="clip-receipt-none", retries=300)
    clip = await made_clip(user, made)
    assert clip.receipt is None
    plain = clip_dialog.Clip(clip.lines, clip.style)
    assert [clip._state(f) for f in range(clip.frames)] == [
        plain._state(f) for f in range(plain.frames)
    ]


async def test_a_receipt_the_preview_never_showed_isnt_in_the_video(
    user: User, store, monkeypatch, tmp_path
):
    asked = fake_receipts(monkeypatch, tmp_path)
    asked["match"] = True  # no line pictures while it runs
    made: list = []
    await open_clip(user, store, monkeypatch, made)
    user.find(marker="clip-more").click()
    user.find(marker="clip-receipt").click()
    await user.should_see(marker="clip-receipt-none", retries=300)
    asked["match"] = False  # it ends, and nothing draws the preview again
    assert (await made_clip(user, made)).receipt is None
    assert asked["covered"] == []


async def test_the_receipt_the_preview_showed_is_in_the_video(
    user: User, store, monkeypatch, tmp_path
):
    asked = fake_receipts(monkeypatch, tmp_path)
    made: list = []
    await open_clip(user, store, monkeypatch, made)
    user.find(marker="clip-more").click()
    await redrawn(user, "clip-receipt")
    asked["match"] = True
    assert (await made_clip(user, made)).receipt is asked["pictures"][0]
    assert asked["sources"] == 1  # the video didn't ask again


# A whole day's loved matches (#817).


def add_hidden_rows(store, match, hour=0):
    """Rows the transcript hides or a video leaves out (#857): a row of the game's and a
    callout, plus a typed line that mentions the name only the game's row has."""
    start = time.mktime((2026, 10, 1, 12 + hour, 0, 0, 0, 0, -1))
    for at, channel, who, text, hero in (
        (10, "system", "PixelPanda", "[PixelPanda] started playing Overwatch.", None),
        (20, "team", "lateLlama", "Hello!", "Ana"),
        (30, "match", "NoodleBonk", "gg PixelPanda", None),
    ):
        store.add_message(ts=start + at, channel=channel, text=text, speaker_raw=who,
                          match_id=match, hero=hero)  # fmt: skip


def add_day(store, *matches):
    """One day's matches: (map, outcome, loved, lines), an hour after each other."""
    start = time.mktime((2026, 10, 1, 12, 0, 0, 0, 0, -1))
    session = store.start_session(start)
    made = []
    for n, (place, outcome, loved, count) in enumerate(matches):
        at = start + n * 3600
        match = store.start_match(session, at, "heroselect", "push", place)
        for i in range(count):
            store.add_message(ts=at + 60 + i * 5, channel="match", text=f"m{n + 1} yap {i}",
                              speaker_raw=("NoodleBonk", "gremlin.exe", "zappy")[(n + i) % 3],
                              match_id=match)  # fmt: skip
        store.end_match(match, at + 1800, outcome)
        if loved:
            store.set_loved(match, at + 1800)
        made.append(match)
    return made


async def open_day(user):
    await user.open("/")
    user.find(marker="nav-sessions").click()
    user.find(marker="day").click()
    await user.should_see(marker="matches-hint")


async def exported(user, monkeypatch) -> list:
    """The videos the open dialog would write, part 1 with its hook."""
    videos: list = []

    def keep(clips, *args, **kwargs):
        videos.extend(clips if isinstance(clips, list) else [clips])
        raise VideoUnavailable("kept.")

    monkeypatch.setattr(clip_dialog.clip_kit, "export_parts", keep)
    monkeypatch.setattr(clip_dialog.clip_kit, "export", keep)
    user.find(marker="clip-make").click()
    await wait_for(lambda: videos, "the export")
    await user.should_see("kept.", retries=300)
    return videos


async def test_a_day_without_a_loved_match_offers_no_video(user: User, store):
    add_day(store, ("esperanca", "victory", False, 3), ("hanaoka", None, True, 0))
    await open_day(user)
    await user.should_not_see(marker="day-video")


async def test_a_days_loved_matches_become_parts_with_match_cards(
    user: User, store, monkeypatch, tmp_path
):
    matches = add_day(store, ("KING'S ROW", "victory", True, 1), ("hanaoka", "defeat", False, 4),
                      ("esperanca", None, True, 24), (None, "draw", True, 9))  # fmt: skip
    store.add_message(ts=time.mktime((2026, 10, 1, 12, 2, 0, 0, 0, -1)), channel="system",
                      text="[zappy] left the game.", match_id=matches[0])  # fmt: skip
    config.save_clip_choices({"receipt": True})
    asked = fake_receipts(monkeypatch, tmp_path)
    await open_day(user)
    (day_button,) = user.find(marker="day-video").elements
    assert "in parts" in day_button.props["title"]
    user.find(marker="day-video").click()
    await user.should_see("This is part 1.", retries=300)
    await user.should_not_see(marker="clip-note")
    hooked, *rest = await exported(user, monkeypatch)
    clips = [hooked.video, *rest]
    said = [line.text for clip in clips for line in clip.lines]
    assert said == [f"m{m} yap {i}" for m, n in ((1, 1), (3, 24), (4, 9)) for i in range(n)]
    names = {"m1": "Match 1 \u00b7 King's Row \u00b7 Victory", "m3": "Match 3 \u00b7 Esperanca",
             "m4": "Match 4 \u00b7 Draw"}  # fmt: skip
    for clip in clips:  # a card first, and wherever the match changes; nowhere else
        texts = [line.text[:2] for line in clip.lines]
        starts = [i for i, m in enumerate(texts) if i == 0 or m != texts[i - 1]]
        assert clip._cards == {i: names[texts[i]] for i in starts}
    assert sum(len(clip._cards) > 1 for clip in clips) >= 1 and len(clips) >= 2
    assert [line.line.text for line in hooked.lines] == ["m1 yap 0"]  # no second match in it
    who = {"NoodleBonk": "Player 1", "zappy": "Player 2", "gremlin.exe": "Player 3"}
    speakers = [who[("NoodleBonk", "gremlin.exe", "zappy")[(m + i) % 3]]
                for m, n in ((0, 1), (2, 24), (3, 9)) for i in range(n)]  # fmt: skip
    assert [line.who for clip in clips for line in clip.lines] == speakers  # one numbering
    assert [text for text, _ in asked["covered"]] == [clip.lines[-1].text for clip in clips]
    assert all(clip.receipt is not None for clip in clips)


async def test_two_short_matches_are_one_video_with_both_cards(user: User, store, monkeypatch):
    add_day(store, ("hanaoka", None, True, 2), ("esperanca", None, True, 2))
    await open_day(user)
    user.find(marker="day-video").click()
    (hooked,) = await exported(user, monkeypatch)
    assert hooked.video.part is None and list(hooked.video._cards) == [0, 2]


@pytest.mark.parametrize("callouts", [False, True])
@pytest.mark.parametrize("count", [5, 90])
async def test_one_loved_match_in_a_day_is_all_its_lines(
    user: User, store, monkeypatch, count, callouts
):
    config.save_show_callouts(callouts)
    _, match = add_day(store, ("hanaoka", None, False, 3), ("esperanca", None, True, count))
    add_hidden_rows(store, match, hour=1)
    await open_day(user)
    user.find(marker="day-video").click()
    if count > 80:
        taken = count + 1 + callouts  # with the typed line, and the callout when shown
        await user.should_see(f"{taken} lines on this day. The first 80 are in.")
    day = await exported(user, monkeypatch)
    assert any("gg Player" in line.text for line in day[0].video.lines)  # the hidden name
    await open_day(user)
    user.find(marker=f"match-{match}").click()
    user.find(marker="video-start").click()
    user.find(marker="snap-all").click()
    user.find(marker="snap-make").click()
    alone = await exported(user, monkeypatch)
    assert len(day) == len(alone)
    assert [v.text for v in (day[0], alone[0])] == [day[0].text] * 2
    for one, other in zip([day[0].video, *day[1:]], [alone[0].video, *alone[1:]], strict=True):
        assert (one.lines, one.part, one.pops, one.frames) == (
            other.lines, other.part, other.pops, other.frames)  # fmt: skip
        assert one._cards == other._cards == {}
        assert one.cover().tobytes() == other.cover().tobytes()


async def test_a_very_long_day_says_what_is_in(user: User, store, monkeypatch):
    add_day(store, *[("hanaoka", None, True, 75)] * 3)
    await open_day(user)
    user.find(marker="day-video").click()
    await user.should_see("225 lines on this day. The first 200 are in.")
    hooked, *rest = await exported(user, monkeypatch)
    assert sum(len(clip.lines) for clip in (hooked.video, *rest)) == 200


async def test_hide_names_knows_who_isnt_in_a_days_video(user: User, store, monkeypatch, tmp_path):
    """A name only a left-out row or a line past the cap has isn't readable in a text."""
    match, *_ = add_day(store, *[("hanaoka", None, True, 75)] * 3)
    start = time.mktime((2026, 10, 1, 12, 0, 0, 0, 0, -1))

    def add(at, channel, who, text, **more):
        store.add_message(ts=start + at, channel=channel, text=text, speaker_raw=who,
                          match_id=match, **more)  # fmt: skip

    add(30, "system", "PixelPanda", "[PixelPanda] started playing Overwatch.")
    add(31, "system", None, "You endorsed MoonPebble!")
    add(33, "system", None, "LeaderGuy's group wants to stay as a team")
    add(32, "system", "tortillaTank", "[tortillaTank] started playing Overwatch.")
    add(40, "match", "NoodleBonk", "gg PixelPanda and lateLlama, hi moonpebble")
    add(41, "team", "tortillaTank", "tortillaTank here", role="me")
    store.add_message(ts=start + 7200 + 900, channel="match", text="last", speaker_raw="lateLlama",
                      match_id=match + 2)  # fmt: skip
    config.save_clip_choices({"receipt": True})
    asked = fake_receipts(monkeypatch, tmp_path)
    await open_day(user)
    user.find(marker="day-video").click()
    await user.should_see("The first 200 are in.")
    await user.should_see("This is part 1.", retries=600)
    hooked, *rest = await exported(user, monkeypatch)
    clips = [hooked.video, *rest]
    lines = [line for clip in clips for line in clip.lines]
    first, mine = lines[:2]
    assert first.who == "Player 1" and mine.who == "tortillaTank"  # kept: my own name
    assert first.text == "gg Player 5 and Player 4, hi Player 6"  # after the three who are shown
    assert mine.text == "tortillaTank here"
    assert {line.who for line in lines} == {"Player 1", "Player 2", "Player 3", "tortillaTank"}
    drawn = " ".join(line.text for line in lines + [h.line for h in hooked.lines]).casefold()
    assert not any(name in drawn for name in ("pixelpanda", "latellama", "moonpebble"))
    assert "leaderguy" in asked["names"]  # hidden in the real picture too
    assert [h.line for h in hooked.lines] == lines[:3]  # the hook says the same
    assert [label for _, label in asked["covered"]] == [clip.lines[-1].who for clip in clips]


@pytest.mark.parametrize("callouts", [False, True])
async def test_a_days_video_has_callouts_only_when_the_chat_shows_them(
    user: User, store, monkeypatch, callouts
):
    config.save_show_callouts(callouts)
    match, wheel_only = add_day(store, ("hanaoka", None, True, 2), ("esperanca", None, True, 0))
    start = time.mktime((2026, 10, 1, 12, 0, 0, 0, 0, -1))
    for at, which, who, text in ((10, match, "lateLlama", "Hello!"),
                                 (90, match, "NoodleBonk", "typed: hi lateLlama"),
                                 (3700, wheel_only, "zappy", "Thanks!")):  # fmt: skip
        hero = None if text.startswith("typed") else "Ana"
        store.add_message(ts=start + at, channel="team", text=text, speaker_raw=who,
                          match_id=which, hero=hero)  # fmt: skip
    await open_day(user)
    user.find(marker="day-video").click()
    (hooked,) = await exported(user, monkeypatch)
    said = [line.text for line in hooked.video.lines]
    assert ("Hello!" in said) == ("Thanks!" in said) == callouts
    assert len(hooked.video._cards) == (2 if callouts else 0)  # a match without chat: no card
    (typed,) = [text for text in said if text.startswith("typed")]
    assert "lateLlama" not in typed and "Player" in typed  # known all the same


async def test_loved_matches_with_only_hidden_callouts_offer_no_video(user: User, store):
    (match,) = add_day(store, ("hanaoka", None, True, 0))
    store.add_message(ts=time.mktime((2026, 10, 1, 12, 1, 0, 0, 0, -1)), channel="team",
                      text="Hello!", speaker_raw="zappy", match_id=match, hero="Ana")  # fmt: skip
    await open_day(user)
    await user.should_not_see(marker="day-video")


@pytest.mark.parametrize("callouts", [False, True])
@pytest.mark.parametrize("flipped", [False, True])
async def test_all_lines_takes_what_the_transcript_shows(
    user: User, store, monkeypatch, callouts, flipped
):
    """#857. `flipped`: the switch is changed in the open transcript, which redraws nothing."""
    config.save_show_callouts(callouts != flipped)
    (match,) = add_day(store, ("hanaoka", None, True, 2))
    add_hidden_rows(store, match)
    await open_day(user)
    user.find(marker=f"match-{match}").click()
    if flipped:
        user.find(marker="callouts-switch").click()
    user.find(marker="video-start").click()
    user.find(marker="snap-all").click()
    await user.should_see(f"{4 if callouts else 3} of 80 picked")
    user.find(marker="snap-make").click()
    (hooked,) = await exported(user, monkeypatch)
    said = [line.text for line in hooked.video.lines]
    assert ("Hello!" in said) == callouts
    assert not any("started playing" in text for text in said)
    (mention,) = [text for text in said if text.startswith("gg ")]
    assert mention.startswith("gg Player ")  # named only in a row that isn't in the video


# --- a voice reads the lines (#1133) ------------------------------------------------------


async def test_without_a_voice_on_this_pc_the_switch_says_so(user: User, store, monkeypatch):
    made: list = []
    await open_clip(user, store, monkeypatch, made)
    (voice,) = user.find(marker="clip-voice").elements
    assert "disabled" in voice.props and voice.props["title"] == clip_dialog._NO_VOICE
    assert voice.props["aria-checked"] == "false"
    user.find(marker="clip-make").click()
    await user.should_see("Your clip is ready", retries=300)
    await user.should_not_see(marker="clip-ai-label")
    assert not made[0][0].video.voiced


async def test_with_the_voice_switch_every_line_is_read_and_the_video_says_ai_voice(
    user: User, store, monkeypatch
):
    import tiktok_rig
    from yaptracker.tiktok_lab import _voice

    monkeypatch.setattr(clip_dialog, "no_voice", lambda: "")
    monkeypatch.setattr(clip_dialog, "pc_voice", lambda: "")
    asked: list = []

    def make(jobs, timeout=0.0):
        asked.append((list(jobs), timeout))
        return tiktok_rig.speak(jobs)

    monkeypatch.setattr(_voice, "make", make)
    heard: list = []

    def export(clip, mood, heroes=(), pick=0, **kwargs):
        heard.append((clip, kwargs.get("sound")))
        return REAL_EXPORT(clip, mood, heroes, pick, opener=tiktok_rig.Encoder, **kwargs)

    await open_clip(user, store, monkeypatch, [])
    monkeypatch.setattr(clip_dialog.clip_kit, "export", export)  # over open_clip's own
    user.find(marker="clip-voice").click()
    await wait_for(lambda: config.clip_choices().get("voice") is True, "the choice is kept")
    user.find(marker="clip-make").click()
    await user.should_see("Your clip is ready", retries=300)
    await user.should_see(marker="clip-ai-label")
    ((jobs, timeout),) = asked
    # only what stands in the bubbles, never a name; two people, two voices
    assert len(jobs) == 2 and jobs[1][0] == "lol what"
    assert not any("Noodle" in words or "Player" in words for words, _, _ in jobs)
    assert jobs[0][1] != jobs[1][1] and timeout > _voice.TIMEOUT_S
    ((hooked, sound),) = heard
    clip = hooked.video
    assert clip.voiced and sound is not None and len(sound) == hooked.frames * 1470 * 4
    encoder = tiktok_rig.Encoder.made[-1]
    assert encoder.with_sound and encoder.heard == len(sound)
    # each line waits for the one before it to be said
    first = len(tiktok_rig.speak(jobs[:1])[0]) / 44_100 * 30
    assert clip.said[1] - clip.said[0] >= first


async def test_a_clip_with_nothing_to_say_is_made_without_a_voice(user: User, store, monkeypatch):
    """Voice on, but every line is icons: no voice is asked for, and no "AI voice" is claimed."""
    from yaptracker.tiktok_lab import _voice

    monkeypatch.setattr(clip_dialog, "no_voice", lambda: "")
    monkeypatch.setattr(clip_dialog, "pc_voice", lambda: "")
    monkeypatch.setattr(_voice, "make", lambda *a, **k: pytest.fail("no voice is needed"))
    made: list = []
    await open_clip(user, store, monkeypatch, made)
    from yaptracker import clip_voice

    monkeypatch.setattr(clip_voice, "cast", lambda lines, *a, **k: [None] * len(lines))
    user.find(marker="clip-voice").click()
    await wait_for(lambda: config.clip_choices().get("voice") is True, "the choice is kept")
    user.find(marker="clip-make").click()
    await user.should_see("Your clip is ready", retries=300)
    await user.should_not_see(marker="clip-ai-label")
    assert not made[0][0].video.voiced


async def test_overwatch_starting_while_the_dialog_is_open_greys_the_switch_and_says_so(
    user: User, store, monkeypatch
):
    why = [""]
    monkeypatch.setattr(clip_dialog, "no_voice", lambda: why[0])
    made: list = []
    await open_clip(user, store, monkeypatch, made)
    user.find(marker="clip-voice").click()
    await wait_for(lambda: config.clip_choices().get("voice") is True, "the choice is kept")
    (voice,) = user.find(marker="clip-voice").elements
    assert "disabled" not in voice.props
    why[0] = clip_dialog._GAME  # Overwatch starts
    await wait_for(lambda: "disabled" in voice.props, "the switch to notice", 30.0)
    user.find(marker="clip-make").click()
    await user.should_see("Your clip is ready", retries=300)
    await user.should_see(marker="clip-silent")
    await user.should_see(clip_dialog._SILENT)
    assert not made[0][0].video.voiced


class Spend:
    def __init__(self, usd=0.0):
        self.usd = usd

    def used(self):
        return self.usd

    def add(self, usd):
        self.usd += usd


async def test_with_voices_set_to_online_the_online_voice_reads_and_the_pcs_fills_in(
    user: User, store, monkeypatch
):
    """Voices are Online in Settings (#1135): each line's text is asked for online, with no
    name; the line that got no answer is this PC's voice's; the hint says what is sent."""
    import tiktok_rig
    from yaptracker import clip_voice
    from yaptracker.tiktok_lab import _voice

    config.save_read_aloud_online(True)
    config.save_openrouter_key("k")
    spend = Spend()
    monkeypatch.setattr(clip_dialog, "_spend", lambda: spend)
    monkeypatch.setattr(clip_dialog, "pc_voice", lambda: "")
    sent: list = []

    def ask_online(said, key, spent, cap, stop=None, speech=None, kept=None):
        sent.append([(line.words, line.online) for line in said if line is not None])
        assert key == "k" and spent is spend and cap == config.ai_cap()
        heard = tiktok_rig.speak([line.job for line in said if line is not None])
        return [heard[0]] + [None] * (len(said) - 1)  # only the first line is answered

    monkeypatch.setattr(clip_voice, "ask_online", ask_online)
    here: list = []
    monkeypatch.setattr(_voice, "make", lambda jobs, timeout=0.0: (
        here.append(list(jobs)), tiktok_rig.speak(jobs))[1])  # fmt: skip
    made: list = []

    def export(clip, mood, heroes=(), pick=0, **kwargs):
        made.append((clip, kwargs.get("sound")))
        return REAL_EXPORT(clip, mood, heroes, pick, opener=tiktok_rig.Encoder, **kwargs)

    await open_clip(user, store, monkeypatch, [])
    monkeypatch.setattr(clip_dialog.clip_kit, "export", export)  # over open_clip's own
    await user.should_see(clip_dialog._ONLINE_HINT)
    user.find(marker="clip-voice").click()
    await wait_for(lambda: config.clip_choices().get("voice") is True, "the choice is kept")
    user.find(marker="clip-make").click()
    await user.should_see("Your clip is ready", retries=300)
    ((lines,),) = (sent,)
    assert len(lines) == 2 and all(online is not None for _, online in lines)
    assert not any("Noodle" in words or "Player" in words for words, _ in lines)
    ((jobs,),) = (here,)
    assert [job[0] for job in jobs] == [lines[1][0]]  # the PC's voice reads the rest
    assert made[0][0].video.voiced and made[0][1] is not None


async def test_online_voices_need_no_download_and_say_so_when_nobody_can_fill_in(
    user: User, store, monkeypatch
):
    from yaptracker import clip_voice

    config.save_read_aloud_online(True)
    config.save_openrouter_key("k")
    monkeypatch.setattr(clip_dialog, "_spend", lambda: Spend())
    monkeypatch.setattr(clip_dialog, "pc_voice", lambda: clip_dialog._NO_VOICE)
    monkeypatch.setattr(clip_voice, "ask_online", lambda said, *a, **k: [None] * len(said))
    made: list = []
    await open_clip(user, store, monkeypatch, made)
    (voice,) = user.find(marker="clip-voice").elements
    assert "disabled" not in voice.props  # no download needed for an online voice
    user.find(marker="clip-voice").click()
    await wait_for(lambda: config.clip_choices().get("voice") is True, "the choice is kept")
    user.find(marker="clip-make").click()
    await user.should_see(clip_dialog._ONLINE_FAILED, retries=300)
    assert not made


async def test_the_months_cap_reached_means_this_pcs_voice(user: User, store, monkeypatch):
    config.save_read_aloud_online(True)
    config.save_openrouter_key("k")
    monkeypatch.setattr(clip_dialog, "_spend", lambda: Spend(config.ai_cap()))
    assert not clip_dialog.online_voice()
    config.save_openrouter_key("")
    monkeypatch.setattr(clip_dialog, "_spend", lambda: Spend())
    assert not clip_dialog.online_voice()


async def test_the_pcs_voice_failing_after_online_answers_makes_no_half_silent_video(
    user: User, store, monkeypatch
):
    import tiktok_rig
    from yaptracker import clip_voice
    from yaptracker.tiktok_lab import _voice

    config.save_read_aloud_online(True)
    config.save_openrouter_key("k")
    monkeypatch.setattr(clip_dialog, "_spend", lambda: Spend())
    monkeypatch.setattr(clip_dialog, "pc_voice", lambda: "")

    def ask_online(said, *a, **k):
        heard = tiktok_rig.speak([line.job for line in said if line is not None])
        return [heard[0]] + [None] * (len(said) - 1)

    monkeypatch.setattr(clip_voice, "ask_online", ask_online)
    monkeypatch.setattr(_voice, "make", lambda jobs, timeout=0.0: None)  # it timed out
    made: list = []
    await open_clip(user, store, monkeypatch, made)
    user.find(marker="clip-voice").click()
    await wait_for(lambda: config.clip_choices().get("voice") is True, "the choice is kept")
    user.find(marker="clip-make").click()
    await user.should_see(clip_dialog._VOICE_FAILED, retries=300)
    assert not made


@pytest.mark.parametrize("online", [False, True])
async def test_the_voice_gets_the_words_of_a_line_fixed_after_it_was_picked(
    user: User, store, monkeypatch, online
):
    """#1139: the voice reads what is stored when the video is made, this PC's and an online
    one, and `cast` gets the stored lines as they are now."""
    import tiktok_rig
    from yaptracker import clip_voice
    from yaptracker.tiktok_lab import _voice

    if online:
        config.save_read_aloud_online(True)
        config.save_openrouter_key("k")
        spend = Spend()
        monkeypatch.setattr(clip_dialog, "_spend", lambda: spend)
    monkeypatch.setattr(clip_dialog, "no_voice", lambda: "")
    monkeypatch.setattr(clip_dialog, "pc_voice", lambda: "")
    words: list = []
    given: list = []
    real_cast = clip_voice.cast

    def cast(lines, messages=None, *args, **kwargs):
        given.append(([line.text for line in lines], [m.text for m in messages or ()]))
        return real_cast(lines, messages, *args, **kwargs)

    def ask_online(said, *args, **kwargs):
        words.extend(line.words for line in said if line is not None)
        return tiktok_rig.speak([line.job for line in said if line is not None])

    def make(jobs, timeout=0.0):
        words.extend(job[0] for job in jobs)
        return tiktok_rig.speak(jobs)

    monkeypatch.setattr(clip_voice, "cast", cast)
    monkeypatch.setattr(clip_voice, "ask_online", ask_online)
    monkeypatch.setattr(_voice, "make", make)
    monkeypatch.setattr(clip_dialog.clip_kit, "export", lambda clip, mood, heroes=(), pick=0,
                        **kwargs: REAL_EXPORT(clip, mood, heroes, pick,
                                              opener=tiktok_rig.Encoder, **kwargs))  # fmt: skip
    ids = await open_match(user, store, loved=True)
    user.find(marker="video-start").click()
    for line in ids:
        user.find(marker=f"line-{line}").click()
    store.edit_message(ids[1], "lol nice one", time.time())  # fixed after it was picked
    user.find(marker="snap-make").click()
    await user.should_see(marker="clip-preview")
    user.find(marker="clip-voice").click()
    await wait_for(lambda: config.clip_choices().get("voice") is True, "the choice is kept")
    user.find(marker="clip-make").click()
    await user.should_see("Your clip is ready", retries=300)
    assert given == [(["gg ez", "lol nice one"], ["gg ez", "lol nice one"])]
    assert len(words) == 2 and words[1] == "lol nice one"  # spelled out for the voice
