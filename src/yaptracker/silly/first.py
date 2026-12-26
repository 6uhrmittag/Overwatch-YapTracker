"""First ever (#957): you typed a word that nobody typed here before, in the whole history. It asks
the search index, only for the words of a line that is new or was read again."""

import re

from nicegui import ui

from yaptracker import yapped
from yaptracker.silly import Feature
from yaptracker.ui.components import count, when

ENOUGH = 100  # yaps: before that nearly every word is new
KEPT = 20  # finds in the feature's file
LONGEST = 24  # letters that fit the tile
WAITING = "type a word nobody ever typed here"
# whole words of 4 letters or more: not "couldn" of "couldn't", not "soldier" of "soldier76"
_WORD = re.compile(r"(?<![\w'’])[^\W\d_]{4,}(?![\w'’])")
_STRETCHED = re.compile(r"(.)\1\1")
_TYPED = "hero IS NULL AND channel != 'system'"
STAR = (
    '<svg viewBox="0 0 60 60" width="60" height="60" aria-hidden="true">'
    '<path fill="var(--yt-accent)" d="M30 1l7 9 10-5 2 11 11 2-5 10 5 9-10 5-1 11-11-2-8 9-8-9-11 '
    '2-1-11-10-5 5-9-5-10 11-2 2-11 10 5z"/><text x="30" y="37" text-anchor="middle" '
    'font-size="20" font-weight="800" fill="var(--yt-on-accent)">1st</text></svg>'
)


def words(text: str, names: set[str]) -> list[str]:
    """The words of a line that can be a find, each once: long enough, no name, not stretched."""
    found = []
    for word in dict.fromkeys(w.lower() for w in _WORD.findall(yapped._ICON.sub(" ", text))):
        key = yapped.name_key(word)
        if (len(word) <= LONGEST and not _STRETCHED.search(word)
                and not {key, key.removesuffix("s")} & names):  # fmt: skip
            found.append(word)
    return found


def said_before(lab, word: str, line) -> bool:
    """Somebody typed it before this line. The index finds it, in any letter case and also
    without its accents ("schon" for "schön"): the screen reader mixes those up."""
    return bool(lab.read(
        "SELECT 1 FROM chat_fts f JOIN live_messages l ON l.id = f.rowid "
        f"WHERE chat_fts MATCH ? AND l.id != ? AND l.ts <= ? AND {_TYPED} LIMIT 1",
        (f'text:"{word}"', line.id, line.ts)))  # fmt: skip


def known_names(lab) -> set[str]:
    rows = lab.read("SELECT display_name FROM players UNION SELECT alias FROM player_aliases")
    known = {name for (name,) in rows if name} | {*lab.identity.me, *lab.identity.crew}
    known |= {name for m in lab.messages for name in (m.speaker_raw, *yapped.row_names(m)) if name}
    parts = {part for name in known for part in re.split(r"[\W_]+", name)}
    return {yapped.name_key(name) for name in known | parts} - {""}


def finds(state: dict) -> list[dict]:
    """What was found so far, oldest first; anything odd in the file is left out."""
    kept = state.get("finds")
    if not isinstance(kept, list):
        return []
    return [f for f in kept if isinstance(f, dict) and isinstance(f.get("word"), str)
            and isinstance(f.get("ts"), (int, float))]  # fmt: skip


def build(lab):
    with ui.element("div").classes("yt-silly-first") as box:
        ui.html(STAR, sanitize=False).classes("yt-silly-first-star")
        with ui.element("div").classes("yt-silly-first-side"):
            big = ui.label(WAITING).classes("yt-silly-first-word").mark("silly-first-word")
            small = ui.label().classes("yt-silly-first-small").mark("silly-first-small")
    now: dict = {"match": (), "lines": None, "found": {}, "yaps": 0}

    def show(new: dict | None) -> None:
        box.classes(**{"add" if new else "remove": "yt-silly-first--new"})
        if new:
            lab.sleep(False)
            big.set_text(new["word"])
            small.set_text(f"you typed it first, in {count(now['yaps'], 'yap', 'yaps')}")
            return
        big.set_text(WAITING)
        old = finds(lab.state)
        if now["yaps"] < ENOUGH:
            small.set_text(f"{count(ENOUGH - now['yaps'], 'more yap', 'more yaps')} and i know "
                           "enough words")  # fmt: skip
        elif old:
            small.set_text(f"last find: {old[-1]['word']} ({when(old[-1]['ts'], lab.now)})")
        else:
            small.set_text("")
        lab.sleep(True, small.text or WAITING)

    def tick() -> None:
        fresh = lab.match_id != now["match"]
        if fresh:
            ((yaps,),) = lab.read(f"SELECT COUNT(*) FROM live_messages WHERE {_TYPED}")
            now.update(match=lab.match_id, lines=None, found={}, yaps=yaps)
        mine = [m for m in lab.typed if m.role == "me" and not m.flagged]
        people = {m.speaker_raw for m in lab.messages}  # somebody new: a name to leave out
        lines = [(m.id, m.text) for m in mine], people
        if lines == now["lines"]:
            return
        now["lines"] = lines
        seen, new = now["found"], []
        ready = bool(mine) and now["yaps"] >= ENOUGH
        names = known_names(lab) if ready else set()
        for m in mine if ready else []:
            for word in words(m.text, names):
                if (m.id, word) not in seen:
                    seen[m.id, word] = not said_before(lab, word, m)
                if seen[m.id, word]:
                    new.append({"match": lab.match_id, "word": word, "ts": m.ts})
        # this match's finds are written anew: a line read again better takes a wrong one back
        before = finds(lab.state)
        kept = [f for f in before if f.get("match") != lab.match_id] + new
        if kept != before and lab.match_id is not None:
            lab.save({"finds": kept[-KEPT:]})
        show(new[-1] if new else None)

    return tick


CSS = """
.yt-silly-first { display: flex; align-items: center; gap: 12px; min-height: 64px; }
.yt-silly-first-star { flex: none; line-height: 0; opacity: .3; }
.yt-silly-first-side { flex: 1; min-width: 0; }
.yt-silly-first-word { font-size: 17px; line-height: 1.15; font-weight: 700; color: var(--yt-muted); overflow-wrap: anywhere; }
.yt-silly-first-small { margin-top: 2px; font-size: 15px; line-height: 1.3; color: var(--yt-muted); }
.yt-silly-first--new .yt-silly-first-word { font: var(--yt-display-style) 800 34px/1 var(--yt-display); text-transform: var(--yt-display-case); color: var(--yt-accent-text); }
.yt-silly-first--new .yt-silly-first-star { opacity: 1; animation: yt-silly-first-pop .5s ease-out; }
@keyframes yt-silly-first-pop { from { transform: scale(0) rotate(-160deg); } 70% { transform: scale(1.2) rotate(10deg); } to { transform: none; } }
@media (prefers-reduced-motion: reduce) { .yt-silly-first--new .yt-silly-first-star { animation: none; } }
"""  # noqa: E501

FEATURE = Feature(
    "first",
    "First ever",
    "You typed a word that nobody ever typed here before? It shows up big. "
    "It needs 100 yaps first.",
    build,
    order=32,
    css=CSS,
)
