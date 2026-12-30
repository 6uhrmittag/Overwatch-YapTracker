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
from yaptracker.window_start import Memory, Vitals, Window

GB = 2**30
PLENTY = Memory(40 * GB, 93 * GB, 30 * GB, 200 * GB)
LOW = Memory(1 * GB, 93 * GB, 20 * GB, GB // 2)


class Proc:
    """A window process: `loads_at` / `dies_at` seconds after its start, or neither (hangs).
    `cpu`: the CPU seconds it uses each second (one that will load works, one that hangs
    doesn't); `cpu_until`: then it stops using any."""

    def __init__(self, world, pid, loads_at=None, dies_at=None, code=1, cpu=None, cpu_until=None):
        self.world, self.pid, self.code = world, pid, code
        self.cpu = (0.2 if loads_at is not None else 0.0) if cpu is None else cpu
        self.cpu_until = cpu_until
        self.loads_at, self.dies_at, self.late_load = loads_at, dies_at, 0
        self.started = self.exitcode = self.ended = None
        self.killed = False

    def start(self):
        self.started = self.world.now

    def age(self):
        return self.world.now - self.started

    def cpu_s(self):
        age = self.age() if self.cpu_until is None else min(self.age(), self.cpu_until)
        return self.cpu * age

    def is_alive(self):
        if self.exitcode is None and self.dies_at is not None and self.age() >= self.dies_at:
            self.exitcode, self.ended = self.code, self.started + self.dies_at
        return self.exitcode is None

    def kill(self):
        self.killed, self.exitcode, self.ended = True, -9, self.world.now
        self.world.extra_loads += self.late_load  # its page request, arriving as it is ended

    def join(self, timeout=None):
        pass

    def loaded(self):
        if self.loads_at is None or self.started is None:
            return False
        ended = self.world.now if self.ended is None else self.ended
        return ended - self.started >= self.loads_at


class World:
    """Runs a Window through scripted processes on a fake clock, until `until` seconds."""

    def __init__(self, *scripts, memory=PLENTY, until=600.0, load=50.0, cpu_known=True):
        self.now, self.until, self.memory = 0.0, until, memory
        self.load, self.cpu_known = load, cpu_known
        self.procs = [Proc(self, 100 + n, **script) for n, script in enumerate(scripts)]
        self.made, self.told, self.always_alive = [], [], True
        self.closed = []  # (message, when) of those closed again
        self.extra_loads, self.up_at, self.asked = 0, 0.0, []
        self.priorities = []  # (pid, lowered, when), without the quiet looking-after
        self.earlier, self.tended, self.connects_after = [], [], 2.0
        self.window = Window(self.make, self.loads, server_up=lambda: self.now >= self.up_at,
                             tell=self.tell, memory=lambda: self.memory,
                             own_log=lambda: "WebView2 said no", clock=lambda: self.now,
                             vitals=self.vitals,
                             lowered=self.lowered, ready=self.connects,
                             wait=self.wait)  # fmt: skip

    def tell(self, text):
        self.told.append(text)
        return lambda: self.closed.append((text, self.now))

    def lowered(self, pid, yes, earlier=(), quiet=False):
        if quiet:
            self.tended.append((pid, yes, self.now))
        else:
            self.priorities.append((pid, yes, self.now))
            self.earlier.append(earlier)

    def connects(self):
        """Pages that are up: asked for `connects_after` seconds ago (None: never)."""
        if self.connects_after is None:
            return 0
        return sum(p.loaded() and p.age() >= p.loads_at + self.connects_after
                   for p in self.made)  # fmt: skip

    def vitals(self, pid=None, earlier=()):
        self.roots = earlier
        if pid is None or not self.cpu_known:
            return Vitals(load=self.load if self.cpu_known else None)
        proc = next(p for p in self.made if p.pid == pid)
        return Vitals(proc.cpu_s(), "normal", self.load)

    def loads(self):
        return self.extra_loads + sum(p.loaded() for p in self.made)

    def make(self, asked=False):
        self.asked.append(asked)
        self.made.append(self.procs[len(self.made)])
        if isinstance(self.made[-1].code, Exception):
            raise self.made[-1].code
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


def test_a_start_that_is_stuck_is_ended_and_tried_once_more(caplog):
    """Stuck: two minutes without any CPU time or a step of the start (#897)."""
    world = World({}, {"loads_at": 4})
    window = world.run()
    first, second = world.made
    assert first.killed and not second.killed and second.started == pytest.approx(120, abs=1)
    assert window.state == "open" and world.always_alive and world.told == []
    assert "no page after 120 s, its process (pid 100) still runs but got nowhere for 120 s" in (
        caplog.text)  # fmt: skip
    assert "window not on screen" in caplog.text
    assert "its process: CPU time 0.0 s, priority normal; PC's CPU 50 %" in caplog.text


def test_a_slow_start_that_gets_somewhere_is_never_started_from_zero(caplog):
    """2026-12-25, a PC at 100 % CPU: 0.3 s of CPU in three minutes, the page after six. Each
    try was ended after a minute then; now the first one is left to open."""
    caplog.set_level(logging.INFO)
    world = World({"loads_at": 365, "cpu": 0.3 / 180, "dies_at": 500, "code": 0}, {}, load=100.0)
    window = world.run()
    assert len(world.made) == 1 and not world.made[0].killed
    assert window.state == "closed" and world.always_alive
    assert "page loaded after 365.0 s (pid 100)" in caplog.text
    slow = [r.getMessage() for r in caplog.records if "left to open" in r.getMessage()]
    assert len(slow) == 6 and all(r.levelno == logging.WARNING for r in caplog.records
                                  if "left to open" in r.getMessage())  # fmt: skip
    assert "no page after 60 s, window not on screen; its process (pid 100) is slow but gets" in (
        slow[0])  # fmt: skip
    assert "RAM 30.0 GB, disk 200.0 GB; its process: CPU time 0.1 s, priority normal; " in slow[0]
    assert "PC's CPU 100 %" in slow[0]


def test_a_start_that_stops_getting_anywhere_is_stuck_from_then_on():
    world = World({"cpu": 1.0, "cpu_until": 200}, {"loads_at": 4})
    world.run()
    first, second = world.made
    assert first.killed and second.started == pytest.approx(200 + 120, abs=6)


def test_a_busy_pc_gets_more_patience_before_a_start_counts_as_stuck():
    """A process that gets no CPU on a PC at 100 % isn't stuck, it waits its turn."""
    world = World({}, {"loads_at": 4}, load=100.0)
    world.run()
    assert world.made[1].started == pytest.approx(300, abs=1)


def test_cpu_time_windows_wont_say_gets_the_long_patience_too():
    world = World({}, {"loads_at": 4}, cpu_known=False)
    world.run()
    assert world.made[1].started == pytest.approx(300, abs=1)


def test_a_dead_process_is_retried_at_once_however_busy_the_pc(caplog):
    world = World({"dies_at": 30, "code": 3, "cpu": 0.5}, {"loads_at": 4}, load=100.0)
    window = world.run()
    assert world.made[1].started == pytest.approx(30, abs=1) and window.state == "open"


def test_the_steps_of_a_start_count_as_getting_somewhere():
    """Python up in the process (its own log), then the window on screen: no CPU time needed."""
    world = World({"loads_at": 250, "cpu": 0.0}, {})
    world.window._own_log = lambda: "window process runs (pid 100)" if world.now >= 100 else ""
    world.window._on_screen = lambda: world.now >= 200
    world.run()
    assert len(world.made) == 1 and world.window.state == "open"


def test_opening_yaptracker_again_doesnt_end_a_slow_start_that_got_going(caplog):
    """The last try looked stuck and was left to itself; it got CPU time later. Opening
    YapTracker again ended it on 2026-12-25 and started from zero."""
    caplog.set_level(logging.INFO)
    hung_then_works = {"loads_at": 400}
    world = World({"dies_at": 1, "code": 3}, hung_then_works, {}, until=900.0)
    world.procs[1].cpu_s = lambda: 0.0 if world.now < 200 else (world.now - 200) * 0.1
    wait = world.wait
    world.window._wait = lambda s: (wait(s), world.now == 300.0 and world.window.again())
    window = world.run()
    assert len(world.made) == 2 and not world.made[1].killed and window.state == "open"
    assert "opened again; its window is slow but on its way (pid 101), left to open" in caplog.text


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
    stuck_then_there = {"loads_at": 337, "dies_at": 500, "code": 0, "cpu": 0.0}
    world = World({}, stuck_then_there, until=900.0)
    window = world.run()
    assert len(world.told) == 1 and world.always_alive
    assert "opened after all, 457 s after the start" in caplog.text
    assert window.state == "closed" and not window.is_alive()


def test_a_window_closed_before_its_page_was_seen_ends_the_app_as_before():
    world = World({"dies_at": 1, "code": 0})
    window = world.run()
    assert window.state == "closed" and len(world.made) == 1 and world.told == []


def test_windows_refusing_to_start_the_process_is_a_failed_try_not_the_end(caplog):
    world = World({"code": OSError(1455, "the paging file is too small")}, {"loads_at": 2})
    window = world.run()
    assert window.state == "open" and window.is_alive() and world.always_alive
    assert "its process couldn't be started (OSError(1455" in caplog.text
    never = World({"code": OSError(1455, "no")}, {"code": MemoryError()}, until=300.0)
    assert never.run().is_alive() and len(never.told) == 1 and never.window.state == "none"


def test_memory_that_was_low_during_the_tries_is_said_even_if_it_is_back():
    world = World({}, {}, memory=LOW)
    world.window._wait = lambda s: (World.wait(world, s), setattr(world, "memory", PLENTY))
    world.run()
    assert "low on memory" in world.told[0]


def test_an_earlier_tries_page_load_doesnt_count_for_the_next_one(caplog):
    world = World({}, {}, until=300.0)
    world.procs[0].late_load = 1
    window = world.run()
    assert window.state == "none" and len(world.told) == 1  # the second try was still watched


def test_the_clock_runs_from_when_the_server_is_up(caplog):
    world = World({"loads_at": 135})  # the app itself took 130 s to start (a migration)
    world.up_at = 130.0
    window = world.run()
    assert window.state == "open" and len(world.made) == 1 and world.told == []
    slow = World({}, {"loads_at": 1})
    slow.up_at = 130.0
    slow.run()
    assert slow.made[1].started == pytest.approx(130 + 120, abs=1)


def test_an_empty_window_closed_by_hand_ends_the_app(caplog):
    caplog.set_level(logging.INFO)
    world = World({"dies_at": 1, "code": 3}, {"dies_at": 200, "code": 0})
    window = world.run()
    assert len(world.told) == 1 and "without ever loading its page" in caplog.text
    assert window.state == "closed" and not window.is_alive()
    crashed = World({"dies_at": 1, "code": 3}, {"dies_at": 200, "code": 5}, until=400.0)
    assert crashed.run().is_alive()  # a crash is no reason to stop recording
    assert "left to itself, ended with exit code 5" in caplog.text


def test_a_window_that_crashes_later_is_an_error_in_the_log(caplog):
    world = World({"loads_at": 3, "dies_at": 9, "code": 0xC0000017})
    assert not world.run().is_alive()
    assert "ended with exit code 3221225495; its own log says: WebView2 said no" in caplog.text


def test_the_second_try_gets_fresh_queues(monkeypatch):
    from nicegui.native import native

    class Real:
        made = []

        def Queue(self):  # noqa: N802
            return object()

        def Process(self, **kwargs):  # noqa: N802
            self.made.append(kwargs["args"])
            return kwargs

    old = (object(), object())
    monkeypatch.setattr(native, "method_queue", old[0])
    monkeypatch.setattr(native, "response_queue", old[1])
    seen = []
    context = window_start._Context(Real(), seen.append)
    context.Process(target=print, args=("http", old[0], old[1], "pipe"), daemon=True)
    seen[0](), seen[0]()
    first, second = Real.made
    assert first == ("http", old[0], old[1], "pipe")
    assert second == ("http", native.method_queue, native.response_queue, "pipe")
    assert native.method_queue is not old[0] and native.response_queue is not old[1]


def test_the_message_isnt_titled_like_the_app_window():
    assert not window_start.TITLE.startswith("YapTracker")  # single_instance finds that


def test_the_window_on_screen_is_a_step_in_the_log(caplog):
    caplog.set_level(logging.INFO)
    world = World({"loads_at": 5})
    world.window._on_screen = lambda: world.now >= 2
    world.run()
    assert "on screen after 2.0 s, page not loaded yet" in caplog.text


def test_a_broken_watch_never_ends_a_running_window(caplog):
    world = World({"loads_at": 3, "dies_at": 50, "code": 0})
    world.window._on_screen = lambda: 1 / 0
    window = world.run()
    assert "the watch over its start failed" in caplog.text
    assert world.always_alive and world.now >= 50 and not window.is_alive()


def test_real_processes_a_failed_start_is_tried_again_without_ending_the_app(tmp_path):
    """The real seam: one process dies while starting, the next one "loads" (writes a file)
    and ends. The window lives until that one has gone."""
    context, marker = multiprocessing.get_context("spawn"), tmp_path / "loaded"
    targets = [(os._exit, (3,)), (Path.touch, (marker,))]
    made, alive_between = [], []

    def make(asked=False):
        target, args = targets[len(made)]
        if made:
            alive_between.append(window.is_alive())
        made.append(context.Process(target=target, args=args, daemon=True))
        return made[-1]

    window = Window(make, lambda: int(marker.exists()), tell=None, memory=lambda: None)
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
    window_start.install(lambda: 1, tell=None)
    window_start.install(lambda: 1, tell=None)  # twice changes nothing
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


def test_opened_again_without_a_window_is_one_more_try(caplog):
    caplog.set_level(logging.INFO)
    world = World({"dies_at": 1, "code": 3}, {}, {"loads_at": 2}, until=900.0)
    wait = world.wait
    world.window._wait = lambda s: (wait(s), world.now == 300.0 and world.window.again())
    window = world.run()
    hung, third = world.made[1:]
    assert hung.killed and third.started == pytest.approx(300, abs=1)
    assert window.state == "open" and world.always_alive and len(world.told) == 1
    assert "opened again without a window: one more try" in caplog.text
    assert "try 1 of 1" in caplog.text
    assert world.asked == [False, False, True] and window.asked  # shown, not minimised


def test_the_window_that_was_asked_for_comes_to_the_front_and_isnt_minimised():
    world = World({"dies_at": 1, "code": 3}, {}, {"loads_at": 2}, until=900.0)
    wait, front = world.wait, []
    world.window._to_front = lambda: front.append(world.now)
    world.window._wait = lambda s: (wait(s), world.now == 300.0 and world.window.again())
    world.run()
    assert front == [pytest.approx(302, abs=1)]

    class Real:
        def Process(self, **kwargs):  # noqa: N802
            return kwargs["args"]

    seen = []
    context = window_start._Context(Real(), seen.append)
    context.Process(target=print, args=("http", {"minimized": True, "x": 1}, None))
    assert seen[0]() == ("http", {"minimized": True, "x": 1}, None)  # a start with Windows
    assert seen[0](True) == ("http", {"minimized": False, "x": 1}, None)


def test_opening_again_never_ends_the_app_even_if_everything_fails(caplog):
    world = World({"dies_at": 1, "code": 3}, {}, {"code": OSError(1455, "no")}, until=900.0)
    wait, calls = world.wait, []

    def tell(text):
        calls.append(text)
        if len(calls) == 2:
            raise RuntimeError("can't start new thread")

    world.window._tell = tell
    world.window._wait = lambda s: (wait(s), world.now == 300.0 and world.window.again())
    window = world.run()
    assert world.made[1].killed and len(calls) == 2
    assert window.is_alive() and world.always_alive and window.state == "none"
    assert "couldn't say so in a message" in caplog.text
    broken = World({"dies_at": 1, "code": 3}, {}, until=900.0)
    broken.window._wait = lambda s: (World.wait(broken, s), broken.now == 300.0 and 1 / 0)
    assert broken.run().is_alive()  # the watch broke, the process is ended later: still no end
    broken.made[1].kill()
    assert broken.window.is_alive()


def test_opened_again_and_still_no_window_is_said_again():
    world = World({"dies_at": 1, "code": 3}, {"dies_at": 1, "code": 3}, {}, until=900.0)
    wait = world.wait
    world.window._wait = lambda s: (wait(s), world.now == 300.0 and world.window.again())
    window = world.run()
    assert window.state == "none" and window.is_alive() and len(world.told) == 2


def test_opened_again_with_a_window_or_one_on_its_way_changes_nothing(caplog):
    caplog.set_level(logging.INFO)
    world = World({"loads_at": 10}, until=100.0)
    wait = world.wait
    world.window._wait = lambda s: (wait(s), world.now in (5.0, 50.0) and world.window.again())
    world.run()
    assert len(world.made) == 1 and world.told == []
    assert "opened again; its window is on its way" in caplog.text
    assert "opened again; its window is open" in caplog.text


@pytest.mark.skipif(sys.platform != "win32", reason="a named Windows event")
def test_a_second_start_reaches_the_running_one():
    import threading

    from yaptracker import single_instance

    name, stop, asked = (
        f"Local\\YapTracker.test.{os.getpid()}",
        threading.Event(),
        threading.Event(),
    )
    assert not single_instance.ask_for_window(name)  # nobody listens yet
    thread = single_instance.when_asked(asked.set, stop, name)
    try:
        assert single_instance.ask_for_window(name)
        assert asked.wait(30)
    finally:
        stop.set()
        thread.join(10)


def test_the_window_runs_at_normal_priority_until_its_page_is_up():
    """#896: at below normal a start on a PC at 100 % CPU took six minutes. Up is not asked
    for: the rest of the load (files, the connection, the first picture) needs the CPU too."""
    world = World({"loads_at": 40, "dies_at": 300, "code": 0})
    world.connects_after = 20.0
    world.run()
    assert world.priorities == [(100, False, 0.0), (100, True, pytest.approx(60, abs=1))]
    looked_after = [when for _, _, when in world.tended]
    assert all(not yes for _, yes, _ in world.tended)  # its new WebView2 processes, as they come
    assert looked_after[0] == pytest.approx(5, abs=1) and looked_after[-1] < 60
    assert len(looked_after) == pytest.approx(11, abs=1)


def test_every_try_starts_at_normal_priority_and_only_the_one_that_opens_is_lowered():
    world = World({"dies_at": 2}, {"loads_at": 5, "dies_at": 100, "code": 0})
    world.run()
    assert [(pid, yes) for pid, yes, _ in world.priorities] == [
        (100, False), (101, False), (101, True)]  # fmt: skip
    assert world.earlier[-1] == (100,)  # its WebView2 browser may serve the second try


def test_a_window_that_comes_late_is_lowered_then_and_not_before():
    world = World({}, {"loads_at": 200, "dies_at": 400, "code": 0})
    world.run()
    assert world.priorities[-1] == (101, True, pytest.approx(200 + 120 + 2, abs=2))
    assert [yes for _, yes, _ in world.priorities] == [False, False, True]


def test_a_page_that_never_connects_is_taken_as_up_after_two_minutes():
    world = World({"loads_at": 10, "dies_at": 400, "code": 0})
    world.connects_after = None
    world.run()
    assert world.priorities[-1] == (100, True, pytest.approx(130, abs=1))


def test_a_priority_that_cant_be_set_never_stops_the_window(caplog):
    world = World({"loads_at": 3, "dies_at": 30, "code": 0})
    world.window._lowered = lambda *args: 1 / 0
    assert world.run().state == "closed"
    assert "couldn't set its process's priority" in caplog.text


@pytest.mark.skipif(sys.platform != "win32", reason="CPU times from Windows")
def test_the_vitals_of_a_real_process_and_the_pcs_load():
    """This process itself: one started from a venv is only a launcher that uses no CPU."""
    from yaptracker import priority

    looks = window_start.Looks()
    before = looks(os.getpid())
    deadline, found = time.monotonic() + 60, before
    while time.monotonic() < deadline and not found.cpu_s - before.cpu_s >= 0.2:
        sum(range(200_000))  # work
        found = looks(os.getpid())
    assert found.cpu_s - before.cpu_s >= 0.2
    assert found.priority == priority.class_of(os.getpid()) and found.priority is not None
    assert found.load is not None and 0 <= found.load <= 100  # 0.2 s of work lie in between
    # Asked again at once it is a load too. That it is the *same* one is the next test's, with
    # made-up times: on a busy CI runner "at once" was long enough to measure anew (#1091).
    again = looks().load
    assert again is not None and 0 <= again <= 100
    assert str(found).startswith("CPU time ") and f"priority {found.priority}; PC's CPU " in (
        str(found))  # fmt: skip
    assert looks().cpu_s is None and looks(None).priority is None  # only the PC's load


def test_the_pcs_load_asked_twice_in_a_row_still_holds(monkeypatch):
    times = iter([(10.0, 100.0), (15.0, 108.0), (15.0, 108.0), (15.01, 108.02), (None)])
    monkeypatch.setattr(window_start.priority, "pc_times", lambda: next(times))
    looks = window_start.Looks()
    assert looks().load == pytest.approx(62.5)
    assert looks().load == pytest.approx(62.5) and looks().load == pytest.approx(62.5)
    assert looks().load == pytest.approx(62.5)  # Windows doesn't say: the last one known


def test_vitals_nobody_knows_are_said_as_unknown():
    assert str(Vitals()) == "CPU time unknown, priority unknown; PC's CPU unknown"
    assert Vitals(load=95.0).busy and not Vitals(load=50.0).busy and not Vitals().busy


BUSY_PC = ("YapTracker is recording. Its window is slow to open because your PC is very busy. "
           "It should appear on its own.")  # fmt: skip


def test_a_slow_start_on_a_busy_pc_is_said_once_and_the_message_closes_when_the_window_opens(
    caplog,
):
    caplog.set_level(logging.INFO)
    world = World({"loads_at": 365, "cpu": 0.002}, load=100.0)
    world.window._tell = lambda text: (world.told_at.append(world.now), world.tell(text))[1]
    world.told_at = []
    world.run()
    assert world.told == [BUSY_PC] and world.told_at == [pytest.approx(60, abs=1)]
    assert world.closed == [(BUSY_PC, pytest.approx(365, abs=1))]
    assert "it opened, so the message about it was closed" in caplog.text


def test_a_slow_start_on_a_pc_that_isnt_busy_is_only_in_the_log():
    world = World({"loads_at": 200})
    world.run()
    assert world.told == [] and world.closed == [] and world.window.state == "open"


def test_a_pc_that_gets_busy_later_is_still_said():
    world = World({"loads_at": 300})
    wait = world.wait
    world.window._wait = lambda s: (wait(s), world.now >= 100 and setattr(world, "load", 99.0))
    world.run()
    assert world.told == [BUSY_PC]


def test_no_window_is_taken_back_too_when_it_opens_after_all():
    world = World({}, {"loads_at": 337, "cpu": 0.0}, until=900.0)
    world.run()
    assert len(world.told) == 1 and world.closed == [(world.told[0], pytest.approx(457, abs=1))]


def test_a_message_that_cant_be_closed_never_stops_the_window(caplog):
    world = World({"loads_at": 100}, load=100.0)
    world.window._tell = lambda text: lambda: 1 / 0
    assert world.run().state == "open"
    assert "couldn't close its message" in caplog.text


def test_the_window_ending_as_the_app_quits_for_an_update_is_no_error(caplog):
    """2026-12-25 19:31:50: the setup ended the window's process, exit code 4294967295."""
    caplog.set_level(logging.INFO)
    world = World({"loads_at": 3, "dies_at": 100, "code": 4294967295})
    wait = world.wait
    world.window._wait = lambda s: (
        wait(s), world.now == 90.0 and world.window.quitting("for an update"))  # fmt: skip
    window = world.run()
    assert window.state == "closed" and not window.is_alive()
    assert ("its process (pid 100) ended with exit code 4294967295 as YapTracker quits for an "
            "update") in caplog.text  # fmt: skip
    assert not [r for r in caplog.records if r.levelno >= logging.WARNING]


def test_a_window_ending_by_itself_is_still_an_error(caplog):
    world = World({"loads_at": 3, "dies_at": 100, "code": 4294967295})
    world.run()
    assert [r for r in caplog.records if r.levelno == logging.ERROR]


@pytest.mark.parametrize("scripts", [({"dies_at": 30, "code": 1}, {}), ({}, {"dies_at": 50})])
def test_a_window_ending_mid_start_as_the_app_quits_is_never_tried_again(scripts, caplog):
    world = World(*scripts, {})
    world.window.quitting("for an update")
    window = world.run()
    assert window.state == "closed" and world.told == []
    assert not [r for r in caplog.records if r.levelno >= logging.ERROR and "ended" in r.message]


def test_quitting_reaches_the_window_nicegui_started(monkeypatch):
    world = World({"loads_at": 3})
    monkeypatch.setattr(window_start, "_windows", [world.window])
    window_start.quitting("for an update")
    assert world.window._quitting == "for an update"


@pytest.mark.skipif(sys.platform != "win32", reason="a Windows message box")
def test_a_real_message_closes_when_asked_and_closing_twice_is_fine():
    import threading

    close = window_start.say("A test of YapTracker's own message. It closes by itself.")
    box = next(t for t in threading.enumerate() if t.name == "window message")
    time.sleep(1)  # usually up by now; closing asks until it is gone either way
    close()
    box.join(60)
    assert not box.is_alive()
    close()


def test_a_window_that_only_waits_is_stuck_all_the_same():
    """NiceGUI's window process looks for work every 16 ms: a little CPU time, no progress."""
    world = World({"cpu": 0.0012}, {"loads_at": 4})
    world.run()
    assert world.made[0].killed and world.made[1].started == pytest.approx(120, abs=1)


def test_cpu_time_going_down_is_a_helper_that_ended_not_a_stuck_window():
    world = World({"loads_at": 400}, {})
    world.procs[0].cpu_s = lambda: 50.0 - world.now * 0.1 if world.now < 100 else world.now * 0.1
    world.run()
    assert len(world.made) == 1 and world.window.state == "open"


def test_one_dip_below_full_load_doesnt_end_a_start_that_waits_for_cpu():
    world = World({}, {"loads_at": 4}, load=100.0)
    wait = world.wait
    world.window._wait = lambda s: (wait(s), world.now >= 150 and setattr(world, "load", 60.0))
    world.run()
    assert world.made[1].started == pytest.approx(300, abs=1)


def test_a_window_that_only_waits_on_a_busy_pc_is_stuck_after_ten_minutes_without_a_step():
    """On a busy PC waiting alone passes for CPU time; a start that works uses far more."""
    world = World({"cpu": 0.002}, {"loads_at": 4}, load=100.0, until=3600.0)
    world.run()
    assert world.made[0].killed and world.made[1].started == pytest.approx(600, abs=6)


def test_a_start_that_uses_real_cpu_time_is_never_ended_however_long_it_takes():
    world = World({"loads_at": 3000, "cpu": 0.05}, {}, load=100.0, until=3600.0)
    world.run()
    assert len(world.made) == 1 and world.window.state == "open"


def test_opening_again_ends_a_stuck_try_even_when_the_pc_got_busy_after_the_verdict(caplog):
    world = World({"dies_at": 1, "code": 3}, {}, {"loads_at": 2}, until=900.0)
    wait = world.wait
    world.window._wait = lambda s: (
        wait(s), world.now >= 123 and setattr(world, "load", 100.0),
        world.now == 135.0 and world.window.again())  # fmt: skip
    world.run()
    assert world.made[1].killed and len(world.made) == 3 and world.window.state == "open"


def test_a_slow_window_that_was_asked_for_comes_shown_and_to_the_front():
    world = World({"dies_at": 1, "code": 3}, {"loads_at": 400}, {}, until=900.0)
    world.procs[1].cpu_s = lambda: 0.0 if world.now < 200 else (world.now - 200) * 0.1
    front = []
    world.window._to_front = lambda: front.append(world.now)
    wait = world.wait
    world.window._wait = lambda s: (wait(s), world.now == 300.0 and world.window.again())
    window = world.run()
    assert window.asked and front == [pytest.approx(401, abs=1)] and len(world.made) == 2


def test_an_earlier_tries_webview2_counts_for_the_next_one():
    world = World({"dies_at": 2}, {"loads_at": 30})
    world.run()
    assert world.roots == (100,)


def test_the_smoke_tests_shorter_patience():
    world = World({}, {"loads_at": 4})
    world.window._patience = (40.0, 40.0)
    world.run()
    assert world.made[1].started == pytest.approx(40, abs=1)


def test_the_busy_message_is_taken_back_before_no_window_is_said():
    """The busy one ("It should appear on its own") would contradict "couldn't open"."""
    world = World({"cpu": 0.0}, {"cpu": 0.0}, load=100.0, until=1500.0)
    world.run()
    assert world.told == [BUSY_PC, window_start.message(False)]
    assert world.closed == [(BUSY_PC, pytest.approx(600, abs=1))]
