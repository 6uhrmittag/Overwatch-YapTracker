"""Old radio (#948): the needle stands on the channel other people write in right now, a small pin
on the one you typed in last. Apart: your next line would go somewhere else than theirs."""

from nicegui import ui

from yaptracker.silly import Feature

ON_AIR_S = 60.0
CHANNELS = ("team", "match", "group")
PLACES = dict(zip(CHANNELS, (138, 220, 302), strict=True))  # px on the dial
OFF = 103  # where the needle rests
WAITING = "radio off. nobody is writing."


def last_channel(lines) -> str | None:
    return next((m.channel for m in reversed(lines) if m.channel in CHANNELS), None)


def tune(typed, now: float, live: bool) -> tuple[str | None, str | None]:
    """(the channel others wrote in last; the one you typed in last). In a match theirs
    counts for a minute; after it the last one stays, as nothing is live any more."""
    lines = [m for m in typed if not m.flagged]
    others = [m for m in lines if m.role != "me" and not (live and now - m.ts >= ON_AIR_S)]
    return last_channel(others), last_channel([m for m in lines if m.role == "me"])


def words(theirs: str | None, yours: str | None, live: bool) -> str:
    if theirs is None:
        return WAITING
    if not live:
        return f"last heard: {theirs}."
    said = f"they write in {theirs}."
    if yours is None:
        return said
    return f"{said} you too." if yours == theirs else f"{said} your last one: {yours}."


def drawing() -> str:
    """The whole radio, once. What moves is moved by the classes on its box."""
    holes = "".join(
        f'<circle cx="{48 + dx * 9}" cy="{45 + dy * 9}" r="2.6"/>'
        for dx in range(-3, 4) for dy in range(-3, 4) if dx * dx + dy * dy < 12
    )  # fmt: skip
    ticks = "".join(
        f'<path d="M{x} {38 if x in PLACES.values() else 43}V54"/>' for x in range(107, 340)
        if (x - 138) % 8.2 < 1 or x in PLACES.values()
    )  # fmt: skip
    stations = "".join(
        f'<text class="yt-silly-radio-station yt-silly-radio-station--{c}" x="{x}" y="33">'
        f"{c.upper()}</text>"
        for c, x in PLACES.items()
    )
    return (
        '<svg viewBox="0 0 352 96" width="100%" aria-hidden="true">'
        '<path d="M30 90v5M322 90v5" stroke="#0b0d12" stroke-width="12"/>'
        '<rect x="2" y="2" width="348" height="88" rx="16" fill="#1f7f78" stroke="#0b0d12" '
        'stroke-width="3"/><path d="M16 7H336" stroke="#5fc9bd" stroke-width="3" '
        'stroke-linecap="round"/><circle cx="48" cy="45" r="35" fill="#f4e6c8" stroke="#0b0d12" '
        f'stroke-width="2.5"/><g fill="#3a2c20">{holes}</g>'
        '<rect x="92" y="12" width="250" height="70" rx="9" fill="#15110c" stroke="#d9b26a" '
        'stroke-width="3"/><rect class="yt-silly-radio-light" x="94" y="14" width="246" '
        'height="66" rx="7" fill="#ffb84d"/>'
        f'<g stroke="#d9b26a" stroke-width="1.6" opacity=".8">{ticks}</g>{stations}'
        '<g class="yt-silly-radio-pin"><path d="M0 57l7 9h-14z" fill="#f2f4f8"/>'
        '<text x="0" y="78">YOU</text></g>'
        '<g class="yt-silly-radio-needle"><rect x="-6" y="34" width="12" height="26" rx="6" '
        'fill="#ff5c66" opacity=".35"/><rect x="-2" y="33" width="4" height="28" rx="2" '
        'fill="#ff5c66"/></g></svg>'
    )


CSS = (
    """
.yt-silly-radio { max-width: 376px; margin: 0 auto; }
.yt-silly-radio svg { display: block; }
.yt-silly-radio svg text { text-anchor: middle; font: italic 800 14px "Barlow Condensed", sans-serif; fill: #f2f4f8; }
.yt-silly-radio svg .yt-silly-radio-station { font-size: 25px; letter-spacing: .5px; fill: #8d7a58; }
.yt-silly-radio-light { opacity: 0; transition: opacity .3s; }
.yt-silly-radio--on .yt-silly-radio-light { opacity: .16; }
.yt-silly-radio--over .yt-silly-radio-station, .yt-silly-radio--over .yt-silly-radio-needle { opacity: .5; }
.yt-silly-radio-needle { transition: transform .8s cubic-bezier(.3, 1.7, .5, 1); }
.yt-silly-radio-pin { opacity: 0; transition: transform .4s ease-out; }
.yt-silly-radio-what { margin-top: 3px; text-align: center; font-size: 15px; line-height: 1.2; font-weight: 700; color: var(--yt-text-soft); }
@media (prefers-reduced-motion: reduce) { .yt-silly-radio-needle, .yt-silly-radio-pin, .yt-silly-radio-light { transition: none; } }
"""  # noqa: E501
    + f".yt-silly-radio-needle {{ transform: translateX({OFF}px); }}\n"
    + "".join(
        f".yt-silly-radio--{c} .yt-silly-radio-needle {{ transform: translateX({x}px); }}\n"
        f".yt-silly-radio--{c} svg .yt-silly-radio-station--{c} {{ fill: var(--yt-{c}); }}\n"
        f".yt-silly-radio--you-{c} .yt-silly-radio-pin "
        f"{{ opacity: 1; transform: translateX({x}px); }}\n"
        for c, x in PLACES.items()
    )
)


def classes(theirs: str | None, yours: str | None, live: bool) -> str:
    on = f" yt-silly-radio--{theirs}" if theirs else ""
    on += " yt-silly-radio--on" if theirs and live else "" if live else " yt-silly-radio--over"
    return "yt-silly-radio" + on + (f" yt-silly-radio--you-{yours}" if yours else "")


def build(lab):
    with ui.element("div").mark("silly-radio-box") as box:
        ui.html(drawing(), sanitize=False)
        what = ui.label().classes("yt-silly-radio-what")
    shown: list = [()]

    def tick() -> None:
        now = *tune(lab.typed, lab.now, lab.in_match), lab.in_match
        lab.sleep(now[0] is None, WAITING)
        if now == shown[0]:
            return
        shown[0] = now
        box.classes(replace=classes(*now))
        what.set_text(words(*now))

    tick()
    return tick


FEATURE = Feature(
    "radio",
    "Old radio",
    "The needle shows the channel people write in right now. "
    "The pin shows the one you typed in last.",
    build,
    order=22,
    css=CSS,
)
