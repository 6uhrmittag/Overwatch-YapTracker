"""The lab's one worker (#1064): it makes what was asked for, one video at a time, and never
while Overwatch runs. A click during a game waits in the queue ("ready after the game").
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


class Worker:
    def __init__(self, runs: Callable[[], bool] = game_runs,
                 clock: Callable[[], float] = time.time, make: Callable = _make.make,
                 tick_s: float = TICK_S) -> None:  # fmt: skip
        self._runs, self._clock, self._make, self._tick_s = runs, clock, make, tick_s
        self._lock = threading.Lock()
        self._queue: list[Job] = []
        self._now: Job | None = None
        self._thread: threading.Thread | None = None
        self._wake = threading.Event()
        self._played, self._closed_at = False, None  # Overwatch was open; since when it isn't
        self._day: str | None = None  # the day Overwatch was last seen running on
        self.notes: dict[str, str] = {}  # idea -> what to say about its last job
        self.unseen = 0  # drafts made since the tab was last open
        self.done = 0  # up with every finished job: an open tab draws again

    def ask(self, idea: str, day: str, pick: int, sound: str) -> str:
        """Queue one video; what to tell the user right now."""
        job = Job(idea, day, pick, sound)
        with self._lock:
            if job != self._now and job not in self._queue:
                self._queue = [j for j in self._queue if j.idea != idea] + [job]
            self.notes[idea] = AFTER_GAME if self._runs() else MAKING
            note = self.notes[idea]
        self.sync()
        return note

    def busy(self, idea: str) -> bool:
        with self._lock:
            return any(job.idea == idea for job in (*self._queue, self._now) if job)

    def seen(self) -> None:
        self.unseen = 0

    def _needed(self) -> bool:
        """Call with the lock held: a queued job, or an evening to wait for."""
        return bool(self._queue) or (_state.evening() and bool(_state.active()))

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
        """One look: make a queued video, or the evening's draft when its time has come."""
        if self._runs():
            self._played, self._closed_at = True, None
            self._day = today(self._clock())  # the evening that is being played
            return
        with self._lock:
            self._now = self._queue.pop(0) if self._queue else None
            job = self._now
        if job is not None:
            try:
                self._one(job)
            finally:
                with self._lock:
                    self._now = None
                self.done += 1
            return
        if not (self._played and _state.evening()):
            return
        if self._closed_at is None:
            self._closed_at = self._clock()
        elif self._clock() - self._closed_at >= CLOSED_S:
            self._played, self._closed_at = False, None
            self.evening_draft()

    def _one(self, job: Job, quiet: bool = False) -> _make.Draft | None:
        idea = _state.by_id(job.idea)
        if idea is None or idea.id not in _state.on():
            return None
        try:
            draft = self._make(idea, Night(job.day), job.pick, job.sound, stop=self._runs)
        except _make.Stopped:  # Overwatch started: again when it is closed
            with self._lock:
                if not any(queued.idea == job.idea for queued in self._queue):
                    self._queue.insert(0, job)
            self.notes[idea.id] = AFTER_GAME
            return None
        except _make.VideoUnavailable as error:  # the encoder, not the idea
            log.warning("tiktok lab: %s: %s", idea.id, error)
            self.notes[idea.id] = str(error)
            return None
        except Exception:
            _state.crashed(idea)
            self.notes[idea.id] = _state.CRASHED
            return None
        if draft is None:
            self.notes[idea.id] = idea.nothing
        else:
            self.notes.pop(idea.id, None)
            if quiet:
                self.unseen += 1
        return draft

    def evening_draft(self) -> _make.Draft | None:
        """One draft with the idea that has the best material tonight; last time's idea only
        when no other has any."""
        night = Night(self._day or today(self._clock()))  # the evening played, not "now"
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
