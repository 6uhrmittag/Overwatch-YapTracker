"""Captions, hashtags and sound search words for yap clips (#795).

All texts live in data/tiktok.json, so the lists can change without code. Pure functions,
no network. Popular TikTok sounds are never bundled: only search words.
"""

import json
import re
import unicodedata
from functools import cache
from pathlib import Path

DATA = Path(__file__).parent / "data" / "tiktok.json"
DEFAULT_MOOD = "chaotic"
FOREIGN = "foreign-chaos"
YAPPED = "yapped"  # YAPPED's video (#791): its own captions, never a choice among the moods


@cache
def _data() -> dict:
    return json.loads(DATA.read_text(encoding="utf-8"))


def _mood(key: str) -> dict:
    if key == YAPPED:
        return _data()[YAPPED]
    all_moods = _data()["moods"]
    return all_moods.get(key) or all_moods[DEFAULT_MOOD]


def moods() -> dict[str, str]:
    """Mood key -> label, in file order."""
    return {k: v["label"] for k, v in _data()["moods"].items()}


def guess_mood(lines) -> str:
    """Guess a mood from SnapLine-like objects (.text, .translation). Chaotic if unsure."""
    scores = dict.fromkeys(_data()["moods"], 0)
    for line in lines:
        words = set(re.findall(r"[^\W_]+", (line.text or "").casefold()))
        low = (line.text or "").casefold()
        for key, mood in _data()["moods"].items():
            for kw in mood["keywords"]:
                if (kw in words) or (" " in kw and kw in low):
                    scores[key] += 1
        # From another language: "“gg” (from Spanish)". The AI's plain version of slang in
        # your own language starts with its name instead ("Plain English: ..."), not foreign.
        if (getattr(line, "translation", "") or "").startswith("\u201c"):
            scores[FOREIGN] += 2
    best = max(scores, key=lambda k: scores[k])
    return best if scores[best] > 0 else DEFAULT_MOOD


def caption(mood: str, pick: int = 0) -> str:
    templates = _mood(mood)["captions"]
    return templates[pick % len(templates)]


def hook(mood: str, pick: int = 0, year: int | None = None) -> str:
    """The text for the first 2.5 s of a video. A hook with {year} is skipped without a year."""
    hooks = [h for h in _mood(mood)["hooks"] if year is not None or "{year}" not in h]
    return hooks[pick % len(hooks)].replace("{year}", str(year))


def _hero_tag(hero: str) -> str:
    plain = unicodedata.normalize("NFKD", hero).encode("ascii", "ignore").decode()
    plain = re.sub(r"[^a-z0-9]", "", plain.lower())
    return "#" + plain if plain else ""


def hashtags(mood: str, heroes=()) -> list[str]:
    """Base three, the mood tag and at most one hero tag (the first usable one)."""
    tags = [*_data()["base_hashtags"], _mood(mood)["hashtag"]]
    for hero in heroes:
        tag = _hero_tag(hero or "")  # most lines have no hero
        if tag:
            tags.append(tag)
            break
    return list(dict.fromkeys(tags))[:5]


def caption_text(mood: str, heroes=(), pick: int = 0, part: tuple[int, int] | None = None) -> str:
    head = caption(mood, pick)
    if part:
        head += f" (Part {part[0]}/{part[1]})"
    return head + "\n\n" + " ".join(hashtags(mood, heroes)) + "\n"


VOICE_TIP = "Keep the original sound up: it is the voice. Added sound low, about 20 %"


def sounds_text(mood: str, voiced: bool = False) -> str:
    """`voiced`: the video has a voice in it (#1133). The usual tip would mute it."""
    data = _data()
    words = "\n".join(f"- {w}" for w in _mood(mood)["sounds"])
    return (
        "Search in TikTok's Add sound:\n"
        f"{words}\n\n"
        f"Trending songs: {data['trending_songs_url']}\n\n"
        f"Tip: {VOICE_TIP if voiced else data['sound_tip']}\n"
    )
