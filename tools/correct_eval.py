"""Eval for AI correction on live-style pictures (#685): the app's own request and its guard.

Hand checks only, with the key in the repo's gitignored .env (OPENROUTER_API_KEY); never in tests
or CI. Budget (CLAUDE.md): $1 an issue, check the key's credit first. The set lives outside the
repo (real names): a folder with
  <id>.webp   the line's picture as the app kept it (data/lines/<yyyy-mm>/<id>.webp)
  meta.json   [{"id", "channel", "ocr_speaker", "ocr_text"}, ...]  what OCR stored
  truth.json  {"<id>": "<what the line really says>"}  written by looking at the pictures
Answers are cached per --name in the folder, so a rerun with the same prompt costs nothing.

    python tools/correct_eval.py <folder> --name old
    python tools/correct_eval.py <folder> --name new --prompt <file with another prompt>

Counted with repeated letters and punctuation folded away (nobody can count 14 o's by eye):
right before / after (with the guard) / unguarded, fixed, broken, refused.
"""

import argparse
import json
import os
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import cv2  # noqa: E402

from yaptracker import ai_correct, ai_translate, images  # noqa: E402
from yaptracker.dedup import _folded  # noqa: E402


def norm(text: str) -> str:
    return re.sub(r"(.)\1+", r"\1", "".join(ai_correct._WORD.findall(_folded(text))))


def env_key() -> str:
    env = Path(__file__).resolve().parents[1] / ".env"
    for line in env.read_text(encoding="utf-8").splitlines() if env.exists() else ():
        if line.startswith("OPENROUTER_API_KEY="):
            return line.split("=", 1)[1].strip().strip('"')
    return os.environ.get("OPENROUTER_API_KEY", "")


def main() -> None:
    args = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    args.add_argument("folder", type=Path)
    args.add_argument("--name", required=True, help="names the answer cache")
    args.add_argument("--prompt", type=Path, help="a prompt to try instead of the app's")
    args.add_argument("--cap", type=float, default=0.25,
                      help="US dollars all runs in this folder may spend in a month")  # fmt: skip
    opts = args.parse_args()
    if opts.prompt:
        ai_correct.PROMPT = opts.prompt.read_text(encoding="utf-8").strip()
    folder: Path = opts.folder
    meta = json.loads((folder / "meta.json").read_text(encoding="utf-8"))
    truth = json.loads((folder / "truth.json").read_text(encoding="utf-8"))
    cache_file = folder / f"answers-{opts.name}.json"
    cache = json.loads(cache_file.read_text(encoding="utf-8")) if cache_file.exists() else {}
    spend = ai_translate.Spend(folder / "spend.json")
    corrector = ai_correct.Corrector(env_key, lambda: opts.cap, spend)
    tally = dict.fromkeys(("lines", "not sent", "right before", "right after", "right unguarded",
                           "fixed", "broken", "refused"), 0)  # fmt: skip
    for entry in meta:
        key, ocr = str(entry["id"]), entry["ocr_text"]
        if key not in truth:
            continue
        tally["lines"] += 1
        want = norm(truth[key])
        before = norm(ocr) == want
        tally["right before"] += before
        if ai_correct.two_lines(ocr):  # the app never sends it
            tally["not sent"] += 1
            tally["right after"] += before
            tally["right unguarded"] += before
            print(key, "ok    " if before else "wrong ", "not sent: two speakers in it")
            continue
        if key not in cache:
            picture = images.read(folder / f"{key}.webp")
            ok, png = cv2.imencode(".png", picture) if picture is not None else (False, None)
            got = (
                corrector.correct(png.tobytes())
                if ok
                else ai_correct.Correction(error="no picture")
            )
            if got.row is None:
                tally["lines"] -= 1
                tally["right before"] -= before
                print(key, "no answer:", got.error)
                continue
            cache[key] = got.row
            cache_file.write_text(json.dumps(cache, ensure_ascii=False, indent=1), "utf-8")
        system = entry.get("channel") == "system"
        speaker = entry.get("ocr_speaker")
        found = ai_correct.judged(cache[key], speaker, ocr, system)  # no names: OCR's stay
        free = ai_correct.judged(cache[key], speaker, "", system)  # the answer alone
        final = ocr if found.skip else found.text
        after = norm(final) == want
        why = found.skip or "; ".join(w for part, w in found.refused if part == "text")
        tally["right after"] += after
        tally["right unguarded"] += norm(ocr if free.skip else free.text) == want
        tally["fixed"] += not before and after
        tally["broken"] += before and not after
        tally["refused"] += bool(why)
        mark = "FIXED " if not before and after else "BROKEN" if before and not after else (
            "ok    " if after else "wrong ")  # fmt: skip
        print(key, mark, repr(final), f"| refused: {why}" if why else "")
    print(opts.name, tally, f"spent ${spend.used():.4f} in this folder this month")


if __name__ == "__main__":
    main()
