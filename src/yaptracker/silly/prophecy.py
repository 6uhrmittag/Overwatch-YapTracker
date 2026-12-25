"""Prophecy (#913): in the queue, one line you or your crew typed tonight becomes scripture. The AI
gets that one line and nothing else. Without a key, or when nothing comes back: `house`.
Pure nonsense, and proud of it.

The scroll is saved the moment the match is over, with the house text on it, so a restart or a
redrawn tile keeps the line and never asks the AI twice."""

import random
import re

from nicegui import ui

from yaptracker import days
from yaptracker.silly import Feature
from yaptracker.ui import backlog
from yaptracker.ui.components import button

WAITING = "the scroll is rolled up. it opens in the queue."
BLANK = "the scroll is blank. it needs one line from you or your crew."
OPENING = "the scroll creaks ..."
READING = "the oracle is still reading the chat ..."
PATIENT_S = 90.0  # after the end, for chat that is still being read
PATIENCE_S = 25.0  # then the house text shows; the AI's takes its place when it still comes
LONGEST = 120  # characters; a longer answer: the house verse
# "her" is a German word too, so it can't be one of them
GENDERED = re.compile(r"\b(he|him|his|she|hers|himself|herself)\b", re.IGNORECASE)
TASK = (
    "Rewrite this one line from a video game chat as a verse of ancient, very serious scripture. "
    "Example: 'omw' becomes 'and lo, they were upon the way'. One sentence: 'and lo,' and at most "
    "12 words after it, all lowercase. Use the language of the line and only that one: a German "
    "line gets a German verse that starts with 'und siehe,'. Whoever typed it is 'they', never "
    "he, him, his, she or her. Keep the meaning recognisable. Pure nonsense, no real religion, "
    "no holy names."
)
DEMO = "and lo, they swore to swap when the next round cometh"
VERSES = ("and lo, it was written: {line}", "and the elders spoke as one: {line}",
          "it was carved into the old payload: {line}", "thus said the ancient bus stop: {line}",
          "and on the seventh respawn it was heard: {line}")  # fmt: skip


def house(match: int, line: str) -> str:
    """The same match and line always give the same verse."""
    return random.Random(match).choice(VERSES).format(line=line)


def pick(match: int, lines: list, used: list[str]):
    """One line for this queue, a new one while there are any; None without lines."""
    fit = [line for line in lines if 2 <= len(line.text.strip()) <= 90]
    fresh = [line for line in fit if line.text not in used]
    return random.Random(match).choice(fresh or fit) if fit else None


def tonights_lines(lab) -> list:
    """Your and your crew's lines of the match just over, else of the newest one of tonight that
    has any."""
    today = days.day_of(lab.now)
    rows = lab.read("SELECT id, started_at FROM matches ORDER BY id DESC LIMIT 8")
    for match, begun in rows:
        if days.day_of(begun) == today and (lines := lab.own_lines(match, limit=20)):
            return lines
    return []


def settled(lab) -> bool:
    """The match is over and its chat is in: a match read afterwards (Competitive) gets its lines
    only now. Never longer than PATIENT_S, the queue may be short."""
    status, match = lab.status, lab.match_id
    if status is None or not status.ended or match is None:
        return False
    since = lab.now - (status.ended_at or 0.0)
    waiting = backlog.now()
    reading = waiting is not None and waiting.state(match) is not None
    return since > PATIENT_S or not reading


def write(lab, used: list[str]) -> dict:
    """The scroll of the match that is just over; asks the AI once and doesn't wait."""
    match = lab.match_id
    line = pick(match, tonights_lines(lab), used)
    scroll = {"match": match, "at": lab.now, "line": "", "text": "", "asked": False, "used": used}
    if line is None:
        return scroll
    asked = lab.ai.ask(job(match), TASK, {}, [line], demo_answer=DEMO)
    return {**scroll, "line": line.text, "text": house(match, line.text), "asked": asked,
            "used": [*used, line.text][-30:]}  # fmt: skip


def job(match: int) -> str:
    return f"prophecy:{match}"


def tidy(answer: str) -> str:
    """The answer on one line; "" when it isn't fit to show, so the house verse stays."""
    text = " ".join(answer.split())
    return "" if len(text) > LONGEST or GENDERED.search(text) else text


CSS = """
.yt-silly-prophecy-scroll { position: relative; margin: 5px 4px; padding: 10px 16px;
  background: #ead9b0; color: #3a2a12; border-radius: 3px; }
.yt-silly-prophecy-scroll::before, .yt-silly-prophecy-scroll::after { content: "";
  position: absolute; left: -5px; right: -5px; height: 9px; border-radius: 5px;
  background: #b98d4f; }
.yt-silly-prophecy-scroll::before { top: -5px; }
.yt-silly-prophecy-scroll::after { bottom: -5px; }
.yt-silly-prophecy-text { font: italic 600 22px/1.3 Georgia, "Times New Roman", serif;
  text-align: center; }
.yt-silly-prophecy-text--soft { font-size: 16px; color: #6b5430; }
.yt-silly-prophecy-foot { display: flex; align-items: center; gap: 8px; margin-top: 6px; }
.yt-silly-prophecy-line { flex: 1; min-width: 0; color: var(--yt-muted); font-weight: 700;
  white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.yt-silly-prophecy-btn { height: 32px; padding: 0 8px; font-size: 15px; }
"""


def build(lab):
    saved = lab.state
    scroll = [saved if {"match", "at", "text", "line", "asked", "used"} <= saved.keys() else None]
    shown = [()]
    with ui.element("div").classes("yt-silly-prophecy-scroll"):
        text = ui.label().classes("yt-silly-prophecy-text").mark("prophecy-text")
    with ui.element("div").classes("yt-silly-prophecy-foot") as foot:
        line = ui.label().classes("yt-silly-prophecy-line")
        button("Copy", lab.safe(lambda *_: copy()), "quiet").classes("yt-silly-prophecy-btn").mark(
            "prophecy-copy"
        )

    def copy() -> None:
        ui.clipboard.write(scroll[0]["text"])
        ui.notify("Prophecy copied.")

    def tick():
        now = scroll[0]
        if now and now["asked"] and (answer := lab.ai.answer(job(now["match"]))) is not None:
            now["text"], now["asked"] = tidy(answer) or now["text"], False
            lab.save(now)
        over = lab.status is not None and lab.status.ended and lab.match_id is not None
        missing = over and (now is None or now["match"] != lab.match_id)
        if missing and settled(lab):
            now = scroll[0] = write(lab, now["used"] if now else [])
            lab.save(now)
            missing = False
        draw(None if missing or not over else now, READING if missing else WAITING)

    def draw(now: dict | None, else_say: str) -> None:
        opening = bool(now and now["asked"] and lab.now - now["at"] < PATIENCE_S)
        says = else_say if now is None else OPENING if opening else now["text"] or BLANK
        if says == shown[0]:
            return
        shown[0] = says
        whole = bool(now and now["text"]) and not opening
        lab.sleep(not whole, says)
        text.set_text(says)
        text.classes(**{"remove" if whole else "add": "yt-silly-prophecy-text--soft"})
        line.set_text(f"once typed as: {now['line']}" if whole else "")
        foot.set_visibility(whole)

    tick()
    return tick


FEATURE = Feature(
    "prophecy",
    "Prophecy",
    "One line you or your crew typed becomes an ancient scroll. It opens in the queue. "
    "Sends only that one line to the AI.",
    build,
    ai=True,
    order=75,
    css=CSS,
)
