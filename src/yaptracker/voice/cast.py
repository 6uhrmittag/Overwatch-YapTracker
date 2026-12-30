"""Who sounds like whom (#982): every yapper gets one of the ticked voices and keeps it.

The voice comes from the player's id, so it is the same next week. Within one match two people
don't share a voice while another one is free: the later one takes the next free voice, for
that match only.

One person has one voice for a whole match (#1077): the name, every line, every hero. `Match`
holds who is who in one match and what each one was dealt, from their first spoken line on."""

import zlib
from dataclasses import dataclass, field

SPREAD = 2654435761  # Knuth's: neighbouring ids land on voices far apart


def key_of(player_id: int | None, speaker: str | None) -> int:
    """What a voice hangs on: the player, or the name as read when no player is known."""
    if player_id is not None:
        return player_id
    return (1 << 40) + zlib.crc32((speaker or "").strip().lower().encode("utf-8"))


def own_voice(key: int, ticked: tuple[int, ...]) -> int:
    """The voice this yapper has whenever nobody else in the match took it first."""
    return ticked[(key * SPREAD % 2**32) % len(ticked)]


class Cast:
    """One match's voices."""

    def __init__(self) -> None:
        self._given: dict[int, int] = {}

    def voice(self, key: int, ticked: tuple[int, ...], picked: int | None = None) -> int:
        """`picked`: the voice chosen for this yapper on their profile. It always wins, ticked
        or not, and the others in the match keep away from it while they can."""
        if picked is not None:
            self._given[key] = picked
            return picked
        given = self._given.get(key)
        if given in ticked:
            return given
        want = own_voice(key, ticked)
        taken = {voice for other, voice in self._given.items() if other != key}
        if want in taken:
            at = ticked.index(want)
            free = [v for v in ticked[at:] + ticked[:at] if v not in taken]
            if free:
                want = free[0]
        self._given[key] = want
        return want


@dataclass
class Part:
    """One person in one match: who they are, and the voice they were dealt. `pc`: the PC's
    voice, theirs or the backup behind an online one; the online voice is the match's
    `online` cast's."""

    key: int  # what their voices hang on: as they were first seen
    ids: set[int] = field(default_factory=set)  # the players their lines were stored with
    names: set[str] = field(default_factory=set)  # their name as read, cleaned and casefolded
    pc: int | None = None  # None: nothing dealt yet (no line of theirs was spoken)
    kind: str = ""  # "picked" on the profile, "hero" (a character), "": one of the ticked
    fallen: str = ""  # why the backup speaks for the rest of the match ("": it doesn't)
    failed: bool = False  # their last line's online voice failed: the PC's voice spoke it
    last: tuple | None = None  # the voice that spoke their last line
    heard: set[tuple] = field(default_factory=set)  # every voice that spoke for them


class Match:
    """One match's people and voices."""

    def __init__(self) -> None:
        self.pc, self.online = Cast(), Cast()
        self._parts: list[Part] = []

    def part(self, player_id: int | None, speaker: str | None) -> Part:
        """Whose line this is. The player's id first, then the name as read, then a name one
        slip of the reading away (as for speakers, #23) when that can only be one person: two
        people with similar names stay two when the store knows them as two players, or when
        more than one is that close."""
        from yaptracker.identity import MATCH, clean  # identity imports the parser: not on top
        from yaptracker.players import similarity

        name = clean(speaker or "").casefold()
        found = None
        if player_id is not None:
            found = next((part for part in self._parts if player_id in part.ids), None)
        if found is None:
            found = next((part for part in self._parts if name in part.names), None)
        if found is None and name:
            near = [
                part for part in self._parts
                if (player_id is None or not part.ids)  # two players are two people
                and any(similarity(name, other) >= MATCH for other in part.names)
            ]  # fmt: skip
            if len(near) == 1:
                found = near[0]
        if found is None:
            found = Part(key_of(player_id, speaker))
            self._parts.append(found)
        if player_id is not None:
            found.ids.add(player_id)
        found.names.add(name)
        return found

    @property
    def heard(self) -> int:
        """How many people a voice spoke for."""
        return sum(1 for part in self._parts if part.heard)

    @property
    def changed(self) -> int:
        """How many of them were heard in more than one voice."""
        return sum(1 for part in self._parts if len(part.heard) > 1)
