"""Slang eval for the AI's plain-language step (#665): the app's own requests against OpenRouter.

Hand checks only, with the key in the repo's gitignored .env (OPENROUTER_API_KEY); never in tests
or CI. Budget (CLAUDE.md): $1 an issue, check the key's credit first. Two steps, like the app:
1. the translation request (`ai_translate`, unchanged) on every set, mixed and shuffled into
   batches of five, once, its answers cached in --cache;
2. the lines it calls "nothing to translate" that have a word `slang.unknown` doesn't know go to
   the plain-language request (`ai_plain`), for each --plain-models, with and without the
   glossary, --repeat times.
Real foreign lines can be added from a copy of the app's database (--db): read there, written only
to --out and --cache, which belong in the scratchpad, never the repo.

    python tools/translate_eval.py --out <scratch>/eval.json --cache <scratch>/cache.json
        [--db <copy of yaptracker.db>] [--repeat 3] [--plain-models a,b]
"""

import argparse
import json
import os
import random
import sqlite3
import statistics
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from yaptracker import ai_plain, ai_translate, slang  # noqa: E402

BATCH = 5
TARGET = "EN"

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


def send(req: urllib.request.Request) -> dict:
    start = time.monotonic()
    with urllib.request.urlopen(req, timeout=60) as response:
        answer = json.load(response)
    choice = answer["choices"][0]
    return {"content": choice["message"]["content"], "s": round(time.monotonic() - start, 2),
            "cost": float((answer.get("usage") or {}).get("cost") or 0.0),
            "model": f"{answer.get('model')} via {answer.get('provider')}"}  # fmt: skip


def step1(key: str, items: list[tuple], cache: dict) -> dict[str, object]:
    """The translation step's answer for every line (cached)."""
    mixed = [it for it in items if not it[1]]
    random.Random(0).shuffle(mixed)
    groups = [[it] for it in items if it[1]] + [mixed[i : i + BATCH]
                                                 for i in range(0, len(mixed), BATCH)]  # fmt: skip
    found = {}
    for group in groups:
        texts, context = [line for _, _, line in group], group[0][1] or None
        name = json.dumps(["step1", ai_translate.DEFAULT_MODEL, texts, context])
        if name not in cache:
            cache[name] = send(ai_translate.request(key, ai_translate.DEFAULT_MODEL, texts,
                                                    TARGET, context))  # fmt: skip
        try:
            done = ai_translate.parse(cache[name]["content"], texts, TARGET)
        except (ValueError, KeyError) as error:
            print(f"step 1 unreadable: {error}")
            done = [ai_translate.Translation(error="unreadable")] * len(texts)
        found.update(zip(texts, done, strict=True))
    return found


def step2(key: str, model: str, glossary: bool, lines: list[tuple], rep: int,
          cache: dict) -> list[dict]:  # fmt: skip
    out = []
    alone = [[it] for it in lines if it[1]]
    rest = [it for it in lines if not it[1]]
    random.Random(rep).shuffle(rest)
    for group in alone + [rest[i : i + BATCH] for i in range(0, len(rest), BATCH)]:
        texts, context = [line for _, _, line in group], group[0][1] or None
        name = json.dumps(["step2", model, glossary, rep, texts, context,
                           ai_plain.prompt(TARGET)])  # fmt: skip
        if name not in cache:
            try:
                cache[name] = send(ai_plain.request(key, model, texts, TARGET, context, glossary))
            except urllib.error.HTTPError as error:  # a model that must think first (#637)
                if error.code != 400:
                    raise
                cache[name] = send(ai_plain.request(key, model, texts, TARGET, context, glossary,
                                                    ai_translate.LITTLE_THINKING))  # fmt: skip
        a = cache[name]
        try:
            done = ai_plain.parse(a["content"], texts, TARGET)
        except (ValueError, KeyError) as error:
            print(f"step 2 unreadable ({model}): {error}: {a['content']!r:.200}")
            done = ["unreadable"] * len(texts)
        for (name_, _, text), d in zip(group, done, strict=True):
            out.append({"set": name_, "line": text, "model": model, "glossary": glossary,
                        "rep": rep, "x": d if isinstance(d, str) else (d.text if d else "="),
                        "note": None if isinstance(d, str) or d is None else d.note,
                        "s": a["s"], "cost": a["cost"] / len(texts),
                        "via": a["model"]})  # fmt: skip
    return out


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", required=True)
    parser.add_argument("--cache", required=True)
    parser.add_argument("--db")
    parser.add_argument("--repeat", type=int, default=3)
    parser.add_argument("--plain-models", default=ai_plain.DEFAULT_MODEL)
    args = parser.parse_args()
    key = env_key()
    cache_path = Path(args.cache)
    cache = json.loads(cache_path.read_text(encoding="utf-8")) if cache_path.exists() else {}
    items = [("slang", c, line) for c, line, _ in SLANG]
    items += [("plain", "", line) for line in PLAIN]
    items += [("foreign", "", t) for t, _ in FOREIGN]
    items += [("foreign", "", t) for t in (db_lines(args.db) if args.db else [])]
    items += [("german", "", line) for line in GERMAN]
    try:
        first = step1(key, items, cache)
        to_plain = [it for it in items if not first[it[2]].error
                    and first[it[2]].code == TARGET and first[it[2]].text == it[2]
                    and slang.unknown(it[2])]  # fmt: skip
        for name in ("slang", "plain", "foreign", "german"):
            rows = [it for it in items if it[0] == name]
            print(f"step 1 {name:8}: {len(rows)} lines, to the plain step: "
                  f"{sum(it in to_plain for it in rows)}")  # fmt: skip
        results = []
        for model in args.plain_models.split(","):
            for glossary in (False, True):
                for rep in range(args.repeat):
                    results += step2(key, model, glossary, to_plain, rep, cache)
    finally:
        cache_path.write_text(json.dumps(cache, ensure_ascii=False), encoding="utf-8")
    Path(args.out).write_text(json.dumps(results, ensure_ascii=False, indent=1), encoding="utf-8")
    for model in args.plain_models.split(","):
        for glossary in (False, True):
            rows = [r for r in results if r["model"] == model and r["glossary"] == glossary]
            slangy = [r for r in rows if r["set"] == "slang"]
            plain = sum(r["x"] not in ("=", "unreadable") for r in slangy)
            times = sorted({(r["rep"], r["s"]) for r in rows})
            print(
                f"{model} glossary={glossary}: slang plain {plain}/{len(slangy)}, other sets "
                f"rewritten {sum(r['x'] not in ('=', 'unreadable') for r in rows) - plain}, "
                f"median {statistics.median(t[1] for t in times):.2f} s, max "
                f"{max(t[1] for t in times):.2f} s, ${sum(r['cost'] for r in rows):.4f}"
            )


if __name__ == "__main__":
    main()
