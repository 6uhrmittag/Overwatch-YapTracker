"""A made-up evening for looking at the Silly Lab (#902) without the game: --dev's pages on a
filled database in a temp folder, with the features you name switched on. Never your own data.

    python tools/silly_demo.py --on egg,snail                  # a match, http://localhost:8080
    python tools/silly_demo.py --on all --scene queue --shot out.png --width 1500,960

Scenes: match (6 minutes in), queue (just over, --result victory|defeat). --shot takes
pictures from WSL with Windows' Edge and exits.
"""

import argparse
import asyncio
import contextlib
import json
import os
import socket
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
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
    from yaptracker import config, days, runtime
    from yaptracker.familiar import FamiliarFaces
    from yaptracker.matches import MatchTracker
    from yaptracker.pause import Pause
    from yaptracker.silly import _files, slug

    config.save_setup_state("done")
    config.save_identity([ME], [DUO])
    config.save_yapped_seen(time.localtime(now).tm_year)  # its banner isn't what we look at
    players: dict[str, int] = {}

    def say(match, ts, who, channel, hero, text):
        if who not in players:
            players[who] = store.add_player(who, ts)
        store.player_seen(players[who], ts)
        store.add_message(ts=ts, channel=channel, text=text, speaker_raw=who, match_id=match,
                          hero=hero, role=ROLE.get(who), player_id=players[who])  # fmt: skip
        return players[who]

    diary = []  # the slug's older pages, for her tab (#970)
    for ago, map_name, mode, outcome, lines in OLD:
        start = now - ago * DAY
        session = store.start_session(start)
        match = store.start_match(session, start, "heroselect", mode, map_name)
        mine = [text for who, _, text in lines if who in ROLE]
        diary.append({"match": match, "day": days.day_of(start), "at": start + 560,
                      "text": slug.house(match, map_name, 9, mine), "asked": False})  # fmt: skip
        for n, (who, channel, text) in enumerate(lines):
            say(match, start + 60 + 40 * n, who, channel, None, text)
        store.end_match(match, start + 540, outcome)
        store.end_session(session, start + 560)
    _files.save("slug", {"pages": diary})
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


EDGE = "/mnt/c/Program Files (x86)/Microsoft/Edge/Application/msedge.exe"
CHAT = """(() => { const at = q => { const r = document.querySelector(q)?.getBoundingClientRect();
  return r && [r.x, r.y, r.width, r.height].map(Math.round).join(' '); };
  const lab = document.querySelector('.yt-lab'), chat = at('.yt-card--chat');
  const found = {width: innerWidth, chat, lab: at('.yt-lab'),
                 sideways: document.body.scrollWidth > innerWidth};
  if (lab) { const was = lab.style.display; lab.style.display = 'none';
             found.chat_moves = at('.yt-card--chat') !== chat; lab.style.display = was; }
  return found; })()"""


def windows(*command: str) -> str:
    return subprocess.run(command, capture_output=True, text=True, check=True,
                          cwd="/mnt/c").stdout.strip()  # fmt: skip


def picture(port: int, out: Path, width: int, args: argparse.Namespace) -> None:
    """One picture with Windows' Edge from WSL, in a throwaway profile: it reaches localhost, and
    no Linux browser is needed."""
    path = out.with_name(f"{out.stem}-{width}.png")
    path.unlink(missing_ok=True)
    temp = Path(windows("wslpath", "-u", windows("cmd.exe", "/c", "echo %TEMP%")))
    with tempfile.TemporaryDirectory(dir=temp, prefix="silly-demo-",
                                     ignore_cleanup_errors=True) as profile:  # fmt: skip
        shot = Path(profile) / "shot.png"
        subprocess.run(
            [EDGE, "--headless=new", "--disable-gpu", "--no-first-run", "--hide-scrollbars",
             f"--user-data-dir={windows('wslpath', '-w', profile)}",
             f"--window-size={width},{args.height}",
             f"--screenshot={windows('wslpath', '-w', profile)}\\shot.png",
             f"http://localhost:{port}/?show={args.view}"], timeout=30, check=False,
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, cwd="/mnt/c")  # fmt: skip
        if shot.exists():
            path.write_bytes(shot.read_bytes())
    print(f"wrote {path}" if path.exists() else f"no picture at {width} px", flush=True)


def shoot(args: argparse.Namespace) -> None:
    """The server as a child, one picture per width at the same time (out-960.png), and from the
    page itself where the chat card is: the same with and without features."""
    with socket.socket() as free:
        free.bind(("", 0))
        port = free.getsockname()[1]
    args.shot = args.shot.resolve()
    args.shot.parent.mkdir(parents=True, exist_ok=True)
    server = subprocess.Popen(
        [sys.executable, __file__, "--on", args.on, "--scene", args.scene, "--result",
         args.result, "--port", str(port), "--measure", "--wait", str(args.wait),
         "--tiktok", args.tiktok,
         "--drafts", str(args.drafts),
         "--click", args.click])  # fmt: skip
    try:
        for _ in range(100 + 900 * args.drafts):  # drafts are made before it listens
            with contextlib.suppress(OSError), socket.create_connection(("127.0.0.1", port), 1):
                break
            time.sleep(0.2)
        with ThreadPoolExecutor() as pool:
            list(pool.map(lambda w: picture(port, args.shot, int(w), args), args.width.split(",")))
    finally:
        server.terminate()
        server.wait(10)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--on", default="", help="feature ids, comma separated, or all")
    parser.add_argument("--tiktok", default="", help="TikTok Lab idea ids, or all (#1064)")
    parser.add_argument("--scene", choices=["match", "queue"], default="match")
    parser.add_argument("--result", choices=["victory", "defeat"], default="victory")
    parser.add_argument(
        "--view",
        default="live",
        help="live, settings, a lab tab (lab-slug), clip or clip-voice (the dialog)",
    )
    parser.add_argument("--port", type=int, default=8080)
    parser.add_argument("--shot", type=Path)
    parser.add_argument("--width", default="1500", help="one or more, comma separated")
    parser.add_argument("--wait", type=float, default=4.0, help="seconds before a picture")
    parser.add_argument(
        "--drafts",
        type=int,
        default=0,
        help="make a draft for the first N TikTok ideas before the page",
    )
    parser.add_argument("--click", default="", help="a CSS selector to click before the picture")
    parser.add_argument("--measure", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--height", type=int, default=950)
    args = parser.parse_args()
    if args.shot:
        shoot(args)
        return
    data = tempfile.mkdtemp(prefix="silly-demo-")
    os.environ["XDG_DATA_HOME"] = os.environ["LOCALAPPDATA"] = data  # before any path is read

    from fastapi import Response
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
    from yaptracker import tiktok_lab
    from yaptracker.tiktok_lab import _state as tiktok_state

    for idea in tiktok_lab.ideas():
        if args.tiktok == "all" or idea.id in args.tiktok.split(","):
            tiktok_state.switch(idea.id, True)
    if args.drafts:  # the tab with drafts in it: made here, before the page is served
        sys.path.insert(0, str(Path(__file__).parent))
        from tiktok_lab_demo import Piped

        from yaptracker.tiktok_lab import _make, _night

        for idea in tiktok_state.active()[: args.drafts]:
            _make.make(idea, _night.Night(_night.today(time.time())), opener=Piped)
    if args.tiktok:  # a made-up logo in the video-art folder: the tab's Logo switch shows
        from PIL import Image, ImageDraw

        from yaptracker import video_art

        mark = Image.new("RGBA", (440, 230), (0, 0, 0, 0))
        ImageDraw.Draw(mark).ellipse((120, 15, 320, 215), fill="#ffb000")
        mark.save(video_art.ensure() / "logo.png")

    def page() -> None:
        shell.root()
        view = ui.context.client.request.query_params.get("show", "live")
        if view in ("clip", "clip-voice"):  # the yap clip dialog over the newest match's lines
            from yaptracker.ui import clip_dialog

            if view == "clip-voice":  # as on a PC with the voice downloaded, Voice on
                clip_dialog.no_voice = clip_dialog.pc_voice = lambda: ""
                config.save_clip_choices({**config.clip_choices(), "voice": True})
            lines = runtime.store.messages_after(None, 400)[-6:]
            clip_dialog.clip_dialog(lines, None)
        elif view != "live":
            ui.context.client.yt_show(view)
        if args.measure:
            client = ui.context.client

            async def measure() -> None:
                print("measured", await client.run_javascript(CHAT, timeout=15), flush=True)
                if args.click:
                    await client.run_javascript(
                        f"document.querySelector({json.dumps(args.click)}).click()", timeout=15
                    )

            # Edge takes its picture once the page has loaded: this picture loads late on purpose
            ui.add_body_html('<img src="/slow.svg" alt="" style="position:absolute;width:0">')
            ui.timer(args.wait / 2, measure, once=True)

    @nicegui_app.get("/slow.svg")
    async def slow() -> Response:
        await asyncio.sleep(args.wait)
        return Response('<svg xmlns="http://www.w3.org/2000/svg"/>', media_type="image/svg+xml")

    shell.register_static_files()
    ui.run(page, host="0.0.0.0", port=args.port, show=False,
           **{**run_options(True), "reload": False})  # fmt: skip


if __name__ in {"__main__", "__mp_main__"}:
    main()
