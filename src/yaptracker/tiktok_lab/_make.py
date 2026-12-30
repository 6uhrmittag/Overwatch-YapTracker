"""An idea's plan becomes a draft (#1064): voices, the footer, the MP4 with its sound, a cover
and the caption, in data/tiktok-lab/drafts/. A video goes to the Videos folder only on a click
(`post`). The last KEEP drafts stay.
"""

import json
import logging
import math
import shutil
import time
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass
from functools import cached_property
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageStat

from yaptracker import clip_kit, config, paths, tiktok, video_art, video_sound
from yaptracker.clip import FPS, HEIGHT, LOGO_HIGH, LOGO_WIDE, SAFE, WIDTH, Frames, picked_logo
from yaptracker.clip_video import Opener, VideoUnavailable, windows_writer, write_mp4
from yaptracker.silly import slug
from yaptracker.snaps import _font
from yaptracker.tiktok_lab import Idea, Plan, Take, _draw, _voice, _words
from yaptracker.tiktok_lab._night import Night
from yaptracker.tiktok_lab._voice import Stopped

log = logging.getLogger(__name__)
__all__ = ["VideoUnavailable"]

KEEP = 10
AI_VOICE = "AI voice"
CREDIT = "made with YapTracker"
TAGS = "#overwatch #overwatch2 #gaming #yaptracker"
_FOOT_Y, _FOOT_PX = SAFE[3] - 48, 30
Speak = Callable[[Sequence[_voice.Job]], list | None]


def drafts_dir() -> Path:
    return paths.data_dir() / "tiktok-lab" / "drafts"


@dataclass(frozen=True)
class Draft:
    folder: str
    idea: str
    day: str
    pick: int
    caption: str
    mood: str
    voiced: bool  # a voice sounds in it: TikTok's AI label is the user's to switch on
    sound: bool
    seconds: float
    made_at: float
    names: str = "hidden"  # who stands over its lines (#1110): "hidden" | "names" | "heroes"

    @property
    def video(self) -> Path:
        return Path(self.folder) / "video.mp4"

    @property
    def cover(self) -> Path:
        return Path(self.folder) / "cover.jpg"


def guess_seconds(words: str) -> float:
    """How long a line would take to say: for a video without a voice."""
    return round(max(0.9, 0.35 + 0.065 * len(words)), 2)


def takes(plan: Plan, sound: str, speak: Speak) -> list[Take]:
    """One Take per Say. With sound, the PC's voice speaks the lines that have one; without
    (or without a voice on this PC) every line gets the time it would take to read."""
    words = [_words.spoken(say.shown, say.lang) for say in plan.says]
    both = list(enumerate(zip(plan.says, words, strict=True)))
    jobs = [(i, (text, say.voice, say.lang)) for i, (say, text) in both if say.voice and text]
    sounds = speak([job for _, job in jobs]) if sound != "none" and jobs else None
    made = dict(zip((i for i, _ in jobs), sounds, strict=True)) if sounds is not None else {}
    out = []
    for i, (say, text) in enumerate(zip(plan.says, words, strict=True)):
        heard = made.get(i)
        if heard is not None and len(heard):
            out.append(Take(round(len(heard) / 44_100, 3), heard))
        else:
            out.append(Take(guess_seconds(text or say.shown)))
    return out


Logos = tuple[Image.Image | None, Image.Image | None]  # the user's own: for dark, for light
LEAD = 36  # frames of the opening card that shows the user's logo (1.2 s)
_SMALL_HIGH, _SMALL_WIDE, _FOOT_GAP = 60, 150, 16  # the logo in the footer, as YAPPED sets it


def own_logos() -> Logos:
    """The user's own logo from their video-art folder (#852), for dark and light grounds,
    when there is one and the Logo switch (the one YAPPED has too) is on. The app never
    bundles or downloads a logo."""
    if config.clip_choices().get("logo") is False:
        return None, None
    files = (video_art.logo(), video_art.logo_dark())
    logo, dark = (video_art.boxed(p, LOGO_HIGH, LOGO_WIDE) if p else None for p in files)
    return logo, dark


class Opened(Frames):
    """An idea's pictures behind a short opening card (#1109): the user's logo big on top,
    the hook under it, on the idea's own colours. No idea leaves room for a big logo over
    its pictures, so it gets its own 1.2 seconds; the first frame still says what this is."""

    def __init__(self, inner: Frames, hook: str, logos: Logos) -> None:
        self._inner, self.frames = inner, inner.frames + LEAD
        first = inner.image(0).convert("RGB")
        soft = first.reduce(8).filter(ImageFilter.GaussianBlur(10)).resize(first.size)
        self._ground = Image.blend(soft, Image.new("RGB", first.size, "#0d0b14"), 0.45)
        placed = picked_logo(*logos, self._ground)
        assert placed is not None, "Opened is only for a video with a logo"
        self._logo, self._box = placed
        self._hook = _draw.title(hook, 104, "#ffffff")

    def _state(self, frame: int) -> tuple:
        return ("open", frame) if frame < LEAD else self._inner._state(frame - LEAD)

    def image(self, frame: int) -> Image.Image:
        if frame >= LEAD:
            return self._inner.image(frame - LEAD)
        picture, t = self._ground.copy(), frame / FPS
        left, top, right, bottom = self._box
        size = 1 + 0.10 * (1 - _draw.ease(t / 0.35)) + 0.012 * math.sin(t * 5)  # lands, breathes
        _draw.put(picture, self._logo, (left + right) / 2, (top + bottom) / 2, size)
        _draw.put(picture, self._hook, _draw.MIDDLE, bottom + 60 + self._hook.height / 2)
        return picture

    def cover(self) -> Image.Image:
        return self._inner.cover()


def opening_sound(track: bytes, music: bool) -> bytes:
    """The sound for a video with an opening card: the card's time first (one bell with
    music on, else silence), then the idea's own track."""
    count = video_sound.RATE * LEAD // FPS
    lead = np.zeros(count, np.float32)
    if music:
        bell = video_sound.note(video_sound.midi(76), 1.0, "bell")[:count] * 0.3
        lead[: len(bell)] += bell
    return np.repeat((lead * 32767).astype("<i2"), 2).tobytes() + track


class Footed(Frames):
    """Any idea's pictures with the lab's footer on them: "AI voice" whenever a voice sounds
    (the voice model's license asks for generated content to be marked), also when the
    YapTracker line is off. `logos`: the user's own, small in front of the words."""

    def __init__(self, inner: Frames, voiced: bool, credit: bool = True,
                 stop: Callable[[], bool] | None = None,
                 logos: Logos = (None, None)) -> None:  # fmt: skip
        self._inner, self.frames, self._stop = inner, inner.frames, stop
        self._logos = tuple(
            None
            if logo is None
            else video_art.fitted(logo.convert("RGBA"), _SMALL_HIGH, _SMALL_WIDE)  # fmt: skip
            for logo in logos
        )
        self.words = " \u00b7 ".join(part for part, on in ((AI_VOICE, voiced), (CREDIT, credit))
                                      if on)  # fmt: skip

    def _state(self, frame: int) -> tuple:
        return self._inner._state(frame)

    @cached_property
    def _mask(self) -> Image.Image:
        font = _font("nunito-sans-latin.woff2", _FOOT_PX // 2, 700)
        wide = int(font.getlength(self.words)) + 8
        mask = Image.new("L", (wide, _FOOT_PX + 16), 0)
        ImageDraw.Draw(mask).text((4, 2), self.words, fill=255, font=font)
        return mask

    def _small(self, light: bool) -> Image.Image | None:
        """The footer's logo for this ground: the one for light grounds where it is light."""
        logo, dark = self._logos
        return (dark or logo) if light else (logo or dark)

    def box(self) -> tuple[int, int, int, int]:
        """Where the words stand: in the middle, or right of the logo with one."""
        mask, middle = self._mask, (SAFE[0] + SAFE[2]) // 2
        small = self._small(False)
        wide = mask.width + (small.width + _FOOT_GAP if small is not None else 0)
        left = middle - wide // 2 + (wide - mask.width)
        return (left, _FOOT_Y, left + mask.width, _FOOT_Y + mask.height)

    def image(self, frame: int) -> Image.Image:
        if self._stop is not None and frame % 30 == 0 and self._stop():
            raise Stopped("Overwatch started: the video waits")  # asked once a second of film
        picture = self._inner.image(frame).convert("RGB")
        if not self.words and not any(self._logos):
            return picture
        box, middle = self.box(), (SAFE[0] + SAFE[2]) // 2
        # The ground where the footer stands: under the words, or with none under the logo.
        under = box if self.words else (middle - _SMALL_WIDE // 2, SAFE[3] - 6 - _SMALL_HIGH,
                                        middle + _SMALL_WIDE // 2, SAFE[3] - 6)  # fmt: skip
        light = sum(ImageStat.Stat(picture.crop(under).reduce(4)).mean) / 3
        small = self._small(light > 150)
        if small is not None:
            left = box[0] - _FOOT_GAP - small.width if self.words else middle - small.width // 2
            bottom = SAFE[3] - 6
            picture.paste(small, (left, bottom - small.height), small)
        if not self.words:
            return picture
        ink = (40, 34, 52) if light > 150 else (214, 210, 226)
        picture.paste(Image.new("RGB", self._mask.size, ink), box[:2], self._mask)
        return picture

    def cover(self) -> Image.Image:
        return self.image(self.frames - 1)


def _folder(root: Path, idea: str, now: float) -> Path:
    base = f"{time.strftime('%Y-%m-%d_%H%M%S', time.localtime(now))}_{idea}"
    folder, n = root / base, 1
    root.mkdir(parents=True, exist_ok=True)
    while True:  # two videos made at once may want the same name: mkdir decides who has it
        try:
            folder.mkdir()
            return folder
        except FileExistsError:
            n += 1
            folder = root / f"{base}-{n}"


def _unlabelled(text: str, labels: set[str]) -> str:
    """A shown text without the speaker's label it is, or begins with ("Noodle: hello")."""
    for label in sorted(labels, key=len, reverse=True):
        if text == label or text == f"{label}:":
            return ""
        if text.startswith(f"{label}: "):
            return text[len(label) + 2 :]
    return text


def _texts(plan: Plan) -> list[str]:
    return [plan.hook, plan.caption, *plan.shown, *(say.shown for say in plan.says)]


def safe(done: Plan, plan: Plan, night: Night) -> bool:
    """What the slow part (an AI's answer) added to a plan may be in a video: no name of
    anybody of that evening or with a sticker or a note (it is prose: against every name
    ever no sentence passes, #1089; and it was only given own and crew lines without a
    name), nothing about the result or how somebody played. The lab's own last look; when it fails,
    the plan as it was before is filmed. (What a plan has from the start are the idea's own
    words and lines from `night`, which are checked there; `make` looks at all of it once
    more: no name of anybody of that evening, nothing about the result.)"""
    before = set(_texts(plan))
    new = [text for text in _texts(done) if text not in before and text.strip()]
    return all(night.names_nobody_here(text) and slug.calm(text) for text in new)


def make(idea: Idea, night: Night, pick: int = 0, sound: str = "all", root: Path | None = None,
         speak: Speak = _voice.make, opener: Opener = windows_writer,
         now: float | None = None,
         stop: Callable[[], bool] | None = None,
         logos: Logos | None = None) -> Draft | None:  # fmt: skip
    """A draft of this idea for this evening, or None when it has nothing tonight. Raises
    what the idea or the encoder raises; nothing half-made stays behind. `stop`: asked again
    and again while the voice works and the pictures are drawn; True (Overwatch started) ends
    the job with `Stopped`. `logos`: instead of the user's own from the folder (tests)."""
    plan = idea.plan(night, pick)
    if plan is None:
        return None
    house = set(plan.house)  # the idea's own words, as its first plan names them
    if plan.finish is not None:
        done = plan.finish()
        plan = done if safe(done, plan, night) else plan
    # With Names on (#1110), a label the evening handed out ("Noodle", "Noodle:") may stand
    # in the picture, alone or in front of its line. Never in the hook, the caption (it
    # names the folder and the file) or in what a voice says.
    labels = night.labels
    strict = (plan.hook, plan.caption, *(say.shown for say in plan.says))
    pictured = [_unlabelled(text, labels) for text in plan.shown if text not in house]
    if not all(slug.calm(text) and (text in house or night.names_nobody_here(text))
               for text in (*strict, *pictured)):  # fmt: skip
        log.warning("tiktok lab: %s wanted to show something it may not; no video", idea.id)
        return None
    with _voice.stopping(stop):
        made = takes(plan, sound, speak)
    if stop is not None and stop():
        raise Stopped("Overwatch started: the video waits")
    film = plan.film(made)
    voiced = sound != "none" and any(take.sound is not None for take in made)
    credit = config.clip_choices().get("wordmark", True) is not False
    logos = own_logos() if logos is None else logos
    opened = any(logos)
    inner = Opened(film.frames, plan.hook, logos) if opened else film.frames
    frames = Footed(inner, voiced, credit, stop, logos=logos)
    track = None
    if sound != "none" and film.mix is not None:
        track = film.mix.pcm(("voice",) if sound == "voice" else None)
        track = opening_sound(track, sound == "all") if opened else track
    now = time.time() if now is None else now
    folder = _folder(root or drafts_dir(), idea.id, now)
    caption = f"{plan.caption}\n\n{TAGS}\n"
    draft = Draft(str(folder), idea.id, night.day, pick, caption, plan.mood, voiced,
                  track is not None, round(frames.seconds, 1), now,
                  night.names if idea.labels else "hidden")  # fmt: skip
    try:
        write_mp4(draft.video, frames.bgrx(), WIDTH, HEIGHT, opener=opener, count=frames.frames,
                  sound=track)  # fmt: skip
        frames.cover().save(draft.cover, "JPEG", quality=92)
        (folder / "caption.txt").write_text(caption, encoding="utf-8")
        (folder / "draft.json").write_text(json.dumps(asdict(draft)), encoding="utf-8")
    except BaseException:
        shutil.rmtree(folder, ignore_errors=True)
        raise
    prune(root)
    return draft


def drafts(root: Path | None = None) -> list[Draft]:
    """Every draft there is, newest first."""
    found = []
    for file in (root or drafts_dir()).glob("*/draft.json"):
        try:
            data = json.loads(file.read_text(encoding="utf-8"))
            draft = Draft(**{**data, "folder": str(file.parent)})
        except (OSError, ValueError, TypeError):
            continue
        if draft.video.is_file():
            found.append(draft)
    return sorted(found, key=lambda d: d.made_at, reverse=True)


def prune(root: Path | None = None, keep: int = KEEP) -> None:
    for old in drafts(root)[keep:]:
        shutil.rmtree(old.folder, ignore_errors=True)


def post(draft: Draft, root: Path | None = None, now: float | None = None) -> clip_kit.Kit:
    """The draft as a clip's folder in Videos (date, time and the idea: never chat text), for
    the done screen. Nothing is sent anywhere."""
    folder = clip_kit._new_folder(root or paths.videos_dir(), draft.idea,
                                  time.time() if now is None else now)  # fmt: skip
    kit = clip_kit.Kit(folder, folder / "video.mp4", folder / "cover.jpg",
                       folder / "caption.txt", folder / "sounds.txt", draft.caption)  # fmt: skip
    try:
        shutil.copyfile(draft.video, kit.video)
        if draft.cover.is_file():
            shutil.copyfile(draft.cover, kit.cover)
        kit.caption_file.write_text(draft.caption, encoding="utf-8")
        kit.sounds_file.write_text(tiktok.sounds_text(draft.mood), encoding="utf-8")
    except OSError:
        shutil.rmtree(folder, ignore_errors=True)
        raise
    return kit
