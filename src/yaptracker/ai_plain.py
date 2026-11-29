"""Plain language for slang (#665), the AI engine's second step: a line the translation step
found to be in a language you read ("=") but with words a plain-English reader may not know
(`slang.unknown`: "Gg mandem styll") goes once more to the AI, with a prompt of its own, and comes
back as a plain version plus a word note ("mandem = the guys · styll = for real").

Two steps, not one prompt: asked for both in one go, the model translated foreign lines worse
and left slang as it was (the eval on #665). The same data as the translation (CLAUDE.md): the
text of the lines and of the lines before; meanings from the glossary below go along as hints
for the words a line has. Same routing, key, cap and spend as `ai_translate`.
"""

import json
import re
import urllib.request

from yaptracker import ai_translate
from yaptracker.translate import TARGETS, Translation, language

# The #665 eval (3 runs, 18 slang lines): Sonnet 5.5 with the glossary 53/54 plain versions and
# knows the rarer words ("wavey", "pengting"); Haiku 49/54 with the glossary, 42 without ("styll" =
# "style"). About $0.001 a line; only lines with slang come here.
DEFAULT_MODEL = "anthropic/claude-sonnet-5.5"

# Words a model often doesn't know or reads wrong (#665 eval: "ahlie", "pengting", "styll"):
# their meaning goes along as a hint when a line has one. Short, the way the reader needs it.
GLOSSARY = {
    "ahlie": "right? / true (agreeing)",
    "allow it": "stop it, drop it",
    "arvo": "afternoon",
    "bare": "very, a lot of",
    "bate": "obvious",
    "blud": "mate",
    "bruv": "mate, bro",
    "bussin": "really good",
    "cba": "can't be bothered",
    "deadass": "seriously",
    "deffo": "definitely",
    "fair dinkum": "genuine, for real",
    "fam": "mate, friend",
    "finna": "going to",
    "gassed": "excited, hyped",
    "innit": "isn't it / right?",
    "lowkey": "kind of, a bit",
    "mandem": "the guys",
    "mans": 'I / he ("mans is tired")',
    "mid": "mediocre",
    "no cap": "no lie, honestly",
    "peak": "bad luck, unfortunate",
    "peng": "great, attractive",
    "pengting": "an attractive person",
    "rizz": "charm",
    "styll": 'for real ("still" as emphasis)',
    "sus": "suspicious",
    "tweakin": "acting crazy",
    "wagwan": "what's up",
    "wallahi": "I swear",
    "wasteman": "a useless person, loser",
}
_WORDS = re.compile(r"[^\W\d_]+")


def hints(texts: list[str]) -> list[str]:
    """The glossary's entries for the words and phrases in `texts`, each once, in order."""
    found = []
    for text in texts:
        words = " ".join(_WORDS.findall(text.lower()))
        for entry, meaning in GLOSSARY.items():
            line = f"{entry} = {meaning}"
            if re.search(rf"\b{re.escape(entry)}\b", words) and line not in found:
                found.append(line)
    return found


def prompt(target: str) -> str:
    lang = TARGETS.get(target, "English")
    return (
        f"You make Overwatch 2 text chat readable for a reader of plain {lang}. They know "
        "common gaming terms (gg, glhf, ez, wp, diff, peel, dive, push, ult, nerf, buff, op, "
        "noob), but not regional or street slang (UK, Scottish, US, Australian, internet), "
        "dialect or abbreviations beyond those. Each numbered line has words like that.\n"
        f'Answer only with JSON: {{"t": [{{"w": ["<word> = <meaning in 1-3 words>", ...], "x": '
        f'"<the line in plain {lang}>"}}]}}, one entry per numbered line, in order.\n'
        '"w": every word or phrase in the line this reader may not know. Only meanings you '
        'know: never guess; a word you don\'t know stays out of "w" and as it is in "x".\n'
        f'"x": the whole line again in plain {lang}, without the words in "w". Keep the meaning '
        "and the tone (rude stays rude, playful stays playful), hero names, map names and "
        "gaming terms. The line only: no notes, brackets or explanations. If nothing in the line "
        'needs it after all, "x" is "=".\n'
        'Example: "proper buzzin for this one bruv" -> {"w": ["proper = really", "buzzin = '
        'excited", "bruv = mate"], "x": "really excited for this one, mate"}.\n'
        "The chat before is context only."
    )


def request(key: str, model: str, texts: list[str], target: str, context: str | None = None,
            glossary: bool = True,
            thinking: dict = ai_translate.NO_THINKING) -> urllib.request.Request:  # fmt: skip
    lines = "\n".join(f"{n}. {' '.join(text.split())}" for n, text in enumerate(texts, start=1))
    asked = f"Chat before:\n{context}\n\nLines:\n{lines}" if context else f"Lines:\n{lines}"
    known = hints(texts) if glossary else []
    if known:
        asked += "\n\nMeanings that may help:\n" + "\n".join(known)
    body = {
        "model": model,
        "messages": [
            {"role": "system", "content": prompt(target)},
            {"role": "user", "content": asked},
        ],  # fmt: skip
        "provider": ai_translate.PROVIDER,
        "usage": {"include": True},
        "temperature": 0.2,
        "reasoning": thinking,
        "max_tokens": (120 if thinking is ai_translate.NO_THINKING else 1000) + 120 * len(texts),
    }
    return urllib.request.Request(
        ai_translate.URL,
        data=json.dumps(body).encode("utf-8"),
        method="POST",
        headers={
            "Authorization": f"Bearer {key}",
            "Content-Type": "application/json",
            "X-Title": "YapTracker",
        },  # fmt: skip
    )


def parse(content: str, texts: list[str], target: str) -> list[Translation | None]:
    """A plain version per line (`note`: the words, "a = b · c = d"), or None: nothing to say,
    the translation step's "nothing to translate" stands."""
    if not isinstance(content, str):
        raise ValueError("no text in the answer")
    # the first JSON object: some models add a note after it
    found = json.JSONDecoder().raw_decode(content[content.find("{") :])[0]["t"]
    if not isinstance(found, list) or len(found) != len(texts):
        raise ValueError(f"answers for {len(texts)} lines: {found!r:.80}")
    out: list[Translation | None] = []
    for text, item in zip(texts, found, strict=True):
        said = item.get("x") if isinstance(item.get("x"), str) else ""
        words = [w.strip() for w in item.get("w") or [] if isinstance(w, str) and "=" in w]
        if not words or said.strip() in ("", "=") or said.strip() == text.strip():
            out.append(None)
        else:
            out.append(Translation(said.strip(), language(target), code=target,
                                   note=" · ".join(words)))  # fmt: skip
    return out
