"""Sticky paw (#907): between two matches you hand it a note, and it holds the note up when the
next match is over, until you press Done. It only repeats your words."""

from nicegui import ui

from yaptracker.silly import Feature
from yaptracker.ui.components import button

QUICK = ("WATER", "SNACK", "REPLY")
LONGEST = 40
ASK = "Give the paw a note for after the next match"
EMPTY = "empty paw. it waves."
KEPT = "The paw has it. After the next match!"
PAW = (
    '<svg viewBox="0 0 48 48" width="44" height="44" aria-hidden="true" fill="var(--yt-accent)">'
    '<ellipse cx="24" cy="33" rx="12" ry="10"/><ellipse cx="8" cy="22" rx="5" ry="6.5"/>'
    '<ellipse cx="18" cy="12" rx="5" ry="7"/><ellipse cx="30" cy="12" rx="5" ry="7"/>'
    '<ellipse cx="40" cy="22" rx="5" ry="6.5"/></svg>'
)


def tidy(text: str | None) -> str:
    return " ".join((text or "").split())[:LONGEST].strip()


def scene(
    note: str,
    after: int | None,
    match_id: int | None,
    in_match: bool,
    ended: bool,
    due: bool = False,
) -> str:
    """ "match": nothing to press. "ask": it takes a note. "kept": it has one for later.
    "up": another match than the one before the note is over, so it holds it up, and
    that stays so after a restart (due)."""
    if in_match:
        return "match"
    if not note:
        return "ask"
    return "up" if due or ended and match_id != after else "kept"


def build(lab):
    kept = lab.state
    now = {
        "note": str(kept.get("note") or ""),
        "after": kept.get("after"),
        "due": bool(kept.get("due")),
    }

    def give(text: str | None) -> None:
        if note := tidy(text):
            # clicked as the match began: that match is already the next one
            keep(note, None if lab.in_match else lab.match_id)

    def keep(note: str, after: int | None) -> None:
        now.update(note=note, after=after, due=False)
        lab.save(dict(now))
        field.set_value("")
        tick()

    with ui.element("div").classes("yt-silly-paw"):
        paw = ui.html(PAW, sanitize=False).classes("yt-silly-paw-paw")
        with ui.element("div").classes("yt-silly-paw-side"):
            small = ui.label().classes("yt-silly-paw-small")
            big = ui.label().classes("yt-silly-paw-big").mark("silly-paw-note")
        done = button("Done", lab.safe(lambda: keep("", None)), "primary").mark("silly-paw-done")
    with ui.element("div").classes("yt-silly-paw-ask") as ask:
        for word in QUICK:
            button(word, lab.safe(lambda w=word: give(w))).classes("yt-silly-paw-btn").mark(
                f"silly-paw-{word.lower()}"
            )
        field = ui.input(placeholder="Or your own words").props(
            f"dense borderless maxlength={LONGEST}"
        )
        field.classes("yt-silly-paw-field").mark("silly-paw-field")
        field.on("keydown.enter", lab.safe(lambda: give(field.value)))
        own = button("Keep it", lab.safe(lambda: give(field.value)))
        own.classes("yt-silly-paw-btn").mark("silly-paw-keep")
    shown: list = [None]

    def tick() -> None:
        ended = lab.status is not None and lab.status.ended
        what = scene(now["note"], now["after"], lab.match_id, lab.in_match, ended, now["due"])
        if what == "up" and not now["due"]:
            now["due"] = True
            lab.save(dict(now))
        # in a match there is nothing to press
        lab.sleep(what == "match", f"for later: {now['note']}" if now["note"] else EMPTY)
        if shown[0] == (what, now["note"]):
            return
        shown[0] = (what, now["note"])
        up = what == "up"
        small.set_text({"match": "The paw holds for later:" if now["note"] else EMPTY,
                        "ask": ASK, "kept": KEPT, "up": "The paw says:"}[what])  # fmt: skip
        big.set_text(now["note"])
        big.set_visibility(bool(now["note"]))
        big.classes(**{"add" if up else "remove": "yt-silly-paw-big--up"})
        big.classes(**{"add" if len(now["note"]) > 14 else "remove": "yt-silly-paw-big--long"})
        paw.classes(**{"add" if up else "remove": "yt-silly-paw-paw--up"})
        done.set_visibility(what in ("up", "kept"))
        ask.set_visibility(what == "ask")

    tick()
    return tick


CSS = """
.yt-silly-paw { display: flex; align-items: center; gap: 12px; min-height: 48px; }
.yt-silly-paw-paw { flex: none; line-height: 0; }
.yt-silly-paw-side { flex: 1; min-width: 0; }
.yt-silly-paw-small { font-size: 15px; font-weight: 700; color: var(--yt-text-soft); }
.yt-silly-paw-big { font: var(--yt-display-style) 800 24px/1.1 var(--yt-display); }
.yt-silly-paw-big--up { font-size: 52px; line-height: 1; padding: 4px 0; transform: rotate(-4deg); transform-origin: left; color: var(--yt-accent-text); }
.yt-silly-paw-big--up.yt-silly-paw-big--long { font-size: 30px; }
.yt-silly-paw-ask { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 8px; margin-top: 6px; padding-bottom: 4px; }
.yt-silly-paw-btn { height: 40px; padding: 0 8px; }
.yt-silly-paw-field { grid-column: span 2; height: 40px; padding: 0 12px; border-radius: var(--yt-radius-field); background: var(--yt-ground); border: 2px solid var(--yt-line-strong); font-weight: 600; }
.yt-silly-paw-paw--up { animation: yt-silly-paw-wave .7s ease-out; }
@keyframes yt-silly-paw-wave { from { transform: translateY(40px) rotate(-30deg); } 50% { transform: translateY(-4px) rotate(20deg); } to { transform: none; } }
@media (prefers-reduced-motion: reduce) { .yt-silly-paw-paw--up { animation: none; } }
"""  # noqa: E501

FEATURE = Feature(
    "paw",
    "Sticky paw",
    "Give it a note in the queue. It holds the note up when the next match is over.",
    build,
    order=40,
    css=CSS,
)
