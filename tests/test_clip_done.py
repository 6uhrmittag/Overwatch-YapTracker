"""The clip's done screen (#792): a heading and three buttons, nothing else."""

import pytest
from nicegui import ui
from nicegui.testing import User, user_simulation

from yaptracker import clip_kit
from yaptracker.clip_kit import Kit
from yaptracker.ui.clip_done import done_screen


def kit(tmp_path):
    folder = tmp_path / "2026-12-21_chaotic-183005"
    return Kit(folder, folder / "video.mp4", folder / "cover.jpg", folder / "caption.txt",
               folder / "sounds.txt", "the lobby said WHAT\n\n#overwatch2\n")  # fmt: skip


@pytest.fixture
async def user(tmp_path):
    def root():
        done_screen(kit(tmp_path))

    async with user_simulation(root=root) as user:
        yield user


async def test_three_buttons_and_a_heading(user: User):
    await user.open("/")
    await user.should_see("Your clip is ready")
    labels = [b.text for b in user.find(kind=ui.element).elements if "yt-btn-label" in b.classes]
    assert sorted(labels) == ["Copy caption", "Open TikTok", "Show file"]
    for marker in ("clip-copy", "clip-tiktok", "clip-show"):
        await user.should_see(marker=marker)


async def test_open_tiktok_asks_for_the_page(user: User, monkeypatch):
    opened = []
    monkeypatch.setattr(clip_kit, "open_tiktok", lambda: opened.append(1))
    await user.open("/")
    user.find(marker="clip-tiktok").click()
    assert opened == [1]


async def test_show_file_without_explorer_says_where_it_is(user: User, monkeypatch, tmp_path):
    monkeypatch.setattr(clip_kit, "show_file", lambda path: False)
    await user.open("/")
    user.find(marker="clip-show").click()
    await user.should_see(str(kit(tmp_path).folder))


async def test_copy_caption_says_copied(user: User):
    await user.open("/")
    user.find(marker="clip-copy").click()
    await user.should_see("Copied")


def parts_kit(tmp_path):
    base = kit(tmp_path)
    parts = tuple(
        clip_kit.Part(base.folder / f"part-{n}.mp4", base.folder / f"part-{n}.jpg", f"caption {n}")
        for n in (1, 2, 3)
    )
    return Kit(base.folder, parts[0].video, parts[0].cover, base.caption_file, base.sounds_file,
               parts[0].caption, parts)  # fmt: skip


async def test_parts_show_buttons_and_copy_the_chosen_ones_caption(tmp_path, monkeypatch):
    copied = []
    monkeypatch.setattr(ui.clipboard, "write", copied.append)
    shown = []
    monkeypatch.setattr(clip_kit, "show_file", lambda path: shown.append(path) or True)

    def root():
        done_screen(parts_kit(tmp_path))

    async with user_simulation(root=root) as user:
        await user.open("/")
        await user.should_see("Your clip is ready: 3 parts")
        await user.should_see("Post them in order. Each part has its own caption.")
        for n in (1, 2, 3):
            await user.should_see(marker=f"clip-part-{n}")
        user.find(marker="clip-copy").click()
        user.find(marker="clip-part-2").click()
        await user.should_see("Copy caption")
        user.find(marker="clip-copy").click()
        user.find(marker="clip-show").click()
        assert copied == ["caption 1", "caption 2"]
        assert shown == [parts_kit(tmp_path).parts[1].video]
