"""Voice fits the hero (#1033, #1050): a yapper whose hero is known speaks as the character of
the hero's kind (voice/characters.py). Its own switch, off by default.

A hero is known from the chat the app reads anyway: a callout ("Name (Hero): Group up!") and
Overwatch's own "Name switched to Hero (was Other)." Nothing else is looked at.

One small table, a hero to a kind of character: armored, robot, soldier, ghostly, healer, small
and quick, pilot. A hero it doesn't name (also every new one) keeps the normal voice. The
characters are our own: none imitates a hero's voice, and none carries a hero's name.
"""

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


def character(hero: str | None) -> int | None:
    """The character for this hero, or None: the normal voice."""
    return CHARACTER.get(hero) if hero else None


class Heroes:
    """Who plays what in the match that runs, from the lines as they are stored.

    A voice changes at most once per hero switch: Overwatch's own switch line counts at once,
    a callout that names another hero than the one known only when a second callout says so
    too (one misread hero name changes nothing)."""

    def __init__(self) -> None:
        self._match: int | None = None
        self._known: dict[str, tuple[str, float]] = {}  # name -> (hero, the line's time)
        self._doubt: dict[str, str] = {}  # name -> a hero one callout named, against the known

    def note(self, message) -> None:
        """Every new stored line passes here."""
        if message.match_id != self._match:
            self._match, self._known, self._doubt = message.match_id, {}, {}
        if message.hero:
            hero = game_lists.hero(message.hero)
            if hero and message.speaker_raw:
                self._seen(message.speaker_raw, hero, message.ts, sure=False)
        elif message.channel == "system":
            switch = hero_switches.find(message.text or "")
            if switch is not None:
                self._seen(switch.name, switch.to, message.ts, sure=True)

    def hero(self, speaker: str | None) -> str | None:
        found = self._known.get(self._key(speaker or ""))
        return found[0] if found else None

    def _key(self, name: str) -> str:
        """The name as known here, a slip of the reading allowed as for speakers (#23)."""
        from yaptracker.identity import MATCH, clean  # identity imports the parser: not on top
        from yaptracker.players import similarity

        read = clean(name).casefold()
        if read in self._known:
            return read
        for known in self._known:
            if similarity(read, known) >= MATCH:
                return known
        return read

    def _seen(self, name: str, hero: str, ts: float, sure: bool) -> None:
        key = self._key(name)
        known = self._known.get(key)
        if known is not None and ts < known[1]:
            return  # a line read late (the tidy-up): what came after it counts
        if known is None or sure or hero in (known[0], self._doubt.get(key)):
            self._known[key] = (hero, ts)
            self._doubt.pop(key, None)
        else:
            self._doubt[key] = hero
