"""Themes (#981): every UI colour is a `--yt-*` variable, so a theme can change it. A new fixed
colour in the UI's CSS, scripts or Python fails here."""

import ast
import re
from pathlib import Path

import pytest

from yaptracker import app, chat_colours, themes
from yaptracker.ui import components, icons

SRC = Path(app.__file__).parent
STATIC = SRC / "ui" / "static"
THEME = STATIC / "theme.css"

# Fixed on purpose: file -> why. Silly Lab drawings (silly/) and the share pictures Pillow draws
# (snaps, clips, receipts, YAPPED's card) are outside ui/, so they aren't looked at at all.
EXCEPTIONS = {
    "yapped.css": "YAPPED looks the same under every theme",
    "yapped.js": "YAPPED's confetti",
}
# YAPPED's banner on Live: its own look, these three rules of theme.css and no other
YAPPED_BANNER = (".yt-yapped-ready {", ".yt-yapped-ready-title {", ".yt-yapped-ready .yt-hint {")
ROOT_BLOCKS = (":root, .yt-pinned {", ":root {")  # where the variables are defined

HEX = r"(?<![&\w])#(?:[0-9a-fA-F]{8}|[0-9a-fA-F]{6}|[0-9a-fA-F]{3,4})(?![\w-])"
FUNCTION = r"\b(?:(?:rgb|hsl)a?|hwb|lab|lch|oklab|oklch|color)\("
# the colour names somebody would really type; "white-space", or a word in a text, is no colour
NAMES = (
    "white|black|red|green|blue|yellow|orange|purple|pink|gold|silver|gr[ae]y|brown|cyan|magenta|"
    "lime|navy|teal|maroon|olive|aqua|fuchsia|violet|indigo|crimson|tomato|coral|salmon|khaki"
)
NAMED = rf"(?<![\w.-])(?:{NAMES})(?![\w-])"
IN_CSS = re.compile(rf"{HEX}|{FUNCTION}|{NAMED}")
_PAINT = r"(?:color|background|fill|stroke|border[a-z-]*|shadow)"
# in Python also Quasar's and Tailwind's colour classes and props: "text-white", "color=orange"
IN_PYTHON = re.compile(
    rf"{HEX}|{FUNCTION}|{_PAINT}\s*[:=][^;>]*?\b(?:{NAMES})(?![\w-])"
    rf"|\b(?:text|bg|border)-(?:{NAMES})\b"
)


def css_colours(css: str) -> list[str]:
    """Fixed colours in a stylesheet, but for the `:root` blocks that define the variables."""
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    for start in ROOT_BLOCKS:
        css = re.sub(rf"^{re.escape(start)}[^}}]*\}}", "", css, flags=re.M)
    lines = [line for line in css.splitlines() if not line.strip().startswith(YAPPED_BANNER)]
    return [m.group() for line in lines for m in IN_CSS.finditer(line)]


def js_colours(js: str) -> list[str]:
    return [m.group() for m in IN_PYTHON.finditer(re.sub(r"//.*|/\*.*?\*/", "", js))]


def python_colours(code: str) -> list[str]:
    """Fixed colours in the strings (f-strings too), not in comments and docstrings (#123)."""
    tree = ast.parse(code)
    docs = {id(node.value) for node in ast.walk(tree) if isinstance(node, ast.Expr)}
    return [
        m.group()
        for node in ast.walk(tree)
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in docs
        # an issue number in a text, "(#649)", is no colour
        for m in IN_PYTHON.finditer(re.sub(r"\(#\d+\)", "", node.value))
    ]


def fixed(path: Path) -> list[str]:
    find = {".css": css_colours, ".js": js_colours, ".py": python_colours}[path.suffix]
    return find(path.read_text(encoding="utf-8"))


def variables(css: str, selector: str) -> dict[str, str]:
    """The variables of this rule's first block, without their `--yt-`."""
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    block = re.search(rf"^{re.escape(selector)} \{{([^}}]*)\}}", css, re.M).group(1)
    return dict(re.findall(r"--yt-([\w-]+):\s*([^;]+);", block))


FILES = [*STATIC.glob("*.css"), *STATIC.glob("*.js"), *(SRC / "ui").glob("*.py"),
         SRC / "icons.py", SRC / "app.py"]  # fmt: skip


@pytest.mark.parametrize("path", FILES, ids=lambda p: p.name)
def test_no_fixed_colour_in_the_ui(path: Path):
    if path.name in EXCEPTIONS:
        assert fixed(path), f"{path.name} has no fixed colour any more: drop its exception"
        return
    assert fixed(path) == [], "use a --yt-* variable (theme.css and themes.py)"


def test_the_search_finds_colours_and_nothing_else():
    assert css_colours(".a { color: #FFF; background: linear-gradient(#0b0d12, white); }") == [
        "#FFF", "#0b0d12", "white"]  # fmt: skip
    assert len(css_colours(".a { border: 1px solid black; box-shadow: 0 0 rgba(0,0,0,.4) }")) == 2
    assert css_colours(":root { --yt-a: #ffffff; }\n.a { white-space: nowrap; } /* #abc */") == []
    assert python_colours('f\'<rect x="{x}" fill="#ff9c2a"/>\'') == ["#ff9c2a"]
    assert python_colours("a.style('color: rgb(1, 2, 3)')") == ["rgb("]
    assert python_colours("a.style('background: white')") == ["background: white"]
    assert css_colours(".a { border: 1px solid red; color: oklch(70% .2 40); }") == [
        "red",
        "oklch(",
    ]
    assert css_colours(":root.x { color: #fff; }\n.yt-yapped-ready-new { color: #fff; }") == [
        "#fff", "#fff"]  # fmt: skip
    assert python_colours("a.classes('text-white')") == ["text-white"]
    assert python_colours("a.props('color=orange')") == ["color=orange"]
    assert python_colours('"""Doc (#401)."""\na = "black"  # #402\nb = "&#8592; hint (#649)"') == []


def test_python_and_the_page_have_the_same_colours():
    css = THEME.read_text(encoding="utf-8")
    assert variables(css, ":root, .yt-pinned") == themes.DEFAULT
    assert variables(css, ":root") == chat_colours.DEFAULTS


def test_every_variable_in_use_exists():
    css = THEME.read_text(encoding="utf-8")
    code = "".join(p.read_text(encoding="utf-8") for p in (*FILES, *(SRC / "silly").glob("*.py")))
    known = set(re.findall(r"--yt-([\w-]+)\s*:", css)) | {"dash"}  # calibrate's own
    assert set(re.findall(r"var\(--yt-([\w-]+)\)", code)) <= known


def test_yapped_is_pinned():
    """A theme sets the variables on <html>; YAPPED sets them back on itself. The chat colours
    are pinned by chat_colours.css: the user's own, never a theme's."""
    show = (SRC / "ui" / "yapped_show.py").read_text(encoding="utf-8")
    banner = (SRC / "ui" / "yapped_entry.py").read_text(encoding="utf-8")
    assert "yp-stage yt-pinned" in show and "yt-yapped-ready yt-pinned" in banner
    css = re.sub(r"/\*.*?\*/", "", THEME.read_text(encoding="utf-8"), flags=re.S)
    everywhere = re.findall(r"^:root, \.yt-pinned \{([^}]*)\}", css, re.M)
    pinned = set(re.findall(r"--yt-([\w-]+):", "".join(everywhere)))
    on_root = set(re.findall(r"--yt-([\w-]+):", "".join(re.findall(r"^:root[^{]*\{([^}]*)\}",
                                                                   css, re.M))))  # fmt: skip
    assert on_root - pinned == set(chat_colours.DEFAULTS)
    assert {"display", "display-style", "display-case"} <= pinned
    for rule in re.findall(r"^\s*(html\.yt-(?:buttons|headings)[^{]*)\{", css, re.M):
        if rule.strip() == "html.yt-headings-plain":  # only variables, pinned like the others
            continue
        assert ":not(.yt-pinned *)" in rule


def test_every_heading_can_be_plain():
    css = re.sub(r"/\*.*?\*/", "", THEME.read_text(encoding="utf-8"), flags=re.S)
    plain = re.search(r"html\.yt-headings-plain :is\(([^)]*)\)", css).group(1).split(", ")
    display = re.findall(r"^\s*(\.[\w-]+) \{[^}]*var\(--yt-display\)", css, re.M)
    assert sorted(plain) == sorted({s for s in display if not s.startswith(".yt-yapped-ready")})


def test_the_logo_and_the_chili_take_the_themes_colours():
    assert 'stroke="var(--yt-on-accent)"' in icons.LOGO
    assert "var(--yt-ok)" in components.CHILI and "var(--yt-danger)" in components.CHILI
