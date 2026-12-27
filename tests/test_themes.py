"""Themes (#981): worked out from a few choices, readable, and safe to take from strangers.
All theme files here are made up."""

import asyncio
import io
import json
import logging
import re
import urllib.request
import zipfile

import pytest
from nicegui.testing import User, user_simulation
from PIL import Image

from yaptracker import app, chat_colours, config, themes
from yaptracker.themes import ThemeError
from yaptracker.ui import look, shell

BASIC = {"yaptracker_theme": 1, "name": "Moss", "mode": "dark", "base": "#0c140e",
         "accent": "#5fbf77"}  # fmt: skip
VOID = {"voidTheme": 1, "name": "My void", "settings": {
    "version": 1, "bgUrl": "https://example.com/picture.png", "bgSource": "custom", "blur": 12,
    "brightness": 80, "contrast": 900, "saturation": 0, "panels": "see-through",
    "panelOpacity": 40, "accentColour": "#A0053F", "accentSource": "custom",
    "baseColour": "#140508", "hideNowPlaying": True, "windowControls": True,
}}  # fmt: skip
TWO_SCHEMES = """
; made up for this test
[Night Owl]
main               = 101820   ; the page
SIDEBAR            = ffffff
button             = #3fa7d6
text               = e8eef2
subtext            = 9fb0ba
card               = 18242f
notification-error = ff7070
player             = ${xrdb:color0}

[paper]
main = faf7f0
button = 8a4f7d
text = ${xrdb:foreground}
"""


def packed(entries: dict[str, bytes | str], how: int = zipfile.ZIP_DEFLATED) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", how) as pack:
        for name, data in entries.items():
            pack.writestr(name, data)
    return out.getvalue()


def png() -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (40, 30), "#304050").save(out, "PNG")
    return out.getvalue()


def text(raw: object) -> bytes:
    return json.dumps(raw).encode()


def one(raw: object) -> themes.Import:
    (found,) = themes.read_import(raw if isinstance(raw, bytes) else text(raw))
    return found


# ---------- Working out the colours ----------


def test_the_default_look_is_exactly_todays():
    assert themes.active().id == themes.DEFAULT_ID
    assert themes.derive(themes.active()) == themes.DEFAULT
    assert chat_colours.window() == chat_colours.DEFAULTS
    assert "true" not in themes.class_js(themes.active())  # no class: today's shapes
    # exported and taken in again it is still the same look
    again = one(themes.as_dict(themes.active())).theme
    assert themes.derive(again) == themes.DEFAULT


@pytest.mark.parametrize("theme", themes.BUILT_IN.values(), ids=lambda t: t.id)
def test_every_built_in_theme_is_readable(theme):
    c = themes.derive(theme)
    assert set(c) == set(themes.DEFAULT)
    assert themes.warnings(theme) == []
    pairs = [
        ("text", ground, 4.5)
        for ground in (
            "ground",
            "panel",
            "panel-raised",
            "panel-inset",
            "banner",
            "night",
            "danger-ground",
        )
    ]
    pairs += [
        (name, ground, 3)
        for name in ("text-soft", "muted", "faint")
        for ground in ("ground", "panel", "panel-raised", "panel-inset", "banner")
    ]
    pairs += [  # banners, pills, placeholders (faint on ground, above), buttons
        ("banner-text", "banner", 3), ("accent-text", "banner", 3), ("accent-text", "panel", 3),
        ("ok", "ok-ground", 3), ("danger", "danger-ground", 3), ("danger", "panel", 3),
        ("on-accent", "accent", 3), ("new-yaps-ink", "accent", 3), ("muted", "keycap", 3),
        ("glyph-ink", "glyph", 3), ("muted", "night", 3),
    ]  # fmt: skip
    low = {(a, b): round(themes.contrast(c[a], c[b]), 2) for a, b, limit in pairs
           if themes.contrast(c[a], c[b]) < limit}  # fmt: skip
    assert low == {}
    # soft buttons: main text on 15 % and 30 % accent
    for share in (0.15, 0.3):
        assert themes.contrast(c["text"], themes.mix(c["panel"], c["accent"], share)) >= 4.5
    themes.use(theme.id)
    assert all(themes.contrast(v, c["panel"]) >= 3 for v in chat_colours.window().values())


@pytest.mark.parametrize("base", ["#000000", "#ffffff", "#777777", "#8a2be2", "#ffee00"])
@pytest.mark.parametrize("mode", ["dark", "light"])
def test_any_base_gets_text_you_can_read(base, mode):
    theme = one({**BASIC, "base": base, "accent": base, "mode": mode}).theme
    c = themes.derive(theme)
    assert themes.contrast(c["text"], c["panel"]) >= 3
    assert themes.contrast(c["on-accent"], c["accent"]) >= 3


def test_own_colours_win_with_a_warning_and_unreadable_main_text_is_refused():
    faint = one({**BASIC, "colours": {"faint": "#141c16"}}).theme
    assert themes.derive(faint)["faint"] == "#141c16"
    assert themes.warnings(faint) == ["Hard to read in this theme: small grey text."]
    chat = one({**BASIC, "chat": {"team": "#141c16"}}).theme
    assert themes.warnings(chat) == ["Hard to read in this theme: Team in chat."]
    # the text follows a surface somebody set
    paper = one({**BASIC, "colours": {"panel": "#ffffff"}}).theme
    assert themes.contrast(themes.derive(paper)["text"], "#ffffff") >= 3
    with pytest.raises(ThemeError, match="main text"):
        one({**BASIC, "colours": {"text": "#141c16"}})


# ---------- Files from strangers ----------


def test_a_theme_goes_out_and_comes_back_the_same(tmp_path):
    full = {
        **BASIC,
        "author": "Somebody",
        "panel_opacity": 35,
        "corners": "soft",
        "buttons": "soft",
        "headings": "plain",
        "chat": {"team": "#33ccff"},
        "colours": {"banner": "#223322"},
        "picture": {"blur": 5, "brightness": 90, "contrast": 110, "saturation": 60},
    }
    theme = themes.add(one(full).theme)
    first, second = themes.export(theme, tmp_path), themes.export(theme, tmp_path)
    assert first.name == "theme-moss.yaptheme" and second.name == "theme-moss-2.yaptheme"
    back = one(first.read_bytes())
    assert themes.as_dict(back.theme) == full and back.notes == ()
    assert themes.add(back.theme).id == theme.id  # the same one twice stays one


@pytest.mark.parametrize(
    "data",
    [
        b"",
        b"\xff\xfe\x00\x01",
        b"hello",
        b'{"yaptracker_theme": 1, "name": ',
        b"[" * 60_000,
        b'{"a":' * 12_000,  # deeper than Python's JSON reader goes
        b"[]",
        b"{}",
        b"[scheme]\ntext = ffffff",  # no main colour
        b"[x]\nmain=000000\n" * 3000,  # each one would be drawn
        text({**BASIC, "yaptracker_theme": 2}),
        text({**BASIC, "yaptracker_theme": True}),
        text({**BASIC, "base": None}),
        text({**BASIC, "mode": "purple"}),
        text({**BASIC, "mode": ["dark"]}),
        text({**BASIC, "colours": ["#ffffff"]}),
        text({**BASIC, "colours": {"text": "red; background:url(https://example.com/x)"}}),
        text({**BASIC, "accent": "red; background:url(https://example.com/x)"}),
        text({**BASIC, "accent": "#ffffff\n"}),
        text({**BASIC, "chat": {"team": "#fff"}}),
        text({**BASIC, "panel_opacity": True}),
        text({**BASIC, "picture": {"blur": float("nan")}}),
        text({"voidTheme": 1, "name": "x"}),
        b"PK\x03\x04 not really",
        packed({"other.txt": "x"}),
        packed({"../theme.json": text(BASIC)}),
        packed({"theme.json": b"{"}),
        packed({"theme.json": text(BASIC)}, zipfile.ZIP_LZMA),
        packed({f"{n}.txt": "x" for n in range(200)} | {"theme.json": text(BASIC)}),
        packed({"theme.json": text(BASIC)})[:60],
    ],
    ids=lambda data: f"{len(data)} bytes",  # the bytes of a zip hold the time: never as an id
)
def test_a_broken_file_changes_nothing_and_says_why(data):
    with pytest.raises(ThemeError) as why:
        themes.read_import(data)
    assert str(why.value).endswith(".") and "Error" not in str(why.value)
    assert themes.yours() == [] and themes.active().id == themes.DEFAULT_ID


def test_huge_files_and_zip_bombs_are_refused():
    big = text({**BASIC, "name": "x" * themes.MAX_TEXT})
    bomb = packed({"theme.json": b" " * 30_000_000 + text(BASIC)})
    assert len(bomb) < 100_000
    lying = bomb.replace((30_000_000 + len(text(BASIC))).to_bytes(4, "little"),
                         (100).to_bytes(4, "little"))  # fmt: skip
    assert lying != bomb
    for data in (big, bomb, lying, b"PK\x03\x04" + bytes(themes.MAX_FILE)):
        with pytest.raises(ThemeError):
            themes.read_import(data)


def test_only_theme_json_is_opened_and_nothing_is_unpacked(monkeypatch, tmp_path):
    opened = []
    real = zipfile.ZipFile.open
    monkeypatch.setattr(zipfile.ZipFile, "open", lambda self, name, *a, **k: (
        opened.append(getattr(name, "filename", name)), real(self, name, *a, **k))[1])  # fmt: skip
    data = {"theme.json": text(BASIC), "../../evil.txt": "x", "custom.css": "body{}"}
    zipped = packed(data)
    pictured = packed({**data, "picture.png": png(), "picture.jpg": b"only one is looked at"})
    opened.clear()
    assert one(zipped).notes == ()
    assert one(pictured).notes == () and one(pictured).picture
    assert opened == ["theme.json", *["theme.json", "picture.png"] * 2]
    assert not list(tmp_path.rglob("evil*")) and not list(tmp_path.rglob("*.css"))


def test_unknown_keys_are_left_out_and_numbers_kept_in_range():
    new = one({**BASIC, "css": "body{}", "colours": {"url": "x"}, "panel_opacity": 1e300,
               "picture": {"blur": -4, "brightness": 10**400, "saturation": 33.4}})  # fmt: skip
    assert new.notes == (themes.LEFT_OUT,)
    assert "css" not in themes.as_text(new.theme) and new.theme.colours == {}
    assert new.theme.panel_opacity == 100
    assert new.theme.picture == {"blur": 0, "brightness": 200, "contrast": 100, "saturation": 33}


def test_names_are_plain_text_and_never_a_path():
    name = "<img src=x onerror=alert(1)>\n\u202e\x00../../../x" + "y" * 100
    theme = themes.add(one({**BASIC, "name": name, "author": "</style><b>"}).theme)
    assert len(theme.name) == 40 and theme.name.isprintable()
    themes.use(theme.id)
    page = (
        look.css(themes.active())
        + themes.class_js(theme)
        + themes.js(theme, look.css(themes.active()))
    )
    assert "img" not in page and "<" not in page
    (file,) = themes.folder().iterdir()
    assert re.fullmatch(r"[a-z0-9-]+-1\.json", file.name)
    dots = themes.add(one({**BASIC, "name": "../../config"}).theme)
    assert dots.id == "config-1" and (themes.folder() / "config-1.json").exists()
    assert themes.add(one({**BASIC, "name": "\u540d"}).theme).id == "theme-1"
    other = themes.add(one({**BASIC, "name": "../../config", "accent": "#ff00ff"}).theme)
    assert other.id == "config-2"  # never over another one
    assert len(themes.yours()) == 4


def test_the_voids_export_with_a_picture_link(monkeypatch):
    def online(*a, **k):
        raise AssertionError("a request went out")

    monkeypatch.setattr(urllib.request, "urlopen", online)
    monkeypatch.setattr("socket.socket.connect", online)
    new = one(VOID)
    t = new.theme
    assert (t.name, t.base, t.accent, t.mode) == ("My void", "#140508", "#a0053f", "dark")
    assert t.picture == {"blur": 12, "brightness": 80, "contrast": 200, "saturation": 0}
    assert (t.panel_opacity, t.corners, t.buttons, t.headings) == (40, "soft", "soft", "plain")
    assert new.notes == (themes.PICTURE_LINK,)
    themes.use(themes.add(t).id)
    assert "example.com" not in look.css(themes.active()) + themes.as_text(themes.active())
    solid = {**VOID, "settings": {**VOID["settings"], "panels": "solid", "bgSource": "off"}}
    assert one(solid).theme.panel_opacity == 100 and one(solid).notes == ()


def test_the_voids_accent_is_the_one_it_showed():
    def void(source: str):
        return one({**VOID, "settings": {**VOID["settings"], "accentSource": source}})

    assert void("off").theme.accent == themes.SPOTIFY_GREEN  # its Base preset: Spotify's green
    for source in ("cover", "background"):
        assert void(source).theme.accent == "#a0053f"
        assert themes.PICTURE_ACCENT in void(source).notes
    assert themes.PICTURE_ACCENT not in void("custom").notes


def test_a_zip_with_an_offset_past_the_file_is_only_a_broken_file(monkeypatch, tmp_path):
    def overflow(*a, **k):
        raise OverflowError("Python int too large to convert to C ssize_t")

    data = themes.export(themes.BUILT_IN["the-void"], tmp_path).read_bytes()
    monkeypatch.setattr(themes.zipfile.ZipFile, "open", overflow)
    with pytest.raises(themes.ThemeError, match="broken"):
        themes.read_import(data)


def test_one_color_ini_with_two_schemes():
    dark, light = themes.read_import(TWO_SCHEMES.encode())
    t = dark.theme
    assert (t.name, t.mode, t.base, t.accent) == ("Night Owl", "dark", "#101820", "#3fa7d6")
    assert t.colours == {"panel": "#18242f", "text": "#e8eef2", "muted": "#9fb0ba",
                         "danger": "#ff7070"}  # fmt: skip
    assert "#ffffff" not in themes.derive(t).values()  # the bright sidebar isn't copied
    assert (light.theme.name, light.theme.mode) == ("paper", "light")
    assert themes.warnings(t) == themes.warnings(light.theme) == []
    unreadable = b"[a]\nmain = 101820\nbutton = 3fa7d6\ntext = 1a2028\ncard = ffffff"
    (found,) = themes.read_import(unreadable)
    assert found.theme.colours == {} and found.notes


# ---------- Start-up ----------


def test_a_missing_or_broken_active_theme_is_the_default_with_a_log_line(caplog):
    theme = themes.add(one(BASIC).theme)
    themes.use(theme.id)
    assert themes.active().name == "Moss"
    file = themes.folder() / f"{theme.id}.json"
    for spoil in (lambda: file.write_text("{"), file.unlink):
        spoil()
        themes._active = None  # a new start
        caplog.clear()
        with caplog.at_level(logging.WARNING):
            assert themes.active().id == themes.DEFAULT_ID
            assert app.native_window_args(False)["background_color"] == themes.DEFAULT["night"]
            assert app.run_options(dev=False)["dark"] is True
        assert "can't be used" in caplog.text


@pytest.mark.parametrize("saved", ["../config", "/etc/passwd", "con", ["x"], 7, "gone-1"])
def test_config_cant_point_elsewhere(saved):
    config.save_theme(saved)
    assert themes.active().id == themes.DEFAULT_ID


def test_no_flash_the_window_and_the_page_start_in_the_theme():
    themes.use("daylight")
    night = themes.derive(themes.BUILT_IN["daylight"])["night"]
    assert app.native_window_args(False)["background_color"] == night
    assert app.run_options(dev=False)["dark"] is False
    themes.use("the-void")
    assert app.run_options(dev=False)["dark"] is True


def test_removing_the_active_theme_goes_back_to_the_default():
    theme = themes.add(one(BASIC).theme)
    themes.use(theme.id)
    themes.remove("the-void")  # built in: stays
    assert "the-void" in [t.id for t in themes.all_themes()]
    themes.remove(theme.id)
    assert themes.active().id == themes.DEFAULT_ID and themes.yours() == []


# ---------- The card ----------


@pytest.fixture
async def user():
    async with user_simulation(root=shell.root) as user:
        yield user


async def until(check) -> None:
    for _ in range(200):
        if check():
            return
        await asyncio.sleep(0.05)
    raise AssertionError("timed out")


async def paste(user: User, data: str) -> None:
    user.find(marker="theme-import").click()
    user.find(marker="theme-paste").trigger("input", data)
    user.find(marker="theme-text").click()


async def test_pick_import_export_and_remove_in_settings(user: User, monkeypatch, tmp_path):
    config.save_setup_state("done")
    monkeypatch.setattr(themes.paths, "export_dir", lambda: tmp_path / "out")
    monkeypatch.setattr("yaptracker.logs.folder_opens", lambda: False)
    await user.open("/")
    user.find(marker="nav-settings").click()
    await user.should_see("by @VoidCrowned")
    order = [m for e in user.client.elements.values() for m in e._markers
             if m in ("theme", "chat-colours")]  # fmt: skip
    assert order == ["theme", "chat-colours"]
    user.find(marker="theme-daylight").click()
    assert config.theme() == "daylight"
    await user.should_see("Reset to the theme")  # the chat colours below follow
    (picker,) = user.find(marker="colour-team").elements
    assert picker.value == "#0077a8"

    await paste(user, "nonsense")
    await user.should_see("Nothing changed.", retries=100)
    assert config.theme() == "daylight"
    user.find(marker="theme-import").click()  # close it, paste() opens it again
    await paste(user, json.dumps(VOID))
    await user.should_see(themes.PICTURE_LINK, retries=100)
    assert config.theme() == "my-void-1"
    user.find(marker="theme-export").click()
    await user.should_see("Saved to")
    assert (tmp_path / "out" / "theme-my-void.yaptheme").exists()
    user.find(marker="theme-remove").click()
    await user.should_see("Really remove it?")
    assert config.theme() == "my-void-1"
    user.find(marker="theme-remove").click()
    await user.should_see("Removed. This is the default look again.")
    assert config.theme() == "" and themes.yours() == []

    await paste(user, TWO_SCHEMES)
    await user.should_see("There are several looks in it. Which one?", retries=100)
    assert themes.yours() == []  # nothing saved before the answer
    user.find(marker="scheme-2").click()
    await until(lambda: config.theme() == "paper-1")


async def test_a_name_with_html_is_only_text(user: User):
    config.save_setup_state("done")
    theme = themes.add(one({**BASIC, "name": "<b>Bold</b>", "author": "<i>x"}).theme)
    themes.use(theme.id)
    await user.open("/")
    user.find(marker="nav-settings").click()
    await user.should_see("<b>Bold</b>")  # a label's text, as it was written
    await user.should_see("In use, by <i>x")


def test_the_same_theme_twice_at_once_stays_one(monkeypatch):
    """A double click on an import: both look for it before either has saved it."""
    import threading
    import time

    real = themes.yours

    def slow():
        found = real()
        time.sleep(0.2)
        return found

    monkeypatch.setattr(themes, "yours", slow)
    theme = themes.check({**BASIC, "name": "Twice"})
    both = [threading.Thread(target=themes.add, args=(theme,)) for _ in range(2)]
    for thread in both:
        thread.start()
    for thread in both:
        thread.join()
    assert len(list(themes.folder().glob("*.json"))) == 1
