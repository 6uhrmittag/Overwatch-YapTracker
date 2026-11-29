"""The window: icon rail and view switching, via NiceGUI's simulated user (no browser)."""

import asyncio
import os
import time

import pytest
from nicegui.testing import User, user_simulation

from yaptracker import __version__
from yaptracker.ui import shell


@pytest.fixture
async def user():
    async with user_simulation(root=shell.root) as user:
        yield user


@pytest.fixture(autouse=True)
def _set_up_already():
    """Most tests are about the views after setup; the wizard tests start fresh (#76)."""
    from yaptracker import config

    config.save_setup_state("done")


def first_start():
    from yaptracker import config, paths

    paths.config_file().unlink()
    config.forget()


async def test_opens_on_live(user: User):
    await user.open("/")
    await user.should_see("Live")
    await user.should_see("Waiting for Overwatch. I'll be right here.")


@pytest.mark.parametrize(
    ("key", "text"),
    [
        ("yappers", "Yappers"),
        ("sessions", "Sessions"),
        ("search", "Search"),
        ("settings", "Settings"),
        ("live", "This match"),
    ],
)
async def test_rail_switches_views(user: User, key: str, text: str):
    await user.open("/")
    user.find(marker=f"nav-{key}").click()
    await user.should_see(text)
    assert "is-active" in user.find(marker=f"nav-{key}").elements.pop().classes


async def test_settings_shows_version(user: User):
    await user.open("/")
    user.find(marker="nav-settings").click()
    await user.should_see(f"YapTracker {__version__}")


def test_rail_has_all_five_views():
    assert [v.label for v in shell.VIEWS] == ["Live", "Yappers", "Sessions", "Search", "Settings"]


async def test_calibration_saves_the_box_for_the_screenshots_resolution(user: User, monkeypatch):
    from yaptracker import config, demo

    monkeypatch.setattr(demo, "ENABLED", True)
    await user.open("/")
    user.find(marker="nav-settings").click()
    await user.should_see("Not calibrated yet", retries=5)
    user.find(marker="calibrate").click()
    await user.should_see("Show me the chat box")
    await user.should_see("615 × 395 px at 55, 510")
    user.find(marker="save").click()
    await user.should_see("Saved")
    await user.should_see("16:9 screens: drawn at 2560×1440, 615 × 395 px at 55, 510")
    assert "16:9" in config.saved_chat_boxes()


async def test_calibration_shows_what_ocr_reads(user: User, monkeypatch):
    from yaptracker import demo

    monkeypatch.setattr(demo, "ENABLED", True)
    await user.open("/")
    user.find(marker="nav-settings").click()
    user.find(marker="calibrate").click()
    # OCR runs in the background; slow CI boxes. No exact count: on this drawn demo picture the
    # "[" of a system line comes and goes with the detection size (#115), real chat reads better.
    await user.should_see("not the wahoo guy again", retries=300)
    await user.should_see("SirPeelsALot (Reinhardt):", retries=5)
    await user.should_see("yaps", retries=5)


async def test_me_and_my_crew_saves_names(user: User):
    from yaptracker import config

    await user.open("/")
    user.find(marker="nav-settings").click()
    await user.should_see("Me & my crew")
    user.find(marker="add-crew").trigger("keydown.enter", "Void")
    await user.should_see("Saved")
    assert config.identity().crew == ("Void",)
    user.find(marker="remove-Void").click()
    await user.should_not_see(marker="remove-Void")
    assert config.identity().crew == ()


async def test_live_view_follows_the_capture(user: User, monkeypatch):
    import numpy as np

    from yaptracker import config, runtime
    from yaptracker.capture.source import Frame
    from yaptracker.capture.watcher import CaptureWatcher

    watcher = CaptureWatcher(lambda: None, lambda _: None)
    monkeypatch.setattr(runtime, "watcher", watcher)
    await user.open("/")
    await user.should_see("Waiting for Overwatch")
    watcher.state, watcher.frames = "capturing", 1
    watcher.last_frame = Frame(0.0, np.zeros((395, 615, 3), np.uint8))
    user.find(marker="nav-yappers").click()
    user.find(marker="nav-live").click()
    await user.should_see("Listening for yaps")
    (preview,) = user.find(marker="preview").elements
    assert "yt-hidden" in preview.classes  # hidden by default: it distracts in play (#163)
    user.find(marker="toggle-preview").click()
    await user.should_see("Chat box 615 \u00d7 395 px, 1 frames")
    assert "yt-hidden" not in preview.classes and config.show_what_i_see()
    user.find(marker="preview-hide").click()
    assert "yt-hidden" in preview.classes and not config.show_what_i_see()


async def test_pause_button_pauses_and_says_so(user: User, monkeypatch):
    from yaptracker import runtime
    from yaptracker.pause import Pause

    monkeypatch.setattr(runtime, "pause", Pause())
    await user.open("/")
    user.find(marker="pause").click()
    await user.should_see("Paused")
    await user.should_see("Ears covered. Nothing is being saved.")
    await user.should_see("Resume")
    user.find(marker="pause").click()
    await user.should_see("Waiting for Overwatch")
    assert not runtime.pause.paused


async def test_start_with_windows_is_explained_outside_the_installed_app(user: User):
    await user.open("/")
    user.find(marker="nav-settings").click()
    await user.should_see("Start with Windows")
    await user.should_see("Only in the installed app (tools/update.ps1).")


async def test_live_hints_once_when_the_window_size_changes(user: User, monkeypatch):
    from yaptracker import config, runtime
    from yaptracker.capture.source import Region
    from yaptracker.capture.watcher import CaptureWatcher

    config.save_chat_region(2560, 1440, Region(55, 510, 615, 395))
    watcher = CaptureWatcher(lambda: None, lambda _: None)
    watcher.state = "capturing"
    monkeypatch.setattr(runtime, "watcher", watcher)
    monkeypatch.setattr(runtime, "window_size", (1920, 1080))
    await user.open("/")
    await user.should_see("Overwatch runs at 1920×1080 now.")
    user.find(marker="size-ok").click()
    assert not config.size_needs_check(1920, 1080)


async def test_settings_shows_what_is_stored(user: User, monkeypatch, tmp_path):
    from yaptracker import runtime
    from yaptracker.store.repo import Store

    store = Store.open(tmp_path / "yaptracker.db", tmp_path / "backups")
    match = store.start_match(store.start_session(1.0), 1.0, "gap")
    store.add_message(ts=1.0, channel="match", text="gg", match_id=match)
    monkeypatch.setattr(runtime, "store", store)
    await user.open("/")
    user.find(marker="nav-settings").click()
    await user.should_see("1 yap, 1 match, 0 yappers")
    store.close()


def test_counts_read_like_a_person_wrote_them():
    from yaptracker.ui.components import count

    counts = [count(n, "match", "matches") for n in (0, 1, 2)]
    assert counts == ["0 matches", "1 match", "2 matches"]


async def test_live_says_the_match_state_in_words(user: User, monkeypatch, tmp_path):
    from yaptracker import runtime
    from yaptracker.capture.watcher import CaptureWatcher
    from yaptracker.matches import MatchTracker
    from yaptracker.pause import Pause
    from yaptracker.store.repo import Store

    store = Store.open(tmp_path / "yaptracker.db", tmp_path / "backups")
    tracker = MatchTracker(store, Pause())
    tracker.capture_alive()
    watcher = CaptureWatcher(lambda: None, lambda _: None)
    watcher.state = "capturing"
    monkeypatch.setattr(runtime, "watcher", watcher)
    monkeypatch.setattr(runtime, "matches", tracker)
    await user.open("/")
    await user.should_see("Between matches")
    await user.should_see("In the queue or menu · the next match starts at hero select")
    await user.should_see("Start match")  # only if hero select was missed (#269)
    tracker.new_match(source="heroselect", mode="UNRANKED", map_name="KING'S ROW")
    await user.should_see("In a match", retries=50)  # the next refresh
    await user.should_see("King's Row · Unranked · 0:0")
    await user.should_see("This match")
    await user.should_see("End match")  # only if the result screen was missed (#269)
    tracker.end_match(outcome="victory")
    await user.should_see("Match over", retries=50)  # the next refresh
    await user.should_see("waiting for the next one")
    await user.should_see("Last match · Victory")  # its lines stay until the next match
    store.close()


async def test_live_says_loudly_when_nothing_is_recorded(user: User, monkeypatch, tmp_path):
    from yaptracker import runtime
    from yaptracker.capture.health import CaptureHealth
    from yaptracker.store.repo import Store

    store = Store.open(tmp_path / "yaptracker.db", tmp_path / "backups")
    now = [time.time()]
    health = CaptureHealth(store, clock=lambda: now[0])
    health.lost("crash")
    now[0] += 30  # the banner waits 10 s (#506)
    monkeypatch.setattr(runtime, "health", health)
    await user.open("/")
    await user.should_see("(capture stopped). I'm restarting it.")  # what to do (#137)
    await user.should_see("Not recording")
    await user.should_see("Overwatch is running, but I can't see it right now.")
    store.close()


async def test_live_says_reconnecting_quietly_for_a_short_gap(user: User, monkeypatch, tmp_path):
    from yaptracker import runtime
    from yaptracker.capture.health import CaptureHealth
    from yaptracker.store.repo import Store

    store = Store.open(tmp_path / "yaptracker.db", tmp_path / "backups")
    health = CaptureHealth(store)
    health.lost("no_frames")  # just now: Windows dropped the window, back in a second (#506)
    monkeypatch.setattr(runtime, "health", health)
    await user.open("/")
    await user.should_see("Reconnecting to Overwatch\u2026")
    await user.should_see("I'm picking it up again, nothing to do.")
    await user.should_not_see("Not recording")
    store.close()


async def test_open_logs_is_greyed_out_off_windows(user: User):
    await user.open("/")
    user.find(marker="nav-settings").click()
    await user.should_see(marker="open-logs")
    button = next(iter(user.find(marker="open-logs").elements))
    assert "disabled" in button.props


async def test_open_logs_opens_the_folder_on_windows(user: User, monkeypatch):
    from yaptracker import logs

    opened = []
    monkeypatch.setattr(logs, "folder_opens", lambda: True)
    monkeypatch.setattr(logs, "open_folder", lambda: opened.append(True))
    await user.open("/")
    user.find(marker="nav-settings").click()
    button = next(iter(user.find(marker="open-logs").elements))
    assert "disabled" not in button.props
    user.find(marker="open-logs").click()
    assert opened == [True]


async def test_settings_shows_debug_samples_and_their_size(user: User, monkeypatch, tmp_path):
    from yaptracker import config, runtime
    from yaptracker.debug import DebugSamples

    sample = tmp_path / "debug" / time.strftime("%Y-%m-%d") / "12-00-00-end"  # older: cleaned up
    sample.mkdir(parents=True)
    (sample / "a.jpg").write_bytes(b"x" * 2_500_000)
    debug = DebugSamples(tmp_path / "debug", config.debug_samples)
    monkeypatch.setattr(runtime, "debug", debug)
    await user.open("/")
    user.find(marker="nav-settings").click()
    await user.should_see("Debug samples: \u2026, kept 14 days and 1 GB at most")  # counting (#387)
    debug.start(background=False)
    await user.should_see("Debug samples: 2.5 MB, kept 14 days and 1 GB at most")
    assert config.debug_samples()  # on in pre-releases
    user.find(marker="debug-switch").click()
    assert not config.debug_samples()


async def test_first_start_walks_through_setup_and_ends_on_live(user: User, monkeypatch):
    from yaptracker import config, demo

    monkeypatch.setattr(demo, "ENABLED", True)  # the demo screenshot stands in for the game
    first_start()
    await user.open("/")
    await user.should_see("Let's find Overwatch")
    await user.should_see("Start Overwatch, I'll wait right here.")
    user.find(marker="setup-next").click()
    await user.should_see("Show me the chat box")  # step 2: the calibration from #10
    user.find(marker="save").click()  # the demo screenshot and the usual box: one click
    await user.should_see("Who are you?")
    await user.should_see("Me & my crew")
    await user.should_see("Start with Windows")
    user.find(marker="add-me").trigger("keydown.enter", "Marv#2718")
    await user.should_see(marker="remove-Marv#2718")
    user.find(marker="setup-done").click()
    await user.should_see("This match")
    assert config.setup_state() == "done"
    (name_hint,) = user.find(marker="no-name").elements
    assert "yt-hidden" in name_hint.classes  # it knows my name: no reminder


async def test_setup_without_my_name_nudges_once_and_live_reminds(user: User, monkeypatch):
    from yaptracker import demo

    monkeypatch.setattr(demo, "ENABLED", True)
    first_start()
    await user.open("/")
    user.find(marker="setup-next").click()
    await user.should_see("Show me the chat box")
    user.find(marker="save").click()
    await user.should_see("Who are you?")
    user.find(marker="setup-done").click()  # no name: a nudge first (#168)
    (nudge,) = user.find(marker="no-name").elements
    assert "yt-hidden" not in nudge.classes  # still on step 3, with the nudge
    await user.should_see("Add at least your own name, otherwise I'll greet you as a stranger.")
    await user.should_see("Go play without my name")
    user.find(marker="setup-done").click()
    await user.should_see("This match")
    (name_hint,) = user.find(marker="no-name").elements
    assert "yt-hidden" not in name_hint.classes
    await user.should_see("I don't know your name yet, so I might greet you as a stranger.")
    user.find(marker="add-my-name").click()
    await user.should_see("Me & my crew")


async def test_skipping_setup_reminds_once(user: User):
    from yaptracker import config

    first_start()
    await user.open("/")
    user.find(marker="skip-setup").click()
    await user.should_see("Setup skipped: I'm using the usual chat spot")
    user.find(marker="setup-ok").click()
    assert config.setup_state() == "skipped-seen"
    await user.open("/")
    await user.should_see("This match")
    await user.should_not_see("Setup skipped")


async def test_setup_can_run_again_from_settings(user: User):
    await user.open("/")
    user.find(marker="nav-settings").click()
    user.find(marker="run-setup").click()
    await user.should_see("Let's find Overwatch")
    user.find(marker="skip-setup").click()
    await user.should_see("Settings")


def test_installs_from_before_the_wizard_count_as_set_up(tmp_path):
    from yaptracker import config
    from yaptracker.capture.source import Region

    path = tmp_path / "config.json"
    assert config.setup_state(path) is None
    config.save_chat_region(2560, 1440, Region(55, 510, 615, 395), path)
    assert config.setup_state(path) == "done"


async def test_calibrate_takes_the_screenshot_from_the_running_game(user: User, monkeypatch):
    import numpy as np

    from yaptracker import demo, runtime
    from yaptracker.capture.watcher import CaptureWatcher

    game = np.ascontiguousarray(np.asarray(demo.screenshot())[:, :, ::-1])
    taken = []
    watcher = CaptureWatcher(lambda: None, lambda _: None)
    watcher.state = "capturing"
    monkeypatch.setattr(watcher, "snapshot", lambda timeout=2.0: taken.append(1) or game)
    monkeypatch.setattr(runtime, "watcher", watcher)
    await user.open("/")
    user.find(marker="nav-settings").click()
    user.find(marker="calibrate").click()
    await user.should_see("This is Overwatch right now.")
    await user.should_see("615 × 395 px at 55, 510")  # the usual box, pre-filled
    user.find(marker="take-new").click()
    await user.should_see(marker="use-file")
    for _ in range(50):
        if len(taken) == 2:
            break
        await asyncio.sleep(0.05)
    assert len(taken) == 2


async def test_live_streams_the_chat_of_this_match(user: User, monkeypatch, tmp_path):
    from yaptracker import runtime
    from yaptracker.matches import MatchTracker
    from yaptracker.pause import Pause
    from yaptracker.store.repo import Store

    store = Store.open(tmp_path / "yaptracker.db", tmp_path / "backups")
    tracker = MatchTracker(store, Pause())
    tracker.capture_alive()
    tracker.chat_changed()
    start, match = tracker.match_started_at, tracker.match_id
    store.add_message(ts=start + 5, channel="match", speaker_raw="NoodleBonk", text="WAHOOOO",
                      match_id=match)  # fmt: skip
    store.add_message(ts=start + 65, channel="team", speaker_raw="tortillaTank", text="o/",
                      match_id=match, role="me")  # fmt: skip
    glitch = store.add_message(ts=start + 70, channel="system", speaker_raw="gremlin.exe",
                               text="[gremlin.exe] started playing Overwatch. EM",
                               match_id=match)  # fmt: skip
    monkeypatch.setattr(runtime, "store", store)
    monkeypatch.setattr(runtime, "matches", tracker)
    await user.open("/")
    await user.should_see("WAHOOOO")
    await user.should_see("NoodleBonk:")
    await user.should_see("you:")  # own lines (#74)
    await user.should_see("1:05")  # time in the match
    await user.should_see("3 yaps · 2 yappers")
    store.update_message(glitch, channel="system", speaker_raw="gremlin.exe",
                         text="[gremlin.exe] started playing Overwatch.")  # fmt: skip
    await user.should_not_see("Overwatch. EM", retries=50)  # the better reading replaced it
    await user.should_see("[gremlin.exe] started playing Overwatch.")
    tracker.new_match()  # the next match starts with an empty feed
    await user.should_see("0 yaps · 0 yappers", retries=50)
    await user.should_not_see("WAHOOOO")
    store.close()


async def test_settings_shows_the_last_daily_backup(user: User):
    from yaptracker import paths

    await user.open("/")
    user.find(marker="nav-settings").click()
    await user.should_see("No daily backup yet")
    paths.backup_dir().mkdir(parents=True, exist_ok=True)
    backup = paths.backup_dir() / "yaptracker-2026-10-01.db"
    backup.write_bytes(b"x")
    noon = time.mktime(time.localtime()[:3] + (12, 0, 0, 0, 0, -1))  # today at noon (#659)
    os.utime(backup, (noon, noon))
    user.find(marker="nav-live").click()
    user.find(marker="nav-settings").click()
    await user.should_see("Last backup: today 12:00 · 1 kept")


async def test_an_icon_shows_as_a_chip_and_the_line_opens_its_picture(user: User, monkeypatch,
                                                                       tmp_path):  # fmt: skip
    import numpy as np

    from yaptracker import runtime
    from yaptracker.capture.source import Region
    from yaptracker.lines import LinePictures
    from yaptracker.matches import MatchTracker
    from yaptracker.pause import Pause
    from yaptracker.store.repo import Store

    store = Store.open(tmp_path / "yaptracker.db", tmp_path / "backups")
    tracker = MatchTracker(store, Pause())
    tracker.capture_alive()
    tracker.chat_changed()
    pictures = LinePictures(tmp_path / "lines")
    ts = tracker.match_started_at + 3
    message = store.add_message(ts=ts, channel="team", speaker_raw="NoodleBonk",
                                text="Thanks! ◇", match_id=tracker.match_id,
                                has_glyphs=True)  # fmt: skip
    pictures.save(message, ts, np.full((80, 615, 3), 90, np.uint8), Region(14, 28, 200, 24))
    monkeypatch.setattr(runtime, "store", store)
    monkeypatch.setattr(runtime, "matches", tracker)
    monkeypatch.setattr(runtime, "pictures", pictures)
    await user.open("/")
    await user.should_see("Thanks!")
    await user.should_see('class="yt-glyph"')  # the ◇ is a chip, not a bare character
    user.find(marker="chat-line").click()  # in the browser, a click on the text bubbles up
    await user.should_see(marker="line-picture")
    store.close()


async def test_the_save_hotkey_has_a_button_too(user: User, monkeypatch, tmp_path):
    """#137: nothing is only reachable by hotkey."""
    import numpy as np

    from yaptracker import config, runtime
    from yaptracker.debug import DebugSamples

    monkeypatch.setattr(runtime, "debug", DebugSamples(tmp_path / "debug", config.debug_samples))
    await user.open("/")
    user.find(marker="nav-settings").click()
    await user.should_see("Save the last 20 s")
    user.find(marker="save-chat").click()
    await user.should_see("Nothing read in the last 20 s")
    runtime.debug.chat_read(1.0, np.zeros((10, 10, 3), np.uint8), [], [], [])
    user.find(marker="save-chat").click()
    await user.should_see("Kept in ")


async def test_settings_explain_themselves(user: User):
    await user.open("/")
    user.find(marker="nav-settings").click()
    await user.should_see("When the limit is reached, the oldest months go first.")  # (#389)
    user.find(marker="calibrate").click()
    await user.should_see(
        "Windows reading is only for when neither starts."
    )  # the OCR engine switch


async def test_a_nearly_full_disk_is_said_in_live(user: User, monkeypatch, tmp_path):
    from yaptracker import runtime
    from yaptracker.debug import DebugSamples

    await user.open("/")
    (banner,) = user.find(marker="disk-low").elements
    assert "yt-hidden" in banner.classes
    debug = DebugSamples(tmp_path / "debug", lambda: True, free=lambda _: 0)
    monkeypatch.setattr(runtime, "debug", debug)  # less than 1 GB free (#452)
    for _ in range(30):  # Live looks again every second
        if "yt-hidden" not in banner.classes:
            break
        await asyncio.sleep(0.1)
    assert "yt-hidden" not in banner.classes
    await user.should_see("Disk almost full: debug samples paused")


async def test_a_broken_settings_file_is_said_once_in_live(user: User, tmp_path):
    from yaptracker import config

    await user.open("/")
    config.broken = tmp_path / "config.broken-20261016-200000.json"  # found at start (#456)
    (banner,) = user.find(marker="config-broken").elements
    for _ in range(30):  # Live looks again every second
        if "yt-hidden" not in banner.classes:
            break
        await asyncio.sleep(0.1)
    await user.should_see("Your settings file was broken, so the defaults are back.")
    user.find(marker="config-broken-ok").click()
    assert "yt-hidden" in banner.classes and config.broken is None


async def test_live_says_when_it_reads_chat_from_the_last_session(user: User, monkeypatch):
    from types import SimpleNamespace

    from yaptracker import runtime
    from yaptracker.later import Backlog

    waiting = Backlog({7: (3, 0)}, 1.0, False, None, restored=3)  # kept at the last quit (#474)
    reader = SimpleNamespace(backlog=lambda: waiting, tidy_frames=[], tidied=None,
                             wants_reread=lambda: False)  # fmt: skip
    monkeypatch.setattr(runtime, "reader", reader)
    await user.open("/")
    await user.should_see("Reading 3 chat pictures from your last session (under a minute).")


async def test_reads_failing_in_a_row_are_said_in_live(user: User, monkeypatch):
    from types import SimpleNamespace

    from yaptracker import runtime
    from yaptracker.reader import FAIL_LIMIT

    class NothingKept(tuple):  # nothing waiting, nothing from the last session (#474)
        def restored(self) -> int:
            return 0

    later = NothingKept()
    reader = SimpleNamespace(failing=FAIL_LIMIT, later=later, tidy_frames=(), tidied=None,
                             wants_reread=lambda: False)  # fmt: skip
    monkeypatch.setattr(runtime, "reader", reader)
    await user.open("/")
    (banner,) = user.find(marker="reads-failing").elements
    for _ in range(30):
        if "yt-hidden" not in banner.classes:
            break
        await asyncio.sleep(0.1)
    assert "yt-hidden" not in banner.classes  # (#457)
    reader.failing = 0
    for _ in range(30):
        if "yt-hidden" in banner.classes:
            break
        await asyncio.sleep(0.1)
    assert "yt-hidden" in banner.classes


async def test_settings_records_the_chat_for_one_evening(user: User):
    """#654: off by default; on, it says until when, and off again."""
    from yaptracker import config
    from yaptracker.recorder import RECORD_S

    await user.open("/")
    user.find(marker="nav-settings").click()
    await user.should_see("Record the chat box for one evening")
    await user.should_see("Not recording.")
    user.find(marker="record-switch").click()
    until = config.record_chat_until()
    assert 0 < until - time.time() <= RECORD_S
    await user.should_see(f"Recording until {time.strftime('%H:%M', time.localtime(until))}.")
    user.find(marker="record-switch").click()
    assert config.record_chat_until() == 0.0
    await user.should_see("Not recording.")
