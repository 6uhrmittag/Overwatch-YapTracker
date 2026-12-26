"""PSST plate (#903): somebody wrote your name, so the tile goes orange until you type or a minute
is over. Else, small: the newest question nobody has typed after."""

from collections.abc import Sequence
from dataclasses import dataclass

from nicegui import ui

from yaptracker.identity import same_name
from yaptracker.silly import Feature
from yaptracker.store.repo import Message

CALL_S = 60.0
ASK_S = 90.0
WAITING = "psst... all quiet here."


@dataclass(frozen=True)
class Psst:
    kind: str  # "you" | "ask"
    who: str
    text: str
    ts: float


def names_me(text: str, me: Sequence[str]) -> bool:
    """One of my names is a word of this line, small typos allowed ("@NoodleBonkl?")."""
    words = [word.strip("@.,:;!?*~()[]\"'<>-") for word in text.split()]
    words += [word[:-2] for word in words if word.endswith(("'s", "’s"))]
    return any(word and same_name(word, name) for word in words for name in me)


def without_me(text: str, me: Sequence[str]) -> str:
    """ "NoodleBonk where are you" -> "where are you": the plate already says YOU!"""
    words = text.split()
    while words and names_me(words[0], me):
        words.pop(0)
    while words and names_me(words[-1], me):
        words.pop()
    return " ".join(words).lstrip(",:;.- ") or text


def find(typed: Sequence[Message], me: Sequence[str], now: float) -> Psst | None:
    """typed: what people typed, oldest first. Being called beats a question."""
    call = ask = None
    for m in typed:
        if m.role == "me":
            call = ask = None  # you typed: whatever it was, it's answered
            continue
        if ask and m.speaker_raw != ask.who:
            ask = None
        if m.role or m.flagged or not m.speaker_raw:
            continue
        if now - m.ts <= CALL_S and names_me(m.text, me):
            call = Psst("you", m.speaker_raw, without_me(m.text, me), m.ts)
        if now - m.ts <= ASK_S and "?" in m.text:
            ask = Psst("ask", m.speaker_raw, m.text, m.ts)
    return call or ask


def build(lab):
    with ui.element("div").classes("yt-silly-psst") as box:
        big = ui.label("YOU!").classes("yt-silly-psst-big")
        with ui.element("div").classes("yt-silly-psst-side"):
            head = ui.label().classes("yt-silly-psst-head")
            said = ui.label().classes("yt-silly-psst-said")
    shown: list = [None]

    def draw(found: Psst | None, age: int) -> None:
        call = found is not None and found.kind == "you"
        box.classes(**{"add" if call else "remove": "yt-silly-psst--you"})
        big.set_visibility(call)
        said.set_visibility(found is not None)
        if found is None:
            head.set_text(WAITING)
            return
        head.set_text(f"{found.who} said your name" if call else f"{found.who} asks · {age} s ago")
        said.set_text(found.text)

    def tick() -> None:
        found = find(lab.typed, lab.identity.me, lab.now)
        lab.sleep(found is None, WAITING)
        # the question's age moves every 5 s: enough to see it get old
        age = int(max(0.0, lab.now - found.ts) // 5 * 5) if found and found.kind == "ask" else 0
        if shown[0] != (found, age):
            shown[0] = (found, age)
            draw(found, age)

    draw(None, 0)
    shown[0] = (None, 0)
    return tick


CSS = """
.yt-silly-psst { display: flex; align-items: center; gap: 14px; margin: -10px -12px; padding: 10px 12px; min-height: 64px; box-sizing: border-box; }
.yt-silly-psst-big { font: var(--yt-display-style) 800 46px/1 var(--yt-display); flex: none; }
.yt-silly-psst-side { min-width: 0; }
.yt-silly-psst-head { font-size: 15px; font-weight: 700; color: var(--yt-muted); }
.yt-silly-psst-said { font-size: 18px; font-weight: 700; line-height: 1.25; display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden; }
.yt-silly-psst--you { background: var(--yt-accent); color: var(--yt-on-accent); }
.yt-silly-psst--you .yt-silly-psst-head { color: var(--yt-on-accent); font-size: 15px; font-weight: 800; }
.yt-silly-psst--you .yt-silly-psst-said { font-size: 24px; font-weight: 800; line-height: 1.15; }
.yt-silly-psst--you .yt-silly-psst-big { animation: yt-silly-psst-pop .35s ease-out; }
@keyframes yt-silly-psst-pop { from { transform: scale(.5) rotate(-12deg); } 60% { transform: scale(1.2) rotate(4deg); } to { transform: none; } }
@media (prefers-reduced-motion: reduce) { .yt-silly-psst--you .yt-silly-psst-big { animation: none; } }
"""  # noqa: E501

FEATURE = Feature(
    "psst",
    "PSST plate",
    "Turns orange when somebody writes your name. It also shows the newest open question.",
    build,
    order=5,
    css=CSS,
)
