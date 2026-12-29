"""User settings in data/config.json. Only what the user changed is stored; the rest is defaults."""

import copy
import json
import logging
import os
import threading
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass
from math import gcd
from pathlib import Path

from yaptracker import __version__, paths
from yaptracker import reading_mode as modes
from yaptracker.capture.changes import ChangeDetector
from yaptracker.capture.source import Region, RelativeRegion, default_chat_region
from yaptracker.identity import Identity
from yaptracker.ocr import engine as ocr

log = logging.getLogger(__name__)

# Each config file is read from disk once and then kept in memory (#451). On Windows a file
# can't be read while another thread replaces it, nor replaced while it's open, and the capture
# thread asks for settings several times a second. Only saves touch the disk after the first read.
_lock = threading.RLock()  # guards _cache; held on the disk only for the first read
_write_lock = threading.Lock()  # one save on disk at a time
_cache: dict[Path, dict] = {}
RETRY_WAITS_S = (0.05, 0.1, 0.2, 0.4)  # between tries when the file is busy (PermissionError)
_save_failing = False  # logged once per run of failed saves
broken: Path | None = None  # a config.json that wasn't JSON, kept under this name (#456)


def _retry(action: Callable):
    for wait in (*RETRY_WAITS_S, None):
        try:
            return action()
        except PermissionError:
            if wait is None:
                raise
            time.sleep(wait)


def _read(path: Path) -> dict:
    """The saved settings. A file that isn't JSON (half-written at a power cut or on a full
    disk, #456) is kept as config.broken-<time>.json and YapTracker starts with the defaults."""
    global broken
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            return data
        raise ValueError(f"not settings: {type(data).__name__}")
    except ValueError as error:
        stamp, n = time.strftime("%Y%m%d-%H%M%S"), 0
        kept = path.with_name(f"{path.stem}.broken-{stamp}.json")
        while kept.exists():  # never over an earlier one
            n += 1
            kept = path.with_name(f"{path.stem}.broken-{stamp}-{n}.json")
        try:
            path.replace(kept)
        except OSError as busy:  # open in an editor: the next save writes over it, so be it
            log.warning("settings: %s was broken (%s) and can't be moved aside (%s); starting "
                        "with the defaults", path.name, error, busy)  # fmt: skip
            broken = path
            return {}
        log.warning("settings: %s was broken (%s), kept as %s; starting with the defaults",
                    path.name, error, kept.name)  # fmt: skip
        broken = kept
        return {}


def _load(path: Path) -> dict:
    with _lock:
        if path not in _cache:
            _cache[path] = _retry(lambda: _read(path))
        return copy.deepcopy(_cache[path])


def forget() -> None:
    """Read the files from disk again next time, e.g. after a test wrote one by hand."""
    global _save_failing, broken
    with _lock:
        _cache.clear()
        _save_failing, broken = False, None


on_save: list[Callable[[], None]] = []  # after every save, e.g. the settings line in the log (#214)


def _write(path: Path) -> None:
    with _lock:
        if path not in _cache:  # forgotten meanwhile (tests)
            return
        data = copy.deepcopy(_cache[path])  # the newest state, also when saves overlap
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    with tmp.open("w", encoding="utf-8") as file:
        file.write(json.dumps(data, indent=2) + "\n")
        file.flush()
        os.fsync(file.fileno())  # on disk before the swap: a power cut leaves old or new (#456)
    tmp.replace(path)


def _save(path: Path, data: dict) -> None:
    """Into memory at once, then to disk; a busy file is tried again and never fails the caller."""
    global _save_failing
    with _lock:
        _cache[path] = copy.deepcopy(data)
    with _write_lock:
        try:
            _retry(lambda: _write(path))
        except OSError as error:
            if not _save_failing:
                log.warning("settings: couldn't save %s, kept in memory: %s", path.name, error)
            _save_failing = True
        else:
            if _save_failing:
                log.info("settings: saved again")
            _save_failing = False
    for listener in on_save:
        listener()


def aspect(width: int, height: int) -> str:
    """'16:9' for 2560x1440 and 1920x1080 alike: one calibration serves every size of a ratio."""
    d = gcd(width, height)
    return f"{width // d}:{height // d}"


def _chat_boxes(path: Path) -> dict:
    """Saved chat boxes by aspect ratio. Converts the old per-resolution pixels once (#84)."""
    data = _load(path)
    if "chat_regions" in data:  # before #84: {"2560x1440": {"x": 55, ...}} in pixels
        for size, r in data.pop("chat_regions").items():
            width, height = (int(n) for n in size.split("x"))
            box = RelativeRegion.from_pixels(Region(**r), width, height)
            data.setdefault("chat_boxes", {})[aspect(width, height)] = {
                **asdict(box),
                "calibrated_at": [width, height],
            }
        _save(path, data)
    return data.get("chat_boxes", {})


@dataclass(frozen=True)
class SavedChatBox:
    box: RelativeRegion
    calibrated_at: tuple[int, int]  # the window size it was drawn on


def saved_chat_boxes(path: Path | None = None) -> dict[str, SavedChatBox]:
    """Calibrated chat boxes by aspect ratio, e.g. {"16:9": SavedChatBox(...)}."""
    return {
        ratio: SavedChatBox(
            RelativeRegion(**{k: v for k, v in b.items() if k != "calibrated_at"}),
            tuple(b["calibrated_at"]),
        )  # fmt: skip
        for ratio, b in _chat_boxes(path or paths.config_file()).items()
    }


def chat_region(width: int, height: int, path: Path | None = None) -> Region:
    """The chat box in pixels for a window of this size: calibrated for its ratio, or default."""
    saved = saved_chat_boxes(path).get(aspect(width, height))
    return saved.box.to_pixels(width, height) if saved else default_chat_region(width, height)


def save_chat_region(width: int, height: int, region: Region, path: Path | None = None) -> None:
    path = path or paths.config_file()
    _chat_boxes(path)  # convert old entries first
    data = _load(path)
    box = RelativeRegion.from_pixels(region, width, height)
    data.setdefault("chat_boxes", {})[aspect(width, height)] = {
        **asdict(box),
        "calibrated_at": [width, height],
    }
    checked = set(data.get("checked_sizes", [])) | {f"{width}x{height}"}
    data["checked_sizes"] = sorted(checked)
    _save(path, data)


def size_needs_check(width: int, height: int, path: Path | None = None) -> bool:
    """One-time hint: Overwatch runs at a size the chat box wasn't drawn on (#84)."""
    path = path or paths.config_file()
    boxes = saved_chat_boxes(path)
    if not boxes or f"{width}x{height}" in _load(path).get("checked_sizes", []):
        return False
    saved = boxes.get(aspect(width, height))
    return saved is None or saved.calibrated_at != (width, height)


def mark_size_checked(width: int, height: int, path: Path | None = None) -> None:
    path = path or paths.config_file()
    data = _load(path)
    data["checked_sizes"] = sorted(set(data.get("checked_sizes", [])) | {f"{width}x{height}"})
    _save(path, data)


def ocr_engine(path: Path | None = None) -> str:
    """The chosen OCR engine, if it runs on this OS; otherwise the default."""
    chosen = _load(path or paths.config_file()).get("ocr_engine", ocr.DEFAULT)
    return chosen if chosen in ocr.available() else ocr.DEFAULT


def save_ocr_engine(name: str, path: Path | None = None) -> None:
    path = path or paths.config_file()
    data = _load(path)
    data["ocr_engine"] = name
    _save(path, data)


def reading(kind: str, path: Path | None = None) -> str:
    """How chat is read during Competitive ("competitive") or other matches ("other") (#331).

    Windows OCR picked as the reader by hand (Void's stopgap, #330) carries over once: other
    matches read light, and the reader of the calibration preview goes back to RapidOCR.
    Competitive keeps its default, reading after the match (#336)."""
    path = path or paths.config_file()
    data = _load(path)
    if data.get("ocr_engine") == modes.LIGHT_ENGINE and "reading" not in data:
        data["reading"] = {"other": modes.LIGHT}
        data["ocr_engine"] = ocr.DEFAULT
        _save(path, data)
    if "reading" in data and "light_default" not in data:
        # Other matches read light by default since #413; before, best. Someone who already
        # set a reading choice keeps best there unless they chose otherwise (Marv's stays).
        data["reading"].setdefault("other", modes.BEST)
        data["light_default"] = True
        _save(path, data)
    default = modes.DEFAULT_COMPETITIVE if kind == "competitive" else modes.DEFAULT_OTHER
    chosen = data.get("reading", {}).get(kind, default)
    return chosen if chosen in modes.CHOICES else default


def save_reading(kind: str, choice: str, path: Path | None = None) -> None:
    path = path or paths.config_file()
    data = _load(path)
    data.setdefault("light_default", True)  # chosen after #413: no carry-over of the old default
    data["reading"] = {**data.get("reading", {}), kind: choice}
    _save(path, data)


# Seconds between two reads of the chat box (#138, #152); 0: as fast as it can, the next read
# starts when the last one is done (strong PCs, Marv #588). The first one is the default.
READ_GAPS = (1.5, 3.0, 0.0)


def read_every_s(path: Path | None = None) -> float:
    chosen = _load(path or paths.config_file()).get("read_every_s", READ_GAPS[0])
    if isinstance(chosen, bool) or not isinstance(chosen, int | float):  # false == 0 (#588)
        return READ_GAPS[0]
    return chosen if chosen in READ_GAPS else READ_GAPS[0]


def save_read_every_s(seconds: float, path: Path | None = None) -> None:
    path = path or paths.config_file()
    data = _load(path)
    data["read_every_s"] = seconds
    _save(path, data)


def snap_style(path: Path | None = None) -> dict:
    """The last yap snap style (#65), as saved by snaps.Style.to_dict()."""
    return _load(path or paths.config_file()).get("snap_style", {})


def save_snap_style(style: dict, path: Path | None = None) -> None:
    path = path or paths.config_file()
    data = _load(path)
    data["snap_style"] = style
    _save(path, data)


def clip_choices(path: Path | None = None) -> dict:
    """The last yap clip's choices (#789): length, beat, look, wordmark. Not Hide names."""
    saved = _load(path or paths.config_file()).get("clip", {})
    return saved if isinstance(saved, dict) else {}


def save_clip_choices(choices: dict, path: Path | None = None) -> None:
    path = path or paths.config_file()
    data = _load(path)
    data["clip"] = choices
    _save(path, data)


# Unbound by default (Void + Marv, #328): every action has a button, nothing in an evening needs
# a key, and Ctrl+Alt is AltGr on German keyboards. "" = not set; set one in Settings -> Hotkeys.
HOTKEYS = {
    "pause": "",  # auto-resumes at the next match
    "new_match": "",  # manual override only; matches split themselves (#21)
    "lookup": "",  # "Who's that?": YapTracker to the front, search focused (#27)
    "save": "",  # optional: keep the last 20 s of chat as a debug sample (#110)
    "mute": "",  # Read chat aloud: the voice quiet, or speaking again (#982)
}


def hotkeys(path: Path | None = None) -> dict[str, str]:
    """Action -> combo, e.g. {"pause": "Ctrl+Alt+P", "save": ""}; "" = not set (#32, #328)."""
    saved = _load(path or paths.config_file()).get("hotkeys", {})
    return {action: saved.get(action, combo) for action, combo in HOTKEYS.items()}


def save_hotkey(action: str, combo: str, path: Path | None = None) -> None:
    path = path or paths.config_file()
    data = _load(path)
    data.setdefault("hotkeys", {})[action] = combo
    _save(path, data)


def drop_ocr_gpu(path: Path | None = None) -> bool:
    """GPU OCR is out of v1 (#219): forget a "Use GPU for OCR" left on. True if it was on."""
    path = path or paths.config_file()
    data = _load(path)
    if "ocr_gpu" not in data:
        return False
    was_on = bool(data.pop("ocr_gpu"))
    _save(path, data)
    return was_on


def channel_colours(path: Path | None = None) -> dict[str, float]:
    """Text hue per channel as learned at calibration, e.g. {"team": 72.0, "system": 56.0}."""
    return _load(path or paths.config_file()).get("channel_colours", {})


def save_channel_colours(colours: dict[str, float], path: Path | None = None) -> None:
    path = path or paths.config_file()
    data = _load(path)
    data["channel_colours"] = {**data.get("channel_colours", {}), **colours}
    _save(path, data)


def places_normalised(path: Path | None = None) -> bool:
    """Older matches' map and mode went through the game lists once (#435)."""
    return _load(path or paths.config_file()).get("places_normalised", False)


def save_places_normalised(path: Path | None = None) -> None:
    path = path or paths.config_file()
    data = _load(path)
    data["places_normalised"] = True
    _save(path, data)


def empty_removed(path: Path | None = None) -> bool:
    """Lines stored without text were removed once (#424)."""
    return _load(path or paths.config_file()).get("empty_removed", False)


def save_empty_removed(path: Path | None = None) -> None:
    path = path or paths.config_file()
    data = _load(path)
    data["empty_removed"] = True
    _save(path, data)


def hints_removed(path: Path | None = None) -> bool:
    """The chat field's hint, once stored as a line, was removed (#422)."""
    return _load(path or paths.config_file()).get("hints_removed", False)


def save_hints_removed(path: Path | None = None) -> None:
    path = path or paths.config_file()
    data = _load(path)
    data["hints_removed"] = True
    _save(path, data)


def marks_checked(path: Path | None = None) -> bool:
    """The "◇" at the end of stored lines was checked once with the look of today (#402): again
    when the look got stricter since (`glyphs.LOOK`; the first check stored just "true")."""
    from yaptracker import glyphs

    return int(_load(path or paths.config_file()).get("marks_checked", 0)) >= glyphs.LOOK


def save_marks_checked(path: Path | None = None) -> None:
    path = path or paths.config_file()
    data = _load(path)
    from yaptracker import glyphs

    data["marks_checked"] = glyphs.LOOK
    _save(path, data)


def icons_named(path: Path | None = None) -> int:
    """The icon library (icons.LIBRARY) stored lines' "◇" were last named with (#121); 0: never."""
    return int(_load(path or paths.config_file()).get("icons_named", 0))


def save_icons_named(library: int, path: Path | None = None) -> None:
    path = path or paths.config_file()
    data = _load(path)
    data["icons_named"] = library
    _save(path, data)


def chat_colours(path: Path | None = None) -> dict[str, str]:
    """The chat colours picked in Settings (#401), e.g. {"team": "#00c1ff"}; the rest default."""
    return _load(path or paths.config_file()).get("chat_colours", {})


def save_chat_colours(colours: dict[str, str], path: Path | None = None) -> None:
    path = path or paths.config_file()
    data = _load(path)
    data["chat_colours"] = colours
    _save(path, data)


def theme(path: Path | None = None) -> str:
    """The id of the theme that is on (#981), e.g. "the-void"; "" is the default look."""
    saved = _load(path or paths.config_file()).get("theme", "")
    return saved if isinstance(saved, str) else ""


def save_theme(theme_id: str, path: Path | None = None) -> None:
    path = path or paths.config_file()
    data = _load(path)
    data["theme"] = theme_id
    _save(path, data)


def own_css(path: Path | None = None) -> dict:
    """The switch "My own CSS" (#981), see own_css.py: on, kept with what, why it went off."""
    saved = _load(path or paths.config_file()).get("own_css", {})
    return saved if isinstance(saved, dict) else {}


def save_own_css(state: dict, path: Path | None = None) -> None:
    path = path or paths.config_file()
    data = _load(path)
    data["own_css"] = state
    _save(path, data)


def identity(path: Path | None = None) -> Identity:
    saved = _load(path or paths.config_file())
    return Identity(me=tuple(saved.get("my_names", [])), crew=tuple(saved.get("crew", [])))


def save_identity(me: list[str], crew: list[str], path: Path | None = None) -> None:
    path = path or paths.config_file()
    data = _load(path)
    data["my_names"], data["crew"] = me, crew
    _save(path, data)


def autostart(path: Path | None = None) -> bool | None:
    """The user's "Start with Windows" choice; None until it has been made once (#45)."""
    return _load(path or paths.config_file()).get("autostart")


def save_autostart(on: bool, path: Path | None = None) -> None:
    path = path or paths.config_file()
    data = _load(path)
    data["autostart"] = on
    _save(path, data)


def setup_state(path: Path | None = None) -> str | None:
    """First-start setup (#76): 'done', 'skipped', 'skipped-seen' (reminded once), or None.

    Installs from before the wizard count as done once a box was drawn or a name entered.
    """
    data = _load(path or paths.config_file())
    if "setup" in data:
        return data["setup"]
    if data.get("chat_boxes") or data.get("chat_regions") or data.get("my_names"):
        return "done"
    return None


def save_setup_state(state: str, path: Path | None = None) -> None:
    path = path or paths.config_file()
    data = _load(path)
    data["setup"] = state
    _save(path, data)


def show_what_i_see(path: Path | None = None) -> bool:
    """Live's "What I see" picture (#163): off unless you switched it on; it distracts in play."""
    return _load(path or paths.config_file()).get("show_what_i_see", False)


def save_show_what_i_see(on: bool, path: Path | None = None) -> None:
    path = path or paths.config_file()
    data = _load(path)
    data["show_what_i_see"] = on
    _save(path, data)


def screen_capture(path: Path | None = None) -> bool:
    """This PC's window capture gave a black picture: switch to the screen sooner (#236)."""
    return _load(path or paths.config_file()).get("screen_capture", False)


def save_screen_capture(on: bool, path: Path | None = None) -> None:
    path = path or paths.config_file()
    data = _load(path)
    data["screen_capture"] = on
    _save(path, data)


def window_place(path: Path | None = None) -> dict | None:
    """Where the app window was (#253): window_place.Place as a dict, or None."""
    return _load(path or paths.config_file()).get("window")


def save_window_place(place: dict | None, path: Path | None = None) -> None:
    path = path or paths.config_file()
    data = _load(path)
    if place is None:
        data.pop("window", None)
    else:
        data["window"] = place
    _save(path, data)


def show_callouts(path: Path | None = None) -> bool:
    """Comms-wheel callouts in Live and transcripts (#289): off unless you switch them on."""
    return _load(path or paths.config_file()).get("show_callouts", False)


def save_show_callouts(on: bool, path: Path | None = None) -> None:
    path = path or paths.config_file()
    data = _load(path)
    data["show_callouts"] = on
    _save(path, data)


def line_pictures(path: Path | None = None) -> bool:
    """Keep the picture of every chat line (#120); on unless switched off."""
    return _load(path or paths.config_file()).get("line_pictures", True)


def save_line_pictures(on: bool, path: Path | None = None) -> None:
    path = path or paths.config_file()
    data = _load(path)
    data["line_pictures"] = on
    _save(path, data)


def last_run_version(path: Path | None = None) -> str | None:
    """The version that ran last (#412): a newer one starting shows What's new once."""
    return _load(path or paths.config_file()).get("last_run_version")


def save_last_run_version(installed: str, path: Path | None = None) -> None:
    path = path or paths.config_file()
    data = _load(path)
    data["last_run_version"] = installed
    _save(path, data)


def ocr_own_process(path: Path | None = None) -> bool:
    """The chat reader's OCR runs in its own process (#563): on. No switch in Settings; setting
    "ocr_own_process": false in config.json reads in the main process again, as before."""
    return _load(path or paths.config_file()).get("ocr_own_process", True) is not False


def update_check(path: Path | None = None) -> bool:
    """Ask GitHub once a day whether a newer YapTracker is out (#46): on unless switched off."""
    return _load(path or paths.config_file()).get("update_check", True)


def save_update_check(on: bool, path: Path | None = None) -> None:
    path = path or paths.config_file()
    data = _load(path)
    data["update_check"] = on
    _save(path, data)


def yapped_seen(path: Path | None = None) -> int | None:
    """The year whose YAPPED was opened (#705): its banner is done, the Settings link stays."""
    seen = _load(path or paths.config_file()).get("yapped_seen")
    return seen if isinstance(seen, int) else None


def save_yapped_seen(year: int, path: Path | None = None) -> None:
    path = path or paths.config_file()
    data = _load(path)
    data["yapped_seen"] = year
    _save(path, data)


def test_versions(path: Path | None = None) -> bool:
    """Get every new build, not only stable releases (#454): off unless switched on."""
    return _load(path or paths.config_file()).get("test_versions", False)


def save_test_versions(on: bool, path: Path | None = None) -> None:
    path = path or paths.config_file()
    data = _load(path)
    data["test_versions"] = on
    _save(path, data)


def picture_cap_mb(path: Path | None = None) -> int:
    """How much space line pictures may take (#389): 2 GB unless set in Settings."""
    return int(_load(path or paths.config_file()).get("picture_cap_mb", 2000))


def save_picture_cap_mb(mb: int, path: Path | None = None) -> None:
    path = path or paths.config_file()
    data = _load(path)
    data["picture_cap_mb"] = mb
    _save(path, data)


def debug_samples(path: Path | None = None) -> bool:
    """Collect debug samples (#63): on by default in test versions (v0.x, and v1.1.0-pre.N after
    v1.0.0), off in stable releases."""
    test_version = __version__.startswith("0.") or "-pre." in __version__
    return _load(path or paths.config_file()).get("debug_samples", test_version)


def record_chat_until(path: Path | None = None) -> float:
    """When the chat recorder stops (#654): 0 when it's off (the default)."""
    until = _load(path or paths.config_file()).get("record_chat_until", 0)
    return float(until) if isinstance(until, int | float) and not isinstance(until, bool) else 0.0


def save_record_chat_until(until: float, path: Path | None = None) -> None:
    path = path or paths.config_file()
    data = _load(path)
    data["record_chat_until"] = until
    _save(path, data)


def save_debug_samples(on: bool, path: Path | None = None) -> None:
    path = path or paths.config_file()
    data = _load(path)
    data["debug_samples"] = on
    _save(path, data)


def change_detector(path: Path | None = None) -> ChangeDetector:
    """Skip-unchanged-frames thresholds (#17); defaults unless config.json says otherwise.

    "change_detection": {"new_share": 0.03, "min_pixels": 40}
    """
    return ChangeDetector(**_load(path or paths.config_file()).get("change_detection", {}))


def translate_chat(path: Path | None = None) -> bool:
    """Translate chat lines (#468; DeepL or AI, #568): off unless switched on."""
    return bool(_load(path or paths.config_file()).get("translate_chat", False))


def save_translate_chat(on: bool, path: Path | None = None) -> None:
    path = path or paths.config_file()
    data = _load(path)
    data["translate_chat"] = on
    _save(path, data)


READ_ALOUD_VOICES = (0, 1, 3, 5, 6, 8, 9)  # Voice 1, 2, 4, 6, 7, 9, 10: Marv's picks (#982)
READ_ALOUD_SPEEDS = (0.9, 1.0, 1.1, 1.2, 1.3)


def read_aloud(path: Path | None = None) -> bool:
    """Read chat aloud (#982): a local voice reads the chat; off unless switched on."""
    return _load(path or paths.config_file()).get("read_aloud") is True


def save_read_aloud(on: bool, path: Path | None = None) -> None:
    path = path or paths.config_file()
    data = _load(path)
    data["read_aloud"] = bool(on)
    _save(path, data)


def read_aloud_whose(path: Path | None = None) -> str:
    """Whose lines are read: "everybody", or "known": people with a sticker or notes, and the
    crew."""
    saved = _load(path or paths.config_file()).get("read_aloud_whose")
    return saved if saved in ("everybody", "known") else "everybody"


def save_read_aloud_whose(whose: str, path: Path | None = None) -> None:
    path = path or paths.config_file()
    data = _load(path)
    data["read_aloud_whose"] = whose
    _save(path, data)


def read_aloud_names(path: Path | None = None) -> bool:
    """Say who is talking when the speaker changes: off unless switched on."""
    return _load(path or paths.config_file()).get("read_aloud_names") is True


def save_read_aloud_names(on: bool, path: Path | None = None) -> None:
    path = path or paths.config_file()
    data = _load(path)
    data["read_aloud_names"] = bool(on)
    _save(path, data)


def read_aloud_own(path: Path | None = None) -> bool:
    """Read my own typed lines too (#1025): off unless switched on."""
    return _load(path or paths.config_file()).get("read_aloud_own") is True


def save_read_aloud_own(on: bool, path: Path | None = None) -> None:
    path = path or paths.config_file()
    data = _load(path)
    data["read_aloud_own"] = bool(on)
    _save(path, data)


def read_aloud_online(path: Path | None = None) -> bool:
    """Online voices for Read chat aloud (#1032): lines are spoken by a voice at OpenRouter,
    with the user's own key. Off unless switched on; without a key it does nothing."""
    return _load(path or paths.config_file()).get("read_aloud_online") is True


def save_read_aloud_online(on: bool, path: Path | None = None) -> None:
    path = path or paths.config_file()
    data = _load(path)
    data["read_aloud_online"] = bool(on)
    _save(path, data)


def read_aloud_online_model(path: Path | None = None) -> str:
    """The model that speaks online (#1032): one of the app's fixed list, else its first."""
    from yaptracker.voice import online

    saved = _load(path or paths.config_file()).get("read_aloud_online_model")
    return saved if saved in online.MODELS else online.DEFAULT_MODEL


def save_read_aloud_online_model(model: str, path: Path | None = None) -> None:
    path = path or paths.config_file()
    data = _load(path)
    data["read_aloud_online_model"] = model
    _save(path, data)


def read_aloud_online_voices(model: str, path: Path | None = None) -> tuple[str, ...]:
    """The online voices given to players, for one model, never none: all of them until some
    are unticked. Only voices the app offers."""
    from yaptracker.voice import online

    offered = tuple(voice.id for voice in online.MODELS[model].voices)
    saved = _load(path or paths.config_file()).get("read_aloud_online_voices")
    mine = saved.get(model) if isinstance(saved, dict) else None
    if isinstance(mine, list):
        ticked = tuple(voice for voice in offered if voice in mine)
        if ticked:
            return ticked
    return offered


def save_read_aloud_online_voices(model: str, voices, path: Path | None = None) -> None:
    path = path or paths.config_file()
    data = _load(path)
    saved = data.get("read_aloud_online_voices")
    saved = dict(saved) if isinstance(saved, dict) else {}
    saved[model] = [str(voice) for voice in voices]
    data["read_aloud_online_voices"] = saved
    _save(path, data)


def read_aloud_hero(path: Path | None = None) -> bool:
    """Voice fits the hero (#1050): a yapper whose hero is known speaks as the character of
    its kind. Off unless switched on."""
    return _load(path or paths.config_file()).get("read_aloud_hero") is True


def save_read_aloud_hero(on: bool, path: Path | None = None) -> None:
    path = path or paths.config_file()
    data = _load(path)
    data["read_aloud_hero"] = bool(on)
    _save(path, data)


def read_aloud_translation(path: Path | None = None) -> bool:
    """Read the translation instead of the line when it has one: off unless switched on."""
    return _load(path or paths.config_file()).get("read_aloud_translation") is True


def save_read_aloud_translation(on: bool, path: Path | None = None) -> None:
    path = path or paths.config_file()
    data = _load(path)
    data["read_aloud_translation"] = bool(on)
    _save(path, data)


def read_aloud_steps(path: Path | None = None) -> int:
    """How many rounds the voice takes to make a line (#986): 6 since #1035 (about 20 % less CPU
    than 8; one word of 40 lines heard differently, none lost). No switch in Settings;
    "read_aloud_steps": 8 or 4 in config.json is there to compare. 4 lost a word in the first
    test."""
    saved = _load(path or paths.config_file()).get("read_aloud_steps")
    return saved if saved in (4, 6, 8) and type(saved) is int else 6


def read_aloud_voices(path: Path | None = None) -> tuple[int, ...]:
    """The voices that are given to players, never none: the ten plain ones (0-9) and our own
    characters after them (#1033), which nobody has ticked at first."""
    from yaptracker.voice import characters

    saved = _load(path or paths.config_file()).get("read_aloud_voices")
    if isinstance(saved, list):
        voices = sorted(
            {v for v in saved if type(v) is int and (0 <= v <= 9 or v in characters.IDS)}
        )
        if voices:
            return tuple(voices)
    return READ_ALOUD_VOICES


def save_read_aloud_voices(voices, path: Path | None = None) -> None:
    path = path or paths.config_file()
    data = _load(path)
    data["read_aloud_voices"] = sorted(set(voices))
    _save(path, data)


def read_aloud_volume(path: Path | None = None) -> int:
    """0-100, applied to the voice's samples."""
    saved = _load(path or paths.config_file()).get("read_aloud_volume")
    return saved if type(saved) is int and 0 <= saved <= 100 else 80


def save_read_aloud_volume(volume: int, path: Path | None = None) -> None:
    path = path or paths.config_file()
    data = _load(path)
    data["read_aloud_volume"] = max(0, min(100, int(volume)))
    _save(path, data)


def read_aloud_speed(path: Path | None = None) -> float:
    saved = _load(path or paths.config_file()).get("read_aloud_speed")
    return saved if saved in READ_ALOUD_SPEEDS and type(saved) is float else 1.1


def save_read_aloud_speed(speed: float, path: Path | None = None) -> None:
    path = path or paths.config_file()
    data = _load(path)
    data["read_aloud_speed"] = float(speed)
    _save(path, data)


def deepl_key(path: Path | None = None) -> str:
    """The user's own DeepL API Free key (#468): only here, never logged or sent elsewhere."""
    return str(_load(path or paths.config_file()).get("deepl_key", ""))


def save_deepl_key(key: str, path: Path | None = None) -> None:
    path = path or paths.config_file()
    data = _load(path)
    data["deepl_key"] = key.strip()
    _save(path, data)


def translate_to(path: Path | None = None) -> str:
    """Translate into "EN" (English, the default) or "DE" (German) (#468)."""
    target = _load(path or paths.config_file()).get("translate_to", "EN")
    return target if target in ("EN", "DE") else "EN"


def save_translate_to(target: str, path: Path | None = None) -> None:
    path = path or paths.config_file()
    data = _load(path)
    data["translate_to"] = target
    _save(path, data)


def translate_auto(path: Path | None = None) -> bool:
    """Foreign lines translate themselves while Translate chat is on (#469): on unless off."""
    return bool(_load(path or paths.config_file()).get("translate_auto", True))


def save_translate_auto(on: bool, path: Path | None = None) -> None:
    path = path or paths.config_file()
    data = _load(path)
    data["translate_auto"] = on
    _save(path, data)


def translate_engine(path: Path | None = None) -> str:
    """Who translates (#568): "deepl" (the default) or "ai" (OpenRouter, the user's own key)."""
    engine = _load(path or paths.config_file()).get("translate_engine", "deepl")
    return engine if engine in ("deepl", "ai") else "deepl"


def save_translate_engine(engine: str, path: Path | None = None) -> None:
    path = path or paths.config_file()
    data = _load(path)
    data["translate_engine"] = engine
    _save(path, data)


def ai_correct(path: Path | None = None) -> bool:
    """Doubtful lines re-read by the AI (#637): on unless switched off; nothing without a key."""
    return bool(_load(path or paths.config_file()).get("ai_correct", True))


def save_ai_correct(on: bool, path: Path | None = None) -> None:
    path = path or paths.config_file()
    data = _load(path)
    data["ai_correct"] = on
    _save(path, data)


def openrouter_key(path: Path | None = None) -> str:
    """The user's own OpenRouter key (#568): only here, never logged or sent elsewhere."""
    return str(_load(path or paths.config_file()).get("openrouter_key", ""))


def save_openrouter_key(key: str, path: Path | None = None) -> None:
    path = path or paths.config_file()
    data = _load(path)
    data["openrouter_key"] = key.strip()
    _save(path, data)


def ai_model(path: Path | None = None) -> str:
    """The OpenRouter model that translates (#568); its default is in ai_translate."""
    from yaptracker.ai_translate import DEFAULT_MODEL

    return str(_load(path or paths.config_file()).get("ai_model") or DEFAULT_MODEL)


def save_ai_model(model: str, path: Path | None = None) -> None:
    path = path or paths.config_file()
    data = _load(path)
    data["ai_model"] = model.strip()
    _save(path, data)


def ai_cap(path: Path | None = None) -> float:
    """What the AI may cost a month, in US dollars (#568)."""
    from yaptracker.ai_translate import DEFAULT_CAP

    try:
        return max(0.0, float(_load(path or paths.config_file()).get("ai_cap", DEFAULT_CAP)))
    except (TypeError, ValueError):
        return DEFAULT_CAP


def save_ai_cap(usd: float, path: Path | None = None) -> None:
    path = path or paths.config_file()
    data = _load(path)
    data["ai_cap"] = max(0.0, float(usd))
    _save(path, data)


def read_languages(path: Path | None = None) -> set[str]:
    """The languages you read (#469), never translated by themselves; Marv's and Void's by
    default. The language translated into always counts as read."""
    saved = _load(path or paths.config_file()).get("read_languages", ["EN", "DE"])
    return {str(code) for code in saved} | {translate_to(path)}


def save_read_languages(codes: set[str], path: Path | None = None) -> None:
    path = path or paths.config_file()
    data = _load(path)
    data["read_languages"] = sorted(codes)
    _save(path, data)


def tiktok_lab(path: Path | None = None) -> dict:
    """The TikTok Lab's switches and choices (#1064); {} at first: everything off."""
    saved = _load(path or paths.config_file()).get("tiktok_lab")
    return saved if isinstance(saved, dict) else {}


def save_tiktok_lab(changed: dict, path: Path | None = None) -> None:
    """These keys anew, the others as they are."""
    path = path or paths.config_file()
    data = _load(path)
    saved = data.get("tiktok_lab")
    data["tiktok_lab"] = {**(saved if isinstance(saved, dict) else {}), **changed}
    _save(path, data)


def silly_on(path: Path | None = None) -> set[str]:
    """The Silly Lab's features that are on (#902), by id; none by default."""
    return set(_silly(_load(path or paths.config_file())).get("on", []))


def silly_crashed(path: Path | None = None) -> set[str]:
    """Those YapTracker switched off itself because they crashed."""
    return set(_silly(_load(path or paths.config_file())).get("crashed", []))


def _silly(data: dict) -> dict:
    saved = data.get("silly")
    return saved if isinstance(saved, dict) else {}


def _silly_ids(data: dict, key: str) -> set[str]:
    saved = _silly(data).get(key)
    return {i for i in saved if isinstance(i, str)} if isinstance(saved, list) else set()


def _silly_refused(data: dict, evening: str) -> set[str]:
    """What you switched off this evening (#936); an older evening's is forgotten."""
    fits = _silly(data).get("refused_on") == evening
    return _silly_ids(data, "refused") if fits else set()


def save_silly(
    feature: str, on: bool, crashed: bool = False, evening: str = "", path: Path | None = None
) -> None:
    """A switch by hand (`evening`: days.day_of now, so it isn't picked again tonight) or a
    crash. Either way it is no pick of "Surprise me every evening" any more."""
    path = path or paths.config_file()
    data = _load(path)
    now, broken = set(_silly(data).get("on", [])), set(_silly(data).get("crashed", []))
    (now.add if on else now.discard)(feature)
    (broken.add if crashed else broken.discard)(feature)
    changed = {
        "on": sorted(now),
        "crashed": sorted(broken),
        "picked": sorted(_silly_ids(data, "picked") - {feature}),
    }
    if evening:
        refused = _silly_refused(data, evening)
        (refused.discard if on else refused.add)(feature)
        changed |= {"refused": sorted(refused), "refused_on": evening}
    data["silly"] = {**_silly(data), **changed}
    _save(path, data)


def save_silly_off(evening: str = "", path: Path | None = None) -> None:
    """All off, the evening surprise too."""
    path = path or paths.config_file()
    data = _load(path)
    refused = _silly_refused(data, evening) | set(_silly(data).get("on", []))
    data["silly"] = {
        "on": [],
        "crashed": sorted(_silly(data).get("crashed", [])),
        "refused": sorted(refused),
        "refused_on": evening,
        "picked_on": _silly(data).get("picked_on", ""),
    }
    _save(path, data)


def silly_evening(path: Path | None = None) -> tuple[bool, str]:
    """ "Surprise me every evening" (#936): (on, the evening it last picked). Off by default."""
    saved = _silly(_load(path or paths.config_file()))
    return saved.get("evening") is True, str(saved.get("picked_on") or "")


def save_silly_evening(on: bool, path: Path | None = None) -> None:
    path = path or paths.config_file()
    data = _load(path)
    data["silly"] = {**_silly(data), "evening": on}
    _save(path, data)


def silly_picks(evening: str, path: Path | None = None) -> tuple[set[str], set[str]]:
    """(its own earlier picks that are still on, what you switched off this evening)"""
    data = _load(path or paths.config_file())
    return _silly_ids(data, "picked"), _silly_refused(data, evening)


def save_silly_picks(evening: str, picks: list[str], path: Path | None = None) -> None:
    """The evening's new picks instead of the earlier ones; the rest stays as it is."""
    path = path or paths.config_file()
    data = _load(path)
    kept = set(_silly(data).get("on", [])) - _silly_ids(data, "picked")
    data["silly"] = {
        **_silly(data),
        "on": sorted(kept | set(picks)),
        "picked": sorted(picks),
        "picked_on": evening,
    }
    _save(path, data)
