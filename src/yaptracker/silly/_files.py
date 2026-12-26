"""The lab's small state (#901): one JSON file per feature in data/silly/. Never the database."""

import json
import logging
import os

from yaptracker import paths

log = logging.getLogger(__name__)


def _path(name: str):
    return paths.data_dir() / "silly" / f"{name}.json"


def load(name: str) -> dict:
    """What was saved, {} for nothing or a broken file (it's only silly state)."""
    try:
        data = json.loads(_path(name).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def save(name: str, data: dict) -> None:
    path = _path(name)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        spare = path.with_suffix(".tmp")
        spare.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        os.replace(spare, path)
    except OSError as error:
        log.warning("silly: %s wasn't saved (%s)", name, type(error).__name__)
