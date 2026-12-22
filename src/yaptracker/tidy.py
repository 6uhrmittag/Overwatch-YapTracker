"""Tidy up a light match (#336). Windows OCR ("light", #331) misses lines and words, so the
changed chat frames of a light match are kept and read again with the best quality once the game
is idle. That reading runs through a dedup of its own (one stream per match), and each line it
finds is put next to the stored light line:

- the same line (close in time, folded text alike, as in #293): the best reading replaces the
  light one. Lines fixed or deleted by hand stay as they are.
- no such line: the light reader missed it; it's inserted at its real time.
- a light line the best reading never confirms, while a kept frame from its time was read, is
  removed: a repeat or a piece the light reader made up (#432). Lines touched by hand stay.
"""

from dataclasses import dataclass, field

from rapidfuzz import fuzz
from rapidfuzz.distance import Levenshtein

from yaptracker.dedup import SAME, Dedup, Yap, match_key, text_key
from yaptracker.store.repo import Message

NEAR_S = 15.0  # a line's light and best readings: first seen at most this far apart
ALIKE = 70  # fuzzy ratio of the folded "speaker text" keys (light readings are rougher)


def _own_line(row: str, read: str, deleted: bool) -> bool:
    """The texts alone, without the name both have, say the same (#874). A row this tidy-up put
    in was read by the same reader: as close as dedup asks for. A deleted light row may be
    rougher: ALIKE, or one letter apart ("og" for "gg" is only 50/100; a lone letter is no
    reading of another)."""
    a, b = text_key(None, row), text_key(None, read)
    if not deleted:
        return fuzz.ratio(a, b) >= SAME
    near = min(len(a), len(b)) > 1 and Levenshtein.distance(a, b) <= 1
    return near or fuzz.ratio(a, b) > ALIKE


def _who(message: Message) -> str | None:
    return message.hero or message.speaker_raw  # a callout goes by its hero, as in match_key


@dataclass
class TidyMatch:
    """One match's tidy-up: its own dedup, and which stored line each best reading is."""

    match_id: int
    dedup: Dedup = field(default_factory=Dedup)
    links: dict[int, int | None] = field(default_factory=dict)  # yap -> line; None: hands off
    taken: set[int] = field(default_factory=set)  # stored lines already paired
    light: dict[int, tuple] = field(default_factory=dict)  # stored line -> its light reading
    fixed: set[int] = field(default_factory=set)  # lines that now differ from the light reading
    found: int = 0
    seen: list[float] = field(default_factory=list)  # times of the kept frames read (#432)

    def unconfirmed(self, stored: list[tuple[Message, bool]], hands_off: set[int]) -> list[int]:
        """Light lines no best reading paired with, though a kept frame from their time was
        read: repeats and pieces the light reader made (#432). Never one touched by hand, nor
        one this tidy-up put in."""
        mine = {message_id for message_id in self.links.values() if message_id is not None}
        return [message.id for message, deleted in stored
                if not deleted and message.id not in self.taken and message.id not in mine
                and message.id not in hands_off
                and any(abs(message.ts - t) <= NEAR_S for t in self.seen)]  # fmt: skip

    def place(self, yap: Yap, stored: list[tuple[Message, bool]]) -> tuple[Message, bool] | None:
        """The stored light line this best reading is, if any: the most alike one close in time.
        (message, hands off): deleted or fixed by hand lines are paired but never changed.
        A deleted row, or one this tidy-up put in, is this line only when the texts alone are
        alike too, else the line is a new one (#874): with a long name in both, "gg" was taken for
        the garbage the AI correction had hidden, or written over the "ty" found just before."""
        key = match_key(yap.best)
        best, best_score, gone = None, ALIKE, False
        for message, deleted in stored:
            if message.id in self.taken or abs(message.ts - yap.first_seen) > NEAR_S:
                continue
            score = fuzz.ratio(key, text_key(_who(message), message.text))
            if score > best_score or (
                score == best_score
                and best is not None
                and abs(message.ts - yap.first_seen) < abs(best[0].ts - yap.first_seen)
            ):
                best, best_score = (message, deleted or message.edited_at is not None), score
                gone = deleted
        if best is not None:
            put_in = best[0].id in self.links.values()  # (light lines paired are in `taken`)
            if (gone or put_in) and not _own_line(best[0].text, yap.best.text, gone):
                return None
            self.taken.add(best[0].id)
            self.light[best[0].id] = shown(best[0])
        return best

    def changed(self, message_id: int, fields: dict) -> None:
        """A line got the best reading: fixed if that differs from its light reading (a reading
        that flips back and forth while it settles counts once, or not at all)."""
        now = (fields["speaker_raw"], fields["text"], fields["hero"], fields["channel"])
        if now == self.light.get(message_id):
            self.fixed.discard(message_id)
        else:
            self.fixed.add(message_id)


def shown(message: Message) -> tuple:
    """What a reading changes about a stored line: speaker, text, hero, channel."""
    return message.speaker_raw, message.text, message.hero, message.channel


def differs(message: Message, fields: dict) -> bool:
    """The best reading would change what's stored."""
    return shown(message) != (fields["speaker_raw"], fields["text"], fields["hero"],
                              fields["channel"])  # fmt: skip
