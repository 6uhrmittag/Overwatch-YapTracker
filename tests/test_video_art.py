"""Video art (#832): the user's own logo and hero pictures, found and resized, never shipped."""

import os

import pytest
from PIL import Image

from yaptracker import export, video_art
from yaptracker.debug import samples_in
from yaptracker.store.repo import Store


@pytest.fixture(autouse=True)
def _fresh_cache():
    video_art.forget()
    yield
    video_art.forget()


def square(path, colour=(200, 30, 30), size=(20, 20)):
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", size, colour).save(path)
    return path


def test_the_folder_sits_in_the_data_folder_and_ensure_makes_heroes(tmp_path):
    assert video_art.folder(tmp_path) == tmp_path / "video-art"
    root = video_art.ensure(tmp_path)
    assert root == tmp_path / "video-art"
    assert (root / "heroes").is_dir()
    assert video_art.ensure(tmp_path) == root  # twice is fine


def test_logo_png_webp_any_case_or_none(tmp_path):
    root = video_art.ensure(tmp_path)
    assert video_art.logo(root) is None
    webp = square(root / "Logo.WEBP")
    assert video_art.logo(root) == webp
    png = square(root / "LOGO.png")
    assert video_art.logo(root) == png  # .png first
    (png).unlink()
    (webp).unlink()
    square(root / "logos.png")
    assert video_art.logo(root) is None


def test_logo_dark_is_found_like_the_logo_and_never_taken_for_it(tmp_path):
    root = video_art.ensure(tmp_path)
    assert video_art.logo_dark(root) is None
    dark = square(root / "Logo-Dark.webp")
    assert video_art.logo_dark(root) == dark
    assert video_art.logo(root) is None
    png = square(root / "logo-dark.png")
    assert video_art.logo_dark(root) == png


@pytest.mark.parametrize(
    ("size", "fitted"),
    [((1200, 623), (440, 228)), ((1200, 200), (440, 73)), ((4000, 100), (440, 11)),
     ((30, 20), (345, 230))],
    ids=["stacked", "wordmark", "strip", "tiny"],
)  # fmt: skip
def test_boxed_fits_a_picture_into_the_box_from_its_own_pixels(tmp_path, size, fitted):
    img = video_art.boxed(square(tmp_path / "logo.png", size=size), 230, 440)
    assert img is not None
    assert (img.size, img.mode) == (fitted, "RGBA")


def test_boxed_refuses_what_is_no_picture_or_too_big(tmp_path):
    fake = tmp_path / "logo.png"
    fake.write_text("not a picture")
    assert video_art.boxed(fake, 230, 440) is None
    assert video_art.boxed(tmp_path / "missing.png", 230, 440) is None
    assert video_art.boxed(square(tmp_path / "wide.png", size=(8001, 2)), 230, 440) is None


@pytest.mark.parametrize(
    ("name", "file"),
    [
        ("Lúcio", "lucio.png"),
        ("Soldier: 76", "soldier76.png"),
        ("Soldier: 76", "Soldier 76.png"),
        ("Soldier: 76", "soldier-76.png"),
        ("D.Va", "dva.png"),
        ("Torbjörn", "torbjorn.webp"),
    ],
)
def test_a_hero_fits_with_case_accents_and_punctuation_forgiven(tmp_path, name, file):
    root = video_art.ensure(tmp_path)
    wanted = square(root / "heroes" / file)
    assert video_art.hero(name, root) == wanted


def test_a_hero_without_a_file_or_a_name_is_none(tmp_path):
    root = video_art.ensure(tmp_path)
    square(root / "heroes" / "lucio.png")
    assert video_art.hero("Mercy", root) is None
    assert video_art.hero("Lucioo", root) is None
    assert video_art.hero(None, root) is None
    assert video_art.hero("", root) is None
    assert video_art.hero("!!", root) is None
    assert video_art.hero("Lúcio", tmp_path / "nowhere") is None


def test_picture_keeps_the_aspect_and_the_colour(tmp_path):
    path = square(tmp_path / "logo.png", (255, 0, 0), (200, 100))
    img = video_art.picture(path, 50)
    assert img is not None
    assert img.size == (100, 50)
    assert img.mode == "RGBA"
    assert img.getpixel((50, 25)) == (255, 0, 0, 255)


def test_a_file_that_is_no_picture_or_too_big_is_none(tmp_path):
    fake = tmp_path / "logo.png"
    fake.write_text("not a picture")
    assert video_art.picture(fake, 50) is None
    assert video_art.picture(tmp_path / "missing.png", 50) is None
    wide = square(tmp_path / "wide.png", size=(8001, 2))
    assert video_art.picture(wide, 50) is None
    assert video_art.picture(square(tmp_path / "ok.png"), 0) is None


def test_a_changed_file_is_read_again(tmp_path):
    path = square(tmp_path / "logo.png", (255, 0, 0))
    assert video_art.picture(path, 10).getpixel((5, 5))[:3] == (255, 0, 0)
    square(path, (0, 0, 255))
    stat = path.stat()
    os.utime(path, ns=(stat.st_atime_ns, stat.st_mtime_ns + 5_000_000_000))
    assert video_art.picture(path, 10).getpixel((5, 5))[:3] == (0, 0, 255)


def test_an_export_and_the_debug_samples_never_hold_video_art(tmp_path):
    root = video_art.ensure(tmp_path)
    logo = square(root / "logo.png", (1, 2, 3), (7, 9))
    square(root / "heroes" / "lucio.png")
    marker = logo.read_bytes()
    store = Store.open(tmp_path / "yaptracker.db", tmp_path / "backups")
    try:
        out = export.export_all(store, tmp_path / "out", 1_700_000_000, markdown=True)
    finally:
        store.close()
    exported = [p for p in out.parent.rglob("*") if p.is_file()]
    assert exported
    for path in exported:
        assert "video-art" not in str(path.relative_to(out.parent))
        assert marker not in path.read_bytes()
    assert samples_in(tmp_path / "debug") == []  # the debug folder is its own, apart from video-art


def test_a_strip_that_would_be_huge_when_resized_is_not_used(tmp_path):
    path = tmp_path / "logo.png"
    Image.new("RGB", (4000, 2), (200, 30, 30)).save(path)
    assert video_art.picture(path, 200) is None


def test_the_listing_changes_when_a_picture_is_put_in_or_swapped(tmp_path):
    root = tmp_path / "video-art"
    assert video_art.listing(root) == ()  # no folder yet
    (root / "heroes").mkdir(parents=True)
    empty = video_art.listing(root)
    Image.new("RGB", (8, 8), (200, 30, 30)).save(root / "logo.png")
    with_logo = video_art.listing(root)
    assert with_logo != empty
    Image.new("RGB", (8, 8), (30, 200, 30)).save(root / "heroes" / "mercy.png")
    assert video_art.listing(root) != with_logo
