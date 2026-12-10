"""YAPPED (#705): the ten yapper cards as the show and the share picture print them. Which
card a year gets is decided in yapped.py (docs/yapped.md, section 5); here is what it says."""

from dataclasses import dataclass

from yaptracker import yapped
from yaptracker.yapped import Yapped


@dataclass(frozen=True)
class Card:
    key: str
    emoji: str
    name: str
    roast: str  # may hold {languages_heard} or {played_matches}
    colour: str
    mood: str  # the stage's colours for it (ui/yapped_show.MOODS)

    def says(self, y: Yapped) -> str:
        return self.roast.format(languages_heard=y.languages_heard,
                                 played_matches=y.played_matches)  # fmt: skip


_CARDS = (
    Card("uwu", "\U0001f380", "The UwU Diplomat",
         "Solves every fight with :3. It has never worked.", "#ff8fc7", "pink"),
    Card("gg", "\U0001f3c1", "The gg Speedrunner",
         "glhf, gg, wp, next. A complete emotional journey.", "#7ce38b", "green"),
    Card("hello", "\U0001f44b", "The Hello! Machine",
         "Why write when a wheel can talk for you?", "#00c1ff", "cyan"),
    Card("one_trick", "\U0001f3a0", "The One-Trick Pony",
         "One hero. One love. Zero flexibility.", "#b98cff", "purple"),
    Card("night", "\U0001f989", "The Night Yapper",
         "Peak performance after bedtime.", "#6f7bff", "indigo"),
    Card("translator", "\U0001f30d", "The Translator",
         "Has been confused in {languages_heard} languages.", "#3dd6c3", "cyan"),
    Card("caps", "\U0001f4e2", "THE CAPS LOCK CAPTAIN",
         "EVERY YAP IS AN EMERGENCY.", "#ff5c66", "red"),
    Card("silent", "\U0001f5ff", "The Silent Tank",
         "Says nothing. Judges everything.", "#7d8699", "grey"),
    Card(yapped.CERTIFIED, "\U0001f399️", "The Certified Yapper",
         "No special skill. Just volume.", "#ff9c2a", "orange"),
    Card(yapped.FRESH, "\U0001f423", "The Fresh Spawn",
         "{played_matches} matches. Everybody starts somewhere.", "#ffc83d", "yellow"),
)  # fmt: skip
CARDS = {card.key: card for card in _CARDS}


def of(y: Yapped) -> Card:
    """The year's card."""
    return CARDS[yapped.card(y)]
