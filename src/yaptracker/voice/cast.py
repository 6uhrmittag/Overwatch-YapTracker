"""Who sounds like whom (#982): every yapper gets one of the ticked voices and keeps it.

The voice comes from the player's id, so it is the same next week. Within one match two people
don't share a voice while another one is free: the later one takes the next free voice, for
that match only."""

import zlib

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
