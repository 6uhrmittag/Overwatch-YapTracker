"""Goldfish (#904): one fish, one big sign with the last important thing somebody typed, for a
half-second catch-up. It sinks after 30 s. Comms wheel lines aren't its job, your own neither."""

import re

from nicegui import ui

from yaptracker.silly import Feature

HOLDS_S = 30.0
WAITING = "blub. no sign right now."
SIGNS = {  # sign -> what people type, whole words only, English and German
    "SWAP?": "swap, switch, counterswap, wechsel, wechseln, wechselt, tauschen",
    "GROUP UP": "group up, regroup, stick together, gruppieren, sammeln, zusammenbleiben, "
                "zusammen bleiben",
    "PUSH": "push, pushen, pusht, vorrücken",
    "WAIT": "wait, hold on, warte, warten, wartet",
    "HEAL?": "heal, heals, healing, heilen, heilung, heilt",
    "GG": "gg, ggs, ggwp, good game, gutes spiel",
    "GLHF": "glhf, gl, hf, good luck, have fun, viel glück, viel spaß, viel erfolg",
}  # fmt: skip
_NOT = "not no never dont cant wont didnt nicht kein keine keinen nie nein"
NOT = frozenset(_NOT.split())
_BY_WORDS = {words: sign for sign, said in SIGNS.items() for words in said.split(", ")}
_ANY = re.compile(
    r"(?<!\w)(" + "|".join(sorted(map(re.escape, _BY_WORDS), key=len, reverse=True)) + r")(?!\w)"
)


def sign_of(text: str) -> str | None:
    """The first sign in a line; None without one, and for "don't push": that's no PUSH."""
    plain = " ".join(re.sub(r"['’`]", "", text.lower()).split())
    if NOT & set(re.findall(r"\w+", plain)):
        return None
    found = _ANY.search(plain)
    return _BY_WORDS[found[1]] if found else None


def newest(typed, now: float) -> tuple[int, str, str] | None:
    """(message id, sign, who) of the newest line with a sign that is at most 30 s old."""
    for m in reversed(typed):
        if m.role == "me" or m.flagged or now - m.ts > HOLDS_S:
            continue
        if sign := sign_of(m.text):
            return m.id, sign, m.speaker_raw or ""
    return None


FISH = """<svg viewBox="0 0 84 60" width="98" height="70" aria-hidden="true">
<path d="M22 32 L3 16 Q8 32 3 49 Z" style="fill:var(--yt-accent-shadow)"/>
<path d="M34 15 Q46 2 58 14 Z" style="fill:var(--yt-accent-shadow)"/>
<ellipse cx="45" cy="32" rx="29" ry="20" style="fill:var(--yt-accent)"/>
<path d="M38 36 Q46 48 54 37 Z" style="fill:var(--yt-accent-shadow)"/>
<circle cx="59" cy="26" r="7" fill="#fff"/><circle cx="61" cy="26" r="3.4" fill="#12151c"/>
<path d="M66 37 q4 2 7 -1" fill="none" stroke="#12151c" stroke-width="2.4" stroke-linecap="round"/>
</svg>"""
CSS = """
.yt-silly-goldfish { display: flex; align-items: center; gap: 14px; height: 92px; }
.yt-silly-goldfish-fish { flex: none; height: 70px; }
.yt-silly-goldfish-side { flex: 1; min-width: 0; }
.yt-silly-goldfish-sign { width: fit-content; max-width: 100%; padding: 3px 18px 7px;
  border-radius: calc(var(--yt-radius-row) - 2px);
  background: var(--yt-text); color: var(--yt-ground);
  box-shadow: 0 4px 0 var(--yt-line-strong); rotate: -2deg; transform-origin: left bottom;
  animation: yt-silly-goldfish-up .35s ease-out; }
.yt-silly-goldfish-word { font: var(--yt-display-style) 800 50px/1 var(--yt-display);
  letter-spacing: .5px;
  white-space: nowrap; }
.yt-silly-goldfish-who { margin-top: 7px; font-size: 15px; line-height: 1.2; font-weight: 700;
  color: var(--yt-muted); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.yt-silly-goldfish-waiting { color: var(--yt-muted); font-weight: 700; }
@keyframes yt-silly-goldfish-up { from { transform: translateY(40px); opacity: 0; } }
@media (prefers-reduced-motion: reduce) { .yt-silly-goldfish-sign { animation: none; } }
"""


def build(lab):
    with ui.element("div").classes("yt-silly-goldfish"):
        ui.html(FISH, sanitize=False).classes("yt-silly-goldfish-fish")
        side = ui.element("div").classes("yt-silly-goldfish-side")
    shown = [()]  # not None: the first draw always happens

    def tick():
        found = newest(lab.typed, lab.now)
        lab.sleep(found is None, WAITING)
        if found == shown[0]:
            return
        shown[0] = found
        side.clear()
        with side:
            if found is None:
                ui.label(WAITING).classes("yt-silly-goldfish-waiting")
                return
            with ui.element("div").classes("yt-silly-goldfish-sign"):
                ui.label(found[1]).classes("yt-silly-goldfish-word")
            ui.label(found[2]).classes("yt-silly-goldfish-who")

    tick()
    return tick


FEATURE = Feature(
    "goldfish",
    "Goldfish",
    "A fish holds up the last important word from chat. It sinks after 30 s. "
    "It knows English and German.",
    build,
    order=10,
    css=CSS,
)
