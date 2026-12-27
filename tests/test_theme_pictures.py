"""A theme's background picture (#981): safe to take from strangers, finished once, cheap to show,
and text over it stays readable. All pictures here are made up."""

import ast
import io
import json
import logging
import re
import struct
import zipfile
import zlib
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest
from nicegui.elements.upload_files import SmallFileUpload
from nicegui.testing import User, user_simulation
from PIL import Image, PngImagePlugin

from test_themes import BASIC, one, packed, text, until
from yaptracker import app, chat_colours, config, theme_pictures, themes
from yaptracker.themes import ThemeError
from yaptracker.ui import look, shell, theme_editor

SRC = Path(app.__file__).parent
SVG = (
    b'<svg xmlns="http://www.w3.org/2000/svg" width="9" height="9"><script>alert(1)</script></svg>'
)
PLAIN = dict(blur=0, brightness=100, contrast=100, saturation=100)
SECRET = "taken at home"


def encoded(picture: Image.Image, kind: str = "PNG", **options) -> bytes:
    out = io.BytesIO()
    picture.save(out, kind, **options)
    return out.getvalue()


def png_header(width: int, height: int) -> bytes:
    """A PNG that says it is this big and has no pixels."""

    def chunk(kind: bytes, data: bytes) -> bytes:
        crc = zlib.crc32(kind + data)
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", crc)

    head = chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
    return b"\x89PNG\r\n\x1a\n" + head + chunk(b"IDAT", b"") + chunk(b"IEND", b"")


def noise(low: int, high: int) -> Image.Image:
    """In blocks of letter size: finer noise would only be its average."""
    few = np.random.default_rng(1).integers(low, high, (45, 80, 3), dtype=np.uint8)
    return Image.fromarray(few).resize((1280, 720), Image.Resampling.NEAREST)


def colourful() -> Image.Image:
    picture = Image.new("RGB", (640, 360), "#202028")
    picture.paste("#c03060", (0, 0, 200, 360))
    return picture


# ---------- Pictures from strangers ----------


@pytest.mark.parametrize(
    "data, why",
    [
        (SVG, theme_pictures.WRONG),
        (b"", theme_pictures.WRONG),
        (b"GIF89a" + bytes(40), theme_pictures.WRONG),
        (encoded(Image.new("P", (9, 9)), "GIF"), theme_pictures.WRONG),
        (encoded(Image.new("RGB", (9, 9)), "BMP"), theme_pictures.WRONG),
        (png_header(8000, 6000), theme_pictures.TOO_BIG),
        (png_header(15000, 15000), theme_pictures.TOO_BIG),  # Pillow's own refusal
        (png_header(30000, 1), theme_pictures.TOO_LONG),
        (png_header(1, 30000), theme_pictures.TOO_LONG),
        (png_header(100, 100), theme_pictures.BROKEN),
        (encoded(Image.new("RGB", (900, 900)), "JPEG")[:-400], theme_pictures.BROKEN),
        (b"\x89PNG" + bytes(theme_pictures.MAX_BYTES), theme_pictures.TOO_BIG),
    ],
    ids=lambda v: f"{len(v)} bytes" if isinstance(v, bytes) else "",
)
def test_what_is_no_picture_for_us_is_refused_in_words(data, why):
    with pytest.raises(ThemeError) as said:
        themes.picture_from(data)
    assert str(said.value) == why


def test_our_copy_has_no_metadata():
    exif = Image.Exif()
    exif[0x010E], exif[0x0112] = SECRET, 6  # lies on its side
    info = PngImagePlugin.PngInfo()
    info.add_text("Comment", SECRET)
    lying = Image.new("RGB", (300, 200), "#a04020")
    for data in (
        encoded(lying, "JPEG", exif=exif, comment=SECRET.encode()),
        encoded(lying, "PNG", exif=exif, pnginfo=info),
        encoded(lying, "WEBP", exif=exif, xmp=SECRET.encode()),
    ):
        assert SECRET.encode() in data
        copy = themes.picture_from(data)
        assert SECRET.encode() not in copy and b"Exif" not in copy
        with Image.open(io.BytesIO(copy)) as kept:
            assert kept.format == "JPEG" and kept.size == (200, 300) and not kept.getexif()
            assert set(kept.info) <= {"jfif", "jfif_version", "jfif_unit", "jfif_density"}


def test_pictures_are_scaled_and_very_long_ones_cut():
    assert theme_pictures.take(encoded(Image.new("RGB", (5120, 2880)), "JPEG")).size == (2560, 1440)
    assert theme_pictures.take(encoded(Image.new("RGB", (300, 200)))).size == (300, 200)
    assert theme_pictures.take(encoded(Image.new("L", (9000, 30)))).size == (60, 30)
    grey = Image.fromarray(np.full((20, 20), 0x8000, dtype=np.uint16))  # 16 bit
    assert theme_pictures.take(encoded(grey)).getpixel((5, 5)) == (128, 128, 128)
    see_through = Image.new("RGBA", (20, 20), (255, 255, 255, 0))
    assert theme_pictures.take(encoded(see_through)).getpixel((5, 5)) == (0, 0, 0)


def test_the_four_settings_are_worked_in():
    picture = colourful()
    plain = theme_pictures.finish(picture, PLAIN)
    assert np.array_equal(np.asarray(plain), np.asarray(picture))

    def spread(**settings) -> tuple[float, float]:
        now = np.asarray(theme_pictures.finish(picture, {**PLAIN, **settings}), dtype=float)
        return now.mean(), (now.max(axis=2) - now.min(axis=2)).mean()

    mean, chroma = spread()
    assert spread(brightness=50)[0] < mean * 0.6 and spread(brightness=0)[0] == 0
    assert spread(saturation=0)[1] < 1 < chroma < spread(saturation=200)[1]
    assert spread(contrast=0)[1] < 1
    blurred = np.asarray(theme_pictures.finish(picture, {**PLAIN, "blur": 50}))
    assert blurred[180, 195, 0] != blurred[180, 150, 0]  # the edge at 200 is soft now


def test_the_accent_from_a_picture_is_lively_and_readable():
    theme = themes.BUILT_IN["the-void"]
    found = themes.accent_from(colourful(), theme)
    colours = themes.derive(theme)
    assert themes.worst(found, [colours["ground"], colours["panel"]]) >= 3
    r, g, b = (int(found[i : i + 2], 16) for i in (1, 3, 5))
    assert r > b > g
    assert themes.accent_from(Image.new("RGB", (90, 90), "#777777"), theme) is None


# ---------- In a .yaptheme ----------


def pictured(picture: bytes, name: str = "picture.png", how: int = zipfile.ZIP_DEFLATED) -> bytes:
    return packed({"theme.json": text(BASIC), name: picture}, how)


def test_a_theme_with_its_picture_goes_out_and_comes_back(tmp_path):
    raw = encoded(colourful(), pnginfo=None)
    new = one(pictured(raw))
    assert new.notes == () and new.picture[:2] == b"\xff\xd8"  # encoded again
    theme = themes.add(new.theme, new.picture)
    themes.use(theme.id)
    now = themes.active()
    assert now.shown and now.image and now == theme
    kept = sorted(p.name for p in theme_pictures.folder().iterdir())
    assert kept == sorted([now.image, now.shown.file])
    assert all((theme_pictures.folder() / name).read_bytes() != raw for name in kept)

    file = themes.export(now, tmp_path)
    with zipfile.ZipFile(file) as pack:
        assert sorted(pack.namelist()) == ["picture.jpg", "theme.json"]
        assert pack.read("picture.jpg") == new.picture
        shared = json.loads(pack.read("theme.json"))
    assert "image" not in shared and "shown" not in shared  # our file names stay here
    back = one(file.read_bytes())
    assert back.picture == new.picture and themes.as_dict(back.theme) == themes.as_dict(theme)
    assert themes.add(back.theme, back.picture).id == theme.id  # the same one twice stays one
    assert themes.add(back.theme).id != theme.id  # without the picture it's another one


def test_a_bad_picture_refuses_the_whole_file():
    bomb = encoded(Image.new("RGB", (9, 9))) + bytes(40_000_000)
    lying = pictured(bomb).replace(len(bomb).to_bytes(4, "little"), (100).to_bytes(4, "little"))
    for data, why in (
        (pictured(SVG), theme_pictures.WRONG),
        (pictured(bomb), theme_pictures.TOO_BIG),
        (lying, ""),
        (pictured(png_header(9000, 9000)), theme_pictures.TOO_BIG),
        (pictured(encoded(colourful()), how=zipfile.ZIP_LZMA), "packed in a way"),
        (pictured(b"", "picture.webp"), theme_pictures.WRONG),
    ):
        assert len(data) < 1_000_000
        with pytest.raises(ThemeError) as said:
            themes.read_import(data)
        assert why in str(said.value)
    assert themes.yours() == [] and not theme_pictures.folder().exists()


def test_a_zip_says_nothing_about_where_a_picture_lies():
    raw = {**BASIC, "image": "../../config.json", "shown": {"file": "x", "bright": "#ffffff"}}
    new = one(raw)
    assert new.notes == (themes.LEFT_OUT,) and not new.theme.image and new.theme.shown is None


# ---------- On disk and to the page ----------


def saved(picture: Image.Image, **choices) -> themes.Theme:
    theme = replace(one(BASIC).theme, panel_opacity=35, **choices)
    return themes.save(theme, themes.picture_from(encoded(picture)))


def test_saving_again_replaces_the_theme_and_tidies_its_old_picture():
    first = saved(colourful())
    themes.use(first.id)
    copy = (theme_pictures.folder() / first.image).read_bytes()
    darker = themes.save(replace(first, picture={**PLAIN, "brightness": 40}), copy)
    assert darker.id == first.id and darker.image == first.image
    assert darker.shown.file != first.shown.file  # another name, so no cache shows the old one
    assert themes.active() == darker and len(themes.yours()) == 1
    files = {p.name for p in theme_pictures.folder().iterdir()}
    assert files == {darker.image, darker.shown.file}
    themes.save(replace(darker, name="No picture"))
    assert themes.active().shown is None and not list(theme_pictures.folder().iterdir())
    other = saved(colourful())
    themes.remove(other.id)
    assert not list(theme_pictures.folder().iterdir())


@pytest.mark.parametrize("which", ["image", "shown"])
@pytest.mark.parametrize("spoil", [Path.unlink, lambda p: p.write_bytes(p.read_bytes()[:50])],
                         ids=["gone", "cut off"])  # fmt: skip
def test_a_missing_or_broken_picture_at_the_start(caplog, which, spoil):
    theme = saved(colourful())
    themes.use(theme.id)
    spoil(theme_pictures.folder() / (theme.image if which == "image" else theme.shown.file))
    themes._active = None  # a new start
    with caplog.at_level(logging.WARNING):
        now = themes.active()
    assert now.id == theme.id and now.shown is None and "without its picture" in caplog.text
    assert "url(" not in look.css(now)
    assert app.native_window_args(False)["background_color"] == themes.derive(now)["night"]


@pytest.mark.parametrize(
    "extra",
    [
        {"image": "../../config.json"},
        {"image": 7},
        {"shown": None},
        {"shown": {"file": "../../x.jpg", "bright": "#ffffff", "dark": "#000000"}},
        {"shown": {"file": "f-0123456789abcdef.jpg", "bright": "x", "dark": "#000000"}},
    ],
)
def test_a_changed_theme_file_cant_point_elsewhere(extra):
    theme = saved(colourful())
    file = themes.folder() / f"{theme.id}.json"
    file.write_text(json.dumps({**json.loads(file.read_text()), **extra}))
    themes.use(theme.id)
    assert themes.active().id == theme.id and themes.active().shown is None


def test_only_finished_pictures_are_served():
    theme = saved(colourful())
    assert theme_pictures.served(theme.shown.file)[:2] == b"\xff\xd8"
    for name in (theme.image, "../../config.json", "..", "f-0123456789abcdef.jpg", "x.jpg", ""):
        assert theme_pictures.served(name) is None
    name = theme_pictures.preview(theme_pictures.small(encoded(colourful(), "JPEG")), PLAIN)[0]
    assert theme_pictures.served(name) and not (theme_pictures.folder() / name).exists()


def test_no_live_filters_and_no_moving_picture():
    """The game runs next to the window (#981): blur and filters are worked in once. YAPPED isn't
    open in a match and keeps its own."""
    css = [(p.name, p.read_text(encoding="utf-8")) for p in (SRC / "ui" / "static").glob("*.css")
           if p.name != "yapped.css"]  # fmt: skip
    for path in (*(SRC / "ui").glob("*.py"), *(SRC / "silly").glob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        docs = {id(n.value) for n in ast.walk(tree) if isinstance(n, ast.Expr)}
        texts = (n for n in ast.walk(tree) if isinstance(n, ast.Constant) and id(n) not in docs)
        css += [(path.name, n.value) for n in texts if isinstance(n.value, str)]
    page = themes.css(saved(colourful()))
    for name, words in (*css, ("the theme", page)):
        words = re.sub(r"/\*.*?\*/", "", words, flags=re.S)
        assert not re.search(r"backdrop-filter|backdropFilter|filter\s*:\s*[^;]*blur\(", words), (
            name
        )
    (layer,) = re.findall(r"\.yt-app::before \{([^}]*)\}", page)
    assert "url(" in layer and not re.search(r"animation|transition|filter", layer)
    assert "yt-app::before" not in "".join(words for _, words in css)


# ---------- Text stays readable ----------


def on_a_picture(theme_id: str, picture: Image.Image, opacity: int = 35, **choices):
    ends = theme_pictures.ends(picture)
    return replace(themes.BUILT_IN[theme_id], panel_opacity=opacity,
                   shown=themes.Shown("f-0123456789abcdef.jpg", *ends), **choices)  # fmt: skip


PICTURES = {
    "white": Image.new("RGB", (90, 90), "#ffffff"),
    "black": Image.new("RGB", (90, 90), "#000000"),
    "bright noise": noise(120, 256),
    "dark noise": noise(0, 90),
    "all noise": noise(0, 256),
}


@pytest.mark.parametrize("opacity", [0, 35, 100])
@pytest.mark.parametrize("name", PICTURES)
@pytest.mark.parametrize("theme_id", themes.BUILT_IN)
def test_text_can_be_read_over_every_picture(theme_id, name, opacity):
    """Over (nearly) every spot of the picture: right on the page, on a card, on the rail."""
    theme = on_a_picture(theme_id, PICTURES[name], opacity)
    colours, (page, used) = themes.derive(theme), themes.covered(theme)
    assert opacity <= used <= 100 and (used == opacity) == (page == 0 or opacity == 100)
    small = PICTURES[name].resize(theme_pictures.CELLS, Image.Resampling.BOX)
    spots = np.unique(np.asarray(small).reshape(-1, 3), axis=0)
    spots = ["#" + bytes(spot).hex() for spot in spots[:: max(1, len(spots) // 150)]]
    lighter = theme.dark
    low = []
    for spot in spots:
        under = themes.mix(spot, colours["ground"], page / 100)
        grounds = {n: themes.mix(under, colours[n], opacity / 100) for n in themes.SEE_THROUGH}
        grounds["page"] = under
        grounds["inset in a card"] = themes.mix(
            grounds["panel"], colours["panel-inset"], opacity / 100
        )
        for where, ground in grounds.items():
            for text_name, limit in (("text", 4.5), ("muted", 3), ("faint", 3), ("accent-text", 3)):
                text_colour = colours[text_name]
                if where == "night" and text_name in ("faint", "accent-text"):
                    continue  # the rail has neither
                got = themes.contrast(text_colour, ground)
                over = themes.luminance(text_colour) > themes.luminance(ground)
                if got < limit or over != lighter:
                    low.append((where, text_name, spot, round(got, 2)))
    # a plain picture has no exceptions, noise a few spots: `ends` leaves out 0.5 % of a picture
    assert len(low) <= (0.02 * len(spots) * 5 if len(spots) > 1 else 0), low[:5]


@pytest.mark.parametrize("theme_id", themes.BUILT_IN)
def test_a_calm_picture_keeps_the_chosen_panels(theme_id):
    calm = noise(0, 50) if themes.BUILT_IN[theme_id].dark else noise(225, 256)
    theme = on_a_picture(theme_id, calm)
    assert themes.covered(theme) == (0, 35) and theme_editor.solid_words(theme) == ""
    hard = on_a_picture(theme_id, PICTURES["all noise"])
    assert "instead of 35 %" in theme_editor.solid_words(hard)


def test_chat_colours_follow_the_picture_but_not_yours():
    theme = on_a_picture("the-void", PICTURES["bright noise"], chat={"team": "#3355dd"})
    cards = themes.work_out(theme).cards
    config.save_chat_colours({"match": "#102030"})
    colours = chat_colours.window(theme)
    assert colours.pop("match") == "#102030"
    assert all(themes.worst(c, cards) >= 3 for c in colours.values())


def test_without_a_picture_panel_opacity_does_nothing():
    css = themes.css(themes.BUILT_IN["the-void"])
    assert ".yt-app" not in css and "rgba(22" not in css


# ---------- The editor ----------


@pytest.fixture
async def user():
    config.save_setup_state("done")
    async with user_simulation(root=shell.root) as user:
        yield user


def draft(user: User) -> themes.Theme | None:
    return getattr(user.client, "yt_draft", None)


def value(user: User, marker: str, new) -> None:
    (field,) = user.find(marker=marker).elements
    with user.client:
        field.value = new


async def open_editor(user: User, how: str = "theme-new") -> None:
    await user.open("/")
    user.find(marker="nav-settings").click()
    user.find(marker=how).click()
    await user.should_see(marker="edit-save", retries=100)


async def pick(user: User, data: bytes) -> None:
    (upload,) = user.find(marker="edit-upload").elements
    file = SmallFileUpload("x.png", "image/png", data)
    await upload.handle_uploads([file])


async def test_a_new_theme_shows_at_once_and_save_keeps_it(user: User):
    themes.use("daylight")
    await open_editor(user)
    await user.should_see("It starts with the look you have now.")
    assert draft(user).name == "My theme" and draft(user).chat
    value(user, "edit-accent", "#8a2be2")
    assert draft(user).accent == "#8a2be2" and config.theme() == "daylight"
    user.find(marker="edit-mode-dark").click()
    assert not themes.is_light(draft(user).base) and draft(user).chat == {}
    user.find(marker="edit-corners-soft").click()
    value(user, "edit-name", "  Grape\n")
    await pick(user, encoded(colourful()))
    await until(lambda: draft(user).shown)
    assert draft(user).shown.file.startswith("v-")
    assert draft(user).panel_opacity == theme_editor.FIRST_PANELS
    before = draft(user).shown
    value(user, "edit-brightness", 40)
    value(user, "edit-brightness", 20)
    await until(lambda: draft(user).shown != before and draft(user).picture["brightness"] == 20)
    value(user, "edit-panels", 30)
    assert themes.yours() == []  # nothing saved yet
    user.find(marker="edit-save").click()
    await until(lambda: config.theme() == "grape-1")
    now = themes.active()
    assert (now.name, now.accent, now.mode, now.corners) == ("Grape", "#8a2be2", "dark", "soft")
    assert now.panel_opacity == 30 and now.picture["brightness"] == 20
    assert now.shown.file.startswith("f-") and draft(user) is None

    user.find(marker="theme-edit").click()  # your own: the same one again
    await user.should_see(marker="edit-save", retries=100)
    value(user, "edit-accent", "#20b2aa")
    user.find(marker="edit-save").click()
    await until(lambda: themes.active().accent == "#20b2aa")
    assert [t.id for t in themes.yours()] == ["grape-1"] and themes.active().shown


async def test_cancel_or_another_view_puts_the_old_look_back(user: User, monkeypatch):
    sent = []
    real = themes.js

    def js(theme, styles):
        sent.append(theme)
        return real(theme, styles)

    monkeypatch.setattr(themes, "js", js)
    themes.use("the-void")
    before = config.theme()
    await open_editor(user, "theme-edit")
    await user.should_see("The Void is built in and stays as it is. This is your own copy.")
    value(user, "edit-base", "#331144")
    assert sent[-1].base == "#331144"
    with user.client:
        look.refresh()  # a chat colour changed below: the draft stays
    assert sent[-1].base == "#331144"
    assert themes.active() is themes.BUILT_IN["the-void"]  # what every other page shows
    user.find(marker="edit-cancel").click()
    await user.should_not_see(marker="edit-save")
    assert sent[-1] is themes.BUILT_IN["the-void"] and draft(user) is None

    for leave in ("nav-live", "calibrate"):
        user.find(marker="nav-settings").click()
        await user.should_see(marker="theme-edit", retries=100)
        user.find(marker="theme-edit").click()
        await user.should_see(marker="edit-save", retries=100)
        value(user, "edit-base", "#331144")
        assert draft(user).base == "#331144"
        user.find(marker=leave).click()
        assert draft(user) is None and sent[-1] is themes.BUILT_IN["the-void"]
    assert config.theme() == before and themes.yours() == []


async def test_a_bad_picture_in_the_editor_changes_nothing(user: User):
    await open_editor(user)
    await pick(user, SVG)
    await user.should_see(theme_pictures.WRONG, retries=100)
    assert draft(user).shown is None
    await pick(user, encoded(Image.new("RGB", (400, 300), "#ffffff")))
    await until(lambda: draft(user).shown)
    await user.should_see("Panels are more solid than you chose", retries=100)
    accent = draft(user).accent
    user.find(marker="edit-accent-take").click()
    await user.should_see(theme_editor.ONLY_GREYS, retries=100)
    assert draft(user).accent == accent
    user.find(marker="edit-remove-picture").click()
    assert draft(user).shown is None
    await user.should_not_see("Panels are more solid than you chose")
    await pick(user, encoded(colourful()))
    await until(lambda: draft(user).shown)
    user.find(marker="edit-accent-take").click()
    await until(lambda: draft(user).accent != accent)


async def test_a_pasted_theme_and_a_tile_end_the_editing(user: User):
    await open_editor(user)
    value(user, "edit-accent", "#8a2be2")
    user.find(marker="theme-daylight").click()
    assert config.theme() == "daylight" and draft(user) is None
    await user.should_not_see(marker="edit-save")
