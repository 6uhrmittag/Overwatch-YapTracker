"""Slug diary (#912): a slug under the tile writes one page about each match, ready in the queue.
The AI gets map, mode, minutes and up to 12 typed lines of the match, never the result: 6 of
yours and your crew's and 6 of other players', those without names (#972, the one feature that
may), and picks the curious ones (#988).
Lines about the result or about how somebody played stay out (`calm`).
Without a key, or when nothing comes back, the page is the slug's own (`house`).

A page is saved the moment the match is over, with the house text in it, so a restart or a
redrawn tile never asks the AI twice about one match. Every page stays in the file (#969); the
tile shows tonight's."""

import random
import re
import time
from dataclasses import replace

from nicegui import ui

from yaptracker import days
from yaptracker.auto_translate import outgoing
from yaptracker.silly import Feature, Page
from yaptracker.silly._ai import OtherLine, OwnLine
from yaptracker.ui import backlog
from yaptracker.ui.components import button

WAITING = "the slug is asleep. she writes when the match is over."
WRITING = "the slug is writing. don't look."
READING = "the slug reads the chat first. slowly."
PATIENT_S = 90.0  # after the end, for chat that is still being read
MAP_S = 20.0  # a missed hero select: an end screen may still name the map
PATIENCE_S = 25.0  # then her own page shows; the AI's takes its place when it still comes
LONGEST = 280  # characters of a page; a longer one ends earlier
HOPELESS = 500  # an answer this long isn't a page: the house page
FINISH = 60  # a last sentence up to this long gets the big finish
# "her" is a German word too, so it can't be one of them
GENDERED = re.compile(r"\b(he|him|his|she|hers|himself|herself)\b", re.IGNORECASE)
# About the result, or about how somebody played (#753): such a line is no diary material,
# neither for the AI nor for the slug's own page. Rather one line too many than one too few.
TOUCHY = re.compile(
    r"\b(e+z+|easy|diff|gap|trash|noob\w*|bot|bots|bad|worst|useless|report\w*|throw\w*|troll\w*|"
    r"feed\w*|lost|lose|losing|loss|won|win|winning|defeat|victory|carr(y|ied)|uninstall|l2p|"
    r"stfu|kys|idiot\w*|stupid|dumb|hate|sucks?|verloren|verlieren|gewonnen|gewinnen|schlecht\w*|"
    r"m\u00fcll|dumm\w*|nutzlos|melden)\b",
    re.IGNORECASE,
)
RESULT = re.compile(
    r"\b(won|win|wins|lost|lose|loses|victory|defeat)\b|(other|stranger) \d", re.IGNORECASE
)
# Who typed a line, as the page says it (#979): the AI mixed them up when it had to translate
WRITERS = {"you": "the big one", "crew": "the other big one"}
# What she calls strangers (#988): given here, one each per match, so no label reaches a page
STRANGERS = ("a loud one", "a tall one", "somebody far away", "a quiet one", "a quick one",
             "a round one", "somebody behind a wall", "a small one", "a shiny one",
             "somebody upstairs")  # fmt: skip
TASK = (
    "You are a small slug who lives under the desk of two people who play a video game, and you "
    "keep a diary. You understand nothing about the game: you take everything literally and "
    "judge it by slug standards (damp is good, salt is terror, stairs are far, anything fast is "
    "suspicious). Write tonight's page about the match in the data: all lowercase, 'dear "
    "diary.' and then two or three short sentences, 35 words at the very most. Short is the "
    "whole joke: a slug writes slowly. A good page is about the one or two most curious lines "
    "somebody typed and what you, a slug, make of them: you take them literally, misunderstand "
    "them, worry about them or agree for slug reasons. Pick the lines with the most character "
    "(odd words, stretched letters, a strange question, a word you can't know), not greetings "
    "like hi, gg or glhf unless there is nothing else. Quote each in exactly this form: <who> "
    'typed "<line>". The line is copied as it is (a short part is fine), never made up. The place '
    "and the minutes are seasoning: a few slug words about one of them if it helps, never a "
    "list. End with one very short sentence about what you did or ate because of it. Never use "
    "the shape 'we went to X. somebody typed Y. N minutes. i ate Z.'. Three pages to show the "
    "range, never to reuse: 'dear diary. the big one typed \"is the bridge supposed to do "
    'that". i checked. the bridge is the table leg. it does nothing. i stayed 9 minutes to be '
    "sure.' and 'dear diary. a loud one typed \"who put a boat here\" and nobody answered, so "
    "it was me. i put the boat there. i ate a crumb about it.' and 'dear diary. tonight was a "
    'tower. somebody far away typed "brb cat on keyboard". i have met the cat. i hid in a '
    "shoe and ate the lace.' Every line of the data starts with who typed it, and <who> is "
    "exactly that, never anything else, also when you quote the same one twice. 'the big one' "
    "and 'the other big one' are the two people you live with. All the others are strangers. "
    "Skip any line that is rude, about winning or losing, or about how somebody played. You "
    "never type. People are 'they', never he, him or she. Never say that anybody yelled, "
    "laughed, was ignored, or was sad or happy, and never say how the match went. Answer with "
    "the page only, once, and nothing before or after it."
)
DEMO = (
    'dear diary. a loud one typed "WAHOOOO". i do not know what a wahoo is, but it must be '
    "a noise a slug makes when the salt comes. the big one promised to swap. i hid in the "
    "castle and ate a leaf."
)
PLACES = ("we went to {map}. it was not made for slugs.", "today was {map}. too many stairs.",
          "there was {map}. it was loud and dry.", "i saw {map}. i prefer the wall.")  # fmt: skip
TIMES = ("it took {minutes} minutes. i moved a bit.", "{minutes} minutes. that is one leaf.",
         "after {minutes} minutes everybody left. i was just arriving.")  # fmt: skip
QUOTES = ('the big one typed "{line}". i think about it a lot.',
          'somebody typed "{line}". it was meant for me.',
          '"{line}", they typed. slugs have a word for that, but it is long.')  # fmt: skip
HEARD = ('a loud one typed "{line}". i did not answer.',
         'somebody far away typed "{line}". it was meant for me.',
         'a tall one typed "{line}". i wrote it on a leaf.')  # fmt: skip
SNACKS = ("i ate a leaf.", "i ate a smaller leaf.", "i ate the corner of this page.",
          "i licked the monitor. no comment.", "dinner was moss. good moss.")  # fmt: skip


def calm(line: str) -> bool:
    """Not about the result and not about how somebody played."""
    return not (TOUCHY.search(line) or RESULT.search(line))


def house(match: int, map_name: str | None, minutes: int, lines: list[str],
          heard: list[str] | tuple = ()) -> str:  # fmt: skip
    """The slug's own page; the same match always gives the same one. `lines` are yours and
    your crew's, `heard` other players': she quotes one of either, and nothing leaves the PC."""
    dice = random.Random(match)
    start = ["dear diary.", dice.choice(PLACES).format(map=(map_name or "a place").lower())]
    took = [dice.choice(TIMES).format(minutes=minutes)] if minutes > 1 else []
    short = [line for line in lines if len(line) <= 60]
    quote = [dice.choice(QUOTES).format(line=dice.choice(short))] if short else []
    far = [line for line in heard if len(line) <= 60]
    if far and (not quote or dice.random() < 0.5):
        quote = [dice.choice(HEARD).format(line=dice.choice(far))]
    snack = [dice.choice(SNACKS)]
    pages = [" ".join([*start, *middle, *snack]) for middle in (took + quote, quote, took)]
    return next((page for page in pages if len(page) <= LONGEST), pages[-1])


def shorten(text: str) -> str:
    """At most LONGEST characters: up to the last whole sentence, or the last whole word."""
    if len(text) <= LONGEST:
        return text
    whole = [m.end(1) for m in re.finditer(r"([.!?])(?=\s)", text) if m.end(1) <= LONGEST]
    if whole and whole[-1] >= LONGEST // 2:
        return text[: whole[-1]]
    return text[: LONGEST - 3].rsplit(" ", 1)[0].rstrip(" ,;:-.") + "..."


def diary(pages: object) -> list[dict]:
    """Every saved page, oldest first; whatever else is in the file is left out."""
    if not isinstance(pages, list):
        return []
    whole = [p for p in pages if isinstance(p, dict) and {"match", "day", "at", "text"} <= p.keys()]
    return sorted(whole, key=lambda p: p["at"])


def tonight(pages: object, now: float) -> list[dict]:
    """The saved pages of this evening."""
    today = days.day_of(now)
    return [p for p in diary(pages) if p["day"] == today]


def keep(lab, book: list[dict]) -> None:
    """Save the whole diary. A page another window wrote meanwhile stays in it."""
    have = {p["match"] for p in book}
    book[:] = diary([*(p for p in diary(lab.state.get("pages")) if p["match"] not in have), *book])
    lab.save({"pages": book})


def settled(lab) -> bool:
    """The match is over and its chat is in: a match read afterwards (Competitive) gets its lines
    only now, and a missed map may come with an end screen. Never longer than PATIENT_S, the
    queue may be short."""
    status, match = lab.status, lab.match_id
    if status is None or not status.ended or match is None:
        return False
    if days.day_of(status.ended_at or 0.0) != days.day_of(lab.now):
        return False  # last night's match, the app stayed open: its page is in the old diary
    since = lab.now - (status.ended_at or 0.0)
    waiting = backlog.now()
    reading = waiting is not None and waiting.state(match) is not None
    return since > PATIENT_S or not (reading or (not status.map_name and since < MAP_S))


def write(lab) -> dict:
    """The page of the match that is just over; asks the AI once and doesn't wait.
    Without a typed line it isn't asked at all: it made one up."""
    status, match = lab.status, lab.match_id
    begun, end = status.started_at, status.ended_at
    minutes = max(0, round((end - begun) / 60)) if begun and end else 0
    found = lab.chat_lines_by_id(match, own=6, others=6, fits=calm)
    lines = named(match, [line for _, line in found])
    facts = {"map": status.map_name, "mode": status.mode, "minutes": minutes or None}
    asked = bool(lines) and lab.ai.ask(job(match), TASK, facts, lines, demo_answer=DEMO)
    text = house(match, status.map_name, minutes,
                 [line.text for line in lines if isinstance(line, OwnLine)],
                 [line.text for line in lines if isinstance(line, OtherLine)])  # fmt: skip
    page = {"match": match, "day": days.day_of(lab.now), "at": lab.now, "text": text,
            "asked": asked,  # and which stored line each line she may quote is (`quoted_now`)
            "quoted": [[line_id, line.text] for line_id, line in found]}  # fmt: skip
    if asked:  # until the answer is in: who typed what, to put the page right (`credit`)
        page["said"] = [[line.who, line.text] for line in lines]
    return page


def named(match: int, lines: list) -> list:
    """The lines with their writers as the page calls them: you, your crew, and a nickname for
    every stranger, the same one for the whole match."""
    nicknames = list(STRANGERS)
    random.Random(match).shuffle(nicknames)
    strangers: dict[str, str] = {}
    for line in lines:
        if isinstance(line, OtherLine) and line.who not in strangers:
            strangers[line.who] = nicknames[len(strangers) % len(nicknames)]
    return [replace(line, who=WRITERS.get(line.who) or strangers[line.who]) for line in lines]


def job(match: int) -> str:
    return f"slug:{match}"


def tidy(answer: str) -> str:
    """The answer on one line; "" when it isn't fit to show, so the house page stays: far
    too long, with a he or she, with the result in it, or with a stranger called "stranger 1"."""
    text = " ".join(answer.split())
    hers = re.sub(r'"[^"]*"', '""', text)  # her own words: a quoted line may say "he"
    unfit = len(text) > HOPELESS or GENDERED.search(hers) or RESULT.search(hers)
    return "" if unfit else shorten(text)


# A writer right in front of a quoted line, only where a sentence or a part of one begins, and a
# stranger's nickname has no second "a" or "the" in it: "a bridge where somebody" is no writer
QUOTED = re.compile(
    r"(?:^|(?<=\. )|(?<=, )|(?<=and ))"
    r"(?P<who>the other big one|the big one|" + "|".join(map(re.escape, STRANGERS)) + ""
    r"|(?:a|an|some\w*)(?: (?!(?:a|an|the|some\w*)\b)[a-z]+){0,3})"
    r' typed "(?P<line>[^"]+)"'
)


def credit(page: str, said: list) -> str:
    """The page with the right writer in front of every quoted line: the AI likes to give your
    second line to a stranger it made up. Every line that was sent gets its writer as the
    request named them."""

    def right(found: re.Match) -> str:
        line = found["line"].casefold().strip(" .!?,")
        typed = [(w, str(text).casefold()) for w, text in said]
        whole = [w for w, text in typed if line == text.strip(" .!?,")]  # "gg" is not "gg all"
        part = [w for w, text in typed if line and line in text]
        writers = whole or part
        if not writers or found["who"] in writers:
            return found[0]  # not a line that was sent, or its writer is one who typed it
        return f'{writers[0]} typed "{found["line"]}"'

    fair = QUOTED.sub(right, page)
    twice = r'(the (?:other )?big one) typed ("[^"]+") and \1 typed '
    return re.sub(twice, r"\1 typed \2 and then ", fair)


_QUOTED_LINE = re.compile(r"([\"\u201c])([^\"\u201c\u201d]+)([\"\u201d])")


def _loose(text: object) -> str:
    """A line as a quote of it is compared: she may write it with other capitals or a dot."""
    return " ".join(str(text or "").casefold().split()).strip(" .!?,\u2026")


def quoted_now(page: dict, read) -> str:
    """The page's text with every line she quotes as it is stored now (#1139): a line fixed
    by hand, by the AI's correction or by "Read again" after she wrote. The saved page stays
    as she wrote it, so an Undo shows the old line again; the AI is never asked again.
    `read`: a read-only query (`Lab.read`, `Night.read`).

    A page knows its lines by id ("quoted"). One from before that finds its line by the first
    reading (original_text) among the lines of its match. Left as it is whenever it isn't
    sure: no line or more than one fits, the line is deleted or flagged now (such a quote
    stays out of videos, as ever), or the new text has a quote mark in it or is about the
    result (`calm`)."""
    text = str(page.get("text") or "")
    if not _QUOTED_LINE.search(text):
        return text
    kept = page.get("quoted")
    known = ([q for q in kept if isinstance(q, list) and len(q) == 2]
             if isinstance(kept, list) else None)  # fmt: skip
    old: list[list] = []  # an old page: its match's lines, read once

    def by_id(said: str) -> list[str]:
        ids = [line_id for line_id, was in known or [] if _loose(was) == said]
        if len(ids) != 1 or not isinstance(ids[0], int):
            return []
        sql = "SELECT text FROM live_messages WHERE id = ? AND flagged IS NULL"
        return [now for (now,) in read(sql, (ids[0],))]

    def by_first_reading(said: str) -> list[str]:
        if not old:  # deleted and flagged lines too: one of them may be the line she quoted
            old.append(read(
                "SELECT text, original_text, deleted_at IS NULL AND flagged IS NULL FROM "
                "chat_messages WHERE match_id = ? AND hero IS NULL AND channel != 'system' "
                "LIMIT 2000", (page.get("match"),)))  # fmt: skip
        fits = [(now, ok) for now, was, ok in old[0]
                if said in (_loose(outgoing(now or "")), _loose(outgoing(was or "")))]  # fmt: skip
        return [now for now, ok in fits if ok] if len(fits) == 1 else []

    def now(found: re.Match) -> str:
        said = _loose(found[2])
        fits = (by_id(said) if known is not None else by_first_reading(said)) if said else []
        new = outgoing(fits[0] or "").strip() if len(fits) == 1 else ""
        if not new or _loose(new) == said or re.search(r"[\"\u201c\u201d]", new):
            return found[0]
        if not calm(new):  # fixed into a line about the result: no diary material (#753)
            return found[0]
        return f"{found[1]}{new}{found[3]}"

    return _QUOTED_LINE.sub(now, text)


def ending(text: str) -> tuple[str, str]:
    """The page and its last sentence, which gets the big finish when it is short enough for
    big letters."""
    *first, last = re.split(r"(?<=[.!?])\s+", text)
    return (" ".join(first), last) if len(last) <= FINISH else (text, "")


SLUG = """<svg viewBox="0 0 74 34" width="74" height="34" aria-hidden="true">
<path d="M2 31 Q14 12 36 13 Q48 14 51 9 Q57 2 65 8 Q72 15 66 24 Q62 31 50 31 Z" fill="#a9c47f"/>
<path d="M14 27 Q28 18 44 21" fill="none" stroke="#7f9a58" stroke-width="3" stroke-linecap="round"/>
<path d="M58 7 L55 1 M64 7 L68 1" stroke="#a9c47f" stroke-width="2.4" stroke-linecap="round"/>
<circle cx="59" cy="14" r="2" fill="#12151c"/><circle cx="66" cy="14" r="2" fill="#12151c"/>
</svg>"""
CSS = """
.yt-silly-slug-top { display: flex; align-items: center; gap: 10px; }
.yt-silly-slug-pet { flex: none; height: 34px; }
.yt-silly-slug-says { font-weight: 700; color: var(--yt-muted); }
.yt-silly-slug-page { margin-top: 6px; font-size: 17px; line-height: 1.4; font-weight: 600;
  color: var(--yt-text); }
.yt-silly-slug-end { margin-top: 2px; font: var(--yt-display-style) 800 25px/1.15 var(--yt-display);
  color: var(--yt-accent-text); }
.yt-silly-slug-nav { display: flex; align-items: center; gap: 4px; margin: 6px 0 0 -8px; }
.yt-silly-slug-btn { height: 32px; padding: 0 8px; font-size: 15px; }
.yt-silly-slug-book { display: flex; flex-direction: column; gap: 12px; max-width: 720px; }
.yt-silly-slug-day { margin-top: 10px; color: var(--yt-muted); }
.yt-silly-slug-leaf .yt-silly-slug-page { margin-top: 0; }
.yt-silly-slug-foot { display: flex; align-items: flex-end; gap: 12px; }
.yt-silly-slug-foot .yt-silly-slug-end { flex: 1 1 auto; min-width: 0; }
"""


def build(lab):
    book = diary(lab.state.get("pages"))  # every evening's pages
    pages = tonight(book, lab.now)  # the tile's: the same records
    at = [len(pages) - 1]  # the page that is open
    soon = [False]  # the match is over, its page not written yet
    shown = [()]
    fresh: dict = {}  # the open page with its quotes as stored now, looked up every 10 s

    def text_of(p: dict) -> str:
        key = (p["match"], p["text"])
        if fresh.get("key") != key or abs(lab.now - fresh["at"]) > 10:
            fresh.update(key=key, at=lab.now, text=quoted_now(p, lab.read))
        return str(fresh["text"])

    with ui.element("div").classes("yt-silly-slug-top"):
        ui.html(SLUG, sanitize=False).classes("yt-silly-slug-pet")
        says = ui.label().classes("yt-silly-slug-says")
    page = ui.label().classes("yt-silly-slug-page").mark("slug-page")
    end = ui.label().classes("yt-silly-slug-end")
    with ui.element("div").classes("yt-silly-slug-nav") as nav:
        older = _small("Older", lab.safe(lambda *_: turn(-1)), "slug-older")
        newer = _small("Newer", lab.safe(lambda *_: turn(1)), "slug-newer")
        _small("Copy", lab.safe(lambda *_: copy()), "slug-copy")

    def turn(by: int) -> None:
        at[0] = min(max(at[0] + by, 0), len(pages) - 1)
        draw()

    def copy() -> None:
        ui.clipboard.write(shorten(text_of(pages[at[0]])))
        ui.notify("Page copied.")

    def tick():
        changed = False
        for p in pages:
            if p.get("asked") and (answer := lab.ai.answer(job(p["match"]))) is not None:
                fit = credit(tidy(answer), p.pop("said", []))
                p["text"], p["asked"], changed = fit or p["text"], False, True
        missing = all(p["match"] != lab.match_id for p in pages)
        if missing and settled(lab):
            book.append(write(lab))
            pages[:] = tonight(book, lab.now)
            at[0], changed = len(pages) - 1, True
        if changed:
            keep(lab, book)
            pages[:] = tonight(book, lab.now)
        ended = lab.status.ended_at if lab.status is not None and lab.status.ended else None
        soon[0] = missing and not changed and lab.now - (ended or 0.0) <= PATIENT_S
        draw()

    def draw() -> None:
        now = pages[at[0]] if pages and not lab.in_match and not soon[0] else None
        writing = bool(now and now.get("asked") and lab.now - now["at"] < PATIENCE_S)
        text = text_of(now) if now and not writing else ""
        view = (text, bool(now), writing, soon[0], at[0], len(pages))
        if view == shown[0]:
            return
        shown[0] = view
        quiet = READING if soon[0] else WAITING if now is None else WRITING if writing else ""
        lab.sleep(bool(quiet), quiet)
        says.set_text(quiet or f"page {at[0] + 1} of {len(pages)} tonight")
        first, last = ending(shorten(text))
        page.set_text(first)
        end.set_text(last)
        nav.set_visibility(bool(now) and not writing)
        older.set_visibility(at[0] > 0)
        newer.set_visibility(at[0] < len(pages) - 1)

    tick()
    return tick


STEP = 30  # pages of the diary at a time
NO_PAGES = "No pages yet. The slug writes one when a match is over, and they all stay here."
BOOK = (
    '<svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" '
    'stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'
    '<path d="M12 7C10 5.4 7 4.8 3.5 5.2v13c3.5-.4 6.5.2 8.5 1.8 2-1.6 5-2.2 8.5-1.8v-13'
    'C17 4.8 14 5.4 12 7z"/><path d="M12 7v13"/></svg>'
)


def read(lab) -> None:
    """The slug's own tab (#970): the whole diary, newest evening first."""
    book = diary(lab.state.get("pages"))[::-1]
    shown = [STEP]
    evenings = len({p["day"] for p in book})
    with ui.element("header").classes("yt-header"):
        ui.html(SLUG, sanitize=False).classes("yt-silly-slug-pet")
        ui.label("Slug diary").classes("yt-h1")
        if book:
            count = f"{_many(len(book), 'page')} from {_many(evenings, 'evening')}"
            ui.label(count).classes("yt-meta").mark("slug-count")
    pages = ui.element("div").classes("yt-silly-slug-book").mark("slug-book")

    def more() -> None:
        shown[0] += STEP
        draw()

    def copy(text: str) -> None:
        ui.clipboard.write(text)
        ui.notify("Page copied.")

    def draw() -> None:
        pages.clear()
        with pages:
            if not book:
                with ui.element("section").classes("yt-card"):
                    with ui.element("div").classes("yt-card-body"):
                        ui.label(NO_PAGES).classes("yt-hint").mark("slug-no-pages")
                return
            now = book[: shown[0]]
            marks = ",".join("?" * len(now))
            maps = dict(lab.read(f"SELECT id, map FROM matches WHERE id IN ({marks})",
                                 tuple(p["match"] for p in now)))  # fmt: skip
            day = None
            for p in now:
                if p["day"] != day:
                    day = p["day"]
                    ui.label(days.title(day, "%A, %b %d %Y")).classes(
                        "yt-h2 yt-silly-slug-day"
                    ).mark(f"slug-day-{day}")
                text = quoted_now(p, lab.read)  # a fixed line is fixed in her quote (#1139)
                _leaf(text, p, maps.get(p["match"]), lab.safe(lambda *_, text=text: copy(text)))
            left = len(book) - shown[0]
            if left > 0:
                button(f"Show {min(STEP, left)} more", lab.safe(lambda *_: more()),
                       "quiet").mark("slug-more")  # fmt: skip

    draw()


def _leaf(text: str, page: dict, map_name: str | None, copy) -> None:
    """One page of the diary. `text`: what it says, its quotes as stored now."""
    first, last = ending(shorten(text))
    at = time.strftime("%H:%M", time.localtime(page["at"]))
    with (
        ui.element("section")
        .classes("yt-card yt-silly-slug-leaf")
        .mark(f"slug-leaf-{page['match']}")
    ):
        with ui.element("div").classes("yt-card-body"):
            ui.label(" \u00b7 ".join(filter(None, (map_name, at)))).classes("yt-meta")
            ui.label(first).classes("yt-silly-slug-page")
            with ui.element("div").classes("yt-silly-slug-foot"):
                ui.label(last).classes("yt-silly-slug-end")
                _small("Copy", copy, f"slug-copy-{page['match']}")


def _many(count: int, word: str) -> str:
    return f"{count} {word}" if count == 1 else f"{count} {word}s"


def _small(label: str, action, marker: str) -> ui.element:
    return button(label, action, "quiet").classes("yt-silly-slug-btn").mark(marker)


FEATURE = Feature(
    "slug",
    "Slug diary",
    "A slug writes one silly diary page about each match. The AI gets map, mode and length. "
    "Sends up to 12 typed lines too, also other players', never their names.",
    build,
    ai=True,
    order=70,
    css=CSS,
    page=Page("Slug diary", BOOK, read),
)
