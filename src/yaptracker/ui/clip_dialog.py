"""The yap clip dialog (#789): the picked lines as a vertical video for TikTok, Reels, Shorts.

The preview plays at once and loops; it is the video's own pictures, small. Three choices in
view (Length, Mood, Hide names), the rest under More. More lines than one video holds become
parts (#790): "Part 1/3", cut where the chat pauses, each ending on the next part's card.
Length, beat and look are remembered.
Every video starts with a hook (#826): 2.5 s that say what this is, with the clip's first
lines as bubbles, named as in the clip (#844). Under More: off, or another text.
Also under More, off: the receipt (#845), the last line's real picture just before its bubble.
A day's loved matches (#817) come with their names: a card says where each match starts.
Hide names is not: it starts ON here every time, with you and your crew kept, because a clip
goes to a public place. (Snaps start with names shown, #366: they mostly go to friends.)
"""

import base64
import logging
from collections.abc import Callable, Sequence
from dataclasses import replace

from nicegui import run, ui
from PIL import Image

from yaptracker import (
    chat_colours,
    clip_kit,
    clip_parts,
    config,
    hook_lines,
    priority,
    tiktok,
    video_art,
)
from yaptracker.clip import BEATS, LOGO_HIGH, LOGO_WIDE, Clip, Frames
from yaptracker.clip_video import VideoUnavailable
from yaptracker.hook import Hooked
from yaptracker.snaps import (
    MAX_LINES,
    PRESETS,
    preset_of,
    remembered,
    row_names,
    snap_lines,
    with_preset,
)
from yaptracker.ui.clip_done import done_screen
from yaptracker.ui.components import (
    allow_switch,
    button,
    set_button_label,
    set_switch,
    switch,
)
from yaptracker.ui.picker import ALL_GONE, as_stored

_LENGTHS = {None: "Auto", 15: "15 s", 30: "30 s"}  # no 60 s: a part holds 20 lines, ~22 s (#820)
AUTO_PART = 30  # seconds a part aims for when the length is Auto
_BEATS = {100: "Chill", 120: "Normal", 140: "Fast"}
_CREW_WHY = "Only with Hide names: right now every name is shown."
_RECEIPT_HINT = "Flash the real chat line before the last bubble. Names stay covered."
_NO_RECEIPT = "No real line this time: its picture can't be shown safely."
_PC_HINT = (
    "The voices of Read chat aloud read the lines, one voice a person. They are this PC's: "
    "nothing is sent. The video runs as long as they need."
)
_ONLINE_HINT = (
    "The online voices of Read chat aloud read the lines. Each line's text goes to "
    "OpenRouter, as the clip shows it. The video runs as long as they need."
)
_ONLINE_FAILED = (
    "The online voice didn't answer for every line. This PC's voice can't fill in right "
    "now, so no video was made. Try again, or switch Voice off."
)
_NO_VOICE = "Download the voice first: Settings, Read chat aloud."
_GAME = "Not while Overwatch runs: the voice needs the CPU. The video is made without it."
_VOICE_FAILED = "The voice didn't work, so no video was made. Try again, or switch Voice off."
_VOICE_STOPPED = "Overwatch started, so the voice stopped. Try again after the game."
_CLOSED = "The dialog was closed, so no video was made."
_SILENT = "Made without the voice."
VOICING = "the voices are warming up\u2026"
_LONGER = "Longer with the voice."
BUSY = "yapping at 30 fps\u2026"
log = logging.getLogger(__name__)


def _choices() -> dict:
    """The remembered choices, with anything odd in the file put back to the default."""
    saved = config.clip_choices()
    return {
        "seconds": saved.get("seconds") if saved.get("seconds") in _LENGTHS else None,
        "bpm": saved.get("bpm") if saved.get("bpm") in BEATS else 120,
        "preset": saved.get("preset") if saved.get("preset") in PRESETS else None,
        "wordmark": saved.get("wordmark") is not False,
        "hook": saved.get("hook") is not False,
        "logo": saved.get("logo") is not False,
        "receipt": saved.get("receipt") is True,
        "voice": saved.get("voice") is True,
    }


def _spend():
    """The month's AI spending, shared with the translation and Read chat aloud."""
    from yaptracker import ai_translate, paths, runtime

    shared = getattr(runtime, "ai_spend", None)
    return shared or ai_translate.Spend(paths.data_dir() / "ai_spend.json")


def online_voice() -> bool:
    """A clip's lines are read by the online voices of Read chat aloud (#1135): Voices are
    set to Online there, an OpenRouter key is set and the month's cap isn't reached."""
    try:
        return (config.read_aloud_online() and bool(config.openrouter_key())
                and _spend().used() < config.ai_cap())  # fmt: skip
    except Exception:  # the spending can't be read: nothing is sent
        log.exception("clip voice: can't tell whether a line may go online")
        return False


def pc_voice() -> str:
    """Why this PC's voice can't speak right now, in words; "" when it can."""
    from yaptracker.tiktok_lab._worker import game_runs
    from yaptracker.voice import model

    if not model.installed():
        return _NO_VOICE
    return _GAME if game_runs() else ""


def no_voice() -> str:
    """Why a clip can't have a voice right now, in words; "" when it can. The voices are the
    ones of Settings, Read chat aloud (#1135): online ones only need the network, this PC's
    needs its download and a PC that isn't in a game."""
    return "" if online_voice() else pc_voice()


def clip_dialog(messages: list, started_at: float | None = 0.0,  # noqa: C901 - a page builder: its handlers need the page's elements (#311)
                export: Callable | None = None, matches: Sequence[str] = (),
                note: str = "", known: Sequence = ()) -> None:  # fmt: skip
    """`matches`: for lines of several matches, the name of each line's match. `note`: a hint
    under the heading. `known`: messages not in the video whose names are hidden all the same
    (`snap_lines`).

    The lines are read from the store again here (#1139), as every way to a video comes by:
    a picker or an open snap holds them as they were when the page was drawn. A line deleted
    since is left out, with its match's name."""
    now = as_stored(messages)
    if matches:
        matches = [name for name, m in zip(matches, now, strict=True) if m is not None]
    left = [m for m in now if m is not None]
    if messages and not left:
        ui.notify(ALL_GONE)
        return
    messages = left
    state = {"hide": True, "crew": True, "pick": 0, "busy": False, "done": 0, "frames": 1,
             "drawn": 0, "failed": False, "hookpick": 0, "covered": {}, "unsure": False,
             "voicing": False,  # the voice is being made: no frame is drawn yet
             "answers": {},  # online voices' answers so far: Try again doesn't pay twice
             "seen": None,  # the receipts in the preview on screen, and what they were made for
             **_choices()}  # fmt: skip
    state["mood"] = tiktok.guess_mood(snap_lines(messages, False, False, started_at))
    heroes = [m.hero for m in messages if getattr(m, "hero", None)]
    with ui.dialog() as dialog, ui.element("section").classes("yt-card yt-snap yt-clip"):
        body = ui.element("div").classes("yt-card-body").mark("clip-body")
    with body:
        ui.label("Your yap clip").classes("yt-h2")
        if note:
            ui.label(note).classes("yt-hint").mark("clip-note")
        with ui.element("div").classes("yt-snap-scroll"), ui.element("div").classes("yt-clip-cols"):
            preview = ui.image().classes("yt-clip-preview").mark("clip-preview")
            with ui.element("div").classes("yt-clip-choices"):
                lengths = ui.element("div")
                moods = ui.element("div")
                caption = ui.label().classes("yt-hint").mark("clip-caption")
                with ui.element("div").classes("yt-switches"):
                    hide_row = switch(
                        "Hide names",
                        True,
                        lambda on: hide(on),
                        hint="TikTok is public. Other players become Player 1, 2, 3...",
                    )
                    hide_row.mark("clip-hide")
                    voice_row = switch(
                        "Voice", state["voice"], lambda on: choose("voice", on), hint=_PC_HINT
                    ).mark("clip-voice")
                button("More", lambda: more.classes(toggle="yt-hidden"), "quiet").mark("clip-more")
                more = ui.element("div").classes("yt-clip-more yt-hidden").mark("clip-more-box")
        with ui.element("div").classes("yt-row yt-snap-actions"):
            make = button("Make the video", lambda: start(), "primary").mark("clip-make")
            said = ui.label().classes("yt-hint").mark("clip-said")
            ui.element("div").classes("yt-grow")
            button("Close", dialog.close, "quiet")

    def segment(box: ui.element, options: dict, chosen, choose, key: str) -> None:
        box.clear()
        with box:
            ui.label(key.capitalize()).classes("yt-meta")  # says what the buttons choose
        with box, ui.element("div").classes("yt-seg yt-seg--wrap").mark(f"clip-{key}s"):
            for value, label in options.items():
                item = ui.element("button").classes("yt-seg-item").props('type="button"')
                item.mark(f"clip-{key}-{value}")
                if value == chosen:
                    item.classes(add="is-active").props('aria-pressed="true"')
                with item:
                    ui.label(label)
                item.on("click", lambda value=value: choose(value))

    def style():
        look = remembered(config.snap_style(), chat_colours.current())  # the snap's look
        if state["preset"]:
            look = with_preset(look, state["preset"], chat_colours.current())
        return replace(look, wordmark=state["wordmark"])

    def pictures(
        logo_on: bool,
    ) -> tuple[Image.Image | None, Image.Image | None, list[Image.Image | None] | None]:
        """The user's own logos, for dark and light grounds (when the switch is on), and a hero
        picture per line, from the video-art folder (#833). Nothing there: None. Reads files:
        from the worker only."""
        paths = (video_art.logo(), video_art.logo_dark()) if logo_on else (None, None)
        logo, dark = (video_art.boxed(p, LOGO_HIGH, LOGO_WIDE) if p else None for p in paths)
        found = [video_art.hero(getattr(m, "hero", None)) for m in messages]
        art = [video_art.picture(p, 360) if p else None for p in found]  # the avatar fills a
        # 110 px circle by its shorter side: enough for a portrait up to 3:1 (#843)
        return logo, dark, art if any(art) else None

    def cards(part: range) -> dict[int, str]:
        """The match cards in these lines: before the first one, and where a match starts."""
        return {i - part.start: matches[i] for i in part
                if matches and (i == part.start or matches[i] != matches[i - 1])}  # fmt: skip

    def clips(chosen: dict, look, pics: tuple, receipts: Callable,
              waits: Sequence[Sequence[int]] | None = None) -> list[Clip]:  # fmt: skip
        """One video, or its parts when there are more lines than one clip shows: then the
        chosen length is what a part aims for (15 s: shorter parts, more of them). `receipts`:
        `read_receipts` for the preview, `seen_receipts` for the video. `waits`: with a
        voice, what `Clip` takes, for each part."""
        lines = snap_lines(messages, chosen["hide"], chosen["crew"], started_at,
                           known)  # one a message  # fmt: skip
        bpm, seconds = chosen["bpm"], chosen["seconds"]
        logo, dark, art = pics
        times, target = [m.ts for m in messages], seconds or AUTO_PART
        parts = [range(len(lines))]
        if len(lines) + len(cards(parts[0])) > MAX_LINES:
            parts = (clip_parts.split_day(times, matches, target, bpm) if matches
                     else clip_parts.split(times, target, bpm))  # fmt: skip
        many = len(parts) > 1
        proofs = receipts(chosen, [part.stop for part in parts])
        return [
            Clip(lines[part.start : part.stop], look, bpm, None if many else seconds,
                 part=(n, len(parts)) if many else None, logo=logo,
                 art=art[part.start : part.stop] if art else None, logo_dark=dark,
                 receipt=proofs[n - 1], cards=cards(part),
                 waits=waits[n - 1] if waits else None, voiced=chosen["speaks"])
            for n, part in enumerate(parts, 1)
        ]  # fmt: skip

    def receipts_for(chosen: dict, stops: list[int]) -> tuple:
        """What a set of receipts was made for: other lines or names, other pictures."""
        return (chosen["receipt"], chosen["hide"], chosen["crew"], tuple(stops))

    def seen_receipts(chosen: dict, stops: list[int]) -> list[Image.Image | None]:
        """For the video: exactly the preview's receipts, never read anew. A line picture the
        user hasn't seen never gets into a video, and one they saw isn't lost (a match may
        have started or ended since). Made for other choices: none."""
        seen = chosen["seen"]
        if seen is None or seen[0] != receipts_for(chosen, stops):
            return [None] * len(stops)
        return seen[1]

    def read_receipts(chosen: dict, stops: list[int]) -> list[Image.Image | None]:
        """For the preview: the receipt of each video (every part, though part 1 plays), when
        the switch is on: the real picture of its last line. `stops`: where each video's lines
        end. All lines up to there go along, so the speaker is numbered as in the bubbles.
        Blocks: from the worker only."""
        if not chosen["receipt"]:
            return [None] * len(stops)
        try:
            src = hook_lines.sources()  # asked every time: none while a match runs
            if src is not None and known:  # the picture hides whom the bubbles hide
                more = {name.casefold() for m in known for name in row_names(m)}
                src = replace(src, names=src.names | more)
        except Exception:
            log.exception("yap clip: no receipt")
            src = None
        return [
            hook_lines.receipt(messages[:stop], chosen["hide"], chosen["crew"], started_at, src,
                               chosen["covered"])
            for stop in stops
        ]  # fmt: skip

    def clip_voice():
        from yaptracker import clip_voice  # numpy and the voice: only when a clip speaks

        return clip_voice

    def spoken(made: list[Clip]) -> list[list] | None:
        """Every part's lines as their voices say them (None: a line with nothing to say).
        The voices are Read chat aloud's (#1135): online ones first when they are on, then
        this PC's, made in one go in a process of its own, for every line that is left. The
        same person keeps their voice through all parts. None: no line here has anything to
        say (icons only), so the video is made as without a voice."""
        from yaptracker import runtime
        from yaptracker.tiktok_lab import _voice
        from yaptracker.tiktok_lab._worker import game_runs

        voice = clip_voice()
        lines = [line for part in made for line in part.lines]
        store = getattr(runtime, "store", None)
        pc_why, online_on = pc_voice(), online_voice()

        def flagged(m) -> bool:
            """As the store has it now: a line can be marked spicy after the page was drawn."""
            now = store.message(m.id) if store is not None and hasattr(m, "id") else m
            return now is None or bool(now.flagged) or bool(getattr(m, "flagged", None))

        said = voice.cast(
            lines, messages if len(messages) == len(lines) else None,  # one a message
            store.voice_of if store is not None else None, online_on, not pc_why, flagged,
        )  # fmt: skip
        if not any(line is not None for line in said):
            return None
        heard: list = [None] * len(said)
        if online_on:
            try:  # the key is read here, before the wait
                heard = voice.ask_online(said, config.openrouter_key(), _spend(),
                                         config.ai_cap(), lambda: body.is_deleted,
                                         kept=state["answers"])  # fmt: skip
            except voice.Stopped as error:
                raise VideoUnavailable(_CLOSED) from error
        left = [n for n, line in enumerate(said) if line is not None and heard[n] is None]
        if left and pc_voice():  # nobody to fill in: never a video with silent lines
            raise VideoUnavailable(_ONLINE_FAILED if online_on else _VOICE_FAILED)
        if left:
            try:  # nobody waits for it any more once the dialog is closed
                with _voice.stopping(lambda: game_runs() or body.is_deleted):
                    made_here = _voice.make([said[n].job for n in left], timeout=_voice.TIMEOUT_S
                                            + voice.PER_LINE_S * len(left))  # fmt: skip
            except _voice.Stopped as error:
                raise VideoUnavailable(_CLOSED if body.is_deleted
                                       else _VOICE_STOPPED) from error  # fmt: skip
            if made_here is None or len(made_here) != len(left):
                raise VideoUnavailable(_VOICE_FAILED)  # never a video with silent lines
            for n, sound in zip(left, made_here, strict=True):
                heard[n] = sound
        if body.is_deleted:
            raise VideoUnavailable(_CLOSED)
        if not any(sound is not None and len(sound) for sound in heard):
            raise VideoUnavailable(_VOICE_FAILED)
        all_of = heard
        parts, at = [], 0
        for part in made:
            parts.append(all_of[at : at + len(part.lines)])
            at += len(part.lines)
        return parts

    def hooked(made: list[Clip], chosen: dict, pics: tuple) -> list[Frames]:
        """The hook in front of the video, or of part 1, with the choices as they were when
        it was asked for: its lines are the clip's first ones, named and drawn alike."""
        if not chosen["hook"]:
            return list(made)
        look = made[0].style
        try:
            lines = hook_lines.for_clip(messages, chosen["hide"], chosen["crew"], started_at,
                                        pics[2], known)  # fmt: skip
        except Exception:  # the hook's lines are a nicety: the text alone still says it
            log.exception("yap clip: no lines for the hook")
            lines = []
        if matches:  # no card fits in a hook: only lines of the day's first match
            lines = lines[: sum(m.channel != "system" and name == matches[0]
                                for m, name in zip(messages, matches, strict=True))]  # fmt: skip
        text = tiktok.hook(chosen["mood"], chosen["hookpick"])
        first = Hooked(made[0], text, lines, look, chosen["bpm"], logo=pics[0],
                       logo_dark=pics[1])  # fmt: skip
        return [first, *made[1:]]

    def controls() -> None:
        why = no_voice()
        set_switch(voice_row, state["voice"])
        allow_switch(voice_row, not why, why)
        voice_hint = _ONLINE_HINT if online_voice() else _PC_HINT
        # the hint stands beside the row, in the switch's item: it says where the voices are
        for label in voice_row.parent_slot.parent.descendants():
            if isinstance(label, ui.label) and label.text in (_PC_HINT, _ONLINE_HINT):
                label.set_text(voice_hint)
        segment(lengths, _LENGTHS, state["seconds"], lambda v: choose("seconds", v), "length")
        segment(moods, tiktok.moods(), state["mood"], lambda v: choose("mood", v), "mood")
        caption.set_text(f"Caption: {tiktok.caption(state['mood'], state['pick'])}")
        more.clear()
        with more:
            beats = ui.element("div")
            segment(beats, _BEATS, state["bpm"], lambda v: choose("bpm", v), "beat")
            looks = ui.element("div")
            presets = {key: label for key, (label, _) in PRESETS.items()}
            now = state["preset"] or preset_of(style(), chat_colours.current())
            segment(looks, presets, now, lambda v: choose("preset", v), "look")
            button("Another caption", lambda: choose("pick", state["pick"] + 1), "quiet").mark(
                "clip-another"
            )
            if state["hook"]:
                said_hook = tiktok.hook(state["mood"], state["hookpick"])
                ui.label(f"Hook: {said_hook}").classes("yt-hint").mark("clip-hook-text")
                button("Another hook", lambda: choose("hookpick", state["hookpick"] + 1),
                       "quiet").mark("clip-hook-another")  # fmt: skip
            button("Open folder", lambda: clip_kit.open_folder(video_art.ensure()),
                   "quiet").mark("clip-art-folder")  # fmt: skip
            ui.label("Put your own logo.png and hero pictures here.").classes("yt-hint")
            ui.label("logo-dark.png is used on light backgrounds.").classes("yt-hint")
            with ui.element("div").classes("yt-switches"):
                switch(
                    "Show the real line",
                    state["receipt"],
                    lambda on: choose("receipt", on),
                    hint=_RECEIPT_HINT,
                ).mark("clip-receipt")
                if state["receipt"] and state["unsure"]:
                    ui.label(_NO_RECEIPT).classes("yt-hint").mark("clip-receipt-none")
                if video_art.logo() or video_art.logo_dark():
                    switch(
                        "Logo",
                        state["logo"],
                        lambda on: choose("logo", on),
                        hint="Your own logo at the top of the hook and on the last picture.",
                    ).mark("clip-logo")
                switch(
                    "Start with a hook",
                    state["hook"],
                    lambda on: choose("hook", on),
                    hint="The first 2.5 seconds say what this is. TikTok decides that fast.",
                ).mark("clip-hook")
                crew = switch(
                    "Keep me & my crew",
                    state["crew"],
                    lambda on: choose("crew", on),
                    hint="With Hide names: your own name and your crew's stay readable.",
                ).mark("clip-crew")
                allow_switch(crew, state["hide"], _CREW_WHY)
                switch(
                    "made with YapTracker",
                    state["wordmark"],
                    lambda on: choose("wordmark", on),
                    hint="A small line at the bottom of the video.",
                ).mark("clip-wordmark")

    def choose(key: str, value) -> None:
        if state["busy"]:  # the video is being made from the choices as they were
            set_switch(hide_row, state["hide"])
            controls()
            return
        state[key], state["failed"] = value, False
        saved = ("seconds", "bpm", "preset", "wordmark", "hook", "logo", "receipt", "voice")
        config.save_clip_choices({k: state[k] for k in saved})
        controls()
        # the caption changes no picture; the mood does when the hook says it
        if key != "pick" and (key != "mood" or state["hook"]):
            redraw()

    def hide(on: bool) -> None:
        if not state["busy"]:
            state["crew"] = on  # names hidden: you and your crew stay; shown: nothing to keep
        choose("hide", on)

    def redraw() -> None:
        with body:  # not in the clicked button's place: that one is drawn again
            ui.timer(0, draw, once=True)

    async def draw() -> None:
        state["drawn"] += 1
        mine, chosen, look = state["drawn"], dict(state), style()
        chosen["speaks"] = state["voice"] and not no_voice()  # its footer says "AI voice"

        seen: list = []

        def receipts(chosen: dict, stops: list[int]) -> list[Image.Image | None]:
            found = read_receipts(chosen, stops)
            seen.append((receipts_for(chosen, stops), found))
            return found

        def work() -> tuple[bytes | None, list[float], bool]:
            with priority.lowest_for_now():  # the game goes first, here too
                pics = pictures(chosen["logo"])
                videos = clips(chosen, look, pics, receipts)
                unsure = chosen["receipt"] and videos[0].receipt is None  # of what plays
                made = hooked(videos, chosen, pics)
                # the preview plays part 1
                data = made[0].preview(stale=lambda: mine != state["drawn"])
                return data, [part.seconds for part in made], unsure

        drawn = await run.io_bound(work)  # None: the app is closing
        if drawn is None or drawn[0] is None or mine != state["drawn"] or preview.is_deleted:
            return  # a newer choice
        data, seconds, unsure = drawn
        state["seen"] = seen[0]  # with the picture it belongs to
        if unsure != state["unsure"]:
            state["unsure"] = unsure
            controls()
        preview.set_source("data:image/webp;base64," + base64.b64encode(data).decode())
        if not state["busy"] and not state["failed"]:  # never over the progress or an error
            parts = f"{len(seconds)} parts, up to {max(seconds):.0f} seconds each. This is part 1."
            one = f"{seconds[0]:.0f} seconds." if len(seconds) == 1 else parts
            # the preview is silent and on the beat: the voice is only made for the video
            said.set_text(f"{one} {_LONGER}" if chosen["speaks"] else one)

    def tell() -> None:
        if state["busy"] and not said.is_deleted:
            said.set_text(VOICING if state["voicing"]
                          else f"{BUSY} {100 * state['done'] // state['frames']} %")  # fmt: skip

    async def start() -> None:
        if state["busy"]:
            return
        chosen, look = dict(state), style()
        why = no_voice()
        chosen["speaks"] = state["voice"] and not why
        controls()  # the Voice switch as it counts now: Overwatch may have started since
        state.update(busy=True, failed=False, done=0, frames=1, voicing=chosen["speaks"])
        make.props("disabled")
        tell()

        def work():
            with priority.lowest_for_now():  # the game goes first
                pics = pictures(chosen["logo"])
                made = clips(chosen, look, pics, seen_receipts)
                tracks: list[bytes] = []
                voices = spoken(made) if chosen["speaks"] else None
                if chosen["speaks"] and voices is None:  # nothing to say: no "AI voice" either
                    chosen["speaks"] = False
                    made = clips(chosen, look, pics, seen_receipts)
                if voices is not None:
                    made = clips(chosen, look, pics, seen_receipts,
                                 [clip_voice().waits(voice) for voice in voices])  # fmt: skip
                wanted = hooked(made, chosen, pics)
                if voices is not None:  # a hook plays before part 1: its lines come later
                    both = zip(wanted, made, voices, strict=True)
                    tracks = [clip_voice().track(whole.frames, part.said, voice,
                                                 whole.frames - part.frames)
                              for whole, part, voice in both]  # fmt: skip
                state.update(voicing=False, frames=sum(part.frames for part in wanted))
                heard: dict = {"progress": lambda done: state.update(done=done)}
                if len(wanted) > 1:  # `export` is a single video's door; parts have their own
                    return clip_kit.export_parts(wanted, state["mood"], heroes, state["pick"],
                                                 **heard, sounds=tracks or None)  # fmt: skip
                if tracks:  # only then: a door of its own needn't know about sound
                    heard["sound"] = tracks[0]
                return (export or clip_kit.export)(wanted[0], state["mood"], heroes,
                                                   state["pick"], **heard)  # fmt: skip

        try:
            kit = await run.io_bound(work)
        except Exception as error:  # whatever went wrong: say it, and the button works again
            if not isinstance(error, VideoUnavailable):
                log.exception("yap clip failed")
            state.update(busy=False, failed=True, voicing=False)
            if not said.is_deleted:
                make.props(remove="disabled")
                set_button_label(make, "Try again")
                said.set_text(str(error) if isinstance(error, VideoUnavailable)
                              else f"That didn't work: {error}")  # fmt: skip
            return
        state["busy"] = False
        if body.is_deleted:
            return
        body.clear()
        with body:
            done_screen(kit)
            if state["voice"] and why:  # asked for, not made: never a silent surprise
                ui.label(f"{_SILENT} {why}").classes("yt-hint").mark("clip-silent")

    def art_changed() -> None:
        """A picture put into the folder while the dialog is open shows in the preview, and
        the Logo switch with it: the video never has what the preview didn't show."""
        now, why = video_art.listing(), (no_voice(), online_voice())
        # Overwatch started or closed, or the voice was downloaded, while the dialog is open:
        # the Voice switch and the preview's "AI voice" say what Make would do right now
        if (now, why) != (state["art"], state["why"]) and not state["busy"]:
            state["art"], state["why"] = now, why
            controls()
            redraw()

    state["art"], state["why"] = video_art.listing(), (no_voice(), online_voice())
    with body:
        ui.timer(0.2, tell)
        ui.timer(2.0, art_changed)
    dialog.on_value_change(lambda e: None if e.value else dialog.delete())  # gone once closed
    controls()
    redraw()
    dialog.open()
