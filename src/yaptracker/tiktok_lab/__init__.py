"""TikTok Lab (#1064): experimental videos YapTracker makes by itself from an evening, each
idea behind its own switch in Settings → TikTok Lab, all off by default.

One idea = one module in this folder with an `IDEA = Idea(...)`. Nothing else to edit: `ideas()`
finds every module here (names starting with "_" are the lab's own parts).

An idea works in two steps, because a voice's length is only known once it has spoken:

    def plan(night, pick):              # the evening, read-only; pick: 0, then 1 for "Another one"
        lines = night.lines()
        if len(lines) < 3:
            return None                 # not enough tonight
        says = (Say("my Overwatch chat, read out"), *(Say(l.text, VOICE) for l in lines[:3]))
        return Plan(HOOK, CAPTION, says, film)

    def film(takes):                    # one Take per Say: how long it lasts, and its sound
        ...                             # lay everything out along those lengths
        return Film(frames, mix)        # clip.Frames and a video_sound.Mix

Rules (docs/ui.md → TikTok Lab):
- Lines come from `night` only: it leaves out what may never be in a video (names, flagged and
  deleted lines, Nope players, lines about the result or how somebody played).
- What a voice says is always made from what the picture shows (`Say.shown`), never a text of
  its own.
- The lab draws the footer ("AI voice" whenever a voice sounds, "AI video" when an AI clip
  plays, "AI video and voice" for both), makes the voices in a process
  of its own, never while Overwatch runs, and an idea that raises is switched off.
- No network but `night.ai` (the Silly Lab's door), no database writes, own state only through
  `_state`.
"""

import functools
import importlib
import logging
import pkgutil
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    import numpy as np

    from yaptracker.clip import Frames
    from yaptracker.tiktok_lab._night import Night
    from yaptracker.video_sound import Mix

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Voice:
    """A voice for videos, made on the PC from the ten plain ones: one of them, or two blended,
    the pitch moved, an effect on top. Our own: no real person and no hero is imitated."""

    name: str
    mix: tuple[tuple[int, float], ...]  # (plain voice 0-9, how much of it)
    pitch: float = 1.0  # above 1: higher
    speed: float = 1.0
    effect: str = ""  # one of voice.characters' effects
    seed: int = 0  # the same line always sounds the same


# The slug's own voice (#1064, Marv and Void 2026-12-29: the sample's voice stays). It never
# depends on the Read chat aloud settings. tests/test_tiktok_lab.py holds these numbers.
SLUG = Voice("Slug", ((4, 0.6), (2, 0.4)), pitch=1.12, speed=0.92, seed=0)


def plain(number: int) -> Voice:
    """One of the ten plain voices (0-4 higher, 5-9 lower)."""
    return Voice(f"Voice {number % 10 + 1}", ((number % 10, 1.0),))


def character(number: int) -> Voice:
    """One of Read chat aloud's characters (10-16) as a video voice; a plain one otherwise."""
    from yaptracker.voice import characters

    made = characters.of(number)
    if made is None:
        return plain(number)
    return Voice(made.name, made.mix, made.pitch, made.speed, made.effect)


@dataclass(frozen=True)
class Say:
    """Something the video shows and, with a voice, says. The spoken words are made from
    `shown` (shorthand spelled out, "helloooo" said as "hello"), so nothing is said that
    isn't on screen."""

    shown: str
    voice: Voice | None = None  # None: shown only (a card, a table flip)
    lang: str = "en"


@dataclass(frozen=True)
class Take:
    """One Say as it came out: how long it lasts, and its sound (44.1 kHz), or None when it
    is shown only, the voice isn't downloaded or the video has no sound."""

    seconds: float
    sound: "np.ndarray | None" = None


@dataclass(frozen=True)
class Film:
    frames: "Frames"
    mix: "Mix | None" = None  # voices as "voice", the rest as "music" and "effect"
    ai_credit: str = ""  # set when an AI clip plays in it: says so as the caption's last line


@dataclass(frozen=True)
class Plan:
    hook: str  # on the first frame; says what this is and has Overwatch in it
    caption: str  # under the video on TikTok; hashtags are added
    says: tuple[Say, ...]
    film: Callable[[Sequence[Take]], Film]
    shown: tuple[
        str, ...
    ] = ()  # every other text the picture shows (titles, maps, names of nights)
    score: float = 1.0  # how good tonight's material is: the evening's draft takes the best
    mood: str = "chaotic"  # for sound ideas, as tiktok.py knows them
    # The slow part (an AI answer), done only when the video is really made, never when the
    # evening's ideas are compared: gives the plan to use instead of this one.
    finish: "Callable[[], Plan] | None" = None
    # Texts of `shown` and `says` that are the idea's own words and no chat ("Little gremlin",
    # a character of the app): not read as a player's name when somebody happens to be called
    # like that. Only what the first plan says counts, never what a finished one adds.
    house: tuple[str, ...] = ()


@dataclass(frozen=True)
class Idea:
    id: str  # as the module; also its key in config.json and in a draft's folder name
    title: str
    hint: str  # plain and short; an AI idea says here what is sent
    plan: "Callable[[Night, int], Plan | None]"
    nothing: str = "Not enough for this one tonight."  # shown when `plan` gives None
    ai: bool = False  # may ask the AI (through night.ai); without a key its house version runs
    order: int = 50
    more: Callable[[Any], None] | None = None  # draws its own choices under More (ui given)
    # It shows who typed a line (`Line.label`), so the tab's Names choice changes its videos.
    # The slug doesn't: she has her own nicknames for everybody.
    labels: bool = True


@functools.cache
def ideas() -> tuple[Idea, ...]:
    """Every idea, in the order Settings and the tab show them. A module that can't be imported
    is logged and left out."""
    found = []
    for name in modules():
        if name.startswith("_"):
            continue
        try:
            found.append(importlib.import_module(f"{__name__}.{name}").IDEA)
        except Exception:
            log.exception("tiktok lab: %s can't be loaded", name)
    return tuple(sorted(found, key=lambda idea: (idea.order, idea.id)))


def modules() -> list[str]:
    """The modules in this folder, in the built app too (the smoke test proves it there)."""
    return sorted(info.name for info in pkgutil.iter_modules(__path__))
