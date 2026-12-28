"""Voice fits the hero (#1033, #1050): a yapper whose hero is known speaks as the character of
the hero's kind (voice/characters.py). Its own switch, off by default.

A hero is known from the chat the app reads anyway: a callout ("Name (Hero): Group up!") and
Overwatch's own "Name switched to Hero (was Other)." Nothing else is looked at.

One small table, a hero to a kind of character: armored, robot, soldier, ghostly, healer, small
and quick, pilot. A hero it doesn't name (also every new one) keeps the normal voice. The
characters are our own: none imitates a hero's voice, and none carries a hero's name.
"""

from collections import OrderedDict

from yaptracker import game_lists, hero_switches

KNIGHT, GREMLIN, MACHINE, SOLDIER, GHOST, PILOT, HEALER = 10, 11, 12, 13, 14, 15, 16
# Easy to change: a hero is a name in one of these lines, written as in game_lists.json.
_KINDS = {
    KNIGHT: "Reinhardt|Brigitte|Doomfist|Mauga|Roadhog|Junker Queen|Zarya|Winston|Hazard",
    MACHINE: "Bastion|Orisa|Zenyatta|Ramattra|Echo",
    SOLDIER: "Soldier: 76|Cassidy|Ashe|Baptiste|Sojourn|Ana|Torbjörn",
    GHOST: "Reaper|Moira|Sombra|Widowmaker|Sigma",
    HEALER: "Mercy|Lifeweaver|Illari|Kiriko",
    GREMLIN: "Tracer|Lúcio|Junkrat|Wrecking Ball|Venture|Juno|Jetpack Cat",
    PILOT: "D.Va|Pharah",
}
CHARACTER = {hero: voice for voice, heroes in _KINDS.items() for hero in heroes.split("|")}
USED = tuple(_KINDS)  # the characters a hero can bring: their common phrases are made ahead
MATCHES = 4  # kept apart: a line of the match before, read late, changes nothing in this one


def character(hero: str | None) -> int | None:
    """The character for this hero, or None: the normal voice."""
    return CHARACTER.get(hero) if hero else None


class Heroes:
    """Who plays what, match by match, from the lines as they are stored.

    A voice changes at most once per hero switch: Overwatch's own switch line counts at once,
    a callout that names another hero than the one known only when a second callout says so
    too (one misread hero name changes nothing)."""

    def __init__(self) -> None:
        # match -> ({name: (hero, the line's time)}, {name: a hero one callout named, against
        # the known one})
        self._matches: OrderedDict[int | None, tuple[dict, dict]] = OrderedDict()

    def note(self, message) -> None:
        """Every new stored line passes here."""
        if message.hero:
            hero = game_lists.hero(message.hero)
            if hero and message.speaker_raw:
                self._seen(message.match_id, message.speaker_raw, hero, message.ts, sure=False)
        elif message.channel == "system":
            switch = hero_switches.find(message.text or "")
            if switch is not None:
                self._seen(message.match_id, switch.name, switch.to, message.ts, sure=True)

    def hero(self, speaker: str | None, match_id: int | None) -> str | None:
        """What this speaker plays in that match, as far as the chat said."""
        known = self._matches.get(match_id, ({}, {}))[0]
        found = known.get(self._key(known, speaker or ""))
        return found[0] if found else None

    @staticmethod
    def _key(known: dict, name: str) -> str:
        """The name as known in that match, a slip of the reading allowed as for speakers
        (#23)."""
        from yaptracker.identity import MATCH, clean  # identity imports the parser: not on top
        from yaptracker.players import similarity

        read = clean(name).casefold()
        if read in known:
            return read
        for other in known:
            if similarity(read, other) >= MATCH:
                return other
        return read

    def _seen(self, match_id: int | None, name: str, hero: str, ts: float, sure: bool) -> None:
        if match_id not in self._matches:
            self._matches[match_id] = ({}, {})
            while len(self._matches) > MATCHES:
                self._matches.popitem(last=False)
        known, doubt = self._matches[match_id]
        key = self._key(known, name)
        last = known.get(key)
        if last is not None and ts < last[1]:
            return  # a line read late (the tidy-up): what came after it counts
        if last is None or sure or hero in (last[0], doubt.get(key)):
            known[key] = (hero, ts)
            doubt.pop(key, None)
        else:
            doubt[key] = hero
