"""The window's theme (#981): the default look's colours, the one place Python code takes them from.

The page gets them from the first block of ui/static/theme.css, as `--yt-<name>`;
tests/test_theme_colours.py keeps the two the same. The chat colours are the user's own
(chat_colours.py). No UI code in here.
"""

MODE = "dark"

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


def colour(name: str) -> str:
    """The theme's value of `--yt-<name>`."""
    return DEFAULT[name]
