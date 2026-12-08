"""YAPPED (#705): which year is on, and its numbers, worked out in the background.

The numbers take about a second on a big database, so they are never worked out on the UI's
thread and never while a match runs. One result is kept per day; the pages only read it.
"""

import logging
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from yaptracker import yapped
from yaptracker.yapped import Quotes, Yapped

log = logging.getLogger(__name__)

BANNER_UNTIL = (1, 15)  # the banner's last day, in January of the year after
RETRY_S = 600.0  # after a failed try (a busy file), not before


def year_of(today: date) -> int:
    """The year YAPPED is about: this one in December, else the last one (so 1 to 15 January
    still shows the year that just ended, and the link in Settings always has a whole year)."""
    return today.year if today.month == 12 else today.year - 1


def banner_days(today: date) -> bool:
    """December and the first half of January: the banner's time."""
    return today.month == 12 or (today.month == 1 and today.day <= BANNER_UNTIL[1])


@dataclass(frozen=True)
class Result:
    day: date  # worked out on
    year: Yapped
    quotes: Quotes

    @property
    def empty(self) -> bool:
        """Nothing to show: no match and no yap of mine in that year."""
        return not (self.year.played_matches or self.year.my_typed or self.year.my_wheel)


class Ready:
    """The day's result. `poke` may be called by every page's timer: one thread at a time
    works, and only outside a match."""

    def __init__(self, work: Callable[[Path, int], tuple[Yapped, Quotes]] | None = None,
                 clock: Callable[[], float] = time.monotonic) -> None:  # fmt: skip
        self._work = work or _work
        self._clock = clock
        self._lock = threading.Lock()
        self._result: Result | None = None
        self._running = False
        self._failed_at: float | None = None

    def get(self, today: date) -> Result | None:
        """The result for YAPPED's year, None while there is none. Yesterday's stays good
        until today's is there."""
        with self._lock:
            result = self._result
        return result if result is not None and result.year.year == year_of(today) else None

    @property
    def working(self) -> bool:
        with self._lock:
            return self._running

    def poke(self, db: Path, today: date, in_match: bool) -> bool:
        """Start working if today's result is missing. True: a thread was started."""
        with self._lock:
            fresh = (self._result is not None and self._result.day == today
                     and self._result.year.year == year_of(today))  # fmt: skip
            waits = self._failed_at is not None and self._clock() - self._failed_at < RETRY_S
            if in_match or fresh or self._running or waits:
                return False
            self._running = True
        threading.Thread(target=self._run, args=(db, today), name="yapped", daemon=True).start()
        return True

    def _run(self, db: Path, today: date) -> None:
        result, failed = None, None
        try:
            started = time.perf_counter()
            year, quotes = self._work(db, year_of(today))
            result = Result(today, year, quotes)
            log.info("yapped: %d worked out in %.2f s", year.year, time.perf_counter() - started)
        except Exception as error:  # a busy or missing file: the show waits, the app goes on
            failed = self._clock()
            log.warning("yapped: couldn't work out the year, trying again later: %s", error)
        finally:
            with self._lock:
                if result is not None:
                    self._result = result
                self._failed_at = failed
                self._running = False


def _work(db: Path, year: int) -> tuple[Yapped, Quotes]:
    y = yapped.compute(db, year)
    return y, yapped.quotes(db, y)


ready = Ready()  # the app's one
