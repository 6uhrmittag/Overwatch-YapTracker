"""The lab's one worker (#1064): it makes what was asked for, at most `PARALLEL` videos at a
time (#1111; the others wait their turn and say so), and never while Overwatch runs. A click
during a game waits in the queue ("ready after the game").
With "Draft after the evening" on it also makes one draft once Overwatch has been closed for
five minutes, with the idea that has the best material, not the same idea twice in a row.

Its thread lives only while there is something to do or to wait for: all ideas off, nothing
asked and the evening switch off means no thread, no timer and no process.
"""

import logging
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass

from yaptracker import runtime
from yaptracker.tiktok_lab import _make, _state
from yaptracker.tiktok_lab._night import Night, today

log = logging.getLogger(__name__)

CLOSED_S = 300.0  # Overwatch closed this long: the evening is over
TICK_S = 5.0
AFTER_GAME = "Ready after the game."
MAKING = "Making it\u2026"
WAITING = "Waiting its turn\u2026"
PARALLEL = 2  # videos made at once: a voice process and an encoder each, on a PC that is also used
FAILED = "That didn't work. The reason is in the log."


def game_runs() -> bool:
    """Overwatch is open (its window is there to capture)."""
    watcher = runtime.watcher
    return watcher is not None and watcher.game_window is not None


@dataclass(frozen=True)
class Job:
    idea: str
    day: str
    pick: int
    sound: str
    names: str = "hidden"  # as picked at the click, whenever the video is made (#1110)


def _helper(work: Callable, job: "Job") -> None:
    threading.Thread(target=work, args=(job,), name="tiktok lab helper", daemon=True).start()


class Worker:
    def __init__(self, runs: Callable[[], bool] = game_runs,
                 clock: Callable[[], float] = time.time, make: Callable = _make.make,
                 tick_s: float = TICK_S,
                 spawn: Callable[[Callable, "Job"], None] | None = None) -> None:  # fmt: skip
        self._runs, self._clock, self._make, self._tick_s = runs, clock, make, tick_s
        self._spawn = spawn or _helper  # tests make a job right inside `step`
        self._lock = threading.Lock()
        self._queue: list[Job] = []
        self._now: list[Job] = []  # being made right now, each by a helper thread
        self._thread: threading.Thread | None = None
        self._wake = threading.Event()
        self._played, self._closed_at = False, None  # Overwatch was open; since when it isn't
        self._day: str | None = None  # the day Overwatch was last seen running on
        # (idea, day) -> what to say about its last job: a card speaks for its own day only
        self.notes: dict[tuple[str, str], str] = {}
        self.unseen = 0  # drafts made since the tab was last open
        self.done = 0  # up with every finished job: an open tab draws again

    def ask(self, idea: str, day: str, pick: int, sound: str, names: str = "hidden") -> str:
        """Queue one video; what to tell the user right now."""
        job, key = Job(idea, day, pick, sound, names), (idea, day)
        with self._lock:
            if job not in self._now and job not in self._queue:
                self._queue = [j for j in self._queue if (j.idea, j.day) != key] + [job]
            being = {(j.idea, j.day) for j in self._now}
            ahead = [j for j in self._queue if (j.idea, j.day) not in being]
            first = key in being or len(being) + ahead.index(job) < PARALLEL
            self.notes[key] = AFTER_GAME if self._runs() else MAKING if first else WAITING
            note = self.notes[key]
        self.sync()
        return note

    def busy(self, idea: str, day: str | None = None) -> bool:
        with self._lock:
            return any(job.idea == idea and day in (None, job.day)
                       for job in (*self._queue, *self._now))  # fmt: skip

    def seen(self) -> None:
        self.unseen = 0

    def _needed(self) -> bool:
        """Call with the lock held: a job queued or being made (it may come back when
        Overwatch starts), or an evening to wait for."""
        return bool(self._queue or self._now) or (_state.evening() and bool(_state.active()))

    def sync(self) -> None:
        """Start the thread when there is work or an evening to wait for. It ends by itself,
        and says so under the lock (`_thread = None`), so a job queued in that moment always
        finds a thread or starts one."""
        with self._lock:
            if self._thread is not None and self._thread.is_alive():
                self._wake.set()
                return
            if not self._needed():
                return
            self._thread = threading.Thread(target=self._loop, name="tiktok lab", daemon=True)
            self._thread.start()

    def stop(self) -> None:
        with self._lock:
            self._queue.clear()
            thread, self._thread = self._thread, None
        self._wake.set()
        if thread is not None and thread is not threading.current_thread():
            thread.join(2)

    def _loop(self) -> None:
        me = threading.current_thread()
        while True:
            with self._lock:
                if self._thread is not me:
                    return
                if not self._needed():
                    self._thread = None
                    return
            try:
                self.step()
            except Exception:
                log.exception("tiktok lab: the worker stumbled")
            self._wake.wait(self._tick_s)
            self._wake.clear()

    def step(self) -> None:
        """One look: hand queued videos to helpers (up to PARALLEL at once; this thread stays
        free, so a click while one is made starts the next at once), or make the evening's
        draft when its time has come."""
        if self._runs():
            self._played, self._closed_at = True, None
            self._day = today(self._clock())  # the evening that is being played
            return
        while (job := self._take()) is not None:
            self._spawn(self._work, job)
            if self._runs():  # the rest waits for the game to close
                return
        with self._lock:
            if self._now or self._queue:  # the evening's draft waits for a free PC
                return
        if not (self._played and _state.evening()):
            return
        if self._closed_at is None:
            self._closed_at = self._clock()
        elif self._clock() - self._closed_at >= CLOSED_S:
            self._played, self._closed_at = False, None
            self.evening_draft()

    def _take(self) -> Job | None:
        """The next job, when fewer than PARALLEL are being made. A card that is being made
        right now is never made a second time beside itself: its next pick waits."""
        with self._lock:
            being = {(job.idea, job.day) for job in self._now}
            free = [job for job in self._queue if (job.idea, job.day) not in being]
            if not free or len(self._now) >= PARALLEL:
                return None
            job = free[0]
            self._queue.remove(job)
            self._now.append(job)
            self.notes[(job.idea, job.day)] = MAKING
            return job

    def _work(self, job: Job) -> None:
        try:
            self._one(job)
        except Exception:
            log.exception("tiktok lab: a job stumbled")
        finally:
            with self._lock:
                self._now.remove(job)
            self.done += 1
            self._wake.set()  # a place is free: the next one's turn

    def _one(self, job: Job, quiet: bool = False) -> _make.Draft | None:
        key = (job.idea, job.day)
        idea = _state.by_id(job.idea)
        if idea is None or idea.id not in _state.on():
            return None
        try:
            if self._runs():  # it started between the worker's look and this helper's start
                raise _make.Stopped("Overwatch runs")
            night = Night(job.day, names=job.names)
            draft = self._make(idea, night, job.pick, job.sound, stop=self._runs)
        except _make.Stopped:  # Overwatch started: again when it is closed
            with self._lock:
                if not any((queued.idea, queued.day) == key for queued in self._queue):
                    self._queue.insert(0, job)
            self.notes[key] = AFTER_GAME
            return None
        except _make.VideoUnavailable as error:  # the encoder, not the idea
            log.warning("tiktok lab: %s: %s", idea.id, error)
            self.notes[key] = str(error)
            return None
        except Exception:
            _state.crashed(idea)
            self.notes[key] = _state.CRASHED
            return None
        if draft is None:
            self.notes[key] = idea.nothing
        else:
            self.notes.pop(key, None)
            if quiet:
                self.unseen += 1
        return draft

    def evening_draft(self) -> _make.Draft | None:
        """One draft with the idea that has the best material tonight; last time's idea only
        when no other has any."""
        # The evening played, not "now". A draft made by itself never has a name in it.
        night = Night(self._day or today(self._clock()), names="hidden")
        if not night.matches:
            return None
        last, scored = _state.last_idea(), []
        for idea in _state.active():
            try:
                plan = idea.plan(night, 0)
            except Exception:
                _state.crashed(idea)
                continue
            if plan is not None:
                scored.append((idea.id != last, plan.score, idea))
        if not scored:
            return None
        idea = max(scored, key=lambda s: (s[0], s[1]))[2]
        draft = self._one(Job(idea.id, night.day, 0, _state.sound()), quiet=True)
        if draft is not None:
            _state.save_last_idea(idea.id)
            self.done += 1
        return draft


worker = Worker()
