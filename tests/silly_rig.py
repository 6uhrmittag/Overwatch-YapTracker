"""What the Silly Lab's tests share (#902): a made-up evening you write line by line, and a
feature opened in the real Live view. Use the fixture `rig` from conftest.py."""

import time
from contextlib import asynccontextmanager

from nicegui.testing import user_simulation

from yaptracker import config, runtime
from yaptracker.familiar import FamiliarFaces
from yaptracker.matches import MatchTracker
from yaptracker.pause import Pause
from yaptracker.silly import _lab, features
from yaptracker.store.repo import Store
from yaptracker.ui import shell

ME, DUO = "NoodleBonk", "SirPeelsALot"


class Rig:
    def __init__(self, monkeypatch) -> None:
        config.save_setup_state("done")
        config.save_identity([ME], [DUO])
        self.store = Store.open()
        self.tracker = MatchTracker(self.store, Pause())
        self.players: dict[str, int] = {}
        monkeypatch.setattr(runtime, "store", self.store)
        monkeypatch.setattr(runtime, "matches", self.tracker)
        monkeypatch.setattr(runtime, "familiar", FamiliarFaces(self.store, config.identity))

    def start(self, map_name="Ilios", mode="QUICK PLAY", ago=300.0) -> int:
        """A match that began `ago` seconds ago and runs now."""
        t, begun = self.tracker, time.time() - ago
        t.session_id = t.session_id or self.store.start_session(begun)
        t.previous_match_id = t.match_id
        t.match_id = self.store.start_match(t.session_id, begun, "heroselect", mode, map_name)
        t.match_started_at, t.match_map, t.match_mode = begun, map_name, mode
        t.match_ended_at = t.match_outcome = None
        t._last_alive = time.time()
        runtime.familiar.match_started(t.match_id)
        return t.match_id

    def end(self, outcome="victory", ago=5.0) -> None:
        t = self.tracker
        t.match_ended_at, t.match_outcome = time.time() - ago, outcome
        self.store.end_match(t.match_id, t.match_ended_at, outcome)

    def say(self, who, text, channel="match", hero=None, ago=10.0, verdict=None) -> int:
        """A line in the running match; hero: a comms wheel line. Returns the message's id."""
        ts = time.time() - ago
        pid = self.players.get(who)
        if pid is None and channel != "system":
            pid = self.players[who] = self.store.add_player(who, ts)
        if verdict:
            self.store.set_verdict(pid, verdict)
        role = {ME: "me", DUO: "crew"}.get(who)
        message = self.store.add_message(
            ts=ts, channel=channel, text=text, speaker_raw=who, match_id=self.tracker.match_id,
            hero=hero, role=role, player_id=pid)  # fmt: skip
        runtime.familiar.heard(pid, self.tracker.match_id)
        return message

    @asynccontextmanager
    async def live(self, *on: str):
        """Live with these features on; user.find(marker="silly-<id>") is the feature's tile."""
        for feature in on:
            _lab.switch(feature, True)
        async with user_simulation(root=shell.root) as user:
            await user.open("/")
            yield user
            assert not config.silly_crashed(), "a feature crashed: see the log above"

    def lab(self, feature_id: str) -> _lab.Lab:
        """The feature's own view of the app, for testing its logic without a page."""
        feature = next(f for f in features() if f.id == feature_id)
        return _lab.Lab(feature, _lab.Moment())
