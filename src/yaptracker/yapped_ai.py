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
import sqlite3
import threading
import urllib.error
import urllib.request
from collections.abc import Callable
from dataclasses import asdict, dataclass, field, replace
from pathlib import Path

from yaptracker import ai_translate, identity, yapped, yapped_cards
from yaptracker.auto_translate import outgoing
from yaptracker.yapped import Yapped

log = logging.getLogger(__name__)

MODEL = "anthropic/claude-sonnet-5.5"  # one request a year: the strong one (Marv, #705)
TIMEOUT_S = 60.0  # a few hundred words from a big model, after a little thinking
MAX_TOKENS = 2500  # a little thinking and the answer (900 was all spent on thinking)
UNKNOWN_COST = 0.05  # US dollars: a lost answer, generously
MY_LINES, CREW_LINES = 60, 24  # how many lines go along at level 2
MIN_WORDS = 3  # shorter ones ("gg", "ty") say nothing about a year

HOUSE = " Here's the house version."
FAILED = "The AI didn't come up with anything usable." + HOUSE
NO_PROVIDER = "No provider that keeps nothing has the AI right now." + HOUSE
SENT_NUMBERS = "Your year's numbers and top words go to the AI. No names."
SENT_LINES = "Some of your own lines and your crew's go along. Lines with a name I know stay here."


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
        "matches_with_a_result": y.decided_matches,
        "wins": y.victories,
        "typed_messages": y.my_typed,
        "typed_words": y.my_words,
        "top_percent_of_chatters_met": y.my_top_percent,
        "most_typed_words": [list(word) for word in y.nameless_words],
        "busiest_hour": y.peak_hour if y.my_typed else None,
        "latest_message_at": y.latest_clock,
        "hello_voice_lines": y.my_hellos,
        "hellos_nobody_answered": y.hello_unanswered,
        "most_played_hero": y.top_hero,
        "favourite_maps": [name for name, _ in y.top_maps],
        "worst_map": y.cursed_map[0] if y.cursed_map else None,
        "when_chatty": {"matches": y.chatty[0], "wins": y.chatty[1]},
        "when_quiet": {"matches": y.quiet[0], "wins": y.quiet[1]},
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


WHOLE_NAME = 5  # a name this long is looked for anywhere in a line, also across words


def names_nobody(line: str, keys: set[str]) -> bool:
    """True when the line has no known name in it: not as a word (also "name's", "nameee",
    "@name99"), and a longer name not anywhere in it ("Pixel Panda", "xXnameXx")."""
    words = {yapped.name_key(token) for token in line.split()}
    words |= {word[:-1] for word in words if word.endswith("s")}
    if words & keys:
        return False
    whole = yapped.name_key(line)
    return not any(len(key) >= WHOLE_NAME and key in whole for key in keys)


def lines(db: Path, y: Yapped, me: tuple[str, ...], crew: tuple[str, ...]) -> list[tuple[str, str]]:
    """Level 2: ("you" | "crew", text) of typed lines, spread over the year. Only lines whose
    speaker is exactly one of the names Settings has now for you and your crew (the stored role
    is a fuzzy match, and may be from an old crew). A line with a name in it stays here,
    whoever wrote it. A nickname nobody ever had as a name can't be known."""
    own = {identity.clean(name).casefold(): "me" for name in me}
    own.update({identity.clean(name).casefold(): "crew" for name in crew
                if identity.clean(name).casefold() not in own})  # fmt: skip
    conn = yapped.open_read_only(db)
    try:
        keys = {yapped.name_key(name) for name in (*yapped.names(conn), *own)} - {""}
        rows = yapped._Year(conn, y.year)(
            "SELECT l.speaker_raw, l.text FROM live_messages l WHERE {lines} AND {typed} "
            "AND l.role IN ('me', 'crew') ORDER BY l.ts, l.id"
        )
    finally:
        conn.close()
    kept: dict[str, list[str]] = {"me": [], "crew": []}
    for speaker, text in rows:
        role = own.get(identity.clean(speaker or "").casefold())
        plain = outgoing(text or "")
        if role and len(yapped.words(plain)) >= MIN_WORDS and names_nobody(plain, keys):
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
    'Plain text only: no emoji, no markdown, no names of people. Always "you", also in the '
    "tagline: never he, she or they for the player."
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
        "reasoning": ai_translate.LITTLE_THINKING,  # jokes land better with a little
        "provider": ai_translate.PROVIDER,
        "usage": {"include": True},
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


_PLAIN = {"\u2018": "'", "\u2019": "'", "\u201a": "'", "\u201c": '"', "\u201d": '"',
          "\u201e": '"', "\u2013": "-", "\u2014": "-", "\u2011": "-", "\u2212": "-",
          "\u2026": "..."}  # fmt: skip
_MARKDOWN = re.compile(r"\*+|`+|^#+\s+")


def clean(text: str, limit: int) -> str:
    """One line the bundled fonts can draw: Latin letters and plain signs, cut at a word."""
    plain = " ".join("".join(_PLAIN.get(ch, ch) for ch in text).split())
    plain = "".join(ch for ch in _MARKDOWN.sub("", plain) if " " <= ch <= "\u017f")
    plain = " ".join(plain.split())
    if len(plain) > limit:
        plain = plain[:limit].rsplit(" ", 1)[0].rstrip(" ,;:-") + "..."
    return plain


def _text(value: object, limit: int) -> str:
    if not isinstance(value, str):
        raise ValueError("not a text")
    return clean(value, limit)


def parse(content: str) -> Encore:
    """The model's JSON as an Encore; ValueError when it isn't what was asked for."""
    start, end = content.find("{"), content.rfind("}")
    data = json.loads(content[start : end + 1])  # ValueError when there is no JSON
    if not isinstance(data.get("awards"), list) or not isinstance(data.get("haiku"), list):
        raise ValueError("awards and haiku must be lists")
    awards = tuple((_text(a["title"], 60), _text(a["line"], 120)) for a in data["awards"][:3])
    haiku = tuple(_text(line, 60) for line in data["haiku"][:3])
    encore = Encore(_text(data["roast"], 320), awards, haiku, _text(data["tagline"], 70), True)
    if not (encore.roast and len(awards) == 3 and all(t and w for t, w in awards)
            and len(haiku) == 3 and all(haiku) and encore.tagline):  # fmt: skip
        raise ValueError("a part is missing")
    return encore


def template(y: Yapped) -> Encore:
    """The finale without an AI: the same shape, from the numbers."""
    if not y.my_typed:
        return _QUIET
    word = clean(y.share_word[0], 30) if y.share_word else ""
    word = word or "gg"
    third = ("The Night Shift Medal",
             f"Busiest at {y.peak_hour}:00. The team thanks you, probably.")  # fmt: skip
    return Encore(
        roast=(f"The jury read all {y.my_typed:,} of your yaps. It needs a lie-down. "
               "The verdict: guilty of yapping, sentenced to another year of it."),
        awards=(
            ("Lifetime Achievement in Yapping",
             f"{y.my_words:,} words. Nobody else was nominated."),
            ("Best Original Word", f'"{word}". Again. And again.'),
            third,
        ),
        haiku=("Fingers on the keys", f"{y.played_matches:,} matches, still talking",
               "The point stands empty"),
        tagline="Certified loud. Peer-reviewed by nobody.",
    )  # fmt: skip


_QUIET = Encore(
    roast=("The jury looked for your yaps and found none. Either you are very wise, or your "
           "keyboard is broken. Both are respected."),
    awards=(("The Silent Treatment Trophy", "Not one typed yap. The chat misses you."),
            ("Best Supporting Silence", "You let everyone else finish. Every time."),
            ("Most Mysterious Teammate", "Nobody knows what you think. Powerful.")),
    haiku=("The chat box is still", "Somewhere a teammate types gg", "You just nod and play"),
    tagline="Says nothing. Still made the show.",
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
        try:
            cost = float((answer.get("usage") or {}).get("cost"))
        except (TypeError, ValueError, AttributeError):  # no price came back: not for free
            cost = UNKNOWN_COST
        spend.add(cost)
        log.info("yapped: the AI's finale cost $%.4f (%d lines went along)", cost, len(level2))
        return parse(answer["choices"][0]["message"]["content"])
    except urllib.error.HTTPError as error:
        log.info("yapped: OpenRouter said %s", error.code)
        return NO_PROVIDER if error.code == 404 else ai_translate._HTTP.get(error.code, FAILED)
    except (urllib.error.URLError, TimeoutError, OSError, http.client.HTTPException) as error:
        log.info("yapped: OpenRouter not reached (%s)", type(error).__name__)
        if isinstance(error, TimeoutError) or "timed out" in str(error):  # billed anyway
            spend.add(UNKNOWN_COST)
        return ai_translate.OFFLINE
    except (ValueError, KeyError, IndexError, TypeError, AttributeError) as error:
        log.info("yapped: odd answer from the AI (%s)", type(error).__name__)
        return FAILED


BUSY = "The AI is already writing. One moment."
IN_MATCH = "Ask again after this match: I leave the database alone while you play."
_asking = threading.Lock()  # one request at a time, so two clicks can't both slip under the cap


@dataclass
class Finale:
    """What the encore slide and the share picture show, and how to ask for a new one."""

    encore: Encore  # the kept AI answer, else the template
    ask: Callable[[bool], "Encore | str"] | None = None  # (own lines too?) -> blocks; None: no key
    changed: list[Callable[[], None]] = field(default_factory=list)  # told after a new answer


def write(db: Path, y: Yapped, key: str, me: tuple[str, ...], crew: tuple[str, ...], cap: float,
          spend: ai_translate.Spend, cache: Cache, with_lines: bool,
          send: Callable[..., dict] | None = None) -> Encore | str:  # fmt: skip
    """The whole click: the lines (if wanted), one request, the answer kept. Blocks. An answer
    that names you or your crew is no answer: it would end up on the share picture."""
    if not _asking.acquire(blocking=False):
        # another click (maybe from a show closed meanwhile) is being answered: its answer is
        # this one's too, not a second request
        if not _asking.acquire(timeout=TIMEOUT_S + 10):
            return BUSY
        _asking.release()
        return cache.get(y.year) or BUSY
    try:
        level2 = lines(db, y, me, crew) if with_lines else []
        answer = ask(key, facts(y), level2, cap, spend, send)
        if isinstance(answer, Encore):
            # the tagline goes on the share picture: never with your or your crew's name on it
            own = {yapped.name_key(name) for name in (*me, *crew)} - {""}
            said = {yapped.name_key(word) for word in answer.tagline.split()}
            if own & (said | {word[:-1] for word in said if word.endswith("s")}):
                answer = replace(answer, tagline=template(y).tagline)
            cache.put(y.year, answer)
        return answer
    except sqlite3.Error as error:  # the lines couldn't be read: nothing was sent
        log.info("yapped: no finale, the database couldn't be read (%s)", type(error).__name__)
        return FAILED
    finally:
        _asking.release()
