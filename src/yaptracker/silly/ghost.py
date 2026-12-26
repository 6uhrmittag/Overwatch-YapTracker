"""Your ghost (#939): it learned to talk from your own newest typed lines and says one thing per
match that is in none of them. Without a key that is a word chain on this PC: which word came after
which. With one the AI gets the map and a few of the same lines (Lab.own_lines: none of anybody
else, none flagged, none with a name)."""

from collections import defaultdict
from collections.abc import Sequence
from random import Random

from nicegui import ui

from yaptracker.silly import Feature
from yaptracker.ui.components import place_name

LEARNS = 200  # lines it looks at
SENT = 25  # of them for the AI
TRIES = 300
SHORTEST, LONGEST = 3, 12  # words
CHARS = 80
ASLEEP = "your ghost sleeps until a match starts"
THINKING = "hmmmm..."
YOUNG = "boo. i need more of your yaps to talk like you."
TASK = (
    "You are a small friendly ghost that learned to talk from one player's chat lines in a game. "
    "Write the one line this player would type next but never did. Copy how they write: the same "
    "language, spelling, small or big letters and length. Mix two of their own topics into one "
    "silly new thought. Do not repeat one of their lines. At most 10 words, one line, no emoji."
)
DEMO = "the bus stole my snacks and i respect that"
GHOST = (
    '<svg viewBox="0 0 64 72" width="64" height="72" aria-hidden="true">'
    '<path d="M8 66V30a24 24 0 0 1 48 0v36l-8-7-8 7-8-7-8 7-8-7z" fill="#e9ecff"/>'
    '<path d="M46 12a24 24 0 0 1 10 18v36l-8-7z" fill="#b9bff0"/>'
    '<ellipse cx="25" cy="31" rx="4" ry="6" fill="#1a1f29"/>'
    '<ellipse cx="42" cy="31" rx="4" ry="6" fill="#1a1f29"/>'
    '<ellipse cx="33.5" cy="43" rx="4" ry="5" fill="#1a1f29"/>'
    '<circle cx="18" cy="40" r="4" fill="#ffb3cf"/><circle cx="49" cy="40" r="4" fill="#ffb3cf"/>'
    "</svg>"
)


def plain(text: str) -> str:
    return " ".join(text.casefold().split())


def is_new(said: str, lines: Sequence[str]) -> bool:
    """Not one of these lines, and not a piece of one."""
    return not any(plain(said) in plain(line) for line in lines)


def babble(lines: Sequence[str], luck: Random) -> str:
    """A new sentence from the words of these lines, each word one that followed the word before
    it somewhere. "" when they hold none: too few lines, or none that share a word."""
    after: dict[str, list[str]] = defaultdict(list)  # "" ends a line
    starts = []
    for line in lines:
        words = line.split()
        if len(words) < 2:
            continue
        starts.append(words[0])
        for word, following in zip(words, [*words[1:], ""], strict=True):
            after[word.casefold()].append(following)
    for _ in range(TRIES if starts else 0):
        said = [luck.choice(starts)]
        while len(said) <= LONGEST and (word := luck.choice(after[said[-1].casefold()])):
            said.append(word)
        sentence = " ".join(said)
        if (SHORTEST <= len(said) <= LONGEST and len(sentence) <= CHARS
                and is_new(sentence, lines)):  # fmt: skip
            return sentence
    return ""


def usable(answer: str | None, lines: Sequence[str]) -> str:
    """The AI's line if it is one short line you never typed, else ""."""
    said = (answer or "").strip()
    return said if said and len(said) <= CHARS and "\n" not in said and is_new(said, lines) else ""


def build(lab):
    with ui.element("div").classes("yt-silly-ghost") as box:
        ui.html(GHOST, sanitize=False).classes("yt-silly-ghost-body")
        with ui.element("div").classes("yt-silly-ghost-side"):
            line = ui.label(ASLEEP).classes("yt-silly-ghost-line").mark("silly-ghost-line")
            small = ui.label().classes("yt-silly-ghost-small")
    now: dict = {"match": None, "lines": [], "waits": False}

    def show(said: str, yaps: int) -> None:
        lab.sleep(not said, YOUNG)
        line.set_text(said or YOUNG)
        small.set_text(f"your ghost, made of {yaps} of your yaps" if said else "")
        box.classes(add="yt-silly-ghost--boo")

    def say(said: str) -> None:
        """Once per match: what it said is kept, also when Live is drawn again or after a
        restart."""
        said = said or babble(now["lines"], Random(f"ghost {now['match']}"))
        yaps = len(now["lines"])
        if said:
            lab.save({"match": now["match"], "said": said, "yaps": yaps})
        show(said, yaps)

    def tick() -> None:
        if lab.match_id is None:
            if now["match"] is None:
                lab.sleep(True, ASLEEP)
            return  # else the last line stays
        job = f"ghost:{lab.match_id}"
        if lab.match_id != now["match"]:
            kept = lab.state
            if kept.get("match") == lab.match_id:
                now.update(match=lab.match_id, lines=[], waits=False)
                show(str(kept.get("said") or ""), int(kept.get("yaps") or 0))
                return
            own = [o for o in lab.own_lines(limit=LEARNS) if o.who == "you"]
            now.update(match=lab.match_id, lines=[o.text for o in own], waits=False)
            box.classes(remove="yt-silly-ghost--boo")
            status = lab.status
            place = place_name(status.map_name) if status and status.map_name else None
            if own and lab.ai.ask(job, TASK, {"map": place}, own[-SENT:], DEMO):
                now["waits"] = True
                lab.sleep(False)
                line.set_text(THINKING)
                small.set_text("")
            else:
                say("")
        if now["waits"] and (answer := lab.ai.answer(job)) is not None:
            now["waits"] = False
            say(usable(answer, now["lines"]))

    return tick


CSS = """
.yt-silly-ghost { display: flex; align-items: center; gap: 14px; min-height: 76px; }
.yt-silly-ghost-body { flex: none; line-height: 0; opacity: .45; }
.yt-silly-ghost-side { flex: 1; min-width: 0; }
.yt-silly-ghost-line { font-size: 23px; line-height: 1.2; font-weight: 800; overflow-wrap: anywhere; }
.yt-silly-ghost-small { margin-top: 4px; font-size: 15px; line-height: 1.25; color: var(--yt-muted); }
.yt-silly-ghost--boo .yt-silly-ghost-body { opacity: 1; animation: yt-silly-ghost-boo .45s ease-out; }
@keyframes yt-silly-ghost-boo { from { transform: translateY(26px) scale(.7); opacity: 0; } 70% { transform: translateY(-5px) scale(1.06); } to { transform: none; opacity: 1; } }
@media (prefers-reduced-motion: reduce) { .yt-silly-ghost--boo .yt-silly-ghost-body { animation: none; } }
"""  # noqa: E501

FEATURE = Feature(
    "ghost",
    "Your ghost",
    "Says one new thing per match, made from your own yaps. With your OpenRouter key an AI "
    "writes it. It sends the map and up to 25 of your lines, never names.",
    build,
    ai=True,
    order=60,
    css=CSS,
)
