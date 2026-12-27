"""What Read chat aloud costs (#986): CPU per spoken line and memory, 8 denoising steps against
6 and 4, on made-up chat lines in English and German.

    python tools/voice_cost.py                 # the voice from the data folder
    python tools/voice_cost.py MODEL_DIR --wav OUT_DIR   # ... and keep the sound, to listen

Needs the voice on the disk (Settings -> Read chat aloud -> Download the voice, or the unpacked
archive). Not while a match runs: it takes a core for a minute. The numbers go into
docs/decisions.md; whether a setting loses words is a listening job (or a speech recognizer's).
"""

import argparse
import statistics
import sys
import time
from pathlib import Path

LINES = [
    ("en", "good game, well played, thank you for the heals"),
    ("en", "can we group up before the next fight please"),
    ("en", "who is on the cart"),
    ("en", "nice one"),
    ("en", "I don't know, to be honest your D P S is O P"),
    ("en", "that was the best nano blade I have seen all week"),
    ("de", "gut gespielt, danke für die Heilung"),
    ("de", "kein Problem, vielleicht später"),
    ("de", "wer spielt denn heute noch eine Runde mit"),
    ("de", "das war richtig stark"),
]


def peak_mb() -> float:
    if sys.platform == "win32":
        import ctypes
        from ctypes import wintypes

        class Counters(ctypes.Structure):
            _fields_ = [("cb", wintypes.DWORD), ("faults", wintypes.DWORD)] + [
                (name, ctypes.c_size_t) for name in (
                    "peak", "now", "paged_peak", "paged", "nonpaged_peak", "nonpaged",
                    "pagefile", "pagefile_peak")]  # fmt: skip

        counters = Counters()
        counters.cb = ctypes.sizeof(counters)
        kernel32 = ctypes.WinDLL("kernel32")
        kernel32.GetCurrentProcess.restype = wintypes.HANDLE
        psapi = ctypes.WinDLL("psapi")
        psapi.GetProcessMemoryInfo.argtypes = (wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD)
        psapi.GetProcessMemoryInfo(kernel32.GetCurrentProcess(), ctypes.byref(counters),
                                   counters.cb)  # fmt: skip
        return counters.peak / 1e6
    import resource

    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("model", nargs="?", help="the unpacked voice (default: the data folder's)")
    parser.add_argument("--wav", help="a folder for the sound of every line and setting")
    parser.add_argument("--steps", default="8,6,4")
    parser.add_argument("--rounds", type=int, default=2)
    args = parser.parse_args()

    from yaptracker.voice import model
    from yaptracker.voice.engine import Supertonic, wav

    folder = Path(args.model) if args.model else model.model_dir()
    if not model.installed(folder):
        sys.exit(f"no voice in {folder}")
    started, cpu = time.monotonic(), time.process_time()
    engine = Supertonic(folder)
    print(f"model loaded in {time.monotonic() - started:.2f} s "
          f"({time.process_time() - cpu:.2f} s CPU), {peak_mb():.0f} MB peak")  # fmt: skip
    engine.say("Okay.", "en", 0, 1.1, 2)  # the first line is much slower than the rest
    print(f"{'steps':>5} {'CPU s / line':>13} {'median':>7} {'slowest':>8} "
          f"{'sound s':>8} {'CPU per s of sound':>19} {'peak MB':>8}")  # fmt: skip
    for steps in (int(n) for n in args.steps.split(",")):
        costs, sounds = [], []
        for _ in range(args.rounds):
            for number, (lang, text) in enumerate(LINES):
                cpu = time.process_time()
                audio = engine.say(text, lang, (0, 1, 3, 5, 6, 8, 9)[number % 7], 1.1, steps)
                costs.append(time.process_time() - cpu)
                sounds.append(len(audio) / engine.rate)
                if args.wav:
                    out = Path(args.wav)
                    out.mkdir(parents=True, exist_ok=True)
                    (out / f"{steps}-steps-{number:02d}-{lang}.wav").write_bytes(
                        wav(audio, engine.rate, 0.8))  # fmt: skip
        print(f"{steps:>5} {statistics.mean(costs):>13.2f} {statistics.median(costs):>7.2f} "
              f"{max(costs):>8.2f} {statistics.mean(sounds):>8.2f} "
              f"{sum(costs) / sum(sounds):>19.2f} {peak_mb():>8.0f}")  # fmt: skip


if __name__ == "__main__":
    main()
