"""The TikTok Lab's switches and small state (#1064). Switches live in config.json under
"tiktok_lab"; nothing here starts anything."""

import logging
import threading

from yaptracker import config
from yaptracker.tiktok_lab import Idea, ideas

log = logging.getLogger(__name__)

CRASHED = "It crashed, so I switched it off. The reason is in the log."
SOUNDS = {"all": "Voice and music", "voice": "Voice only", "none": "No sound"}
_version = [0]  # up with every switch: the menu and an open tab look again
_switching = threading.Lock()


def version() -> int:
    return _version[0]


def _saved() -> dict:
    return config.tiktok_lab()


def _ids(key: str) -> set[str]:
    saved = _saved().get(key)
    return {i for i in saved if isinstance(i, str)} if isinstance(saved, list) else set()


def on() -> set[str]:
    return _ids("on")


def crashed_ids() -> set[str]:
    return _ids("crashed")


def active() -> list[Idea]:
    now = on()
    return [idea for idea in ideas() if idea.id in now] if now else []


def by_id(idea_id: str) -> Idea | None:
    return next((idea for idea in ideas() if idea.id == idea_id), None)


def switch(idea_id: str, now_on: bool, crashed: bool = False) -> None:
    with _switching:  # two videos can crash at the same time (#1111)
        now, broken = on(), crashed_ids()
        (now.add if now_on else now.discard)(idea_id)
        (broken.add if crashed else broken.discard)(idea_id)
        config.save_tiktok_lab({"on": sorted(now), "crashed": sorted(broken)})
        _version[0] += 1


NAMES = ("hidden", "names", "heroes")
_names = ["hidden"]  # the tab's Names choice (#1110): never saved, hidden at every start


def names() -> str:
    return _names[0]


def pick_names(choice: str) -> None:
    _names[0] = choice if choice in NAMES else "hidden"


def all_off() -> None:
    """Every idea off, and "Draft after the evening" with them."""
    _names[0] = "hidden"
    config.save_tiktok_lab({"on": [], "evening": False})
    _version[0] += 1


def crashed(idea: Idea) -> None:
    """Call inside `except`."""
    log.exception("tiktok lab: %s crashed and is off now", idea.id)
    switch(idea.id, False, crashed=True)


def evening() -> bool:
    """ "Draft after the evening"; off by default."""
    return _saved().get("evening") is True


def switch_evening(now_on: bool) -> None:
    config.save_tiktok_lab({"evening": bool(now_on)})
    _version[0] += 1


def sound() -> str:
    saved = _saved().get("sound")
    return saved if saved in SOUNDS else "all"


def save_sound(choice: str) -> None:
    if choice in SOUNDS:
        config.save_tiktok_lab({"sound": choice})


def choice(key: str, default: str = "") -> str:
    """An idea's own remembered pick (e.g. the slug's voice)."""
    picks = _saved().get("choices")
    value = picks.get(key) if isinstance(picks, dict) else None
    return value if isinstance(value, str) else default


def save_choice(key: str, value: str) -> None:
    picks = _saved().get("choices")
    config.save_tiktok_lab({"choices": {**(picks if isinstance(picks, dict) else {}), key: value}})


def last_idea() -> str:
    return str(_saved().get("last_idea") or "")


def save_last_idea(idea_id: str) -> None:
    config.save_tiktok_lab({"last_idea": idea_id})
