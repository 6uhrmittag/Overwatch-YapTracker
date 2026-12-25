"""Lamp moths (#906): every yap is a moth round the lamp, in its channel's colour, for 60 s.
A dark lamp: nothing was missed. Your own yaps bring no moth, you know those."""

from nicegui import ui

from yaptracker import reading_mode, runtime
from yaptracker.silly import Feature
from yaptracker.ui import backlog

STAYS_S = 60.0
NEW_S = 3.0  # only a yap this young flies in: a page drawn again doesn't replay the others
MOST = 10
WAITING = "lamp's off. you missed nothing."
LATER = "lamp's off. i read this chat after the match."
PAUSED = "lamp's off. i'm on a break."
CHANNELS = ("team", "match", "group")
SEATS = [  # (px right of the lamp, px below it, turn): evenly round the glow, all facing it;
    # opposite each other first, so few moths look even too
    (67, 0, -90), (-67, 0, 90), (17, 42, -23), (-17, -42, -203), (-50, 29, 60),
    (50, -29, -120), (50, 29, -60), (-50, -29, -240), (-17, 42, 23), (17, -42, -157),
]  # fmt: skip


def moths(typed, now: float) -> dict[int, tuple[str, bool]]:
    """Message id -> (channel, just landed), the newest 10 of the last 60 s."""
    young = [m for m in typed if m.role != "me" and not m.flagged and now - m.ts < STAYS_S]
    return {m.id: (m.channel if m.channel in CHANNELS else "chat", now - m.ts < NEW_S)
            for m in young[-MOST:]}  # fmt: skip


def dark_words(match_id: int | None) -> str:
    """A dark lamp only promises that nothing was missed while chat is read live."""
    if runtime.pause.paused:
        return PAUSED
    after = runtime.reading is not None and runtime.reading.chosen() == reading_mode.AFTER
    waiting = backlog.now()  # its chat is still being read
    return LATER if after or (waiting and waiting.state(match_id)) else WAITING


def seat(taken: set[int]) -> int:
    return next(n for n in range(len(SEATS)) if n not in taken)


LAMP = """<svg viewBox="0 0 60 112" width="60" height="112" aria-hidden="true">
<circle class="yt-silly-moths-glow" cx="30" cy="56" r="27"/>
<path d="M30 0 V36" stroke="var(--yt-line-strong)" stroke-width="3"/>
<path d="M12 54 Q14 34 30 34 Q46 34 48 54 Z" fill="var(--yt-line-strong)"/>
<circle class="yt-silly-moths-bulb" cx="30" cy="58" r="10"/></svg>"""
MOTH = """<svg viewBox="0 0 30 24" width="34" height="27" aria-hidden="true">
<path d="M14 12 Q4 -3 1 6 Q0 14 14 14 Z M16 12 Q26 -3 29 6 Q30 14 16 14 Z
 M14 14 Q5 15 7 22 Q12 23 15 15 Z M16 14 Q25 15 23 22 Q18 23 15 15 Z" fill="currentColor"/>
<ellipse cx="15" cy="13" rx="2" ry="7" fill="#f2f4f8"/>
<path d="M14 7 L11 2 M16 7 L19 2" stroke="#f2f4f8" stroke-width="1.2"/></svg>"""
CSS = (
    """
.yt-silly-moths { position: relative; height: 112px; }
.yt-silly-moths-lamp { position: absolute; left: 50%; top: 0; margin-left: -30px; height: 112px; }
.yt-silly-moths-glow { fill: var(--yt-accent); opacity: 0; }
.yt-silly-moths-bulb { fill: var(--yt-panel-inset); }
.yt-silly-moths--lit .yt-silly-moths-glow { opacity: .22; }
.yt-silly-moths--lit .yt-silly-moths-bulb { fill: #ffd98a; }
.yt-silly-moths-moth { position: absolute; height: 27px; transition: transform .5s, opacity .5s; }
.yt-silly-moths-moth--new { animation: yt-silly-moths-land .6s ease-out; }
.yt-silly-moths-moth--gone { transform: translateY(-40px); opacity: 0; }
.yt-silly-moths-dark { position: absolute; inset: auto 0 0; text-align: center; font-weight: 700;
  font-size: 15px; line-height: 1.2; color: var(--yt-muted); }
@keyframes yt-silly-moths-land { from { transform: translate(24px, -50px); opacity: 0; } }
@media (prefers-reduced-motion: reduce) {
  .yt-silly-moths-moth { animation: none; transition: none; } }
"""
    + "".join(f".yt-silly-moths-in-{c} {{ color: var(--yt-{c}); }}\n" for c in (*CHANNELS, "chat"))
    + "".join(
        f".yt-silly-moths-seat-{n} {{ left: calc(50% + {x - 17}px); top: {y + 43}px; "
        f"rotate: {turn}deg; }}\n"
        for n, (x, y, turn) in enumerate(SEATS)
    )
)


def build(lab):
    box = ui.element("div").classes("yt-silly-moths")
    with box:
        ui.html(LAMP, sanitize=False).classes("yt-silly-moths-lamp")
        dark = ui.label(WAITING).classes("yt-silly-moths-dark")
    sitting: dict[int, tuple[ui.element, int]] = {}  # message id -> its moth and seat
    leaving: list[ui.element] = []  # faded out, taken away in the next tick

    def tick():
        while leaving:
            leaving.pop().delete()
        why = dark_words(lab.match_id)
        dark.set_text(why)  # sent only when it changed
        now = moths(lab.typed, lab.now)
        lab.sleep(not now, why)
        if now.keys() == sitting.keys():
            return
        for gone in sitting.keys() - now.keys():
            moth, _ = sitting.pop(gone)
            moth.classes(add="yt-silly-moths-moth--gone")
            leaving.append(moth)
        for new in [i for i in now if i not in sitting]:
            channel, landing = now[new]
            place = seat({n for _, n in sitting.values()})
            with box:
                moth = ui.html(MOTH, sanitize=False).classes(
                    f"yt-silly-moths-moth yt-silly-moths-in-{channel} yt-silly-moths-seat-{place}"
                )
            if landing:
                moth.classes(add="yt-silly-moths-moth--new")
            moth.mark("moth")
            sitting[new] = moth, place
        box.classes(**{"add" if sitting else "remove": "yt-silly-moths--lit"})
        dark.set_visibility(not sitting)

    tick()
    return tick


FEATURE = Feature(
    "moths",
    "Lamp moths",
    "Every new yap is a moth round the lamp for 60 s. No moths, no light: you missed nothing.",
    build,
    wide=False,
    order=30,
    css=CSS,
)
