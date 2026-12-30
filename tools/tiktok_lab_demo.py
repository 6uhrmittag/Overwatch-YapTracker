"""Stills and whole videos of the TikTok Lab's ideas (#1064), without the app's window.

    python tools/tiktok_lab_demo.py --idea slug --stills out/        # 4 stills, made-up chat
    python tools/tiktok_lab_demo.py --idea slug --video out.mp4      # a video of made-up chat
    python tools/tiktok_lab_demo.py --idea slug --video out.mp4 --data COPY --day 2026-12-28
    python tools/tiktok_lab_demo.py --idea slug --stills out/ --boxes   # she acts: made-up clips

`--data` is a COPY of a data folder (yaptracker.db, config.json, silly/, video-art/ with the
user's own clips of the slug), never the live one. `--boxes` puts clips of coloured boxes into
the made-up evening's folder: a still of a real clip never goes to GitHub.
A video needs Windows' encoder: from WSL the frames are piped to a Windows Python that runs
mf_writer.py (stdlib only). `--voice` is the unpacked voice model's folder; without it the video
has music and text only. Neither stills of real chat nor such videos ever go to GitHub.
No video and no voice while Overwatch runs; four stills are light enough.
"""

import argparse
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

ME, DUO, OTHER = "NoodleBonk", "SirPeelsALot", "tortillaTank"
ROLE = {ME: "me", DUO: "crew"}
EVENING = (  # map, then (who, text): all made up
    ("Ilios", ((ME, "is the bridge supposed to do that"), (OTHER, "soup is a drink, discuss"),
               (DUO, "i think the bridge is shy"))),
    ("Rialto", ((ME, "who put a boat here"), (DUO, "it was me, i put the boat"),
                (ME, "helloooo beautiful peopleeeee"))),
    ("Havana", ((DUO, "winner buys soup"), (ME, "i want soup now"), (OTHER, "brb cat on keyboard"),
                (ME, "aaaaaaaah"), (ME, "(╯°□°)╯︵ ┻━┻"))),
    ("Midtown", ((ME, "nice hat"), (DUO, "ty i grew it myself"), (OTHER, "wild hat honestly"))),
    ("Busan", ((ME, "i am the bus now"), (DUO, "beep beep :3"))),
)  # fmt: skip
PAGES = (
    'dear diary. the big one typed "is the bridge supposed to do that". i checked. the bridge '
    "is the table leg. it does nothing. i ate a leaf.",
    'dear diary. the big one typed "helloooo beautiful peopleeeee". that is a very long word '
    "for a small mouth. i hid in a shoe and ate the lace.",
    'dear diary. the other big one typed "winner buys soup". i do not know what a winner is. '
    "but i want the soup.",
)


def game_runs() -> bool:
    try:
        out = subprocess.run(["tasklist.exe"], capture_output=True, text=True, timeout=20).stdout
    except (OSError, subprocess.TimeoutExpired):
        return False
    return "overwatch.exe" in out.lower()


def made_up(now: float) -> str:
    """A made-up evening in the (temporary) data folder; its day."""
    from yaptracker import config, days
    from yaptracker.silly import _files
    from yaptracker.store.repo import Store

    config.save_setup_state("done")
    config.save_identity([ME], [DUO])
    store, players, pages = Store.open(), {}, []
    session = store.start_session(now - 4000)
    for n, (place, lines) in enumerate(EVENING):
        start = now - 3600 + n * 660
        match = store.start_match(session, start, "heroselect", "QUICK PLAY", place)
        for k, (who, text) in enumerate(lines):
            if who not in players:
                players[who] = store.add_player(who, start)
            late = 70 if k and place == "Midtown" else 0  # an answer that took its time
            store.add_message(ts=start + 60 + 25 * k + late, channel="match", text=text,
                              speaker_raw=who,
                              match_id=match, hero=None, role=ROLE.get(who),
                              player_id=players[who])  # fmt: skip
        for k, (who, hero) in enumerate(((ME, "Lúcio"), (DUO, "Mercy"), (OTHER, "Reinhardt"))):
            store.add_message(ts=start + 20 + k, channel="team", text="Group up with me!",
                              speaker_raw=who, match_id=match, hero=hero, role=ROLE.get(who),
                              player_id=players.setdefault(who, store.add_player(who, start))
                              if who not in players else players[who])  # fmt: skip
        store.end_match(match, start + 600, "victory")
        if n < len(PAGES):
            pages.append({"match": match, "day": days.day_of(start), "at": start + 610,
                          "text": PAGES[n], "asked": True})  # fmt: skip
    old = [{"match": -k, "day": "2026-01-01", "at": 1000.0 + k, "text": "dear diary. moss.",
            "asked": False} for k in range(1, 12)]  # fmt: skip
    _files.save("slug", {"pages": [*old, *pages]})
    store.close()
    return days.day_of(now - 3600)


def boxes(folder: Path) -> None:
    """Clips for the slug (#1116) as nobody would keep them: the drawn stage, and a coloured
    box that jumps on it. Still at the start and the end, as the real ones."""
    import json

    from yaptracker.tiktok_lab.slug import stage_picture

    folder.mkdir(parents=True, exist_ok=True)
    stage, entries = stage_picture(), []
    for name, colour, words in (("leaf", "#ff9c00", ["leaf"]), ("shoe", "#4aa3ff", ["hid", "ate"]),
                                ("soup", "#e0457b", ["soup"])):  # fmt: skip
        pictures = []
        for n in range(48):
            picture = stage.copy()
            picture.paste("#ffffff", (4 * n, 1276, 4 * n + 4, 1280))  # WebP joins equal frames
            if 5 <= n < 43:
                x, y = 60 + 12 * n, 860 - round(150 * abs((n - 5) % 19 - 9.5) / 9.5)
                picture.paste(colour, (x, y, x + 110, y + 110))
            pictures.append(picture)
        pictures[0].save(folder / f"{name}.webp", save_all=True, append_images=pictures[1:],
                         duration=42, quality=80, method=0)  # fmt: skip
        entries.append({"file": f"{name}.webp", "mood": "box", "words": words, "at": 1.0,
                        "top": 1060, "over_paper": False})  # fmt: skip
    listed = {"size": [*stage.size], "fps": 24, "clips": entries}
    (folder / "clips.json").write_text(json.dumps(listed), encoding="utf-8")


def tones(jobs):
    """Instead of a voice: only the lengths matter for a still."""
    import numpy as np

    return [np.zeros(int((0.35 + 0.065 * len(text)) * 44_100), np.float32) + 1e-4
            for text, _voice, _lang in jobs]  # fmt: skip


class Piped:
    """Windows' encoder from WSL: frames and sound go down a pipe to tools/mf_encode.py."""

    def __init__(self, path, width, height, fps, bitrate, sound=False):
        def win(p) -> str:
            return subprocess.run(["wslpath", "-w", str(p)], capture_output=True, text=True,
                                  check=True).stdout.strip()  # fmt: skip

        self._child = subprocess.Popen(
            ["py.exe", "-3.12", win(ROOT / "tools" / "mf_encode.py"),
             win(ROOT / "src" / "yaptracker"), win(path),
             str(width), str(height), str(fps), str(bitrate), str(int(sound))],
            stdin=subprocess.PIPE, cwd="/mnt/c")  # fmt: skip

    def write(self, frame):
        self._child.stdin.write(frame)

    def sound(self, pcm):
        self._child.stdin.write(pcm)

    def close(self):
        self._child.stdin.close()
        if self._child.wait(300):
            raise OSError("the Windows encoder failed")

    abandon = close


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--idea", required=True)
    parser.add_argument("--stills", type=Path, help="a folder for 4 PNGs")
    parser.add_argument("--video", type=Path, help="the MP4 to write")
    parser.add_argument("--data", type=Path, help="a COPY of a data folder; default: made-up chat")
    parser.add_argument("--day", help="with --data: the evening, e.g. 2026-12-28")
    parser.add_argument("--voice", type=Path, help="the unpacked voice model's folder")
    parser.add_argument("--pick", type=int, default=0)
    parser.add_argument("--sound", default="all", choices=["all", "voice", "none"])
    parser.add_argument("--logo", type=Path, help="a picture to stand in as the user's logo")
    parser.add_argument("--names", default="hidden", choices=["hidden", "names", "heroes"])
    parser.add_argument("--boxes", action="store_true", help="made-up clips for the slug")
    args = parser.parse_args()
    if (args.video or args.voice) and game_runs():
        sys.exit("Overwatch runs: no video and no voice now. Four stills are fine.")
    if args.data and "AppData" in str(args.data.resolve()):
        sys.exit("--data must be a copy, never the live data folder.")
    scratch = tempfile.mkdtemp(prefix="tiktok-lab-demo-", dir=Path.home())
    home = args.data.resolve() if args.data else Path(scratch)
    os.environ["XDG_DATA_HOME"] = os.environ["LOCALAPPDATA"] = str(home)
    from yaptracker import paths

    if args.data:  # the copy is the data folder itself
        paths.data_dir = lambda: home
    from yaptracker import tiktok_lab
    from yaptracker.tiktok_lab import _make, _voice
    from yaptracker.tiktok_lab._night import Night

    day = args.day or made_up(time.time())
    if args.logo:
        if args.data:  # a copy has the user's own logo in it: that one is used, and kept
            sys.exit("--logo is for the made-up evening only; a data copy brings its own.")
        from yaptracker import video_art

        (video_art.ensure() / "logo.png").write_bytes(args.logo.read_bytes())
    if args.boxes:
        if args.data:
            sys.exit("--boxes is for the made-up evening only; a data copy brings its own clips.")
        from yaptracker.tiktok_lab import _clips

        boxes(_clips.folder())
    idea = next((i for i in tiktok_lab.ideas() if i.id == args.idea), None)
    if idea is None:
        sys.exit(f"no such idea: {args.idea} (there are: {[i.id for i in tiktok_lab.ideas()]})")
    night = Night(day, names=args.names)

    def speak(jobs):
        if args.voice:
            return _voice.make(jobs, folder=args.voice)
        return tones(jobs) if args.stills else None

    if args.stills:
        plan = idea.plan(night, args.pick)
        if plan is None:
            sys.exit(idea.nothing)
        film = plan.film(_make.takes(plan, args.sound, speak))
        logos = _make.own_logos()
        inner = _make.Opened(film.frames, plan.hook, logos) if any(logos) else film.frames
        frames = _make.Footed(inner, voiced=True, acted=bool(film.ai_credit))
        args.stills.mkdir(parents=True, exist_ok=True)
        spots = [0, frames.frames // 3, frames.frames * 2 // 3, frames.frames - 1]
        for n, act in enumerate(getattr(film.frames, "acts", ())[:2], 1):  # the slug acts there
            spots[n] = act.first + act.frames // 2 + frames.frames - film.frames.frames
        for n, frame in enumerate(spots, 1):
            out = args.stills / f"{idea.id}-{n}.png"
            frames.image(frame).reduce(2).save(out)
            print(f"wrote {out} (second {frame / 30:.1f} of {frames.seconds:.1f})")
    if args.video:
        root = Path(scratch) / "drafts"
        opener = Piped if sys.platform != "win32" else _make.windows_writer
        draft = _make.make(idea, night, args.pick, args.sound, root=root, speak=speak,
                           opener=opener)  # fmt: skip
        if draft is None:
            sys.exit(idea.nothing)
        args.video.parent.mkdir(parents=True, exist_ok=True)
        args.video.write_bytes(draft.video.read_bytes())
        print(f"wrote {args.video}: {draft.seconds} s, voice: {draft.voiced}")


if __name__ == "__main__":
    main()
