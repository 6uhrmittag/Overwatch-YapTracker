"""Chat colours (#401): the colour of each channel in Live, transcripts, search and yap snaps.

Overwatch's own defaults, so YapTracker looks like the chat box people know, and changeable in
Settings, because players pick their own chat colours in Overwatch. System lines stay grey by
default (Marv: Overwatch's yellow is too bright here); "Chat" is a line no channel was found for.

Two answers since themes (#981): `window` is what the window shows (yours, else the theme's),
`current` is what yap snaps, clips and YAPPED show (yours, else Overwatch's), under any theme.
"""

import re

from yaptracker import config, themes

DEFAULTS = {
    "team": "#00c1ff",
    "match": "#fd8d00",
    "group": "#7ce38b",
    "system": "#8a93a6",
    "chat": "#9aa3b5",
}
NAMES = {"team": "Team", "match": "Match", "group": "Group", "system": "System", "chat": "Chat"}
READABLE = themes.READABLE  # WCAG contrast for bold text: below it, a colour is hard to read
_HEX = re.compile(r"^#[0-9a-f]{6}$")


def valid(colour: object) -> bool:
    return isinstance(colour, str) and bool(_HEX.match(colour.lower()))


def picked() -> dict[str, str]:
    """The colours you picked yourself. Saved ones equal to the default don't count: one change
    used to save all five (#981)."""
    saved = config.chat_colours()
    return {k: saved[k].lower() for k, v in DEFAULTS.items()
            if valid(saved.get(k)) and saved[k].lower() != v}  # fmt: skip


def current() -> dict[str, str]:
    """Every channel's colour in snaps, clips and YAPPED: yours, else Overwatch's default."""
    return {**DEFAULTS, **picked()}


def window(theme: themes.Theme | None = None) -> dict[str, str]:
    """Every channel's colour in the window: yours, else the theme's, else the default. `theme`:
    not the active one but one you are changing."""
    theme = theme or themes.active()
    return {k: themes.chat_colour(theme, k, v) for k, v in DEFAULTS.items()} | picked()


def save(channel: str, colour: str) -> dict[str, str]:
    """Returns the window's colours."""
    mine = {**picked(), channel: colour.lower()}
    config.save_chat_colours({k: v for k, v in mine.items() if v != DEFAULTS[k]})
    return window()


def reset() -> dict[str, str]:
    config.save_chat_colours({})
    return window()


def readable(colour: str) -> bool:
    """Readable on the active theme's cards, where the lines sit."""
    return themes.worst(colour, themes.work_out(themes.active()).cards) >= READABLE


def css(theme: themes.Theme | None = None) -> str:
    """The colours as variables; `html:root` wins over theme.css whatever loads first. YAPPED
    (.yt-pinned) gets its own, without the theme's."""
    return "\n".join(
        f"{where} {{" + "".join(f" --yt-{k}: {v};" for k, v in colours.items()) + " }"
        for where, colours in (("html:root", window(theme)), (".yt-pinned", current()))
    )
