"""Phrases every chat is full of, made ahead (#1030): on Marv's chat the 10 commonest phrases
are 30 % of all typed lines, and each one made beside a match costs a second of one core and
2 to 5 s of waiting. Made once for every ticked voice, outside a match, and kept in the data
folder beside the voice (data\\voice\\ready), they are ready from the first match on.

Written as people type them and passed through `for_voice`, so the words are exactly what the
voice gets for such a line."""

import hashlib
from pathlib import Path

from yaptracker.voice.words import for_voice

# The same list for every language a short line may be spoken in: "nice" by somebody whose last
# clear line was German is a German line for the voice, and "hallo" as a first line an English
# one (live.py: unsure means the speaker's last language, else English).
TYPED = (
    "gg wp|gg|glhf|ggs|wp|u2|ty|thx|hello|hi|hey|nice|sorry|lol|yes|no|ok|haha|uwu|np|gj|mb|"
    "hallo|danke|ja|nein"
)
LANGUAGES = ("en", "de")


def folder(voice: Path) -> Path:
    """Beside the voice's own folder, so it is the data folder's and goes with the voice."""
    return voice.parent / "ready"


def phrases(voices) -> list[tuple[str, str, int]]:
    """(words, language, voice) of every sound to have ready, the commonest first."""
    wanted = []
    for lang in LANGUAGES:
        for words in dict.fromkeys(for_voice(line, lang) for line in TYPED.split("|")):
            wanted += [(words, lang, voice) for voice in voices if words]
    return wanted


def file_of(key: tuple) -> str:
    """The file a kept sound lives in: its key (cache.key_of), unreadable on purpose."""
    return hashlib.sha1(repr(key).encode("utf-8")).hexdigest()[:24] + ".npy"
