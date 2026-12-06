"""One-time clean-ups of lines that were never chat, each with a backup first."""

import json
import logging
import re
import time
from collections.abc import Callable
from pathlib import Path

from yaptracker.parser import is_input_hint
from yaptracker.store.backups import before_merge

log = logging.getLogger(__name__)


def normalise_places_once(store, backups: Path, done: Callable[[], bool],
                          save: Callable[[], object]) -> int:  # fmt: skip
    """Matches from before #276 keep hero select's raw readings ("3 COLO SEO", a map read as
    the mode): through the game lists once, what still matches nothing cleared (#435).
    Returns how many matches changed."""
    from yaptracker import game_lists

    if done():
        return 0
    changes = []
    for match_id, raw_map, raw_mode in store.match_places():
        now = (game_lists.map_name(raw_map), game_lists.queue(raw_mode))
        if now != (raw_map, raw_mode):
            changes.append((match_id, *now))
    if changes:
        before_merge(store.backup_to, backups, "cleanup")
        for match_id, map_name, mode in changes:
            store.set_match_place(match_id, map_name, mode)
        log.info("normalised map and mode of %d older match(es) (#435)", len(changes))
    save()
    return len(changes)


def remove_empty_lines_once(store, backups: Path, done: Callable[[], bool],
                            save: Callable[[], object]) -> int:  # fmt: skip
    """Lines stored without any text (#424): a callout whose message row wasn't read yet, or
    "[Name]:". Removed once, with players only they made. Returns how many lines went."""
    if done():
        return 0
    ids = store.empty_lines()
    if ids:
        before_merge(store.backup_to, backups, "cleanup")
        players = store.remove_lines(ids)
        log.info("removed %d stored line(s) without text and %d player(s) only they made (#424)",
                 len(ids), players)  # fmt: skip
    save()
    return len(ids)


def remove_input_hints_once(store, backups: Path, done: Callable[[], bool],
                            save: Callable[[], object]) -> int:  # fmt: skip
    """The chat field's hint stored as a line ("Match: PRESS TAB TO CYCLE CHANNELS", #422):
    removed once, with players only it made. Returns how many lines went."""
    if done():
        return 0
    ids = [i for i, text in store.lines_like("%CYCLE%") if is_input_hint(text)]
    if ids:
        before_merge(store.backup_to, backups, "cleanup")
        players = store.remove_lines(ids)
        log.info("removed %d stored chat field hint(s) and %d player(s) only they made (#422)",
                 len(ids), players)  # fmt: skip
    save()
    return len(ids)


FIX_LIST = "cleanup.json"  # in the data folder; a list somebody looked through line by line
_NEEDS = {"fix": ("id", "was"), "delete": ("id", "was"), "add": ("after", "speaker", "text"),
          "drop_player": ("id", "name")}  # fmt: skip


def checked(listed: object) -> tuple[str, list[dict]]:
    """(name, actions) of a fix list, or ValueError saying what is wrong with it: nothing of a
    list is applied unless all of it can be."""
    if not isinstance(listed, dict) or not isinstance(listed.get("actions"), list):
        raise ValueError("no list of actions")
    name = re.sub(r"[^\w-]", "_", str(listed.get("name") or "list"))
    for n, action in enumerate(listed["actions"], 1):
        needs = _NEEDS.get(action.get("do") if isinstance(action, dict) else None)
        if needs is None:
            raise ValueError(f"action {n}: unknown")
        if any(key not in action for key in needs):
            raise ValueError(f"action {n} ({action['do']}): needs {', '.join(needs)}")
        if "was" in needs and not (isinstance(action["was"], list) and len(action["was"]) == 2):
            raise ValueError(f"action {n} ({action['do']}): was is [speaker, text]")
    return name, listed["actions"]


def apply_fix_list(store, backups: Path, folder: Path, link: Callable[[str | None, float], object],
                   role: Callable[[str | None], str | None]) -> list[str]:  # fmt: skip
    """Fixes to stored lines from a list in the data folder (#685: lines an AI correction made
    worse, repeats, players only a wrong name made), applied once at start: checked whole, a
    backup first, all lines or none, the list renamed right away so it never runs twice, and a
    report next to it. Without the file nothing happens. Returns the report."""
    path = folder / FIX_LIST
    if not path.exists():
        return []
    try:  # utf-8-sig: Windows tools like to put a byte order mark in front
        name, actions = checked(json.loads(path.read_text(encoding="utf-8-sig")))
    except (OSError, ValueError) as error:
        log.warning("the fix list %s isn't applied, nothing changed: %s", path.name, error)
        return []
    backup = before_merge(store.backup_to, backups, "cleanup")
    said, relink = store.apply_fixes(actions, time.time(), role)
    try:
        path.replace(folder / f"cleanup-{name}.done.json")
    except OSError as error:  # a second run skips every line: none is what `was` says any more
        log.warning("the fix list couldn't be renamed (%s)", type(error).__name__)
    for message_id in relink:  # the speaker is OCR's again: so is the player
        message = store.message(message_id)
        if message is not None and message.channel != "system":
            store.set_message_player(message_id, link(message.speaker_raw, message.ts))
    for action in actions:
        if action["do"] != "drop_player":
            continue
        if store.player_name(action["id"]) != action["name"]:
            said.append((False, f"player {action['id']}: skipped (not that player any more)"))
        elif store.drop_player_if_unused(action["id"]):
            said.append((True, f"player {action['id']}: removed (no line left)"))
        else:
            said.append((False, f"player {action['id']}: skipped (it still has lines, also "
                                "deleted ones, notes or a verdict)"))  # fmt: skip
    done = sum(changed for changed, _ in said)
    head = (f"Fix list {name}: {done} of {len(said)} applied, {len(said) - done} skipped or "
            f"already done. Backup before it: {backup.name}")  # fmt: skip
    log.info("%s", head)
    report = [head, *(line for _, line in said)]
    try:
        (folder / f"cleanup-{name}-report.txt").write_text(
            "\n".join([head, "", *report[1:]]) + "\n", encoding="utf-8")  # fmt: skip
    except OSError as error:
        log.warning("the fix list's report couldn't be written (%s)", type(error).__name__)
    return report


def close_open_gaps(store) -> None:
    """Gaps a killed run left open (#463), closed at start; never stops the start."""
    try:
        if closed := store.close_open_gaps():
            log.warning("closed %d gap(s) left open by a run that was killed", closed)
    except Exception:
        log.exception("closing old gaps failed")
