"""A newer YapTracker is out (#46): the daily check, What's new, the banner and About."""

import asyncio
import json
import logging
import urllib.error
from pathlib import Path
from types import SimpleNamespace

import pytest
from nicegui.testing import User, user_simulation

from yaptracker import config, paths, runtime
from yaptracker.ui import shell
from yaptracker.ui.updates import bar_texts
from yaptracker.update_download import Progress, Updater
from yaptracker.updates import DAY_S, NOTES_CAP, UpdateCheck, candidates, version, whats_new


def release(tag, *bullets, prerelease=True, draft=False):
    body = "### What's new\n" + "".join(f"- {b}\n" for b in bullets) + "\nUpdate: run it."
    return {"tag_name": tag, "prerelease": prerelease, "draft": draft, "body": body}


RELEASES = [  # as GitHub lists them, newest first
    release("v0.5.412", "Grímsvötn is now **recognized**.", "Behind the scenes: a test."),
    release(
        "v0.5.410", "A quiet chat no longer splits a match.", "Grímsvötn is now **recognized**."
    ),
    release("v0.5.405", "Old news."),
    release("v0.5.399", "Older news."),
]


def test_versions_compare_as_numbers_and_a_test_version_comes_before_its_release():
    assert version("v0.5.399") < version("v0.5.412") < version("v1.0.0")
    assert version("v1.0.0") < version("v1.1.0-pre.5") < version("v1.1.0-pre.12") < version("1.1.0")
    assert version("v1.1.0-pre.512") < version("v1.1.1") and version("1.0.1") > version("1.0.0")
    assert version("0.5.412") == (0, 5, 412, 1, 0) and version("0.0.0.dev0") == (0, 0, 0, 1, 0)
    assert version("nightly") is None


def tags(releases):
    return [r["tag_name"] for r in releases]


def test_stable_only_unless_test_versions_or_no_stable_release_yet():
    """#454: Marv's and Void's v0 installs keep updating until v1.0.0 is out, switch or not."""
    before_v1 = [release("v0.5.512"), release("v0.5.511"), release("v0.5.513", draft=True)]
    assert tags(candidates(before_v1, "0.5.400")) == ["v0.5.512", "v0.5.511"]
    later = [release("v1.1.0-pre.520"), release("v1.0.0", prerelease=False), *before_v1]
    assert tags(candidates(later, "0.5.400")) == ["v1.0.0"]  # from any v0: the newest stable
    assert tags(candidates(later, "1.0.0", test_versions=True))[:2] == ["v1.1.0-pre.520", "v1.0.0"]


def test_a_promoted_build_is_up_to_date_with_its_stable_release():
    stable = release("v1.1.0", "Fewer crashes.", prerelease=False)
    stable["body"] += "\nSame build as v1.1.0-pre.512."  # what the promote workflow writes
    for installed, offered in (("1.1.0-pre.512", None), ("1.1.0-pre.500", "v1.1.0"),
                               ("1.0.0", "v1.1.0")):  # fmt: skip
        check = UpdateCheck(installed, lambda: True, fetch=lambda: [stable], clock=lambda: 1.0)
        assert check.check().newest == offered, installed


def test_a_stable_release_is_never_offered_to_a_later_test_install():
    """#515: v1.1.0 is built from v1.1.0-pre.512; pre.513 is later code, pre.512 and older
    get it."""
    stable = release("v1.1.0", "Fewer crashes.", prerelease=False)
    stable["body"] += "\n\nBuilt from v1.1.0-pre.512 (the tested test version)."
    out = [
        stable,
        release("v1.1.0-pre.514", "Later."),
        release("v1.1.0-pre.513", "Late."),
        release("v1.1.0-pre.512", "Fewer crashes."),
        release("v1.0.0", prerelease=False),
    ]
    for installed, test, offered in (
        ("1.1.0-pre.513", False, None),  # stable only: nothing newer than pre.513
        ("1.1.0-pre.514", False, None),
        ("1.1.0-pre.513", True, "v1.1.0-pre.514"),  # not the stable, which sorts above by name
        ("1.1.0-pre.512", False, "v1.1.0"),  # the tested one itself: offered the stamped build
        ("1.1.0-pre.500", False, "v1.1.0"),
        ("1.0.0", False, "v1.1.0"),
        ("1.1.0", False, None),
        ("1.1.0", True, "v1.1.0-pre.514"),  # the stamped build counts as pre.512
    ):
        check = UpdateCheck(installed, lambda: True, fetch=lambda: out, clock=lambda: 1.0,
                            test_versions=lambda test=test: test)  # fmt: skip
        assert check.check().newest == offered, (installed, test)
    with_test = candidates(out, "1.0.0", test_versions=True)
    assert tags(with_test)[:4] == ["v1.1.0-pre.514", "v1.1.0-pre.513", "v1.1.0", "v1.1.0-pre.512"]
    assert whats_new(with_test, "1.1.0-pre.513") == ["Later."]  # not the stable's bullets
    assert whats_new(with_test, "1.1.0") == ["Later.", "Late."]


def test_the_switch_decides_whether_test_versions_are_offered(tmp_path):
    out = [release("v1.1.0-pre.520"), release("v1.0.0", prerelease=False)]
    on = {"test": False}
    check = UpdateCheck("1.0.0", lambda: True, fetch=lambda: out, clock=lambda: 1.0,
                        test_versions=lambda: on["test"])  # fmt: skip
    assert check.check().newest is None
    on["test"] = True
    assert check.check().newest == "v1.1.0-pre.520"
    assert not config.test_versions()  # off by default, for everyone (#454)


def test_whats_new_lists_every_release_since_mine_once():
    assert whats_new(RELEASES, "0.5.405") == [
        "Grímsvötn is now **recognized**.",
        "A quiet chat no longer splits a match.",
        "(+ 1 behind-the-scenes change)",
    ]
    many = [release(f"v0.6.{n}", f"Change {n}.") for n in range(30, 0, -1)]
    notes = whats_new(many, "0.5.0")
    assert len(notes) == NOTES_CAP + 1 and notes[-1] == f"... and {30 - NOTES_CAP} more"


def test_a_newer_version_is_found_and_logged(caplog):
    caplog.set_level(logging.INFO, "yaptracker.updates")
    check = UpdateCheck("0.5.405", lambda: True, fetch=lambda: RELEASES, clock=lambda: 1000.0)
    found = check.check()
    assert (found.newest, check.newest) == ("v0.5.412", "v0.5.412")
    assert found.notes[0] == "Grímsvötn is now **recognized**."
    assert "update: v0.5.412 is out (this is v0.5.405)" in caplog.text
    up_to_date = UpdateCheck("0.5.412", lambda: True, fetch=lambda: RELEASES)
    assert up_to_date.check().newest is None and "update: up to date (v0.5.412)" in caplog.text


def test_offline_is_one_log_line_and_no_banner(caplog):
    caplog.set_level(logging.INFO, "yaptracker.updates")

    def offline():
        raise urllib.error.URLError("getaddrinfo failed")

    check = UpdateCheck("0.5.405", lambda: True, fetch=offline)
    found = check.check()
    assert check.newest is None and "getaddrinfo failed" in found.error
    assert caplog.text.count("update: check failed (URLError") == 1


def test_once_a_day_never_in_a_match_and_switchable():
    now, in_match, on = [0.0], [True], [True]
    check = UpdateCheck("0.5.405", lambda: on[0], busy=lambda: in_match[0],
                        fetch=lambda: RELEASES, clock=lambda: now[0])  # fmt: skip
    assert not check.due()  # in a match: after it
    in_match[0] = False
    assert check.due()
    check.check()
    now[0] = DAY_S - 1
    assert not check.due()
    now[0] = DAY_S
    assert check.due()
    on[0] = False
    assert not check.due()


@pytest.fixture
async def user():
    async with user_simulation(root=shell.root) as user:
        yield user


async def test_live_shows_the_banner_until_later(user: User, monkeypatch):
    config.save_setup_state("done")
    check = UpdateCheck("0.5.405", lambda: True, fetch=lambda: RELEASES)
    monkeypatch.setattr(runtime, "updates", check)
    await user.open("/")
    (banner,) = user.find(marker="update").elements
    assert "yt-hidden" in banner.classes  # never checked: nothing to say
    check.check()
    await user.should_see("YapTracker v0.5.412 is out.")
    user.find(marker="update-notes").click()
    await user.should_see("Grímsvötn is now recognized.")
    user.find(marker="update-later").click()
    assert "yt-hidden" in banner.classes


async def test_about_checks_now_and_has_the_switch(user: User, monkeypatch):
    config.save_setup_state("done")
    check = UpdateCheck("0.5.412", lambda: True, fetch=lambda: RELEASES)
    monkeypatch.setattr(runtime, "updates", check)
    await user.open("/")
    user.find(marker="nav-settings").click()
    await user.should_see("I look for a newer version once a day.")
    user.find(marker="update-check").click()
    await user.should_see("Up to date (v0.5.412), checked at")
    user.find(marker="update-switch").click()
    assert config.update_check() is False
    await user.should_see("For testing: get every new build, not only stable releases.")
    user.find(marker="test-versions-switch").click()  # (#454)
    assert config.test_versions() is True


def test_update_now_runs_from_the_install_root_only(monkeypatch, tmp_path):
    from yaptracker import updates

    monkeypatch.setattr(updates.sys, "platform", "win32")
    monkeypatch.setattr(updates.sys, "frozen", True, raising=False)
    monkeypatch.setattr(updates.sys, "executable", "/x/YapTracker/app/YapTracker.exe")
    assert updates.install_root() == Path("/x/YapTracker")
    assert updates.cannot_update_now() is None
    # an install by hand somewhere else: the setup only installs into ...\YapTracker\app
    monkeypatch.setattr(updates.sys, "executable", "/x/Games/YT/app/YapTracker.exe")
    assert "needs YapTracker in a folder named YapTracker" in updates.cannot_update_now()
    monkeypatch.setattr(updates.sys, "executable", "/x/Downloads/YapTracker/YapTracker.exe")
    assert updates.install_root() is None  # unpacked somewhere else: the setup.exe by hand
    assert "Only in the installed YapTracker" in updates.cannot_update_now()


ASSETS = [
    {"name": "YapTracker-0.5.412-win64.zip", "browser_download_url": "https://x/zip", "size": 9},
    {
        "name": "YapTracker-0.5.412-setup.exe",
        "browser_download_url": "https://github.com/x/releases/download/v0.5.412/setup.exe",
        "size": 118801724,
        "digest": "sha256:" + "ab" * 32,
    },
]
WITH_SETUP = [{**RELEASES[0], "assets": ASSETS}, *RELEASES[1:]]


def test_the_check_finds_the_new_versions_setup_exe():
    from yaptracker.updates import Setup, setup_of

    check = UpdateCheck("0.5.405", lambda: True, fetch=lambda: WITH_SETUP)
    assert check.check().setup == Setup(
        "YapTracker-0.5.412-setup.exe", ASSETS[1]["browser_download_url"], 118801724, "ab" * 32
    )
    assert setup_of(RELEASES[0]) is None  # a release from before the setup.exe (#44)
    odd = {"name": "..\\evil-setup.exe", "browser_download_url": "https://x", "size": 1}
    assert setup_of({"assets": [odd]}) is None  # the name becomes a file name: only ours
    plain = {"name": "YapTracker-1.4.0-pre.913-setup.exe", "browser_download_url": "https://x"}
    assert setup_of({"assets": [plain]}) == Setup(plain["name"], "https://x", None, None)


class FakeDownload:
    """A Download that goes where the test says."""

    made: list = []

    def __init__(self, url, target, expect=None, sha256=None):
        self.url, self.target, self.expect, self.sha256 = url, target, expect, sha256
        self.state, self.error, self.cancelled, self.started = "running", None, False, False
        self.at = Progress(0, 100 * 1024 * 1024, 0.0, 0, 4)
        FakeDownload.made.append(self)

    def start(self):
        self.started = True

    def cancel(self):
        self.cancelled = True

    def progress(self):
        return self.at


@pytest.fixture
def updater(monkeypatch, tmp_path):
    FakeDownload.made = []
    check = UpdateCheck("0.5.405", lambda: True, fetch=lambda: WITH_SETUP)
    check.check()
    started = []
    made = Updater(check, root=lambda: Path("/x/YapTracker"), directory=lambda: tmp_path,
                   start=lambda setup, root: started.append((setup, root)),
                   make=FakeDownload, tried=tmp_path / "data" / "update_tried.json",
                   cannot=lambda: None)  # fmt: skip
    made.started = started
    monkeypatch.setattr(runtime, "updates", check)
    monkeypatch.setattr(runtime, "updater", made)
    return made


def test_update_now_downloads_the_setup_then_runs_it(updater, tmp_path):
    assert updater.state == "idle" and updater.progress() is None
    updater.begin()
    (download,) = FakeDownload.made
    assert updater.state == "downloading" and download.started
    assert download.url == ASSETS[1]["browser_download_url"]  # the release's own URL
    assert download.target == tmp_path / "YapTracker-0.5.412-setup.exe"
    assert (download.expect, download.sha256) == (118801724, "ab" * 32)
    updater.begin()  # a second click, or the button in About: still the one download
    assert len(FakeDownload.made) == 1
    with pytest.raises(RuntimeError):
        updater.install()  # not before the setup is here
    assert not updater.restart_by_itself(in_match=False)

    download.state = "done"
    assert updater.state == "ready"
    assert updater.restart_by_itself(in_match=False)  # outside a match: one click was enough
    assert not updater.restart_by_itself(in_match=False)  # said once
    updater.install()
    assert updater.started == [(download.target, Path("/x/YapTracker"))]
    assert updater.state == "installing"


def test_in_a_match_the_restart_waits_for_a_click(updater):
    updater.begin()
    FakeDownload.made[0].state = "done"
    assert not updater.restart_by_itself(in_match=True)
    assert not updater.restart_by_itself(in_match=False)  # nor behind your back after the match
    assert updater.state == "ready"
    updater.install()  # "Restart to update"
    assert updater.state == "installing"


def test_a_failed_download_says_why_and_can_be_tried_again(updater):
    updater.begin()
    first = FakeDownload.made[0]
    first.state, first.error = "failed", "no connection"
    assert (updater.state, updater.problem) == ("failed", "Download failed: no connection.")
    updater.begin()  # Try again
    assert len(FakeDownload.made) == 2 and updater.state == "downloading"
    assert updater.problem is None


def test_cancel_goes_back_to_update_now_at_once(updater):
    updater.begin()
    updater.cancel()
    assert FakeDownload.made[0].cancelled
    assert updater.state == "idle"  # though its connections may take a moment to end
    updater.begin()
    assert len(FakeDownload.made) == 2 and updater.state == "downloading"
    updater.stop()  # the app closes mid-download
    assert FakeDownload.made[1].cancelled


def test_a_setup_that_cant_start_can_be_downloaded_again(updater):
    def scanner_took_it(setup, root):
        raise FileNotFoundError(2, "The system cannot find the file specified")

    updater._start = scanner_took_it
    updater.begin()
    FakeDownload.made[0].state = "done"
    with pytest.raises(FileNotFoundError):
        updater.install()
    assert updater.state == "failed"
    assert updater.problem == "The setup couldn't start: the setup.exe is gone (a virus scanner?)."
    assert not updater.restart_by_itself(in_match=False)
    updater.begin()  # Try again: a fresh download
    assert len(FakeDownload.made) == 2 and updater.state == "downloading"


def test_update_now_only_where_the_setup_installs(updater):
    updater._cannot = lambda: "Update now needs YapTracker in a folder named YapTracker"
    updater.begin()
    FakeDownload.made[0].state = "done"
    with pytest.raises(RuntimeError):
        updater.install()
    assert updater.started == [] and updater.state == "failed"


def test_a_downloaded_setup_survives_a_failed_check_but_not_a_newer_version(updater):
    updater.begin()
    FakeDownload.made[0].state = "done"
    check = updater._check
    check._fetch = lambda: (_ for _ in ()).throw(OSError("offline"))
    check.check()  # the next daily look fails: no news
    assert check.newest is None and updater.state == "ready"
    newer = [{**WITH_SETUP[0], "tag_name": "v0.5.413"}, *WITH_SETUP]
    check._fetch = lambda: newer
    check.check()  # an even newer one is out: that's the one to get now
    assert updater.state == "idle"


def test_the_next_start_says_when_the_setup_didnt_go_through(updater, tmp_path):
    from yaptracker.update_download import after_setup

    tried, setup_log = tmp_path / "data" / "update_tried.json", tmp_path / "setup.log"
    updater.begin()
    FakeDownload.made[0].state = "done"
    updater.install()
    assert json.loads(tried.read_text(encoding="utf-8"))["to"] == "v0.5.412"

    # It went through: the new version runs, nothing to say
    assert after_setup("0.5.412", tried, setup_log) is None
    assert not tried.exists()  # read once

    # The old one came back: say so, with what the setup logged
    tried.write_text(json.dumps({"from": "0.5.405", "to": "v0.5.412"}), encoding="utf-8")
    setup_log.write_text(
        "2026-12-20 22:00:01.123   Log opened.\n"
        "2026-12-20 22:00:02.456   PrepareToInstall failed: Couldn't move the old YapTracker in"
        " C:\\x\\app aside. Is it still running? Close it and try again.\n",
        encoding="utf-8",
    )
    said = after_setup("0.5.405", tried, setup_log)
    assert said == (
        "The update to v0.5.412 didn't go through: you still have v0.5.405. The setup said: "
        "Couldn't move the old YapTracker in C:\\x\\app aside. Is it still running? Close it "
        "and try again."
    )
    assert after_setup("0.5.405", tried, setup_log) is None  # said once
    tried.write_text("{broken", encoding="utf-8")
    assert after_setup("0.5.405", tried, tmp_path / "none.log") is None


def test_a_release_without_a_setup_says_so(updater):
    updater._check.found.setup = None
    updater.begin()
    assert updater.state == "failed"
    assert updater.problem == "Download failed: v0.5.412 has no setup.exe."
    assert FakeDownload.made == []


def test_the_setup_runs_silently_and_starts_yaptracker_again(monkeypatch, tmp_path):
    from yaptracker import update_download

    setup, root = tmp_path / "YapTracker-update" / "YapTracker-1.4.0-setup.exe", Path("C:/Y T")
    assert update_download.setup_command(setup, root) == [
        str(setup), "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/RELAUNCH", "/UPDATE",
        f"/DIR={root / 'app'}", f"/LOG={setup.parent / 'setup.log'}",
    ]  # fmt: skip
    started = []
    monkeypatch.setenv("_PYI_APPLICATION_HOME_DIR", "C:/old/app/_internal")
    monkeypatch.setattr(update_download.subprocess, "Popen",
                        lambda cmd, **kw: started.append((cmd, kw)))  # fmt: skip
    update_download.run_setup(setup, root)
    ((cmd, how),) = started
    assert cmd[0] == str(setup) and "powershell" not in " ".join(cmd).lower()
    assert "_PYI_APPLICATION_HOME_DIR" not in how["env"]  # the new YapTracker starts fresh
    assert "PATH" in how["env"]


def test_the_bars_words():
    mb = 1024 * 1024
    assert bar_texts(Progress(int(31.2 * mb), int(66.4 * mb), 8.4 * mb, 0, 4), False) == (
        "Pushing the payload", "46% · 31.2 / 66.4 MB · 8.4 MB/s", pytest.approx(0.4699, abs=1e-3)
    )  # fmt: skip
    assert bar_texts(Progress(62 * mb, int(66.4 * mb), 8.4 * mb, 0, 4), False)[0] == (
        "OVERTIME! Push!"
    )
    assert bar_texts(Progress(62 * mb, int(66.4 * mb), 0.1 * mb, 1, 4), True)[:2] == (
        "Slow line, reconnecting", "93% · 62.0 / 66.4 MB · 0.1 MB/s"
    )  # fmt: skip
    assert bar_texts(Progress(3 * mb, None, 1.5 * mb, 0, 1), False) == (
        "Pushing the payload", "3.0 MB so far · 1.5 MB/s", 0.0
    )  # fmt: skip


def hidden(user, marker):
    return "yt-hidden" in next(iter(user.find(marker=marker).elements)).classes


def texts(user, marker):
    return {element.text for element in user.find(marker=marker).elements}


async def said(user, text):
    await seen(lambda: text in texts(user, "update-now-said"), f"it says: {text}")


async def seen(condition, what):
    for _ in range(100):  # the button looks again twice a second; CI runners are slow
        if condition():
            return
        await asyncio.sleep(0.1)
    raise AssertionError(f"never happened: {what}")


async def test_update_now_works_any_time_and_says_why_it_cant(user: User, monkeypatch, updater):
    """#416: no "After this match": Marv decides when to update (a menu line had started a
    match that never ended, and the button stayed greyed out). #773: it downloads in the app."""
    from yaptracker import updates
    from yaptracker.ui import updates as ui_updates

    config.save_setup_state("done")
    await user.open("/")
    await user.should_see("YapTracker v0.5.412 is out.")
    button = next(iter(user.find(marker="update-now").elements))
    assert "Only in the installed YapTracker" in button.props["title"]  # this is a source run
    quits = []
    monkeypatch.setattr(updates, "cannot_update_now", lambda: None)
    monkeypatch.setattr(ui_updates, "quit_app", lambda: quits.append("quit"))
    monkeypatch.setattr(runtime, "matches", SimpleNamespace(running=True))  # a match runs
    await seen(lambda: "disabled" not in button.props, "Update now can be clicked")
    assert hidden(user, "update-bar") and hidden(user, "update-restart")

    user.find(marker="update-now").click()
    (download,) = FakeDownload.made
    await user.should_see("Pushing the payload")
    await said(user, "YapTracker keeps reading chat meanwhile.")
    assert hidden(user, "update-now") and not hidden(user, "update-bar")
    download.at = Progress(62 * 1024 * 1024, 100 * 1024 * 1024, 2.5 * 1024 * 1024, 1, 4)
    await seen(lambda: "62% · 62.0 / 100.0 MB · 2.5 MB/s" in texts(user, "update-numbers"),
               "the bar's numbers follow the download")  # fmt: skip
    assert "Slow line, reconnecting" in texts(user, "update-what")

    download.state = "done"  # in a match: the restart is yours to click
    await said(user, "Ready. YapTracker closes for a moment and comes back.")
    assert not hidden(user, "update-restart") and updater.started == []
    user.find(marker="update-restart").click()
    await said(user, "GG. YapTracker closes now and is back in a minute.")
    assert updater.started == [(download.target, Path("/x/YapTracker"))]
    await seen(lambda: quits == ["quit"], "YapTracker quits for the setup")
    notes = json.loads((paths.data_dir() / "whats_new.json").read_text(encoding="utf-8"))
    assert notes["to"] == "0.5.412"  # What's new is ready for the new version's first start


async def test_outside_a_match_one_click_updates(user: User, monkeypatch, updater):
    from yaptracker import updates
    from yaptracker.ui import updates as ui_updates

    config.save_setup_state("done")
    quits = []
    monkeypatch.setattr(updates, "cannot_update_now", lambda: None)
    monkeypatch.setattr(ui_updates, "quit_app", lambda: quits.append("quit"))
    await user.open("/")
    await user.should_see("YapTracker v0.5.412 is out.")
    user.find(marker="update-now").click()
    await user.should_see("Pushing the payload")
    FakeDownload.made[0].state = "done"
    await said(user, "GG. YapTracker closes now and is back in a minute.")
    assert len(updater.started) == 1  # once, though Live and Settings both show the button
    await seen(lambda: quits == ["quit"], "YapTracker quits for the setup")


async def test_cancel_and_a_failed_download_in_the_app(user: User, monkeypatch, updater):
    from yaptracker import updates

    config.save_setup_state("done")
    monkeypatch.setattr(updates, "cannot_update_now", lambda: None)
    await user.open("/")
    await user.should_see("YapTracker v0.5.412 is out.")
    user.find(marker="update-now").click()
    await user.should_see("Pushing the payload")
    user.find(marker="update-cancel").click()
    await seen(lambda: not hidden(user, "update-now"), "Update now is back after Cancel")
    assert FakeDownload.made[0].cancelled

    user.find(marker="update-now").click()
    second = FakeDownload.made[1]
    second.state, second.error = "failed", "no connection"
    await said(user, "Download failed: no connection. YapTracker stays as it is.")
    assert not hidden(user, "update-again")
    user.find(marker="update-again").click()
    await user.should_see("Pushing the payload")
    assert len(FakeDownload.made) == 3


async def test_the_app_says_when_an_update_didnt_go_through(user: User, monkeypatch, updater):
    from yaptracker import updates

    config.save_setup_state("done")
    monkeypatch.setattr(updates, "cannot_update_now", lambda: None)
    updater.before = "The update to v0.5.412 didn't go through: you still have v0.5.405."
    await user.open("/")
    await user.should_see("YapTracker v0.5.412 is out.")
    await said(user, updater.before)  # the last try, after the old one came back

    def blocked(setup, root):
        raise PermissionError(13, "Access is denied")

    updater._start = blocked
    user.find(marker="update-now").click()
    await said(user, "YapTracker keeps reading chat meanwhile.")
    FakeDownload.made[0].state = "done"  # outside a match the restart is tried by itself: fails
    await said(
        user,
        "The setup couldn't start: Windows didn't let it start (a virus scanner?). "
        "YapTracker stays as it is.",
    )
    assert not hidden(user, "update-again")  # and Try again downloads it anew
