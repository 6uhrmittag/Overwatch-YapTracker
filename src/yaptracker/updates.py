"""Is there a newer YapTracker? (#46) Once a day, the app asks GitHub for its releases.

This is the only network call the app itself makes (CLAUDE.md: local-only, with this exception):
one GET of the repo's release list, nothing sent but the request. On by default, switchable in
Settings -> About. Never during a match: it waits until the match is over. Offline or rate
limited: one log line, the next try a day later. Stable releases only, unless "Get test
versions" is on (#454), or no stable release exists yet (before v1.0.0 every build was a
pre-release). Older stable releases were a promoted pre-release, the same build, with "Same build
as v1.1.0-pre.512" in their notes: that build counts as up to date with it. Since #514 a stable
release is a stamped rebuild without that line, so the pre-release's installs are offered it. Its
notes say "Built from v1.1.0-pre.512" (#515): it sorts right after that test version and before
v1.1.0-pre.513, so a later test install is never offered the older code.

Update now (#773) downloads the release's setup.exe inside the app (update_download.py) and runs
it silently; YapTracker quits, the setup swaps the app folder, never touches the data folder and
starts YapTracker again. No PowerShell, no console window. The setup.exe is also the way in by
hand, and the rescue when the app can't start (tools/update.ps1 is gone, Marv 2026-12-20).
"""

import json
import logging
import re
import sys
import threading
import time
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

log = logging.getLogger(__name__)

REPO = "6uhrmittag/Overwatch-YapTracker"
# 100 (#281): enough to find the installed version for "What's new since".
URL = f"https://api.github.com/repos/{REPO}/releases?per_page=100"
DAY_S = 24 * 60 * 60
FIRST_CHECK_S = 30  # after the start: the app comes up first
POLL_S = 60  # how often the thread looks whether a check is due (and the match is over)
NOTES_CAP = 15  # bullets in What's new


def fetch_releases() -> list[dict]:
    request = urllib.request.Request(
        URL, headers={"User-Agent": "YapTracker", "Accept": "application/vnd.github+json"}
    )
    with urllib.request.urlopen(request, timeout=20) as response:
        return json.load(response)


Version = tuple[int, int, int, int, int]
NOTHING: Version = (0, 0, 0, 0, 0)
SAME_BUILD = re.compile(r"Same build as v?(\d+\.\d+\.\d+(?:-pre\.\d+)?)")
BUILT_FROM = re.compile(r"^Built from (v?\d+\.\d+\.\d+(?:-pre\.\d+)?)", re.MULTILINE)
Rank = tuple[int, ...]


def version(text: str | None) -> Version | None:
    """(0, 5, 412, 1, 0) from "v0.5.412" or "0.5.412"; (1, 1, 0, 0, 5) from "v1.1.0-pre.5", a
    test version that comes before "v1.1.0" (1, 1, 0, 1, 0). None for anything else
    ("0.0.0.dev0" is 0.0.0)."""
    found = re.match(r"v?(\d+)\.(\d+)\.(\d+)(?:-pre\.(\d+))?", text or "")
    if not found:
        return None
    pre = found[4]
    return int(found[1]), int(found[2]), int(found[3]), 0 if pre else 1, int(pre or 0)


def candidates(releases: list[dict], installed: str, test_versions: bool = False) -> list[dict]:
    """The releases that count, newest first: no drafts; stable releases only, unless test
    versions are wanted or there is no stable release yet."""
    found = [r for r in releases if not r.get("draft") and version(r.get("tag_name"))]
    if not test_versions and any(not r.get("prerelease") for r in found):
        found = [r for r in found if not r.get("prerelease")]
    return sorted(found, key=rank, reverse=True)


def rank(release: dict) -> Rank:
    """Where a release sorts (#515): its version, except a stable release built from a test
    version ("Built from v1.1.0-pre.512" in its notes), which comes right after that one and
    before v1.1.0-pre.513, the later code."""
    built = None if release.get("prerelease") else BUILT_FROM.search(release.get("body") or "")
    if built:
        return (*version(built[1]), 1)
    return (*(version(release.get("tag_name")) or NOTHING), 0)


def installed_rank(installed: str, releases: list[dict]) -> Rank:
    """The installed version's rank: its own release's if listed (a stamped v1.1.0 sorts like
    the test version it was built from), else its version."""
    mine = version(installed)
    for release in releases:
        if mine is not None and version(release.get("tag_name")) == mine:
            return rank(release)
    return (*(mine or NOTHING), 0)


def newer(release: dict, installed: str, releases: list[dict]) -> bool:
    """A later release than the installed one, and not the very build that runs (older stable
    releases were the promoted pre-release's build, named in a "Same build as" line; since #514
    a stable release is a stamped rebuild without one). `releases`: the list to find the
    installed one's rank in (#515)."""
    same = SAME_BUILD.search(release.get("body") or "")
    if same and version(same[1]) == version(installed):
        return False
    return rank(release) > installed_rank(installed, releases)


def whats_new(releases: list[dict], installed: str) -> list[str]:
    """The release notes since the installed version, newest first (#281's text):
    every "- " bullet once, "Behind the scenes" ones only counted, at most NOTES_CAP."""
    mine = installed_rank(installed, releases) if version(installed) else None
    bullets: list[str] = []
    behind = 0
    for release in releases:
        if mine is not None and rank(release) <= mine:
            break
        for line in (release.get("body") or "").splitlines():
            if not line.startswith("- "):
                continue
            if line.startswith("- Behind the scenes"):
                behind += 1
            elif line[2:] not in bullets:
                bullets.append(line[2:])
    notes = bullets[:NOTES_CAP]
    if len(bullets) > NOTES_CAP:
        notes.append(f"... and {len(bullets) - NOTES_CAP} more")
    if behind:
        notes.append(f"(+ {behind} behind-the-scenes change{'s' if behind > 1 else ''})")
    return notes


SETUP_NAME = re.compile(r"YapTracker-[A-Za-z0-9.+-]+-setup\.exe")


@dataclass(frozen=True)
class Setup:
    """A release's setup.exe, as the release list names it: what Update now downloads (#773)."""

    name: str
    url: str
    size: int | None = None
    sha256: str | None = None


def setup_of(release: dict) -> Setup | None:
    """The release's YapTracker-<version>-setup.exe; None when it has none (before #44)."""
    for asset in release.get("assets") or []:
        name, url = str(asset.get("name") or ""), asset.get("browser_download_url")
        if not SETUP_NAME.fullmatch(name) or not isinstance(url, str):
            continue
        size, digest = asset.get("size"), str(asset.get("digest") or "")
        return Setup(
            name,
            url,
            size if isinstance(size, int) and size > 0 else None,
            digest[7:] if re.fullmatch(r"sha256:[0-9a-fA-F]{64}", digest) else None,
        )
    return None


@dataclass
class Found:
    """What the last check found."""

    at: float
    newest: str | None = None  # a newer version's tag, e.g. "v0.5.412"; None: up to date
    notes: list[str] = field(default_factory=list)
    error: str | None = None  # the check failed (offline, rate limit)
    setup: Setup | None = None  # the newer version's setup.exe, for Update now (#773)


class UpdateCheck:
    def __init__(
        self,
        installed: str,
        enabled: Callable[[], bool],
        busy: Callable[[], bool] = lambda: False,
        fetch: Callable[[], list[dict]] = fetch_releases,
        clock: Callable[[], float] = time.time,
        cache: Path | None = None,
        test_versions: Callable[[], bool] = lambda: False,
    ) -> None:
        self.installed = installed
        self._enabled, self._busy, self._fetch, self._clock = enabled, busy, fetch, clock
        self._test_versions = test_versions  # "Get test versions" in Settings (#454)
        self._cache = cache  # the releases last fetched, for What's new after an update (#412)
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self.found: Found | None = None

    @property
    def newest(self) -> str | None:
        """A newer version's tag, for the Live banner; None when up to date or never checked."""
        found = self.found
        return found.newest if found is not None else None

    def due(self) -> bool:
        """Switched on, not in a match, and the last check (or failure) is a day old."""
        found = self.found
        return (
            self._enabled()
            and not self._busy()
            and (found is None or self._clock() - found.at >= DAY_S)
        )

    def check(self) -> Found:
        """Ask GitHub now (also Settings -> About -> Check now). Never raises."""
        with self._lock:
            now = self._clock()
            try:
                releases = candidates(self._fetch(), self.installed, self._test_versions())
                save_releases(self._cache, releases)
            except Exception as error:  # offline, rate limit, garbage: silent, tomorrow again
                found = Found(now, error=f"{type(error).__name__}: {error}"[:200])
                log.info("update: check failed (%s)", found.error)
            else:
                newest = releases[0]["tag_name"] if releases else None
                if newest and newer(releases[0], self.installed, releases):
                    found = Found(now, newest, whats_new(releases, self.installed),
                                  setup=setup_of(releases[0]))  # fmt: skip
                    log.info("update: %s is out (this is v%s)", newest, self.installed)
                else:
                    found = Found(now)
                    log.info("update: up to date (v%s)", self.installed)
            self.found = found
            return found

    def start(self) -> None:
        self._thread = threading.Thread(target=self._run, name="update check", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    def _run(self) -> None:
        self._stop.wait(FIRST_CHECK_S)
        while not self._stop.is_set():
            if self.due():
                self.check()
            self._stop.wait(POLL_S)


# What's new after an update (#412) ----------------------------------------------------------

_KEPT = ("tag_name", "body", "prerelease", "draft")


def save_releases(path: Path | None, releases: list[dict]) -> None:
    """The fetched releases, trimmed to what What's new needs; no-op without a path."""
    if path is None:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    trimmed = [{k: r.get(k) for k in _KEPT} for r in releases]
    path.write_text(json.dumps(trimmed, ensure_ascii=False), encoding="utf-8")


def _load(path: Path) -> object:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def save_notes(path: Path, before: str, after: str | None, notes: list[str]) -> None:
    """Update now: the notes it already has, for the first start of the new version."""
    path.parent.mkdir(parents=True, exist_ok=True)
    data = {"from": before.lstrip("v"), "to": (after or "").lstrip("v"), "notes": notes}
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


def notes_for(installed: str, notes_file: Path) -> dict | None:
    """What's new in the installed version, as last shown (#412): About can show it again."""
    saved = _load(notes_file)
    if (
        isinstance(saved, dict)
        and saved.get("notes")
        and version(saved.get("to")) == version(installed)
    ):
        return saved
    return None


def after_update(installed: str, last_run: str | None, notes_file: Path, cache: Path,
                 fetch: Callable[[], list[dict]] = fetch_releases) -> dict | None:  # fmt: skip
    """What's new at the first start of a new version: {"from", "to", "notes"} (notes None:
    offline, no list), or None (fresh install, same version, downgrade). From what Update now
    saved, else the releases the daily check cached, else one fetch (the allowed URL). Newer
    goes by rank (#515): a stamped v1.1.0 comes before v1.1.0-pre.513, despite its name."""
    now, before = version(installed), version(last_run)
    if now is None or before is None or now == before:
        return None
    if now < before and not (now[:3] == before[:3] and before[3] and not now[3]):
        return None  # a downgrade; only stamped v1.1.0 -> v1.1.0-pre.N may be newer code
    saved = _load(notes_file)
    if (
        isinstance(saved, dict)
        and saved.get("notes")
        and (
            version(saved.get("to")),
            version(saved.get("from")),
        )
        == (now, before)
    ):
        return {"from": last_run, "to": installed, "notes": saved["notes"]}
    releases = _load(cache)
    if not isinstance(releases, list) or not any(version(r.get("tag_name")) == now
                                                 for r in releases):  # fmt: skip
        try:
            releases = candidates(fetch(), installed, test_versions=True)
            save_releases(cache, releases)
        except Exception as error:
            log.info("update: no notes for What's new (%s)", type(error).__name__)
            return {"from": last_run, "to": installed, "notes": None}
    top = installed_rank(installed, releases)  # a stamped v1.1.0 ends at its test version (#515)
    if top <= installed_rank(last_run, releases):
        return None  # e.g. v1.1.0-pre.513 back to the stamped v1.1.0 (forced)
    mine = [r for r in releases if version(r.get("tag_name")) and rank(r) <= top]
    found = {"from": last_run, "to": installed, "notes": whats_new(mine, last_run)}
    notes_file.write_text(json.dumps(found, ensure_ascii=False), encoding="utf-8")
    return found


def install_root() -> Path | None:
    """<root>\\app\\YapTracker.exe -> <root>, the folder the setup installs into. None when this
    isn't an installed YapTracker (run from source, --dev, or unpacked somewhere else)."""
    if not getattr(sys, "frozen", False) or sys.platform != "win32":
        return None
    app_dir = Path(sys.executable).parent
    return app_dir.parent if app_dir.name.lower() == "app" else None


def cannot_update_now() -> str | None:
    """Why Update now can't run here, or None when it can. A running match doesn't stop it
    (Marv, #416): you decide when to update."""
    root = install_root()
    if root is None:
        return "Only in the installed YapTracker. To install it: the setup.exe from GitHub."
    if root.name.lower() != "yaptracker":  # the setup installs only into ...\YapTracker\app
        return (f"Update now needs YapTracker in a folder named YapTracker, not {root}. "
                "Run the newest setup.exe instead.")  # fmt: skip
    return None
