"""The post kit (#792): a clip's own folder with the video, a cover, a caption and sound ideas.

The folder name is the date, the time and the mood: never chat text or a player's name, because
the folder sits in Videos where anyone looking over a shoulder sees it. Opening TikTok's upload
page in the browser is the only web thing here; the app itself sends nothing.
"""

import shutil
import subprocess
import sys
import time
import webbrowser
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

from yaptracker import paths, tiktok
from yaptracker.clip import HEIGHT, WIDTH, Frames
from yaptracker.clip_video import Opener, VideoUnavailable, windows_writer, write_mp4

TIKTOK_UPLOAD = "https://www.tiktok.com/tiktokstudio/upload"


@dataclass(frozen=True)
class Part:
    video: Path
    cover: Path
    caption: str


@dataclass(frozen=True)
class Kit:
    folder: Path
    video: Path
    cover: Path
    caption_file: Path
    sounds_file: Path
    caption: str
    parts: tuple[Part, ...] = ()  # empty for one video; else every part, part 1 first
    voiced: bool = False  # a voice sounds in it (#1133): the done screen reminds of TikTok's label

    @property
    def videos(self) -> tuple[Part, ...]:
        """Every video of the kit: the parts, or the one video."""
        return self.parts or (Part(self.video, self.cover, self.caption),)


def _new_folder(root: Path, mood: str, now: float) -> Path:
    stamp = time.localtime(now)
    base = f"{time.strftime('%Y-%m-%d', stamp)}_{mood}-{time.strftime('%H%M%S', stamp)}"
    root.mkdir(parents=True, exist_ok=True)
    folder, n = root / base, 1
    while True:
        try:
            folder.mkdir()
            return folder
        except FileExistsError:
            n += 1
            folder = root / f"{base}-{n}"


def export(
    clip: Frames,
    mood: str,
    heroes=(),
    pick: int = 0,
    root: Path | None = None,
    now: float | None = None,
    opener: Opener = windows_writer,
    progress: Callable[[int], None] | None = None,
    sound: bytes | None = None,
) -> Kit:
    """Write the clip's folder. A failed video leaves no empty folder behind. `sound`
    (#1133): its sound track, as `write_mp4` takes it."""
    return _export([clip], mood, heroes, pick, root, now, opener, progress, [sound])


def export_parts(
    clips: Sequence[Frames],
    mood: str,
    heroes=(),
    pick: int = 0,
    root: Path | None = None,
    now: float | None = None,
    opener: Opener = windows_writer,
    progress: Callable[[int], None] | None = None,
    sounds: Sequence[bytes | None] | None = None,
) -> Kit:
    """One folder, part-1.mp4, part-1.jpg, ...; `progress` counts frames over all parts.
    `sounds`: a sound track for each part, or None."""
    if not clips:
        raise ValueError("A kit needs at least one clip.")
    return _export(list(clips), mood, heroes, pick, root, now, opener, progress, sounds)


def _export(clips, mood, heroes, pick, root, now, opener, progress, sounds=None) -> Kit:
    total = len(clips)
    sounds = list(sounds) if sounds else [None] * total
    folder = _new_folder(root or paths.videos_dir(), mood, time.time() if now is None else now)
    if total == 1:
        names = [("video.mp4", "cover.jpg")]
        captions = [tiktok.caption_text(mood, heroes, pick)]
        text = captions[0]
    else:
        names = [(f"part-{n}.mp4", f"part-{n}.jpg") for n in range(1, total + 1)]
        captions = [tiktok.caption_text(mood, heroes, pick, part=(n, total))
                    for n in range(1, total + 1)]  # fmt: skip
        text = "\n".join(f"--- Part {n}/{total} ---\n{c}" for n, c in enumerate(captions, 1))
    parts = tuple(
        Part(folder / v, folder / c, cap) for (v, c), cap in zip(names, captions, strict=True)
    )
    kit = Kit(folder, parts[0].video, parts[0].cover, folder / "caption.txt",
              folder / "sounds.txt", captions[0], parts if total > 1 else (),
              any(sound is not None for sound in sounds))  # fmt: skip
    try:
        done = 0
        for clip, part, sound in zip(clips, parts, sounds, strict=True):
            heard = None if progress is None else (lambda n, base=done: progress(base + n))
            write_mp4(part.video, clip.bgrx(), WIDTH, HEIGHT, opener=opener, progress=heard,
                      count=clip.frames, sound=sound)  # fmt: skip
            clip.cover().convert("RGB").save(part.cover, "JPEG", quality=92)
            done += clip.frames
        kit.caption_file.write_text(text, encoding="utf-8")
        kit.sounds_file.write_text(tiktok.sounds_text(mood, kit.voiced), encoding="utf-8")
    except BaseException as error:  # nothing half-made stays in Videos
        shutil.rmtree(folder, ignore_errors=True)
        if isinstance(error, OSError):
            raise VideoUnavailable(f"The clip's files couldn't be written: {error}.") from error
        raise
    return kit


def open_tiktok(opener: Callable[[str], object] = webbrowser.open) -> None:
    """TikTok Studio's upload page in the default browser."""
    opener(TIKTOK_UPLOAD)


def show_file(path: Path, run: Callable[..., object] = subprocess.Popen) -> bool:
    """The file selected in Explorer. False where there is no Explorer."""
    if sys.platform != "win32":
        return False
    # One string, only the path in quotes: as a list, a path with a space would be quoted
    # together with the switch, and Explorer then opens some other folder.
    run(f'explorer /select,"{path}"')
    return True


def open_folder(path: Path, run: Callable[..., object] = subprocess.Popen) -> bool:
    """The folder opened in Explorer. False where there is no Explorer."""
    if sys.platform != "win32":
        return False
    run(f'explorer "{path}"')  # one string, as in show_file
    return True
