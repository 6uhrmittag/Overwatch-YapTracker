"""The window's start is watched (#877): a start that fails or hangs is tried once more, then
said, and never ends the app. Fake processes and a fake clock; one test with real processes."""

import inspect
import logging
import multiprocessing
import os
import sys
import time
from pathlib import Path

import pytest

from yaptracker import window_start
from yaptracker.window_start import Memory, Window

GB = 2**30
PLENTY = Memory(40 * GB, 93 * GB, 30 * GB, 200 * GB)
LOW = Memory(1 * GB, 93 * GB, 20 * GB, GB // 2)


class Proc:
    """A window process: `loads_at` / `dies_at` seconds after its start, or neither (hangs)."""

    def __init__(self, world, pid, loads_at=None, dies_at=None, code=1):
        self.world, self.pid, self.code = world, pid, code
        self.loads_at, self.dies_at = loads_at, dies_at
        self.started = self.exitcode = None
        self.killed = False

    def start(self):
        self.started = self.world.now

    def age(self):
        return self.world.now - self.started

    def is_alive(self):
        if self.exitcode is None and self.dies_at is not None and self.age() >= self.dies_at:
            self.exitcode = self.code
        return self.exitcode is None

    def kill(self):
        self.killed, self.exitcode = True, -9

    def join(self, timeout=None):
        pass

    def loaded(self):
        if self.loads_at is None or self.started is None or self.exitcode not in (None, 0):
            return False
        return self.age() >= self.loads_at


class World:
    """Runs a Window through scripted processes on a fake clock, until `until` seconds."""

    def __init__(self, *scripts, memory=PLENTY, until=600.0):
        self.now, self.until, self.memory = 0.0, until, memory
        self.procs = [Proc(self, 100 + n, **script) for n, script in enumerate(scripts)]
        self.made, self.told, self.always_alive = [], [], True
        self.window = Window(self.make, lambda: any(p.loaded() for p in self.made),
                             tell=self.told.append, memory=lambda: self.memory,
                             own_log=lambda: "WebView2 said no", clock=lambda: self.now,
                             wait=self.wait)  # fmt: skip

    def make(self):
        self.made.append(self.procs[len(self.made)])
        return self.made[-1]

    def wait(self, seconds):
        self.always_alive = self.always_alive and self.window.is_alive()
        self.now += seconds
        if self.now >= self.until:
            self.window.stop()

    def run(self):
        self.window.run()
        return self.window


def test_a_normal_start_is_logged_and_ends_when_the_window_is_closed(caplog):
    caplog.set_level(logging.INFO)
    world = World({"loads_at": 3, "dies_at": 300, "code": 0})
    window = world.run()
    assert window.state == "closed" and not window.is_alive()
    assert world.always_alive and len(world.made) == 1 and world.told == []
    assert world.now == pytest.approx(300, abs=1)  # it ended with the window, not before
    text = caplog.text
    assert "starting its process (try 1 of 2); free: commit 40.0 of 93.0 GB, RAM 30.0 GB" in text
    assert "process started (pid 100)" in text
    assert "page loaded after 3.0 s (pid 100)" in text
    assert "closed (exit code 0)" in text
    assert not [r for r in caplog.records if r.levelno >= logging.WARNING]


def test_a_start_that_fails_is_tried_once_more_and_the_app_lives_on(caplog):
    world = World({"dies_at": 2, "code": 3}, {"loads_at": 4})
    window = world.run()
    assert window.state == "open" and window.is_alive() and world.always_alive
    assert len(world.made) == 2 and world.told == []
    assert "its process (pid 100) ended with exit code 3 after 2.0 s" in caplog.text
    assert "its own log says: WebView2 said no" in caplog.text


def test_a_start_that_hangs_is_ended_after_a_minute_and_tried_once_more(caplog):
    world = World({}, {"loads_at": 4})
    window = world.run()
    first, second = world.made
    assert first.killed and not second.killed and second.started == pytest.approx(60, abs=1)
    assert window.state == "open" and world.always_alive and world.told == []
    assert "no page after 60 s, its process (pid 100) still runs" in caplog.text
    assert "window not on screen" in caplog.text


def test_no_window_after_two_tries_is_said_once_and_recording_goes_on(caplog):
    world = World({"dies_at": 1, "code": 3}, {})
    window = world.run()
    assert window.state == "none" and window.is_alive() and world.always_alive
    assert world.told == [
        "YapTracker is recording, but its window couldn't open. Open YapTracker again to try "
        "once more."
    ]
    assert not world.made[1].killed  # left to itself: it may still come
    assert "no window after 2 tries, recording goes on without it" in caplog.text


def test_low_memory_is_said_in_the_message(caplog):
    world = World({}, {}, memory=LOW)
    world.run()
    assert world.told == [
        "YapTracker is recording, but its window couldn't open. Your PC is low on memory. "
        "Close some apps, then open YapTracker again."
    ]
    assert "(low on memory)" in caplog.text
    assert "free: commit 1.0 of 93.0 GB, RAM 20.0 GB, disk 0.5 GB" in caplog.text


def test_a_window_that_comes_late_still_counts_and_closing_it_ends_the_app(caplog):
    world = World({}, {"loads_at": 337, "dies_at": 500, "code": 0}, until=900.0)
    window = world.run()
    assert len(world.told) == 1 and world.always_alive
    assert "opened after all, 397 s after the start" in caplog.text
    assert window.state == "closed" and not window.is_alive()


def test_a_window_closed_before_its_page_was_seen_ends_the_app_as_before():
    world = World({"dies_at": 1, "code": 0})
    window = world.run()
    assert window.state == "closed" and len(world.made) == 1 and world.told == []


def test_the_window_on_screen_is_a_step_in_the_log(caplog):
    caplog.set_level(logging.INFO)
    world = World({"loads_at": 5})
    world.window._on_screen = lambda: world.now >= 2
    world.run()
    assert "on screen after 2.0 s, page not loaded yet" in caplog.text


def test_a_broken_watch_never_ends_a_running_window(caplog):
    world = World({"loads_at": 3, "dies_at": 50, "code": 0})
    world.window._loaded = lambda: 1 / 0
    window = world.run()
    assert "the watch over its start failed" in caplog.text
    assert world.always_alive and world.now >= 50 and not window.is_alive()


def test_real_processes_a_failed_start_is_tried_again_without_ending_the_app(tmp_path):
    """The real seam: one process dies while starting, the next one "loads" (writes a file)
    and ends. The window lives until that one has gone."""
    context, marker = multiprocessing.get_context("spawn"), tmp_path / "loaded"
    targets = [(os._exit, (3,)), (Path.touch, (marker,))]
    made, alive_between = [], []

    def make():
        target, args = targets[len(made)]
        if made:
            alive_between.append(window.is_alive())
        made.append(context.Process(target=target, args=args, daemon=True))
        return made[-1]

    window = Window(make, marker.exists, tell=None, memory=lambda: None, timeout_s=120)
    window.start()
    deadline = time.monotonic() + 120
    while window.is_alive() and time.monotonic() < deadline:
        time.sleep(0.05)
    assert not window.is_alive() and window.state == "closed"
    assert [p.exitcode for p in made] == [3, 0] and alive_between == [True]


def test_nicegui_still_starts_its_window_the_way_the_watch_stands_in_for(monkeypatch):
    """`install` relies on three lines of NiceGUI's `activate`: an upgrade that changes them
    must fail here, not on someone's PC."""
    from nicegui.native import native, native_mode

    source = inspect.getsource(native_mode.activate)
    for line in ("native.SPAWN_CONTEXT.Process(target=_open_window", "process.start()",
                 "while process.is_alive():"):  # fmt: skip
        assert line in source
    real = native.SPAWN_CONTEXT
    monkeypatch.setattr(native, "SPAWN_CONTEXT", real)
    window_start.install(lambda: True, tell=None)
    window_start.install(lambda: True, tell=None)  # twice changes nothing
    process = native.SPAWN_CONTEXT.Process(target=print, args=("hi",), daemon=True)
    assert isinstance(process, Window) and process.is_alive()
    assert native.SPAWN_CONTEXT._real is real and native.SPAWN_CONTEXT.Queue == real.Queue


def test_memory_reads_what_windows_has_free():
    found = window_start.memory()
    if sys.platform != "win32":
        assert found is None
        return
    assert 0 < found.commit_free <= found.commit_total and found.ram_free > 0
    assert found.disk_free is not None and "commit" in str(found)


def test_low_memory_is_about_commit_not_ram():
    assert LOW.low and not PLENTY.low
    assert not Memory(4 * GB, 93 * GB, GB // 10).low
    assert str(Memory(4 * GB, 8 * GB, GB)) == "commit 4.0 of 8.0 GB, RAM 1.0 GB"
