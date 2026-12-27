"""The window's theme (#981): a theme is a few choices (base colour, accent, dark or light, three
styles), never CSS. YapTracker works out every `--yt-*` colour from them. No UI code in here.

The default look is DEFAULT, the same list as the first block of ui/static/theme.css
(tests/test_theme_colours.py). Themes come from strangers: `check` lets only known keys, real
colours and numbers in a range through; names are plain text, never HTML, CSS or a path. A
picture is always our own copy of the pixels (theme_pictures.py).
Your own chat colours beat a theme's (chat_colours.py).
"""

import bisect
import io
import json
import logging
import re
import threading
import unicodedata
import zipfile
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field, replace
from pathlib import Path

from PIL.Image import Image

from yaptracker import config, paths, theme_pictures

log = logging.getLogger(__name__)

DEFAULT = {
    "night": "#0d1016",
    "ground": "#12151c",
    "panel": "#1a1f29",
    "panel-raised": "#1f2530",
    "panel-inset": "#151a22",
    "panel-hover": "#2a303d",
    "line": "#252b38",
    "line-strong": "#343c4d",
    "text": "#f2f4f8",
    "text-soft": "#c3cad8",
    "muted": "#9aa3b5",
    "faint": "#6f788c",
    "accent": "#ff9c2a",
    "accent-text": "#ff9c2a",
    "accent-light": "#ffb45a",
    "accent-shadow": "#b86a10",
    "on-accent": "#12151c",
    "new-yaps-ink": "#1a1205",
    "ok": "#7ce38b",
    "ok-ground": "#1c2a22",
    "ok-line": "#2f5a3a",
    "danger": "#ff5c66",
    "danger-ground": "#2b1214",
    "banner": "#2e2210",
    "banner-line": "#5c4216",
    "banner-text": "#ffd08a",
    "shadow": "#0b0d12",
    "shadow-soft": "rgba(0,0,0,.35)",
    "shadow-strong": "rgba(0,0,0,.45)",
    "keycap": "#262d3a",
    "knob": "#f2f4f8",
    "glyph": "#2a2236",
    "glyph-ink": "#e7a6ff",
    "hit": "rgba(255,155,45,.28)",
    "verdict-friend": "#ffc83d",
    "verdict-friend-ink": "#2a1d00",
    "verdict-fun": "#b98cff",
    "verdict-fun-ink": "#1d0b3a",
    "verdict-neutral": "#7d8699",
    "verdict-neutral-ink": "#12151c",
    "verdict-avoid": "#ff5c66",
    "verdict-avoid-ink": "#2b0508",
}

FORMAT = 1  # "yaptracker_theme" in the file
MAX_TEXT = 64 * 1024  # theme.json, pasted text, color.ini
MAX_FILE = 20 * 1024 * 1024  # a .yaptheme with its picture
MAX_ENTRIES = 100  # files in a .yaptheme; ours has two
MAX_NAME = 40
MAX_SCHEMES = 24  # looks taken from one color.ini
SUFFIX = ".yaptheme"
PICTURES = ("picture.png", "picture.jpg", "picture.webp")
CHANNELS = ("team", "match", "group", "system", "chat")
PICTURE = {  # setting: (least, most, usual)
    "blur": (0, 50, 0),
    "brightness": (0, 200, 100),
    "contrast": (0, 200, 100),
    "saturation": (0, 200, 100),
}
CHOICES = {  # the first is the default look
    "mode": ("dark", "light"),
    "corners": ("arcade", "soft"),
    "buttons": ("arcade", "soft"),
    "headings": ("arcade", "plain"),
}
CLASSES = {  # on <html>; theme.css has their rules
    "yt-corners-soft": lambda theme: theme.corners == "soft",
    "yt-buttons-soft": lambda theme: theme.buttons == "soft",
    "yt-headings-plain": lambda theme: theme.headings == "plain",
}
SEE_THROUGH = ("night", "panel", "panel-raised", "panel-inset")  # with a picture behind them
GREYS, CLOSER = ("text-soft", "muted", "faint"), 0.35  # on a picture, this much nearer the text
PICTURES_URL = "/theme-pictures"
READABLE_TEXT, READABLE = 4.5, 3.0  # WCAG contrast: main text, everything else
REFUSED = 3.0  # main text below this on the panels: no theme
WHITE, BLACK = "#ffffff", "#000000"
_HEX = re.compile(r"#[0-9a-fA-F]{6}")
_USER_ID = re.compile(r"[a-z0-9-]{1,40}-[0-9]{1,6}")


class ThemeError(Exception):
    """Why this theme can't be used, in words for the user."""


@dataclass(frozen=True)
class Shown:
    """The finished picture: its file, and the colours of its bright and its dark parts."""

    file: str
    bright: str
    dark: str


@dataclass(frozen=True)
class Theme:
    name: str
    base: str
    accent: str
    author: str = ""
    mode: str = "dark"
    corners: str = "arcade"
    buttons: str = "arcade"
    headings: str = "arcade"
    picture: dict[str, int] = field(default_factory=lambda: {k: v[2] for k, v in PICTURE.items()})
    panel_opacity: int = 100
    colours: dict[str, str] = field(default_factory=dict)  # single --yt-<name> colours
    chat: dict[str, str] = field(default_factory=dict)  # channel colours
    id: str = ""  # "" until saved; ours, never from a file
    image: str = ""  # our copy of its picture, a file in theme_pictures.folder(); ours, too
    shown: Shown | None = None  # what the window shows of it; None: no picture

    @property
    def dark(self) -> bool:
        return self.mode == "dark"

    @property
    def built_in(self) -> bool:
        return self.id in BUILT_IN


DEFAULT_ID = "yaptracker"
BUILT_IN = {
    theme.id: theme
    for theme in (
        Theme("YapTracker", DEFAULT["ground"], DEFAULT["accent"], id=DEFAULT_ID),
        Theme(  # Void's Spotify theme, without its picture; they agreed (#981)
            "The Void", "#0a0514", "#7a6be8", author="@VoidCrowned", panel_opacity=35,
            corners="soft", buttons="soft", headings="plain", id="the-void",
        ),
        Theme(
            "Daylight", "#f0e8db", "#c2571a", mode="light", id="daylight",
            chat={"team": "#0077a8", "match": "#b35c00", "group": "#2e7d3c", "system": "#6b6f78",
                  "chat": "#5f6570"},
        ),
    )
}  # fmt: skip


# ---------- Colour maths ----------


def mix(a: str, b: str, share: float) -> str:
    """`a` with this share of `b` in it."""
    pairs = ((int(a[i : i + 2], 16), int(b[i : i + 2], 16)) for i in (1, 3, 5))
    return "#" + "".join(f"{round(x + (y - x) * share):02x}" for x, y in pairs)


def luminance(colour: str) -> float:
    def linear(c: float) -> float:
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4

    r, g, b = (linear(int(colour[i : i + 2], 16) / 255) for i in (1, 3, 5))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(a: str, b: str) -> float:
    """WCAG contrast ratio, 1 (none) to 21 (black on white)."""
    la, lb = sorted((luminance(a), luminance(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def worst(colour: str, grounds: Iterable[str]) -> float:
    return min(contrast(colour, ground) for ground in grounds)


def is_light(colour: str) -> bool:
    """Black text reads better on it than white."""
    return contrast(colour, BLACK) > contrast(colour, WHITE)


def readable(
    colour: str, grounds: list[str], limit: float = READABLE, end: str | None = None
) -> str:
    """The colour, made lighter or darker (or towards `end`) until it can be read on all of
    these."""
    end = end or max(WHITE, BLACK, key=lambda c: worst(c, grounds))
    for step in range(21):
        if worst(now := mix(colour, end, step / 20), grounds) >= limit:
            return now
    return end


# ---------- From the choices to every colour ----------

_CARDS = ("ground", "panel", "panel-raised", "panel-inset")
_PAGE = (*_CARDS, "banner", "danger-ground")
# Text and icons: how readable, and what they sit on ("picked": a line or button tinted with accent)
TEXTS: dict[str, tuple[float, tuple[str, ...]]] = {
    "text": (READABLE_TEXT, (*_PAGE, "night", "panel-hover", "picked")),
    "text-soft": (READABLE, _PAGE),
    "muted": (READABLE, (*_PAGE, "night", "keycap", "line")),
    "faint": (READABLE, (*_CARDS, "banner")),
    "accent-text": (READABLE, (*_CARDS, "banner")),
    "on-accent": (READABLE, ("accent",)),
    "new-yaps-ink": (READABLE, ("accent",)),
    "ok": (READABLE, (*_CARDS, "ok-ground")),
    "danger": (READABLE, (*_CARDS, "danger-ground")),
    "banner-text": (READABLE, (*_CARDS, "banner")),
    "glyph-ink": (READABLE, ("glyph",)),
    **{f"verdict-{v}-ink": (READABLE, (f"verdict-{v}",))
       for v in ("friend", "fun", "neutral", "avoid")},
}  # fmt: skip
WORDS = {  # in a warning
    "text": "the main text",
    "text-soft": "softer text",
    "muted": "grey text",
    "faint": "small grey text",
    "accent-text": "accent text",
    "on-accent": "text on the accent",
    "new-yaps-ink": "the new yaps button",
    "ok": "green text",
    "danger": "red text",
    "banner-text": "banner text",
    "glyph-ink": "icons in chat",
    "verdict-friend-ink": "the Bestie sticker",
    "verdict-fun-ink": "the Fun sticker",
    "verdict-neutral-ink": "the Meh sticker",
    "verdict-avoid-ink": "the Nope sticker",
}


def _rgba(colour: str, alpha: str) -> str:
    return f"rgba({','.join(str(int(colour[i : i + 2], 16)) for i in (1, 3, 5))},{alpha})"


def _worked_out(theme: Theme) -> dict[str, str]:
    """Every colour from base, accent and mode, before the text is made readable. Dark: the
    surfaces are the base with more and more white. Light: cards are lighter than the base,
    everything else is it with more and more black."""
    base, accent, dark = theme.base, theme.colours.get("accent", theme.accent), theme.dark
    ink = WHITE if dark else BLACK

    def by_mode(on_dark: float, on_light: float) -> float:
        return on_dark if dark else on_light

    panel = theme.colours.get("panel") or mix(base, WHITE, by_mode(0.05, 0.55))
    ground = theme.colours.get("ground", base)
    ok, danger, purple = DEFAULT["ok"], DEFAULT["danger"], DEFAULT["verdict-fun"]
    on_accent = max((mix(base, BLACK, by_mode(0.3, 0.92)), WHITE),
                    key=lambda c: contrast(c, accent))  # fmt: skip
    return {
        **DEFAULT,  # the verdicts: a sticker brings its own ground
        "night": mix(base, BLACK, by_mode(0.25, 0.05)),
        "ground": base,
        "panel": panel,
        "panel-raised": mix(panel, WHITE, by_mode(0.03, 0.6)),
        "panel-inset": mix(panel, ground, 0.6),
        "panel-hover": mix(panel, ink, by_mode(0.08, 0.07)),
        "line": mix(panel, ink, by_mode(0.06, 0.1)),
        "line-strong": mix(panel, ink, by_mode(0.13, 0.24)),
        "text": mix(base, ink, by_mode(0.95, 0.85)),
        "text-soft": mix(base, ink, by_mode(0.78, 0.7)),
        "muted": mix(base, ink, by_mode(0.62, 0.6)),
        "faint": mix(base, ink, by_mode(0.45, 0.52)),
        "accent": accent,
        "accent-text": accent,
        "accent-light": mix(accent, WHITE, 0.25),
        "accent-shadow": mix(accent, BLACK, 0.3),
        "on-accent": on_accent,
        "new-yaps-ink": on_accent,
        "ok": mix(ok, BLACK, by_mode(0, 0.55)),
        "ok-ground": mix(panel, ok, by_mode(0.12, 0.25)),
        "ok-line": mix(panel, ok, by_mode(0.35, 0.7)),
        "danger": mix(danger, BLACK, by_mode(0, 0.3)),
        "danger-ground": mix(panel, danger, by_mode(0.12, 0.16)),
        "banner": mix(panel, accent, by_mode(0.15, 0.16)),
        "banner-line": mix(panel, accent, by_mode(0.35, 0.5)),
        "banner-text": mix(accent, ink, by_mode(0.5, 0.35)),
        "shadow": mix(base, BLACK, by_mode(0.4, 0.25)),
        "shadow-soft": _rgba(BLACK, ".35" if dark else ".16"),
        "shadow-strong": _rgba(BLACK, ".45" if dark else ".25"),
        "keycap": mix(panel, ink, by_mode(0.06, 0.08)),
        "knob": mix(base, WHITE, 0.95) if dark else WHITE,
        "glyph": mix(panel, purple, by_mode(0.14, 0.22)),
        "hit": _rgba(accent, ".28"),
    }


def _on(colours: dict[str, str], name: str) -> list[str]:
    """What this text sits on."""
    picked = mix(colours["panel"], colours["accent"], 0.3)
    return [picked if ground == "picked" else colours[ground] for ground in TEXTS[name][1]]


def _is_default(theme: Theme) -> bool:
    mine = BUILT_IN[DEFAULT_ID]
    return (theme.base, theme.accent, theme.mode) == (mine.base, mine.accent, mine.mode)


@dataclass(frozen=True)
class Worked:
    """A theme worked out. With a picture, `page` % of the page colour lie over it, and `cards`
    is what a card looks like over its bright and its dark parts."""

    colours: dict[str, str]
    page: int
    cards: tuple[str, ...]


def work_out(theme: Theme) -> Worked:
    """Every `--yt-<name>` of this theme: worked out, with the theme's own single colours on top,
    and the text that isn't one of those made readable on what it sits on."""
    if _is_default(theme) and not theme.colours:
        colours = dict(DEFAULT)
    else:
        colours = (dict(DEFAULT) if _is_default(theme) else _worked_out(theme)) | theme.colours
        for name, (limit, _) in TEXTS.items():
            if name not in theme.colours:
                colours[name] = readable(colours[name], _on(colours, name), limit)
    if theme.shown is None:
        return Worked(colours, 0, (colours["panel"],))
    return _over_picture(theme, theme.shown, colours)


def _over_picture(theme: Theme, shown: Shown, colours: dict[str, str]) -> Worked:
    """Text stays readable on every picture (#981): the greys come nearer to the main text, then
    the page colour covers the picture more and more until text can be read right on the page.
    Cards, the rail and what lies in them only mix that with colours the text can be read on
    already, so they are fine, too, and as see-through as chosen."""
    colours = colours | {name: mix(colours[name], colours["text"], CLOSER)
                         for name in GREYS if name not in theme.colours}  # fmt: skip
    light = luminance(colours["text"]) > luminance(colours["ground"])

    def seen(page: int) -> dict[str, list[str]]:
        under = [mix(end, colours["ground"], page / 100) for end in (shown.bright, shown.dark)]
        cards = {name: [mix(end, colours[name], theme.panel_opacity / 100) for end in under]
                 for name in SEE_THROUGH}  # fmt: skip
        return {"ground": under, "picked": [mix(end, colours["accent"], 0.3) for end in under],
                **cards}  # fmt: skip

    def reads(text: str, ground: str) -> float:
        """Contrast, but light text has to be lighter than all of the picture, dark text darker:
        in between it would get lost in the mid-tones."""
        a, b = luminance(text) + 0.05, luminance(ground) + 0.05
        return a / b if light else b / a

    # a theme's own colour that can't be read on its plain cards either is no reason to go on
    enough = {name: min(TEXTS[name][0], *(reads(colours[name], g) for g in _on(colours, name)))
              for name in ("text", *GREYS)}  # fmt: skip

    def fits(page: int) -> bool:
        now = seen(page)
        return all(reads(colours[name], ground) >= limit for name, limit in enough.items()
                   for where in TEXTS[name][1] for ground in now.get(where, ()))  # fmt: skip

    page = bisect.bisect_left(range(100), True, key=fits)  # more of the page never reads worse
    now, end = seen(page), WHITE if light else BLACK
    for name, (limit, places) in TEXTS.items():  # accent, green, red, banner text
        over = [ground for where in places for ground in now.get(where, ())]
        if over and name not in theme.colours:
            colours[name] = readable(colours[name], _on(colours, name) + over, limit, end)
    return Worked(colours, page, (colours["panel"], *now["panel"]))


def derive(theme: Theme) -> dict[str, str]:
    return work_out(theme).colours


def covered(theme: Theme) -> tuple[int, int]:
    """How much of the picture is covered, in %: right on the page, and under a panel. The second
    is the chosen panel opacity unless the picture needed more for the text."""
    page = work_out(theme).page
    return page, round(100 - (100 - page) * (100 - theme.panel_opacity) / 100)


def chat_colour(theme: Theme, channel: str, usual: str) -> str:
    """The theme's colour for a channel, else the usual one, readable on this theme's panels. The
    theme's own only changes for its picture: one that can't be read anyway is its own choice."""
    now, own = work_out(theme), theme.chat.get(channel)
    if own and (theme.shown is None or contrast(own, now.colours["panel"]) < READABLE):
        return own
    if theme.shown is None:
        return readable(usual, [now.colours["panel"]])
    light = luminance(now.colours["text"]) > luminance(now.colours["ground"])
    return readable(own or usual, list(now.cards), end=WHITE if light else BLACK)


def accent_from(small: Image, theme: Theme) -> str | None:
    """A lively colour from the theme's finished picture, readable on its page and its cards.
    None: the picture has only greys."""
    found = theme_pictures.accent(theme_pictures.finish(small, theme.picture))
    colours = derive(theme)
    return found and readable(found, [colours["ground"], colours["panel"]])


def warnings(theme: Theme) -> list[str]:
    """What is hard to read because the theme says so itself; [] for a readable one."""
    if _is_default(theme) and not theme.colours:
        colours, hard = dict(DEFAULT), []
    else:
        colours = derive(theme)
        hard = [WORDS[n] for n, (limit, _) in TEXTS.items()
                if worst(colours[n], _on(colours, n)) < limit]  # fmt: skip
    hard += [f"{c.capitalize()} in chat" for c, own in theme.chat.items()
             if contrast(own, colours["panel"]) < READABLE]  # fmt: skip
    return [f"Hard to read in this theme: {', '.join(hard)}."] if hard else []


# ---------- A theme file's content ----------


def plain(text: object) -> str:
    """A name from outside as one short line: no control or direction characters."""
    if not isinstance(text, str):
        return ""
    kept = "".join(" " if c.isspace() else c for c in text[:4000]
                   if c.isspace() or unicodedata.category(c)[0] != "C")  # fmt: skip
    return " ".join(kept.split())[:MAX_NAME].strip()


def _colour(value: object, what: str) -> str:
    if not isinstance(value, str) or not _HEX.fullmatch(value):
        raise ThemeError(f"The {what} isn't a colour like #7a6be8.")
    return value.lower()


def _number(value: object, least: int, most: int, what: str) -> int:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value != value:
        raise ThemeError(f"The {what} isn't a number.")
    return round(max(least, min(most, value)))


def _part(raw: dict, key: str) -> dict:
    value = raw.get(key, {})
    if not isinstance(value, dict):
        raise ThemeError(f'The part "{key}" of this theme is broken.')
    return value


def _single(raw: dict, key: str, known: Iterable[str]) -> dict[str, str]:
    part = _part(raw, key)
    return {name: _colour(part[name], f'"{name}" colour') for name in known if name in part}


def check(raw: object, theme_id: str = "") -> Theme:
    """A theme from a file's content; only what we know gets in. ThemeError says what's wrong."""
    if not isinstance(raw, dict) or "yaptracker_theme" not in raw:
        raise ThemeError("This isn't a YapTracker theme.")
    if raw["yaptracker_theme"] != FORMAT or isinstance(raw["yaptracker_theme"], bool):
        raise ThemeError("This theme needs a newer YapTracker.")
    choices = {key: raw.get(key, allowed[0]) for key, allowed in CHOICES.items()}
    for key, value in choices.items():
        if value not in CHOICES[key]:
            raise ThemeError(f'"{key}" has to be {" or ".join(CHOICES[key])}.')
    picture = _part(raw, "picture")
    theme = Theme(
        name=plain(raw.get("name")) or "Imported theme",
        author=plain(raw.get("author")),
        base=_colour(raw.get("base"), "base colour"),
        accent=_colour(raw.get("accent"), "accent colour"),
        **choices,
        picture={key: _number(picture.get(key, usual), least, most, f'"{key}"')
                 for key, (least, most, usual) in PICTURE.items()},
        panel_opacity=_number(raw.get("panel_opacity", 100), 0, 100, "panel opacity"),
        colours=_single(raw, "colours", DEFAULT),
        chat=_single(raw, "chat", CHANNELS),
        id=theme_id,
    )  # fmt: skip
    colours = derive(theme)
    if contrast(colours["text"], colours["panel"]) < REFUSED:
        raise ThemeError("The main text can't be read on this theme's cards.")
    return theme


def as_dict(theme: Theme) -> dict:
    return {
        "yaptracker_theme": FORMAT,
        "name": theme.name,
        "author": theme.author,
        "mode": theme.mode,
        "base": theme.base,
        "accent": theme.accent,
        "picture": dict(theme.picture),
        "panel_opacity": theme.panel_opacity,
        "corners": theme.corners,
        "buttons": theme.buttons,
        "headings": theme.headings,
        "colours": dict(theme.colours),
        "chat": dict(theme.chat),
    }


def as_text(theme: Theme) -> str:
    return json.dumps(as_dict(theme), indent=2, ensure_ascii=False)


def _json(text: str) -> object:
    try:
        return json.loads(text)
    except (ValueError, RecursionError):  # RecursionError: thousands of brackets
        raise ThemeError("This text is broken or cut off. Copy it again, all of it.") from None


# ---------- Imports ----------


@dataclass(frozen=True)
class Import:
    """A theme somebody wants in, not saved yet, and what they should know about it."""

    theme: Theme
    notes: tuple[str, ...] = ()
    picture: bytes | None = None  # our copy


PICTURE_LINK = (
    "The picture is only a link. YapTracker loads nothing from the internet. "
    "Save the picture on this PC, then click Edit and pick the file."
)
PICTURE_ACCENT = (
    "The Void took its accent from a picture there. Here it is the colour saved with the theme."
)
SPOTIFY_GREEN = "#1ed760"  # The Void's accent while its "accent source" is off
LEFT_OUT = "It has parts YapTracker doesn't know. They were left out."


def read_import(data: bytes) -> list[Import]:
    """The theme in a file or a pasted text, known by its content, not its name: a .yaptheme, our
    theme.json, The Void's export or a Spicetify color.ini (one per scheme). Saves nothing."""
    if data[:4] == b"PK\x03\x04":
        return [_from_zip(data)]
    if len(data) > MAX_TEXT:
        raise ThemeError("This file is too big for a theme.")
    try:
        text = data.decode("utf-8-sig").strip()
    except UnicodeDecodeError:
        raise ThemeError("This file isn't a theme.") from None
    if not text:
        raise ThemeError("There is nothing in it.")
    if text.startswith("{"):
        raw = _json(text)
        if isinstance(raw, dict) and "voidTheme" in raw:
            return [_from_the_void(raw)]
        return [Import(check(raw), _unknown(raw))]
    return _from_color_ini(text)


def _unknown(raw: dict) -> tuple[str, ...]:
    known = set(as_dict(BUILT_IN[DEFAULT_ID]))
    parts = ((raw.get("colours", {}), DEFAULT), (raw.get("chat", {}), CHANNELS),
             (raw.get("picture", {}), PICTURE), (raw, known))  # fmt: skip
    return (LEFT_OUT,) if any(set(part) - set(names) for part, names in parts) else ()


def _from_zip(data: bytes) -> Import:
    """theme.json and the picture out of a .yaptheme, read by their names. Nothing else is
    opened, nothing is written to disk."""
    if len(data) > MAX_FILE:
        raise ThemeError("This file is too big for a theme.")
    if data.count(b"PK\x01\x02") > MAX_ENTRIES:  # before the list of files is built
        raise ThemeError("There are too many files in it for a theme.")
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as pack:
            names = set(pack.namelist())
            if "theme.json" not in names:
                raise ThemeError("There is no theme in this file.")
            text = _entry(pack, "theme.json", MAX_TEXT, "This file is too big for a theme.")
            image = next((name for name in PICTURES if name in names), None)
            picture = image and _entry(
                pack, image, theme_pictures.MAX_BYTES, theme_pictures.TOO_BIG
            )
    except ThemeError:
        raise
    except (
        Exception
    ):  # a made-up zip finds many ways to fail (an offset past the file: OverflowError)
        raise ThemeError("This file is broken. Ask for it again.") from None
    try:
        raw = _json(text.decode("utf-8-sig"))
    except UnicodeDecodeError:
        raise ThemeError("This file is broken. Ask for it again.") from None
    theme = check(raw)
    return Import(theme, _unknown(raw), picture_from(picture) if picture is not None else None)


def _entry(pack: zipfile.ZipFile, name: str, most: int, too_big: str) -> bytes:
    """One file of the zip, counted while it unpacks (the size in the header can lie)."""
    entry = pack.getinfo(name)
    # the others can unpack a lot at once, whatever we ask for
    if entry.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED):
        raise ThemeError("This file is packed in a way YapTracker can't read.")
    with pack.open(entry) as file:
        data = file.read(most + 1)
    if len(data) > most:
        raise ThemeError(too_big)
    return data


def picture_from(data: bytes) -> bytes:
    """Our copy of a picture from outside. Takes a second for a big one: not on the UI thread."""
    try:
        return theme_pictures.copy_of(data)
    except theme_pictures.PictureError as error:
        raise ThemeError(str(error)) from None


# The Void (Spicetify), its export text: what it shows for a value that is missing
_VOID = {"baseColour": "#0a0a0a", "accentColour": "#7a6be8", "panelOpacity": 35, "blur": 0,
         "brightness": 100, "contrast": 100, "saturation": 100}  # fmt: skip


def _from_the_void(raw: dict) -> Import:
    """{"voidTheme": 1, "name": ..., "settings": {...}}. Its Spotify-only settings don't matter
    here, and its picture is a link: never loaded."""
    settings = raw.get("settings")
    if raw["voidTheme"] != 1 or not isinstance(settings, dict):
        raise ThemeError("This text from The Void is broken. Export it there again.")
    get = {key: settings.get(key, usual) for key, usual in _VOID.items()}
    base = _colour(get["baseColour"], "base colour")
    # which accent The Void showed: the saved one only with "custom"
    source = settings.get("accentSource", "off")
    if source == "off":
        get["accentColour"] = SPOTIFY_GREEN
    theme = check({
        "yaptracker_theme": FORMAT,
        "name": raw.get("name"),
        "mode": "light" if is_light(base) else "dark",
        "base": base,
        "accent": get["accentColour"],
        "picture": {key: get[key] for key in PICTURE},
        "panel_opacity": 100 if settings.get("panels") == "solid" else get["panelOpacity"],
        "corners": "soft",
        "buttons": "soft",
        "headings": "plain",
    })  # fmt: skip
    link = settings.get("bgUrl") and settings.get("bgSource") != "off"
    notes = ((PICTURE_LINK,) if link else ()) + (
        (PICTURE_ACCENT,) if source in ("cover", "background") else ())  # fmt: skip
    return Import(theme, notes)


_SCHEME = re.compile(r"\[([^\]]*)\]")
_INI_COLOUR = re.compile(r"#?([0-9a-fA-F]{6})")


def _from_color_ini(text: str) -> list[Import]:
    """Spicetify's color.ini: `[scheme]`, then `key = RRGGBB`. One theme per scheme that has a
    main colour. Other values (`${xrdb:...}`) and its sidebar, which can be bright, are skipped."""
    schemes: list[tuple[str, dict[str, str]]] = []
    for line in text.splitlines():
        line = line.split(";")[0].strip()
        if scheme := _SCHEME.fullmatch(line):
            schemes.append((plain(scheme.group(1)) or "Unnamed", {}))
        elif schemes and "=" in line:
            key, value = (part.strip() for part in line.split("=", 1))
            if colour := _INI_COLOUR.fullmatch(value):
                schemes[-1][1][key.lower()] = "#" + colour.group(1).lower()
    usable = [(name, colours) for name, colours in schemes if "main" in colours]
    if not usable:
        raise ThemeError("I can't find a theme in this. A color.ini needs a main colour.")
    if len(usable) > MAX_SCHEMES:  # thousands fit in 64 KB, and each one is worked out and drawn
        raise ThemeError(f"There are too many looks in it. {MAX_SCHEMES} is the most.")
    return [_from_scheme(name, colours) for name, colours in usable]


def _from_scheme(name: str, scheme: dict[str, str]) -> Import:
    base, light = scheme["main"], is_light(scheme["main"])
    accent = scheme.get("button") or scheme.get("button-active") or BUILT_IN[DEFAULT_ID].accent
    theme = Theme(name, base, accent, mode="light" if light else "dark")
    # Its other colours were picked for Spotify's places. One that can't be read here is worked out.
    wanted = {"panel": "card", "text": "text", "muted": "subtext", "danger": "notification-error"}
    left_out = False
    for ours, theirs in wanted.items():
        if theirs not in scheme:
            continue
        tried = replace(theme, colours={**theme.colours, ours: scheme[theirs]})
        fits = is_light(scheme[theirs]) == light if ours == "panel" else not warnings(tried)
        theme, left_out = (tried, left_out) if fits else (theme, True)
    note = "Some of its colours are hard to read here. YapTracker picked close ones."
    return Import(theme, (note,) if left_out else ())


# ---------- Your themes on disk ----------

_lock = threading.RLock()  # saving and tidying up run in worker threads


def folder() -> Path:
    return paths.data_dir() / "themes"


def _slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:30].strip("-") or "theme"


def _new_file(where: Path, name: Callable[[int], str], data: bytes) -> Path:
    """Writes a file that wasn't there: the first free number, never over another one."""
    where.mkdir(parents=True, exist_ok=True)
    n = 1
    while True:
        path = where / name(n)
        try:
            with path.open("xb") as file:
                file.write(data)
            return path
        except FileExistsError:
            n += 1
        except OSError:  # a full disk: no half theme stays behind
            path.unlink(missing_ok=True)
            raise


def _read(theme_id: str) -> Theme:
    """A saved theme. The id is a pattern of ours, so config.json can't point elsewhere."""
    if not _USER_ID.fullmatch(theme_id):
        raise ThemeError("not a theme's id")
    with (folder() / f"{theme_id}.json").open("rb") as file:
        data = file.read(MAX_TEXT + 1)
    if len(data) > MAX_TEXT:
        raise ThemeError("too big")
    raw = _json(data.decode("utf-8-sig"))
    return _with_picture(check(raw, theme_id), raw)


def _with_picture(theme: Theme, raw: dict) -> Theme:
    """Its picture, as we saved it. Something is wrong with it: the theme without one. Only looks
    at the files, because this runs before the window opens."""
    image, shown = raw.get("image"), raw.get("shown")
    if not image:
        return theme
    try:
        if not theme_pictures.COPY.fullmatch(image) or not theme_pictures.whole(image):
            raise ThemeError("its picture is gone or broken")
        theme = replace(theme, image=image)  # the editor can finish it again from this one
        if not theme_pictures.FINISHED.fullmatch(shown["file"]):
            raise ThemeError("not a finished picture's name")
        if not theme_pictures.whole(shown["file"]):
            raise ThemeError("its finished picture is gone or broken")
        ends = (_colour(shown[key], key) for key in ("bright", "dark"))
        return replace(theme, shown=Shown(shown["file"], *ends))
    except Exception as error:
        log.warning("themes: %s without its picture (%s: %s)", theme.id, type(error).__name__,
                    error)  # fmt: skip
        return theme


def yours() -> list[Theme]:
    """The themes you made or imported; a broken file is skipped."""
    found = []
    for path in sorted(folder().glob("*.json")):
        try:
            found.append(_read(path.stem))
        except (ThemeError, OSError, ValueError) as error:
            log.warning("themes: %s left out: %s", path.name, error)
    return found


def all_themes() -> list[Theme]:
    return [*BUILT_IN.values(), *yours()]


def add(theme: Theme, picture: bytes | None = None) -> Theme:
    """Saves an imported theme under a name of ours. The same one twice stays one."""
    image = theme_pictures.name_of(picture) if picture else ""
    with _lock:  # two imports at once (a double click) must not both find it missing
        for known in yours():
            if replace(known, id="", shown=None) == replace(theme, id="", image=image, shown=None):
                return known
        return save(replace(theme, id=""), picture)


def save(theme: Theme, picture: bytes | None = None) -> Theme:
    """Saves a theme: over the old one if it has an id, else as a new one. `picture`: our copy.
    The filters are worked in here, once, so not on the UI thread. ThemeError or OSError: nothing
    changed."""
    theme = check(as_dict(theme), theme.id)
    with _lock:
        saved = {}
        if picture:
            image, file, bright, dark = theme_pictures.save(picture, theme.picture)
            theme = replace(theme, image=image, shown=Shown(file, bright, dark))
            saved = {"image": image, "shown": {"file": file, "bright": bright, "dark": dark}}
        data = json.dumps(as_dict(theme) | saved, indent=2, ensure_ascii=False).encode("utf-8")
        if theme.id:
            theme_pictures.write(folder() / f"{theme.id}.json", data)
        else:
            path = _new_file(folder(), lambda n: f"{_slug(theme.name)}-{n}.json", data)
            theme = replace(theme, id=path.stem)
        _forget(theme.id)
        _tidy_pictures()
    log.info("themes: %s saved", theme.id)
    return theme


def _tidy_pictures() -> None:
    """Pictures no theme names go. A broken theme file still names its own."""
    try:
        text = "".join(path.read_text(encoding="utf-8", errors="replace")
                       for path in folder().glob("*.json"))  # fmt: skip
        theme_pictures.tidy(text)
    except OSError as error:
        log.warning("themes: can't tidy the pictures: %s", error)


def export(theme: Theme, where: Path) -> Path:
    """Writes the theme as a .yaptheme, to share."""
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as pack:
        pack.writestr("theme.json", as_text(theme))
        if theme.image:
            pack.write(theme_pictures.folder() / theme.image, "picture.jpg", zipfile.ZIP_STORED)
    stem = f"theme-{_slug(theme.name)}"
    name = lambda n: f"{stem}{f'-{n}' if n > 1 else ''}{SUFFIX}"  # noqa: E731
    return _new_file(where, name, out.getvalue())


def remove(theme_id: str) -> None:
    """Deletes one of your themes. The active one: back to the default look."""
    if not _USER_ID.fullmatch(theme_id):
        return
    with _lock:
        (folder() / f"{theme_id}.json").unlink(missing_ok=True)
        _tidy_pictures()
    log.info("themes: %s removed", theme_id)
    if config.theme() == theme_id:
        use(DEFAULT_ID)


# ---------- The active theme ----------

_active: tuple[Path, str, Theme] | None = None  # read from disk once


def _forget(theme_id: str) -> None:
    """The active theme's file was written again."""
    global _active
    if _active is not None and _active[1] == theme_id:
        _active = None


def use(theme_id: str) -> Theme:
    global _active
    config.save_theme("" if theme_id == DEFAULT_ID else theme_id)
    _active = None
    log.info("themes: %s is on", theme_id)
    return active()


def active() -> Theme:
    """The theme that is on. Whatever is wrong with it, the window opens: with the default."""
    global _active
    theme_id = DEFAULT_ID
    try:
        theme_id = config.theme() or DEFAULT_ID
        if _active is not None and _active[:2] == (folder(), theme_id):
            return _active[2]
        theme = BUILT_IN.get(theme_id) or _read(theme_id)
    except Exception as error:
        log.warning("themes: %r can't be used (%s: %s), so it's the default look", theme_id,
                    type(error).__name__, error)  # fmt: skip
        theme = BUILT_IN[DEFAULT_ID]
    _active = (folder(), theme_id, theme)
    return theme


def colour(name: str) -> str:
    """The active theme's value of `--yt-<name>`."""
    return derive(active())[name]


# ---------- To the page ----------

STYLE_ID = "yt-theme"  # the <style> with the theme's variables


def css(theme: Theme) -> str:
    """The theme as variables; `html:root` wins over theme.css whatever loads first."""
    now = work_out(theme)
    root = "html:root {" + "".join(f" --yt-{k}: {v};" for k, v in now.colours.items()) + " }"
    return root + (_picture_css(theme, now) if theme.shown else "")


def _picture_css(theme: Theme, now: Worked) -> str:
    """The finished picture behind the app frame. Only the frame's own surfaces are see-through:
    dialogs, menus, tooltips and the Saved bar are outside of it. The game runs next to this, so
    never a backdrop-filter, a CSS filter or an animation here (tests/test_theme_pictures.py)."""
    glass = "".join(f" --yt-{name}: {_rgba(now.colours[name], f'{theme.panel_opacity / 100:g}')};"
                    for name in SEE_THROUGH)  # fmt: skip
    page = _rgba(now.colours["ground"], f"{now.page / 100:g}")
    return (
        f"\n.yt-app {{ isolation: isolate;{glass} }}"
        "\n.yt-app::before { content: ''; position: fixed; inset: 0; z-index: -1; "
        f"background: linear-gradient({page}, {page}), "
        f"url('{PICTURES_URL}/{theme.shown.file}') center / cover no-repeat; }}"
    )


def class_js(theme: Theme) -> str:
    """The theme's other choices as classes on <html>."""
    return "".join(
        f"document.documentElement.classList.toggle('{name}', {str(on(theme)).lower()});"
        for name, on in CLASSES.items()
    )


def js(theme: Theme, styles: str) -> str:
    """The theme for a page that is already open, no restart needed. `styles`: the new content of
    its <style>. Quasar's colours sit on <body>, and setDark is NiceGUI's."""
    colours = derive(theme)
    quasar = {"primary": colours["accent"], "dark": colours["ground"],
              "dark-page": colours["night"]}  # fmt: skip
    sets = "".join(f"document.body.style.setProperty('--q-{k}', '{v}');" for k, v in quasar.items())
    return (
        f"(() => {{ document.getElementById('{STYLE_ID}').textContent = {json.dumps(styles)};"
        f"{class_js(theme)}{sets}setDark({str(theme.dark).lower()}); }})()"
    )
