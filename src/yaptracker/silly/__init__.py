"""Silly Lab (#901): small experimental features, each behind its own switch in Settings →
Experimental, all off by default.

One feature = one module in this folder with a `FEATURE = Feature(...)`. Nothing else to edit:
`features()` finds every module here (names starting with "_" are the lab's own parts).

    from yaptracker.silly import Feature

    def build(lab):                     # called once, inside the feature's own tile
        words = ui.label()
        def tick():                     # once a second while Live is open; None: no ticks
            words.set_text(f"{len(lab.messages)} yaps")
        return tick

    # nothing to show and nothing to press right now? lab.sleep(True, "no yaps yet."): the tile is
    # one thin row under the others until lab.sleep(False). Call it in every tick, it's cheap.

    FEATURE = Feature("yap_count", "Yap count", "Counts the yaps of this match.", build)

A feature may bring one tab of its own (#970): `page=Page("Diary", ICON, read)`. The menu shows
it while the feature is on, and `read(lab)` draws it when it is opened.

Rules (docs/ui.md → Silly Lab): off means off, read-only database, own state only through
`lab.state`, no network but `lab.ai`, and a feature that raises is switched off (_lab.py).
"""

import functools
import importlib
import logging
import pkgutil
from collections.abc import Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from yaptracker.silly._lab import Lab

log = logging.getLogger(__name__)

Tick = Callable[[], None]


@dataclass(frozen=True)
class Page:
    """A feature's own tab in the menu, there only while the feature is on."""

    label: str  # the menu item's name: plain
    icon: str  # an SVG drawn like those in ui/icons.py, never an emoji
    render: "Callable[[Lab], None]"  # draws the tab when it is opened; click handlers: lab.safe


@dataclass(frozen=True)
class Feature:
    id: str  # as the module, also its key in config.json and its file in data/silly/
    title: str  # may be silly
    hint: str  # plain and short (#649); an AI feature says here what is sent
    build: "Callable[[Lab], Tick | None]"
    ai: bool = False  # uses the OpenRouter key; without one its house version runs
    wide: bool = True  # False: half the lab area's width
    order: int = 50  # lower = further up: what helps in a match first
    css: str = ""  # there only while the feature is on; class names start with "yt-silly-<id>"
    page: Page | None = None  # its own tab in the menu


@functools.cache
def features() -> tuple[Feature, ...]:
    """Every feature, in the order Live and Settings show them. A module that can't be
    imported is logged and left out: it must not take the others along."""
    found = []
    for name in modules():
        if name.startswith("_"):
            continue
        try:
            found.append(importlib.import_module(f"{__name__}.{name}").FEATURE)
        except Exception:
            log.exception("silly: %s can't be loaded", name)
    return tuple(sorted(found, key=lambda f: (f.order, f.id)))


def modules() -> list[str]:
    """The modules in this folder, in the built app too (PyInstaller's pkgutil hook; the smoke
    test proves it there)."""
    return sorted(info.name for info in pkgutil.iter_modules(__path__))
