"""What the TikTok Lab's tests share (#1064): a made-up evening with everything in it that may
never reach a video, a fake voice and a fake encoder. All names and lines are invented."""

import json

import numpy as np
from PIL import Image

from silly_rig import DUO, ME
from test_mp4 import fake_mp4
from yaptracker import days
from yaptracker.tiktok_lab._night import Night

STRANGER, NOPE = "tortillaTank", "GrumpWaffle"
NAMES = (ME, DUO, STRANGER, NOPE, "PixelPanda")
# Lines that may never be shown, said or captioned, each for its own reason.
FLAGGED = "this one got a report link"
DELETED = "this one was deleted by hand"
FROM_NOPE = "the nope player typed this"
WITH_NAME = f"thanks {STRANGER} you are the best"
ABOUT_RESULT = "we lost because of the bridge"
FORBIDDEN = (FLAGGED, DELETED, FROM_NOPE, WITH_NAME, ABOUT_RESULT)
MAPS = ("Ilios", "Rialto", "Havana", "Midtown", "Busan")
OWN = (
    ("is the bridge supposed to do that", "i think the bridge is shy"),
    ("who put a boat here", "it was me, i put the boat"),
    ("helloooo beautiful peopleeeee", "winner buys soup"),
    ("brb my tea is plotting something", "(╯°□°)╯︵ ┻━┻"),
    ("nice hat", "ty i grew it myself"),
)


def evening(rig, matches: int = 4) -> Night:
    """`matches` matches of today, each with typed lines of me, my duo and a stranger, a comms
    wheel line, and every kind of line that must stay out."""
    for n in range(matches):
        ago = 600.0 * (matches - n)
        rig.start(MAPS[n % len(MAPS)], ago=ago + 400)
        mine, theirs = OWN[n % len(OWN)]
        rig.say(ME, mine, ago=ago + 300)
        rig.say(STRANGER, "soup is a drink, discuss", ago=ago + 290)
        rig.say(DUO, theirs, ago=ago + 280)
        rig.say(ME, "Group up with me!", hero="Lúcio", channel="team", ago=ago + 270)
        rig.say(STRANGER, WITH_NAME, ago=ago + 260)
        rig.say(ME, ABOUT_RESULT, ago=ago + 250)
        rig.say(NOPE, FROM_NOPE, ago=ago + 240, verdict="avoid")
        rig.store.set_flag(rig.say(ME, FLAGGED, ago=ago + 230), "manual")
        rig.store.delete_message(rig.say(ME, DELETED, ago=ago + 220), 1.0)
        rig.say("", "PixelPanda started playing Overwatch.", channel="system", ago=ago + 210)
        rig.say(ME, "does anyone else hear a duck", ago=ago + 200)
        rig.say(STRANGER, "quack", ago=ago + 120)  # 80 s later: a long wait for an answer
        rig.end(ago=ago)
    return Night(days.day_of(rig.tracker.match_started_at))


def speak(jobs):
    """A fake voice: a tone as long as the words, the same every time."""
    out = []
    for text, voice, _lang in jobs:
        t = np.arange(int((0.3 + 0.05 * len(text)) * 44_100)) / 44_100
        out.append((0.8 * np.sin(2 * np.pi * (180 + 20 * len(voice.name)) * t)).astype(np.float32))
    return out


def mute(jobs):
    """No voice on this PC."""
    return None


class Encoder:
    """A fake of Windows' encoder that takes sound too; `made` keeps every one."""

    made: list = []

    def __init__(self, path, width, height, fps, bitrate, sound=False):
        self.path, self.shape, self.fps, self.with_sound = path, (width, height), fps, sound
        self.frames, self.heard, self.first = 0, 0, None
        Encoder.made.append(self)

    def write(self, frame):
        self.first = self.first or frame
        self.frames += 1

    def sound(self, pcm):
        self.heard += len(pcm)

    def close(self):
        self.path.write_bytes(fake_mp4(self.frames, *self.shape, self.fps,
                                       sound_s=self.heard / 176_400))  # fmt: skip


def everything_said(plan) -> str:
    """Every text of a plan, as one string to search."""
    return "\n".join([plan.hook, plan.caption, *plan.shown, *(say.shown for say in plan.says)])


def slug_pages(night) -> None:
    """The slug's diary for this evening: a page that quotes my line, one that quotes my duo's,
    one without a quote, and three that may never be read out. Eleven older pages lie before
    them, so tonight's first is page 12."""
    from yaptracker.silly import _files

    ids = [match.id for match in night.matches]
    texts = [
        f'dear diary. the big one typed "{OWN[0][0]}". i checked. the bridge is the table leg. '
        "i ate a leaf.",
        f'dear diary. the other big one typed "{OWN[1][1]}". i do not own a boat. i ate moss.',
        "dear diary. today was loud and dry. i ate the corner of this page.",
        f'dear diary. the big one typed "{FLAGGED}". i hid.',
        f'dear diary. a loud one typed "{WITH_NAME}". i hid again.',
        f"dear diary. {STRANGER} was here. i ate a crumb.",
    ]
    old = [{"match": -n, "day": "1999-01-01", "at": float(n), "text": "dear diary. moss.",
            "asked": False} for n in range(1, 12)]  # fmt: skip
    new = [{"match": ids[n % len(ids)], "day": night.day, "at": 1e9 + n, "text": text,
            "asked": True} for n, text in enumerate(texts)]  # fmt: skip
    _files.save("slug", {"pages": [*old, *new]})


def seed(idea, night) -> None:
    """What an idea needs besides the chat."""
    for give in SEEDS.get(idea.id, ()):
        give(night)


SEEDS: dict = {"slug": (slug_pages,)}


# --- the slug's clips (#1116): coloured boxes made for the test, never a real one ----------

GROUND, BOX = (36, 26, 58), (169, 196, 127)
MOVES = (0, 0, 0, 200, 400, 600, 300, 0, 0)  # where the box stands: still for 3, and for the last 2


def picture(x: int, tick: int, size=(720, 1280), box=BOX) -> Image.Image:
    made = Image.new("RGB", size, GROUND)
    made.paste(box, (x, 600, x + 100, 700))
    # a small mark that is elsewhere every time: WebP joins frames that are the same
    made.paste((255, 255, 255), (8 * tick, 0, 8 * tick + 4, 4))
    return made


def webp(path, moves=MOVES, size=(720, 1280), box=BOX):
    first, *rest = [picture(x, n, size, box) for n, x in enumerate(moves)]
    first.save(path, "WEBP", save_all=True, append_images=rest, duration=42, lossless=False,
               quality=30, method=0)  # fmt: skip
    with Image.open(path) as made:
        assert getattr(made, "n_frames", 1) == len(moves), "the test's own clip lost frames"
    return path


def entry(file="good.webp", **other) -> dict:
    return {"file": file, "mood": "hungry", "words": ["cake"], "at": 1.5, "top": 990,
            "over_paper": False} | other  # fmt: skip


def listed(root, *entries, **other) -> None:
    whole = {"size": [720, 1280], "fps": 24, "clips": list(entries)} | other
    (root / "clips.json").write_text(json.dumps(whole), encoding="utf-8")
