"""A made-up evening for looking at the Silly Lab (#902) without the game: --dev's pages on a
filled database in a temp folder, with the features you name switched on. Never your own data.

    python tools/silly_demo.py --on egg,snail                  # a match, http://localhost:8080
    python tools/silly_demo.py --on all --scene queue --port 8091 --shot out.png --width 960

Scenes: match (6 minutes in), queue (just over, --result victory|defeat). --shot writes a picture
with Chromium and exits (snap Chromium can't write to /tmp: use a folder under your home).
"""

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

DAY = 86400.0
ME, DUO = "NoodleBonk", "SirPeelsALot"
OLD = [  # (days ago, map, mode, result, [(speaker, channel, text)])
    (20, "Ilios", "QUICK PLAY", "defeat", [(ME, "match", "why is there a well here"),
     ("tortillaTank", "match", "the well is the best player"), (ME, "team", "next time i go mercy"),
     ("Bapricot", "team", "lamp is up")]),
    (12, "King's Row", "UNRANKED", "victory", [(ME, "match", "why is the payload wet"),
     ("gremlin.exe", "match", "gg wp"), (ME, "match", "gg see you at the bus stop"),
     ("tortillaTank", "team", "i am the door")]),
    (5, "Busan", "QUICK PLAY", "victory", [(ME, "team", "omw with snacks"),
     (DUO, "team", "i brought zero snacks"), ("Bapricot", "match", "hola que tal")]),
    (5, "King's Row", "QUICK PLAY", "defeat", [(ME, "match", "there is a bus and i fear it"),
     ("xX_Sn4ck_Xx", "match", "gg")]),
]  # fmt: skip
NOW = [  # (seconds into the match, speaker, channel, hero, text)
    (15, "tortillaTank", "match", None, "WAHOOOO"),
    (40, ME, "match", None, "not the wahoo guy again"),
    (75, "Bapricot", "team", "Ana", "Group up!"),
    (90, "gremlin.exe", "team", "Genji", "I need healing!"),
    (130, "gremlin.exe", "team", None, "sorry the skrungle got me"),
    (190, DUO, "team", None, "can someone go kiriko"),
    (215, "gremlin.exe", "team", "Sombra", "Hello!"),
    (260, ME, "team", None, "swap next round i promise"),
    (285, "xX_Sn4ck_Xx", "match", None, "hola de donde eres"),
    (318, "tortillaTank", "match", None, "anyone wanna group after this?"),
    (338, "Bapricot", "team", "Ana", "Group up!"),
    (350, "tortillaTank", "match", None, "NoodleBonk where are you"),
]
ROLE = {ME: "me", DUO: "crew"}
VERDICT = {"tortillaTank": ("friend", "the wahoo guy, brings maracas"), "Bapricot": ("fun", "")}


def fill(store, now: float, scene: str, result: str) -> None:
    """The evening, straight into the store and the running app's match tracker."""
    from yaptracker import config, runtime
    from yaptracker.familiar import FamiliarFaces
    from yaptracker.matches import MatchTracker
    from yaptracker.pause import Pause

    config.save_setup_state("done")
    config.save_identity([ME], [DUO])
    players: dict[str, int] = {}

    def say(match, ts, who, channel, hero, text):
        if who not in players:
            players[who] = store.add_player(who, ts)
        store.player_seen(players[who], ts)
        store.add_message(ts=ts, channel=channel, text=text, speaker_raw=who, match_id=match,
                          hero=hero, role=ROLE.get(who), player_id=players[who])  # fmt: skip
        return players[who]

    for ago, map_name, mode, outcome, lines in OLD:
        start = now - ago * DAY
        session = store.start_session(start)
        match = store.start_match(session, start, "heroselect", mode, map_name)
        for n, (who, channel, text) in enumerate(lines):
            say(match, start + 60 + 40 * n, who, channel, None, text)
        store.end_match(match, start + 540, outcome)
        store.end_session(session, start + 560)
    for who, (verdict, notes) in VERDICT.items():
        store.set_verdict(players[who], verdict)
        store.set_notes(players[who], notes)
    begun = now - 360
    session = store.start_session(begun - 900)
    before = store.start_match(session, begun - 800, "heroselect", "QUICK PLAY", "Busan")
    say(before, begun - 700, ME, "match", None, "i am the bus now")
    store.end_match(before, begun - 160, "victory")
    match = store.start_match(session, begun, "heroselect", "QUICK PLAY", "King's Row")
    tracker = MatchTracker(store, Pause())
    tracker.session_id, tracker.match_id, tracker.previous_match_id = session, match, before
    tracker.match_started_at, tracker.match_map, tracker.match_mode = (
        begun,
        "King's Row",
        "QUICK PLAY",
    )
    tracker._last_alive = now
    runtime.matches, runtime.familiar = tracker, FamiliarFaces(store, config.identity)
    for at, who, channel, hero, text in NOW:
        runtime.familiar.heard(say(match, begun + at, who, channel, hero, text), match)
    if scene == "queue":
        store.end_match(match, now - 5, result)
        tracker.match_ended_at, tracker.match_outcome = now - 5, result


def shoot(port: int, out: Path, width: int, height: int, view: str) -> None:
    time.sleep(3)
    browser = shutil.which("chromium") or shutil.which("google-chrome")
    out.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        [browser, "--headless=new", "--disable-gpu", "--hide-scrollbars", "--timeout=7000",
         "--virtual-time-budget=6000", f"--window-size={width},{height}", f"--screenshot={out}",
         f"http://127.0.0.1:{port}/?show={view}"], check=False, timeout=90,
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)  # fmt: skip
    print(f"wrote {out}" if out.exists() else "no picture: is the folder under your home?")
    os._exit(0 if out.exists() else 1)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--on", default="", help="feature ids, comma separated, or all")
    parser.add_argument("--scene", choices=["match", "queue"], default="match")
    parser.add_argument("--result", choices=["victory", "defeat"], default="victory")
    parser.add_argument("--view", choices=["live", "settings"], default="live")
    parser.add_argument("--port", type=int, default=8080)
    parser.add_argument("--shot", type=Path)
    parser.add_argument("--width", type=int, default=1500)
    parser.add_argument("--height", type=int, default=950)
    args = parser.parse_args()
    data = tempfile.mkdtemp(prefix="silly-demo-")
    os.environ["XDG_DATA_HOME"] = os.environ["LOCALAPPDATA"] = data  # before any path is read

    from nicegui import app as nicegui_app
    from nicegui import ui

    from yaptracker import config, demo, runtime, silly
    from yaptracker.app import run_options
    from yaptracker.store.repo import Store
    from yaptracker.ui import shell

    demo.ENABLED = True
    runtime.store = Store.open()
    fill(runtime.store, time.time(), args.scene, args.result)
    known = {f.id for f in silly.features()}
    wanted = known if args.on == "all" else {n for n in args.on.split(",") if n}
    if wanted - known:
        sys.exit(f"no such feature: {', '.join(sorted(wanted - known))}")
    for name in wanted:
        config.save_silly(name, True)

    def page() -> None:
        shell.root()
        view = ui.context.client.request.query_params.get("show", "live")
        if view != "live":
            ui.context.client.yt_show(view)

    shell.register_static_files()
    if args.shot:
        shot = args.shot.resolve()
        nicegui_app.on_startup(lambda: threading.Thread(
            target=shoot, args=(args.port, shot, args.width, args.height, args.view),
            daemon=True).start())  # fmt: skip
    ui.run(page, host="0.0.0.0", port=args.port, show=False,
           **{**run_options(True), "reload": False})  # fmt: skip


if __name__ in {"__main__", "__mp_main__"}:
    main()
