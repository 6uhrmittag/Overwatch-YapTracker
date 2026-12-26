"""Mixtape (#941): the ghost of a racing game, for chat. The tape of your last match on this map
plays along with this one: what you or your crew typed back then comes up at the same second of
the match. A line with a name I know, or a flagged one, is never on it."""

from dataclasses import dataclass

from nicegui import ui

from yaptracker.auto_translate import outgoing
from yaptracker.silly import Feature
from yaptracker.ui.components import place_name, when

MOST = 60  # lines on one tape
LOOK_AT = 3  # matches whose lines are read: each one costs a look at every known name
STEP_S = 10  # how often "next line in" moves
NEW_S = 3.0
WAITING = "no map yet. the tape waits."
EMPTY = "blank tape. it records you for next time."


@dataclass(frozen=True)
class Line:
    at: float  # seconds into its match
    who: str  # "you" | "crew"
    text: str


@dataclass(frozen=True)
class Tape:
    recorded: float  # when that match began
    lines: tuple[Line, ...]


def load(lab, map_name: str, begun: float) -> Tape | None:
    """The newest earlier match on this map with a line for the tape. Read once per match."""
    rows = lab.read(
        "SELECT id, started_at FROM matches WHERE map = ? COLLATE NOCASE AND id != ? "
        "AND started_at < ? AND id IN (SELECT match_id FROM live_messages WHERE role IN "
        "('me', 'crew') AND hero IS NULL AND flagged IS NULL AND channel != 'system') "
        f"ORDER BY started_at DESC LIMIT {LOOK_AT}",
        (map_name, lab.match_id, begun),
    )
    for match, started in rows:
        fine = {(o.who, o.text) for o in lab.own_lines(match, limit=MOST)}  # none with a name
        said = lab.read(
            "SELECT ts, role, text FROM live_messages WHERE match_id = ? AND role IN ('me', "
            "'crew') AND hero IS NULL AND flagged IS NULL AND channel != 'system' ORDER BY ts, id",
            (match,),
        )
        lines = [Line(max(0.0, ts - started), "you" if role == "me" else "crew", outgoing(text))
                 for ts, role, text in said if text]  # fmt: skip
        lines = tuple(line for line in lines if (line.who, line.text) in fine)
        if lines:
            return Tape(started, lines)
    return None


def playing(tape: Tape, second: float) -> tuple[int, int | None]:
    """(how many lines have come up, seconds to the next one in steps of 10; None: no more)."""
    done = sum(line.at <= second for line in tape.lines)
    if done == len(tape.lines):
        return done, None
    left = tape.lines[done].at - second
    return done, max(1, -int(-left // STEP_S)) * STEP_S


def clock(seconds: float) -> str:
    return f"{int(seconds) // 60}:{int(seconds) % 60:02d}"


def drawing(done: int, total: int, spin: bool) -> str:
    """The cassette; the tape moves from the left reel to the right one, line by line."""
    part = done / total if total else 0.0
    turn = " yt-silly-mixtape-reel--new" if spin else ""
    reels = "".join(
        f'<circle cx="{x}" cy="42" r="{r:.1f}" fill="#5b3a2a"/>'
        f'<g class="yt-silly-mixtape-reel{turn}"><circle cx="{x}" cy="42" r="8" fill="#f2f4f8"/>'
        f'<path d="M{x} 35v4M{x} 45v4M{x - 7} 42h4M{x + 3} 42h4" stroke="#12151c" '
        'stroke-width="2.4"/></g>'
        for x, r in ((38, 15.5 - 6 * part), (82, 9.5 + 6 * part))
    )
    return (
        '<svg viewBox="0 0 120 80" width="120" height="80" aria-hidden="true">'
        '<rect x="1.5" y="1.5" width="117" height="77" rx="8" fill="#2b3242" stroke="#0b0d12" '
        'stroke-width="3"/><rect x="9" y="8" width="102" height="52" rx="5" fill="#f4e6c8"/>'
        '<path d="M9 13a5 5 0 0 1 5-5h92a5 5 0 0 1 5 5v3H9z" fill="#ff5c8a"/>'
        '<path d="M9 16h102v3H9z" fill="#ff9c2a"/><path d="M9 19h102v3H9z" fill="#4fd6c4"/>'
        '<rect x="20" y="25" width="80" height="34" rx="17" fill="#12151c"/>'
        f"{reels}"
        '<path d="M26 77l5-13h58l5 13z" fill="#1b202b"/>'
        '<circle cx="42" cy="71" r="2.4" fill="#f2f4f8"/><circle cx="78" cy="71" r="2.4" '
        'fill="#f2f4f8"/><g fill="#6f788c"><circle cx="7" cy="7" r="1.6"/><circle cx="113" cy="7" '
        'r="1.6"/><circle cx="7" cy="73" r="1.6"/><circle cx="113" cy="73" r="1.6"/></g></svg>'
    )


CSS = """
.yt-silly-mixtape { display: flex; align-items: center; gap: 12px; min-height: 80px; }
.yt-silly-mixtape-tape { flex: none; line-height: 0; transform: rotate(-3deg); }
.yt-silly-mixtape-side { flex: 1; min-width: 0; }
.yt-silly-mixtape-top, .yt-silly-mixtape-next { font-size: 15px; line-height: 1.25; font-weight: 700; color: var(--yt-muted); }
.yt-silly-mixtape-line { font-size: 22px; font-weight: 800; line-height: 1.15; margin: 2px 0; display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden; }
.yt-silly-mixtape-next--note { transform: rotate(-1.5deg); transform-origin: 0 50%; color: var(--yt-text-soft); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.yt-silly-mixtape-reel { transform-box: fill-box; transform-origin: center; }
.yt-silly-mixtape-reel--new { animation: yt-silly-mixtape-spin 1.2s ease-out; }
@keyframes yt-silly-mixtape-spin { from { transform: rotate(-540deg); } }
@media (prefers-reduced-motion: reduce) { .yt-silly-mixtape-reel--new { animation: none; } }
"""  # noqa: E501


def words(tape: Tape | None, second: float, now: float) -> tuple[str, str, str]:
    """During a match: the small line on top, the big one, the small one below."""
    if tape is None:
        return "", EMPTY, ""
    done, left = playing(tape, second)
    below = "end of the tape" if left is None else f"next line in {clock(left)}"
    if not done:
        return f"your chat here, {when(tape.recorded, now)}", "...", below
    line = tape.lines[done - 1]
    who = "you" if line.who == "you" else "your crew"
    return f"{who} at {clock(line.at)}, {when(tape.recorded, now)}", f"“{line.text}”", below


def after(texts: list[str], map_name: str) -> tuple[str, str, str]:
    """In the queue: what this match put on tape, and its newest line."""
    count = len(texts)
    lines = "1 line" if count == 1 else f"{count} lines"
    if not texts:
        return "", "blank tape. next side!", ""
    return "on tape for next time:", f"{lines} from {place_name(map_name)}", f"“{texts[-1]}”"


def build(lab):
    with ui.element("div").classes("yt-silly-mixtape"):
        cassette = ui.html(drawing(0, 0, False), sanitize=False).classes("yt-silly-mixtape-tape")
        with ui.element("div").classes("yt-silly-mixtape-side"):
            top = ui.label().classes("yt-silly-mixtape-top")
            big = ui.label(WAITING).classes("yt-silly-mixtape-line").mark("mixtape-line")
            below = ui.label().classes("yt-silly-mixtape-next")
    state: dict = {"key": None, "tape": None, "reels": (0, 0), "typed": None, "texts": []}

    def show(said: tuple[str, str, str], reels: tuple[int, int], spin: bool = False) -> None:
        lab.sleep(not said[0], said[1])  # only a waiting line has nothing on top
        for label, text in zip((top, big, below), said, strict=True):
            label.set_text(text)  # sent only when it changed
        if reels != state["reels"]:
            state["reels"] = reels
            cassette.set_content(drawing(*reels, spin))

    def tick() -> None:
        status = lab.status
        place = status.map_name if status and lab.match_id is not None else None
        if not place or status.started_at is None:
            show(("", WAITING, ""), (0, 0))
            return
        if not lab.in_match:
            typed = [(m.id, m.text) for m in lab.typed
                     if m.role in ("me", "crew") and not m.flagged]  # fmt: skip
            if state["typed"] != (lab.match_id, typed):  # what `load` will find next time
                state["typed"] = lab.match_id, typed
                own = lab.own_lines(lab.match_id, MOST) if typed else []
                state["texts"] = [o.text for o in own]
            mine = state["texts"]
            below.classes(add="yt-silly-mixtape-next--note")
            show(after(mine, place), (1, 1) if mine else (0, 0))
            return
        if state["key"] != (lab.match_id, place):
            state["key"] = lab.match_id, place
            below.classes(remove="yt-silly-mixtape-next--note")
            state["tape"] = load(lab, place, status.started_at)
        tape, second = state["tape"], lab.now - status.started_at
        done = playing(tape, second)[0] if tape else 0
        spin = bool(done) and second - tape.lines[done - 1].at < NEW_S
        show(words(tape, second, lab.now), (done, len(tape.lines) if tape else 0), spin)

    tick()
    return tick


FEATURE = Feature(
    "mixtape",
    "Mixtape",
    "Your last chat on this map plays along. "
    "What you or your crew wrote comes up at the same second.",
    build,
    order=28,
    css=CSS,
)
