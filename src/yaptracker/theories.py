"""Theories (#751): two yappers who answered each other often in one match, as one quiet line.

"Answered" is simple: a typed line right after the other one's, within ANSWER_S seconds, either
way round. Only what the chat shows: the app sees who wrote, never why, so it is always a theory.
Two people arguing count the same as two friends, and the words say neither. Pure counting: no
sticker, note, flag or Report link feeds it, and it reads the same whatever the players' stickers
are (#753). Not you, your crew, system lines or unmatched names (the rule of who_wrote.writers).
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

ANSWER_S = 20.0  # a typed line this soon after the other one's answers it (as YAPPED's hello)
MIN_ANSWERS = 5  # fewer answers: no line at all


@dataclass(frozen=True)
class Theory:
    players: tuple[int, int]  # player ids, the one who wrote first in the match first
    answers: int  # how often one wrote right after the other, both ways counted


def _who(message) -> int | None:
    """The player a typed line counts for; None for you, your crew and unmatched names."""
    if message.player_id is None or message.role in ("me", "crew"):
        return None
    return message.player_id


def find(messages: Sequence) -> Theory | None:
    """One match's lines in time order -> the pair that answered each other most, if at least
    MIN_ANSWERS times; a tie goes to the pair that wrote first. Comms wheel and system lines are
    skipped; your, your crew's and unmatched lines are a line in between, so nobody answers
    across them."""
    first: dict[int, int] = {}  # player -> when they first wrote, in typed lines
    answers: dict[tuple[int, int], int] = {}
    last: tuple[int | None, float] | None = None  # the typed line before: who, when
    for m in messages:
        if m.hero is not None or m.channel == "system":
            continue
        who = _who(m)
        if who is not None:
            first.setdefault(who, len(first))
        before = last[0] if last is not None and m.ts - last[1] <= ANSWER_S else None
        if who is not None and before is not None and before != who:
            pair = (before, who) if first[before] < first[who] else (who, before)
            answers[pair] = answers.get(pair, 0) + 1
        last = (who, m.ts)
    if not answers:
        return None
    pair = min(answers, key=lambda p: (-answers[p], first[p[0]], first[p[1]]))
    return Theory(pair, answers[pair]) if answers[pair] >= MIN_ANSWERS else None


def pieces(theory: Theory, names: Mapping[int, str | None]) -> list[tuple[str, int | None]]:
    """The line after its "Theory" kicker, as (text, player id or None) pieces, so the names
    can be clickable: 'TofuTank and SaltShaker answered each other 9 times. A duo? Or fate.'"""
    a, b = theory.players
    return [(names.get(a) or "?", a), (" and ", None), (names.get(b) or "?", b),
            (f" answered each other {theory.answers} times. A duo? Or fate.", None)]  # fmt: skip
