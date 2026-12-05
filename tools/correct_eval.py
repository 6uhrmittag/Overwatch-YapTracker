"""Eval for AI correction on live-style pictures (#685): the app's own request and its guard.

Hand checks only, with the key in the repo's gitignored .env (OPENROUTER_API_KEY); never in tests
or CI. Budget (CLAUDE.md): $1 an issue, check the key's credit first. The set lives outside the
repo (real names): a folder with
  <id>.webp   the line's picture as the app kept it (data/lines/<yyyy-mm>/<id>.webp)
  meta.json   [{"id", "channel", "ocr_text"}, ...]  what OCR stored (original_text)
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

from yaptracker import ai_correct, ai_translate, glyphs  # noqa: E402
from yaptracker.dedup import _folded  # noqa: E402


def norm(text: str) -> str:
    return re.sub(r"(.)\1+", r"\1", "".join(ai_correct._WORD.findall(_folded(text))))


def main() -> None:
    args = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    args.add_argument("folder", type=Path)
    args.add_argument("--name", required=True, help="names the answer cache")
    args.add_argument("--prompt", type=Path, help="a prompt to try instead of the app's")
    args.add_argument("--cap", type=float, default=0.25, help="US dollars this run may spend")
    opts = args.parse_args()
    if opts.prompt:
        ai_correct.PROMPT = opts.prompt.read_text(encoding="utf-8").strip()
    folder: Path = opts.folder
    meta = json.loads((folder / "meta.json").read_text(encoding="utf-8"))
    truth = json.loads((folder / "truth.json").read_text(encoding="utf-8"))
    cache_file = folder / f"answers-{opts.name}.json"
    cache = json.loads(cache_file.read_text(encoding="utf-8")) if cache_file.exists() else {}
    spend = ai_translate.Spend(folder / f"spend-{opts.name}.json")
    corrector = ai_correct.Corrector(lambda: os.environ["OPENROUTER_API_KEY"], lambda: opts.cap,
                                     spend)  # fmt: skip
    tally = dict.fromkeys(("lines", "right before", "right after", "right unguarded", "fixed",
                           "broken", "refused"), 0)  # fmt: skip
    for entry in meta:
        key, ocr = str(entry["id"]), entry["ocr_text"]
        if key not in truth:
            continue
        if key not in cache:
            ok, png = cv2.imencode(".png", cv2.imread(str(folder / f"{key}.webp")))
            got = corrector.correct(png.tobytes())
            if got.row is None:
                print(key, "no answer:", got.error)
                continue
            cache[key] = got.row
            cache_file.write_text(json.dumps(cache, ensure_ascii=False, indent=1), "utf-8")
        read = ai_correct.row_read(cache[key], entry.get("channel") == "system")
        ai = read[1] if read and read[1].strip() else ocr
        why = None
        if ai_correct.two_lines(ocr):
            why = "not sent: two speakers in it"
        elif glyphs.unnamed(ocr) != glyphs.unnamed(ai):
            why = ai_correct.worse_text(ocr, ai)
        final = ocr if why else ai
        want = norm(truth[key])
        before, after = norm(ocr) == want, norm(final) == want
        tally["lines"] += 1
        tally["right before"] += before
        tally["right after"] += after
        tally["right unguarded"] += norm(ai) == want
        tally["fixed"] += not before and after
        tally["broken"] += before and not after
        tally["refused"] += why is not None
        mark = "FIXED " if not before and after else "BROKEN" if before and not after else (
            "ok    " if after else "wrong ")  # fmt: skip
        print(key, mark, repr(ai), f"| refused: {why}" if why else "")
    print(opts.name, tally, f"spent ${spend.used():.4f}")


if __name__ == "__main__":
    main()
