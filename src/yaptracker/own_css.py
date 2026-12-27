"""My own CSS (#981): `data/themes/custom.css`, an experimental switch in Settings, off by default.
It is never part of a theme: themes.py doesn't know the file. The page's side: ui/own_css.py.

A new look is only on trial until you say Keep: that isn't saved, so whatever happens (no answer,
a crash, YapTracker closed) it is off again. What was kept is saved with the version of
YapTracker and of the file, and any other pair is looked at before it counts as fine.
"""

import hashlib
import logging
from dataclasses import dataclass
from pathlib import Path

from yaptracker import __version__, config, themes

log = logging.getLogger(__name__)

MAX_BYTES = 256 * 1024
KEEP_S = 15.0  # no answer to "Keep this look?" for this long: off
# `html:root`, not `:root`: the theme's own rule is written that way and would win.
STARTER = """/* Your own CSS for YapTracker. It comes after the theme. Save it and it shows at once.
   Use html:root, or the theme wins. The full list is in docs/themes.md on GitHub.

   Colours: --yt-ground (page), --yt-panel (cards), --yt-text, --yt-muted (small text),
   --yt-accent (buttons), --yt-accent-text (words in the accent colour).
   Shapes: --yt-radius-card, --yt-radius-control.

   Class names can change with any update. Nothing from the internet loads.
   Can't use the window any more? Empty this file and save it. */

/* An example. Take the comment marks away to try it.
html:root {
  --yt-accent: #7a6be8;
  --yt-radius-card: 6px;
}
*/
"""
TOO_BIG = "custom.css is too big, so it isn't loaded. 256 KB is the most."
NOT_TEXT = "custom.css can't be read, so it isn't loaded. Save it as UTF-8 text."
NO_CSS = "YapTracker was started with --no-css, so your own CSS is off."
MISSING = "There is no custom.css, so nothing is loaded."


@dataclass(frozen=True)
class Css:
    """The file as it is now. `version` is "" when there is nothing to load, `problem` says why."""

    data: bytes = b""
    version: str = ""
    problem: str = ""


def file() -> Path:
    return themes.folder() / "custom.css"


_seen: tuple[Path, int, int] | None = None  # the file as last read: it, its time, its size
_css = Css()
_trial: object | None = None  # a look nobody said Keep to yet


def css() -> Css:
    """The file, read again only when it changed. Never raises. Busy (an editor is saving it):
    what was there before, and the next look tries again."""
    global _seen, _css
    path = file()
    try:
        stat = path.stat()
        now = (path, stat.st_mtime_ns, stat.st_size)
        if now != _seen:
            _css, _seen = _read(path), now
            log.info("own css: %s", _css.problem or f"{len(_css.data)} bytes read")
    except FileNotFoundError:
        _css, _seen = Css(problem=MISSING), None
    except Exception as error:  # whatever it is, the window opens
        if _seen is None or _seen[0] != path:
            _css, _seen = Css(problem=NOT_TEXT), None
        log.debug("own css: can't read it right now: %s", error)
    return _css


def _read(path: Path) -> Css:
    with path.open("rb") as stream:
        data = stream.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        return Css(problem=TOO_BIG)
    try:
        data.decode("utf-8")
    except UnicodeDecodeError:
        return Css(problem=NOT_TEXT)
    return Css(data, hashlib.sha256(data).hexdigest()[:16])


def make_starter() -> None:
    """The first time: a file to start from. Never over one that is there."""
    try:
        file().parent.mkdir(parents=True, exist_ok=True)
        with file().open("x", encoding="utf-8", newline="\n") as stream:
            stream.write(STARTER)
    except FileExistsError:
        pass
    except OSError as error:  # said in Settings: there is no file
        log.warning("own css: can't write the first file: %s", error)


# ---------- On and off ----------


def is_on() -> bool:
    return _trial is not None or config.own_css().get("on") is True


def asking() -> bool:
    """On, and nobody said Keep yet."""
    return _trial is not None


def why_off() -> str:
    """Why YapTracker switched it off itself, for Settings; "" when you did."""
    why = config.own_css().get("why")
    return why if isinstance(why, str) and not is_on() else ""


def try_it() -> object:
    """On, until `keep` or `off`. Returns the trial, for `end_trial`."""
    global _trial
    make_starter()
    config.save_own_css({"on": False})
    _trial = object()
    log.info("own css: on, waiting for Keep")
    return _trial


def keep(shown: str) -> None:
    """`shown`: the version of the file you said it to."""
    global _trial
    if _trial is not None:
        _trial = None
        # written once: saved over since, and the new one is still to be looked at
        config.save_own_css({"on": True, **(_pair() if shown == css().version else {})})
        log.info("own css: kept")


def end_trial(trial: object) -> bool:
    """The time is up. False: it was answered, or another trial runs."""
    if trial is not _trial:
        return False
    off(f"No answer in {KEEP_S:g} seconds, so I switched your own CSS off.")
    return True


def off(why: str = "") -> None:
    global _trial
    _trial = None
    config.save_own_css({"on": False, "why": why})
    log.info("own css: off. %s", why)


def _pair() -> dict[str, str]:
    return {"version": __version__, "css": css().version}


def unchecked() -> str:
    """The version of the CSS that has to be looked at: the file or YapTracker is another one than
    the last time all was visible. "" is nothing to do."""
    saved = config.own_css()
    if asking() or saved.get("on") is not True or not css().version:
        return ""
    now = _pair()
    return "" if all(saved.get(k) == v for k, v in now.items()) else now["css"]


def fine(version: str) -> None:
    """You kept this version of the file, or all is still visible with it: not looked at again
    until something changes. Saved over since: the new one is still to be looked at."""
    if version == css().version:
        config.save_own_css({"on": True, **_pair()})
