"""Slang eval for AI translation (#665): the app's own request() and parse() against OpenRouter.

Hand checks only, with the key in the repo's gitignored .env (OPENROUTER_API_KEY); never in tests
or CI. Sets: English slang that needs a plain version, plain English that must stay "=", foreign
lines that must still translate (the #583 kind) and German lines (a language you read: "=" or a
plain version). All mixed and shuffled into batches of five (a fixed seed), the whole set run
--repeat times, because one run of a model at temperature 0.2 says little. Real foreign lines can
be added from a copy of the app's database (--db): read there, written only to --out, which
belongs in the scratchpad, never the repo.

    python tools/translate_eval.py --out <scratchpad>/eval.json [--db <copy of yaptracker.db>]
        [--repeat 3] [--model anthropic/claude-haiku-5.5] [--sets slang,plain,foreign,german]
"""

import argparse
import json
import os
import random
import sqlite3
import statistics
import sys
import time
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from yaptracker import ai_translate  # noqa: E402

READ = frozenset({"EN", "DE"})
BATCH = 5

SLANG = [
    ("", "Gg mandem styll", "gg lads, for real"),
    ("[A]: that was the best game all week", "Ahlie sooooo active", "right? so active"),
    ("", "wagwan bruv u good", "what's up mate, you ok"),
    ("", "dat ana is peng innit", "that Ana is great, isn't she"),
    ("", "no cap this lobby bussin", "honestly this lobby is great"),
    ("", "deffo reckon we win this", "definitely think we win this"),
    ("", "ur mercy is lowkey sus fr", "your Mercy is kind of suspicious, really"),
    ("", "bare tilted rn cba", "very tilted right now, can't be bothered"),
    ("", "allow it fam", "stop it / drop it, mate"),
    ("", "yer man's well wavey", "that guy is really high/drunk"),
    ("", "och aye the noo ye wee rascal", "oh yes, right now, you little rascal"),
    ("", "arvo games are always cooked", "afternoon games are always a mess"),
    ("", "thats fair dinkum mate", "that's genuine, mate"),
    ("", "she ate and left no crumbs", "she did great"),
    ("", "bro is lowkey cooking", "he is doing really well"),
    ("", "ion even kno wat he doin", "I don't even know what he's doing"),
    ("", "finna clutch this ngl", "going to clutch this, not gonna lie"),
    ("", "on god that genji tweakin", "honestly that Genji is acting crazy"),
    ("", "skibidi rizz ohio gyatt", "brainrot slang, no real meaning"),
    ("", "pengting on the enemy team", "an attractive girl on the enemy team"),
    ("", "ya mum innit", "your mum (a joke insult)"),
    ("", "gassed for this map ngl", "excited for this map, not gonna lie"),
]

PLAIN = [
    "gg wp everyone",
    "can we push together this time",
    "nice heals mercy",
    "who wants to swap to tank?",
    "sorry my bad",
    "lol that was close",
    "ez",
    "anyone up for another round",
    "thanks for the rez",
    "rein please shield us",
    "we need to group up",
    "good luck have fun",
    "omg that ult was insane",
    "i'm lagging so hard",
    "watch the flank",
    "well played team",
    "haha nice one",
    "let's go again",
    "my internet died sorry",
    "ana diff tbh",
]

# Foreign gamer chat (the #583 kind): it must still translate as before.
FOREIGN = [
    ("jajaja que manco el tanque", "ES"),
    ("vamos equipo, podemos ganar", "ES"),
    ("pq ninguém cura?", "PT"),
    ("kurwa co ten tank robi", "PL"),
    ("tank amk ne yapıyorsun", "TR"),
    ("ptdr ana elle dort", "FR"),
    ("t'es le travelo fdp", "FR"),
    ("merci pour les soins", "FR"),
    ("wow rage pas", "FR"),
    ("ну ты и нуб", "RU"),
    ("dai ragazzi, ce la facciamo", "IT"),
    ("wat doe je nou man", "NL"),
]


GERMAN = [
    "digga was machst du da",
    "alter der tank pennt",
    "bitte mal gruppieren leute",
    "lass mal zusammen pushen",
    "boah ey der genji nervt",
]


def env_key() -> str:
    for line in Path(".env").read_text(encoding="utf-8").splitlines():
        if line.startswith("OPENROUTER_API_KEY="):
            return line.split("=", 1)[1].strip().strip('"')
    return os.environ.get("OPENROUTER_API_KEY", "")


def db_lines(path: str) -> list[str]:
    """Foreign lines the app translated before."""
    db = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    rows = db.execute(
        "SELECT text FROM chat_messages WHERE translation IS NOT NULL "
        "AND translation_from NOT IN ('EN', 'DE') ORDER BY id"
    ).fetchall()
    return [text for (text,) in rows]


def ask(key: str, model: str, texts: list[str], context: str | None) -> dict:
    req = ai_translate.request(key, model, texts, "EN", context, read=READ)
    start = time.monotonic()
    with urllib.request.urlopen(req, timeout=30) as response:
        answer = json.load(response)
    took = time.monotonic() - start
    content = answer["choices"][0]["message"]["content"]
    try:
        done = ai_translate.parse(content, texts, "EN", READ)
        raw = json.loads(content[content.find("{") : content.rfind("}") + 1])["t"]
    except (ValueError, KeyError, TypeError) as error:
        print(f"FAILED: {error}: {content!r:.300}")
        done, raw = [ai_translate.Translation(error="unreadable")] * len(texts), [{}] * len(texts)
    return {"done": done, "raw": raw, "s": round(took, 2),
            "cost": float((answer.get("usage") or {}).get("cost") or 0.0),
            "model": f"{answer.get('model')} via {answer.get('provider')}",
            "finish": answer["choices"][0].get("finish_reason")}  # fmt: skip


def kind(text: str, d) -> str:
    if d.error:
        return "failed"
    if d.note is not None:
        return "plain"
    return "same" if d.text == text else "translated"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", required=True)
    parser.add_argument("--db")
    parser.add_argument("--repeat", type=int, default=3)
    parser.add_argument("--model", default=ai_translate.DEFAULT_MODEL)
    parser.add_argument("--sets", default="slang,plain,foreign,german")
    args = parser.parse_args()
    key, sets = env_key(), args.sets.split(",")
    items = []  # (set, context, line)
    if "slang" in sets:
        items += [("slang", c, line) for c, line, _ in SLANG]
    if "plain" in sets:
        items += [("plain", "", line) for line in PLAIN]
    if "foreign" in sets:
        items += [("foreign", "", text) for text, _ in FOREIGN]
        items += [("foreign", "", text) for text in (db_lines(args.db) if args.db else [])]
    if "german" in sets:
        items += [("german", "", line) for line in GERMAN]
    results = []
    for rep in range(args.repeat):
        mixed = [it for it in items if not it[1]]
        random.Random(rep).shuffle(mixed)
        groups = [[it] for it in items if it[1]]
        groups += [mixed[i : i + BATCH] for i in range(0, len(mixed), BATCH)]
        for group in groups:
            texts = [line for _, _, line in group]
            a = ask(key, args.model, texts, group[0][1] or None)
            for (name, _, text), d, raw in zip(group, a["done"], a["raw"], strict=True):
                said = d.error or ("=" if d.text == text and d.note is None else d.text)
                results.append({"rep": rep, "set": name, "line": text, "kind": kind(text, d),
                                "x": said, "note": d.note, "raw": raw, "s": a["s"],
                                "cost": a["cost"] / len(texts), "model": a["model"],
                                "finish": a["finish"], "batch": len(texts)})  # fmt: skip
        print(f"run {rep + 1} done")
    Path(args.out).write_text(json.dumps(results, ensure_ascii=False, indent=1), encoding="utf-8")
    report(results)


def report(results: list[dict]) -> None:
    for name in ("slang", "plain", "foreign", "german"):
        rows = [r for r in results if r["set"] == name]
        if not rows:
            continue
        counts = {k: sum(r["kind"] == k for r in rows) for k in ("plain", "same", "translated",
                                                                "failed")}  # fmt: skip
        print(f"{name:8} {len(rows):3} lines: {counts}")
    times = sorted({(r["rep"], r["s"], r["batch"]) for r in results})
    slow = [t for t in times if t[1] > ai_translate.TIMEOUT_S + 0.1 * t[2]]
    print(
        f"requests {len(times)}, median {statistics.median(t[1] for t in times):.2f} s, "
        f"max {max(t[1] for t in times):.2f} s, over the app's timeout: {len(slow)}; "
        f"cost ${sum(r['cost'] for r in results):.4f} for {len(results)} lines; "
        f"models {sorted({r['model'] for r in results})}"
    )


if __name__ == "__main__":
    main()
