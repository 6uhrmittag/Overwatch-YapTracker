"""YAPPED's AI encore (#705, Marv 2026-12-08): a roast, three awards and a haiku about your
year, written by an AI through OpenRouter with the user's own key. One request, only after a
click, with the same routing, cap and spend file as the AI translation.

What goes out (CLAUDE.md, Hard guardrails): level 1, numbers and words YAPPED shows anyway,
picked one by one in `facts` (never the whole year: it has names); level 2, on top, some of
the user's own typed lines and their crew's, labelled "you" and "crew". Never a name, and no
line that has a word that is anybody's name. Without a key, or when the request fails, the
finale is the template below: YAPPED never depends on the AI.
"""

import http.client
import json
import logging
import os
import re
import urllib.error
import urllib.request
from collections.abc import Callable
from dataclasses import asdict, dataclass
from pathlib import Path

from yaptracker import ai_translate, yapped, yapped_cards
from yaptracker.auto_translate import outgoing
from yaptracker.yapped import Yapped

log = logging.getLogger(__name__)

MODEL = "anthropic/claude-sonnet-5.5"  # one request a year: the strong one (Marv, #705)
TIMEOUT_S = 45.0  # a few hundred words from a big model
MAX_TOKENS = 900
UNKNOWN_COST = 0.03  # US dollars: a lost answer, generously
MY_LINES, CREW_LINES = 60, 24  # how many lines go along at level 2
MIN_WORDS = 3  # shorter ones ("gg", "ty") say nothing about a year

FAILED = "The AI didn't come up with anything usable. Here's the house version."
SENT_NUMBERS = "Your year's numbers and top words go to the AI. No names, no chat lines."
SENT_LINES = "Some of your own lines and your crew's go along. Never anyone else's, never a name."


@dataclass(frozen=True)
class Encore:
    roast: str
    awards: tuple[tuple[str, str], ...]  # (title, what for)
    haiku: tuple[str, ...]
    tagline: str  # one short line, also on the share picture
    by_ai: bool = False


def facts(y: Yapped) -> dict:
    """Level 1: the numbers and words that go out, picked one by one. No names."""
    card = yapped_cards.of(y)
    loudest = y.loudest
    return {
        "year": y.year,
        "days_tracked": y.days_tracked,
        "evenings_played": y.evenings,
        "matches": y.played_matches,
        "wins": y.victories,
        "typed_messages": y.my_typed,
        "typed_words": y.my_words,
        "top_percent_of_chatters_met": y.my_top_percent,
        "most_typed_words": [list(word) for word in y.nameless_words],
        "busiest_hour": y.peak_hour,
        "latest_message_at": y.latest_clock,
        "hello_voice_lines": y.my_hellos,
        "hellos_nobody_answered": y.hello_unanswered,
        "most_played_hero": y.top_hero,
        "favourite_maps": [name for name, _ in y.top_maps],
        "worst_map": y.cursed_map[0] if y.cursed_map else None,
        "wins_when_chatty": list(y.chatty),
        "wins_when_quiet": list(y.quiet),
        "messages_by_the_crew": y.crew_typed,
        "gg_typed": y.my_gg,
        "gg_typed_by_crew": y.crew_gg,
        "cute_messages": y.cute_lines,
        "all_caps_messages": y.caps_lines,
        "strangers_met": y.yappers_met,
        "strangers_met_once": y.met_once,
        "reunions": y.reunions,
        "verdicts_given": {verdict: count for verdict, count in y.verdicts},
        "report_links_offered": y.spicy_lines,
        "loudest_match": {"messages": loudest.yaps, "people": loudest.yappers,
                          "minutes": loudest.minutes and round(loudest.minutes),
                          "result": loudest.outcome, "map": loudest.map} if loudest else None,
        "languages_heard": y.languages_heard,
        "endorsements_given": y.endorsed,
        "hero_switches_seen": y.switches,
        "personality_card": card.name,
    }  # fmt: skip


def _spread(found: list[str], limit: int) -> list[str]:
    """`limit` of them, evenly over the year."""
    if len(found) <= limit:
        return found
    return [found[round(n * (len(found) - 1) / (limit - 1))] for n in range(limit)]


def lines(db: Path, y: Yapped) -> list[tuple[str, str]]:
    """Level 2: ("you" | "crew", text) of typed lines, spread over the year. A line with a
    word that is anybody's name stays here, whoever wrote it."""
    conn = yapped.open_read_only(db)
    try:
        known = yapped.names(conn)
        rows = yapped._Year(conn, y.year)(
            "SELECT l.role, l.text FROM live_messages l WHERE {lines} AND {typed} "
            "AND l.role IN ('me', 'crew') ORDER BY l.ts, l.id"
        )
    finally:
        conn.close()
    kept: dict[str, list[str]] = {"me": [], "crew": []}
    for role, text in rows:
        plain = outgoing(text or "")
        words = [word.casefold() for word in yapped.words(plain)]
        tokens = {token.strip(".,:;!?()[]\"'").casefold() for token in plain.split()}
        if len(words) >= MIN_WORDS and not known & {*words, *tokens}:
            kept[role].append(plain)
    return ([("you", text) for text in _spread(kept["me"], MY_LINES)]
            + [("crew", text) for text in _spread(kept["crew"], CREW_LINES)])  # fmt: skip


PROMPT = (
    "You write the finale of YAPPED, a silly year-in-review of one Overwatch player's text "
    'chat. You get their year as numbers, and maybe some of their own chat lines ("you") and '
    'their duo partner\'s ("crew"). Be funny, specific and warm: an affectionate roast '
    "between friends, never mean, nothing about real-world traits. Build on the numbers and "
    "on how they write. Answer with JSON only:\n"
    '{"roast": "2-3 sentences, at most 45 words, in the second person", '
    '"awards": [{"title": "a mock award, at most 6 words", "line": "what for, at most 14 '
    'words"}, ... exactly 3], '
    '"haiku": ["5 syllables", "7 syllables", "5 syllables"], '
    '"tagline": "at most 8 words, for a poster"}\n'
    "Plain text only: no emoji, no markdown, no names of people."
)


def request(key: str, level1: dict, level2: list[tuple[str, str]],
            model: str = MODEL) -> urllib.request.Request:  # fmt: skip
    said = "\n".join(f"{who}: {text}" for who, text in level2)
    content = "The year in numbers:\n" + json.dumps(level1, ensure_ascii=False)
    if said:
        content += "\n\nSome of their lines:\n" + said
    body = {
        "model": model,
        "messages": [{"role": "system", "content": PROMPT}, {"role": "user", "content": content}],
        "max_tokens": MAX_TOKENS,
        "provider": ai_translate.PROVIDER,
        "usage": {"include": True},
    }
    return urllib.request.Request(
        ai_translate.URL,
        data=json.dumps(body).encode("utf-8"),
        headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
    )


_PLAIN = {"\u2018": "'", "\u2019": "'", "\u201c": '"', "\u201d": '"', "\u2013": "-",
          "\u2014": "-", "\u2026": "..."}  # fmt: skip


def clean(text: object, limit: int) -> str:
    """One line the bundled fonts can draw: Latin letters and plain signs, cut at a word."""
    plain = "".join(_PLAIN.get(ch, ch) for ch in str(text or ""))
    plain = " ".join("".join(ch for ch in plain if " " <= ch <= "\u017f").split())
    plain = re.sub(r"[*_#`]+", "", plain)
    if len(plain) > limit:
        plain = plain[:limit].rsplit(" ", 1)[0].rstrip(",;:-") + "..."
    return plain


def parse(content: str) -> Encore:
    """The model's JSON as an Encore; ValueError when it isn't what was asked for."""
    start, end = content.find("{"), content.rfind("}")
    data = json.loads(content[start : end + 1])  # ValueError when there is no JSON
    awards = tuple((clean(a["title"], 60), clean(a["line"], 120)) for a in data["awards"][:3])
    haiku = tuple(clean(line, 60) for line in data["haiku"][:3])
    encore = Encore(clean(data["roast"], 320), awards, haiku, clean(data["tagline"], 70), True)
    if not (encore.roast and len(awards) == 3 and all(t and w for t, w in awards)
            and len(haiku) == 3 and all(haiku) and encore.tagline):  # fmt: skip
        raise ValueError("a part is missing")
    return encore


def template(y: Yapped) -> Encore:
    """The finale without an AI: the same shape, from the numbers."""
    word = y.share_word[0] if y.share_word else "gg"
    return Encore(
        roast=(f"The jury read all {y.my_typed:,} of your yaps. It needs a lie-down. "
               "The verdict: guilty of yapping, sentenced to another year of it."),
        awards=(
            ("Lifetime Achievement in Yapping",
             f"{y.my_words:,} words. Nobody else was nominated."),
            ("Best Original Word", f'"{word}". Again. And again.'),
            ("The Night Shift Medal",
             f"Busiest at {y.peak_hour}:00. The team thanks you, probably."),
        ),
        haiku=("Fingers on the keys", f"{y.played_matches:,} matches, still talking",
               "The point stands empty"),
        tagline="Certified loud. Peer-reviewed by nobody.",
    )  # fmt: skip


class Cache:
    """The AI's answer, kept for the year in the data folder: the same finale on every open
    until "roll again"."""

    def __init__(self, path: Path) -> None:
        self._path = path

    def get(self, year: int) -> Encore | None:
        try:
            data = json.loads(self._path.read_text(encoding="utf-8"))
            if data.get("year") != year:
                return None
            kept = data["encore"]
            return Encore(str(kept["roast"]), tuple((str(t), str(w)) for t, w in kept["awards"]),
                          tuple(str(line) for line in kept["haiku"]), str(kept["tagline"]),
                          True)  # fmt: skip
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            return None

    def put(self, year: int, encore: Encore) -> None:
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            spare = self._path.with_suffix(".tmp")
            spare.write_text(json.dumps({"year": year, "encore": asdict(encore)}),
                             encoding="utf-8")  # fmt: skip
            os.replace(spare, self._path)
        except OSError as error:  # shown this time, asked again next time
            log.warning("yapped: the AI's finale wasn't saved (%s)", type(error).__name__)


def ask(
    key: str,
    level1: dict,
    level2: list[tuple[str, str]],
    cap: float,
    spend: ai_translate.Spend,
    send: Callable[..., dict] | None = None,
) -> Encore | str:
    """One request. The Encore, or in words why there is none (the template shows then).
    Blocks for seconds: not for the UI's thread."""
    key = (key or "").strip()
    if not key:
        return ai_translate.NO_KEY
    if spend.used() >= cap:
        return ai_translate.capped(cap)
    send = send or ai_translate._open
    try:
        answer = send(request(key, level1, level2), TIMEOUT_S)
        cost = float((answer.get("usage") or {}).get("cost") or 0.0)
        spend.add(cost)
        log.info("yapped: the AI's finale cost $%.4f (%d lines went along)", cost, len(level2))
        return parse(answer["choices"][0]["message"]["content"])
    except urllib.error.HTTPError as error:
        log.info("yapped: OpenRouter said %s", error.code)
        return ai_translate._HTTP.get(error.code, FAILED)
    except (urllib.error.URLError, TimeoutError, OSError, http.client.HTTPException) as error:
        log.info("yapped: OpenRouter not reached (%s)", type(error).__name__)
        if isinstance(error, TimeoutError) or "timed out" in str(error):  # billed anyway
            spend.add(UNKNOWN_COST)
        return ai_translate.OFFLINE
    except (ValueError, KeyError, IndexError, TypeError, AttributeError) as error:
        log.info("yapped: odd answer from the AI (%s)", type(error).__name__)
        return FAILED
