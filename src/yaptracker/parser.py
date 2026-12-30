"""OCR lines -> chat lines: kind, channel, speaker, hero, text (formats verified in #13).

Shapes seen on real 2560x1440 screenshots (brackets wrap the name, not the channel):
  [Name]: text                          typed chat; team/match/group is only known from the icon
                                        colour (#14), so channel stays "unknown" here
  Name (Hero): text                     comms wheel -> team
  Name (Hero) to you: text              ... with a target
  Name (Hero) to Other (Hero): text
  Name (Hero) wants to stop the robot!  ... without a colon
                                        (Hero) is one of the game's heroes: any other "(...)"
                                        belongs to the text, e.g. a kaomoji (#887)
  [Name] started playing Overwatch.     system (bracketed name, no colon; a few known phrases)
  [Name] text                           any other phrase: typed chat, OCR lost the colon
  You have joined a group!              system without a name (_NAMELESS_SYSTEM)
  Name switched to Ashe (was Sierra).   system: a hero switch (#262, hero_switches)
  Your report was successfully received.  system: the game's answer to a report (#755)
  [Match] ...                           input line of the open chat box -> ignored; with a
                                        colon too, where it stands apart under the chat (#755)
Long messages wrap onto a closer-spaced line without icon; those are joined.
"""

import re
import statistics
from collections.abc import Callable
from dataclasses import dataclass, replace

from yaptracker import callouts, game_lists, hero_switches
from yaptracker.capture.source import Region
from yaptracker.glyphs import GLYPH
from yaptracker.ocr.engine import OcrLine
from yaptracker.quality import reading_quality

_COLON = r"\s*[:：;]\s*"
_TYPED = re.compile(r"^\[(?P<name>[^\]\s]+)\][^\s:：]?" + _COLON + r"(?P<text>.*)$")
# The closing bracket is sometimes misread ("[Name1: hi"); keep what OCR saw as the name.
_TYPED_NO_BRACKET = re.compile(r"^\[(?P<name>[^\]\s:：]+)" + _COLON + r"(?P<text>.*)$")
# Both brackets misread as I, l, 1 or | ("IBravolnCharliel: hi", #329): the name without them.
_TYPED_MISREAD = re.compile(
    r"^[\[Il1|](?P<name>[^\s:：;\[\]]{2,})[\]Il1|]" + _COLON + r"(?P<text>.*)$"
)
# Nothing readable between the brackets (#686): a name of one or two tiny marks OCR finds no
# letter in ("[]: she looks like a cartoon"). Still a message of its own, by somebody.
# Also when OCR lost the colon ("[] hi there"), as for "[Name] text".
_TYPED_UNREAD = re.compile(r"^\[\s*\](?:" + _COLON + r"|\s+)(?P<text>.*)$")
# The match clock read as a typed line (#1108): "[02:47" is a line by "02" saying "47". No
# name is only digits (a BattleTag starts with a letter), so digits saying digits is no chat.
_DIGITS = re.compile(r"\d{1,3}")
UNREADABLE = "?"  # the speaker of such a line: shown as it is, never linked to a player
_COMMS = re.compile(
    r"^(?P<name>[^\s\[\]()]+)\s*\((?P<hero>[^)]+)\)"
    r"(?:\s+to\s+(?P<target>you|[^\s()]+)(?:\s*\((?P<target_hero>[^)]+)\))?)?"
    r"(?:" + _COLON + r"(?P<text>.*)|\s+(?P<action>wants to .*))$"
)
_NEW_HERO = re.compile(r"^[A-Z\u00c0-\u00de][\w.:' -]{2,}$")  # "Newhero", never "l" or "o_o"
_COMMS_START = re.compile(r"^[^\s\[\]()]+\s*\((?P<hero>[^)]+)\)")
_SYSTEM_NAMED = re.compile(r"^\[(?P<name>[^\]]+)\]\s+(?P<text>[^:：\s].*)$")
# The few system lines with a [Name] in front (#13, #184). Any other "[Name] text" is typed
# chat whose colon OCR lost ("[Name] WW", "[Name] fun game :3").
_NAMED_SYSTEM = (
    r"(?:started|stopped) playing\b",  # a friend coming online or going offline (#306)
    r"started spectating\b",  # often in the debug samples (#306)
    r"(?:has )?joined the (?:game|group)\b",
    r"(?:has )?l?eft the (?:game|group)\b",  # "eft the game.": OCR lost the l (#403)
    r"is now (?:online|offline|the group leader)\b",
    r"invited you\b",
    r"was invited to the group\b",  # Void's crop (#228)
    r"(?:accepted|declined) your\b",
)
_SYSTEM_PHRASE = re.compile(r"^(?:" + "|".join(_NAMED_SYSTEM) + ")", re.IGNORECASE)
# A colon OCR read twice ("[Name]: : WW") is not part of the text; ":3" and ":)" are.
_STRAY_COLON = re.compile(r"^(?:[:：;.]\s+)+")
# System lines without a [Name] (yellow i icon). Each is how a line starts; add new ones here as
# the debug samples (#63) show them.
_NAMELESS_SYSTEM = (
    r"You have joined a group",
    r"You have left the group",
    r"You left the group",
    r"You endorsed .+",
    r"\d+ friends? playing Overwatch",  # "1 friend playing Overwatch." (#101)
    r"Endorsement Received",  # after a match, in the menu (#176)
    r"\S+'s group wants to stay as a team",
)
_SYSTEM_PLAIN = re.compile(r"^(?:" + "|".join(_NAMELESS_SYSTEM) + ")")
# The game's answer once you've reported a player (#755): a system row of its own, without a
# name, under the line it came after; also misread ("Vour renort was successfully received").
# Every reading in Marv's samples is this English one; no German client sample yet.
REPORT_ANSWER = "Your report was successfully received."
_ANSWER_SAME = 85  # fuzzy ratio, as for the chat field's hint
# Comms-wheel callouts that end with an icon (#259; seen in Marv's samples: 👍, the group-up
# arrows, the fall-back arrow, a health cross). "Hello!" and "Enemy X!" have none.
ICON_CALLOUTS = frozenset({"thanks!", "group up!", "fall back!", "i need healing!"})
_INPUT = re.compile(r"^\[(Match|Team|Group)\](?!" + _COLON + ")")
# The empty chat field's hint (#422): input whatever is read before it ("[Match]: PRESS TAB TO
# CYCLE CHANNELS" with a misread colon was stored as a line from "Match"). Every reading in
# Marv's samples is this English one; no German client sample yet.
HINT = "PRESS TAB TO CYCLE CHANNELS"
_PROMPT = re.compile(r"^\[?(?P<word>[A-Za-z]{3,6})\](?!\s*" + _COLON + ")")
_PROMPTS = ("Match", "Team", "Group")
_REPORT = re.compile(r"\s*\[Report\](?:\s*" + GLYPH + r")*\s*$")  # a ◇ after it isn't an icon
# Overwatch puts no icon after a system line's text: a ◇ there is the map behind it (#402).
_TRAILING_GLYPH = re.compile(r"(?:\s*" + GLYPH + r")+\s*$")


@dataclass(frozen=True)
class ChatLine:
    kind: str  # message | comms | system | input | cut | unknown
    channel: str  # team | match | group | system | unknown
    text: str
    confidence: float
    box: Region
    speaker: str | None = None
    hero: str | None = None
    target: str | None = None  # "you" or a name, for comms lines
    flagged: bool = False  # Overwatch appended a [Report] link
    role: str | None = None  # "me" / "crew" once the identity is applied (#74)
    head: Region | None = None  # the first row: where the channel icon sits (#173)

    @property
    def quality(self) -> float:
        """Confidence minus junk characters (#195): which reading of a line to keep."""
        return reading_quality(self.text, self.confidence)


def _answer_ratio(text: str) -> float:
    from rapidfuzz import fuzz

    plain = " ".join(text.replace(GLYPH, " ").split()).rstrip(".").lower()
    return fuzz.ratio(plain, REPORT_ANSWER.rstrip(".").lower())


def _report_answer(text: str) -> bool:
    """The game's answer to a report, as all of the row's text (#755)."""
    return _answer_ratio(text) >= _ANSWER_SAME


def _without_report_answer(text: str) -> str:
    """The row without the report answer OCR read onto its end (#755): "[Bo]: gg Your report
    was successfully received." is "[Bo]: gg". Only after a line's start with something said:
    a player who types the sentence said it."""
    starts = [m.start() for m in re.finditer(r"\S+", text)][1:]  # a word stays before it
    tails = starts[-len(REPORT_ANSWER.split()) - 1 :]  # its words; OCR may split one
    ratio, start = max(((_answer_ratio(text[s:]), s) for s in tails), default=(0.0, 0))
    before = text[:start].rstrip()
    if ratio < _ANSWER_SAME or not _starts_line(before) or before[-1] in ":：;":
        return text
    return before


def _comms(text: str) -> re.Match | None:
    """The comms-wheel line this text is (#887). The "(...)" after the name is a hero only when
    it is one of the game's, give or take a misread letter: a typed line read without its
    brackets, with a kaomoji or any "(...)" in it, was taken for a callout by a made-up hero,
    in team chat. A hero the bundled list doesn't know yet (a new season) still counts when it
    is written like a name and the line is to somebody or says a wheel phrase."""
    m = _COMMS.match(text)
    if m is None:
        return None
    # "Name (Hero) to Other (Hero):": one real hero of the two is enough, the other may be new
    if any(game_lists.hero_like(hero) for hero in (m["hero"], m["target_hero"])):
        return m
    if not _NEW_HERO.match(m["hero"]):
        return None
    said = (m["text"] or m["action"] or "").strip()
    return m if m["target"] or (said and callouts.is_phrase(said)) else None


def _comms_start(text: str) -> bool:
    """A wheel line's beginning, as far as it's read: "Name (Hero)" with a real hero."""
    m = _COMMS_START.match(text)
    if m is None:
        return False
    return game_lists.hero_like(m["hero"]) or _comms(text) is not None


def _starts_line(text: str) -> bool:
    if hero_switches.line(text):  # "Name switched to Ashe (was Sierra)." (#262)
        return True
    if _report_answer(text):  # its own row, never a wrap of the line above (#755)
        return True
    if _comms_start(text):
        return True
    return any(p.match(text) for p in (_TYPED, _TYPED_NO_BRACKET, _TYPED_MISREAD, _TYPED_UNREAD,
                                       _SYSTEM_NAMED, _SYSTEM_PLAIN, _INPUT))  # fmt: skip


# The channel icon read as a word: empty (" Name (Hero): Hello!") or a mark or digit
# ("* Name (Hero): Hello!", "0 [Name] left the game.", #403).
_ICON_WORD = re.compile(r"^(?:[^\s\w]{1,2}|\W?\d)\s+")


def _without_icon_word(line: OcrLine) -> OcrLine:
    """The line without its icon read as a word, if what's left starts a line. Its box then
    starts at the first real word, so the icon is found left of it again."""
    text = line.text.strip()
    icon: str | None = ""
    if (m := _ICON_WORD.match(text)) and not _starts_line(text) and _starts_line(text[m.end() :]):
        text, icon = text[m.end() :], m[0].strip()
    if text == line.text:
        return line
    parts = line.parts
    while len(parts) > 1 and parts[0][0].strip() in ("", icon):
        icon = icon if parts[0][0].strip() == "" else None  # only one word was the icon
        parts = parts[1:]
    box = line.box
    if parts != line.parts:
        x0, y0 = min(b.x for _, b in parts), min(b.y for _, b in parts)
        x1 = max(b.x + b.width for _, b in parts)
        y1 = max(b.y + b.height for _, b in parts)
        box = Region(x0, y0, x1 - x0, y1 - y0)
    return replace(line, text=text, box=box, parts=parts)


def _misread_prompt(text: str) -> bool:
    """The chat field's prompt read badly: "[Mateh] hi", "Match] hi" (#254). Its text is what
    tells the input row; finding it by its frame was taken out (#759). Never a system line like
    "[Teams] started playing Overwatch."."""
    from rapidfuzz import fuzz

    m = _PROMPT.match(text)
    if m is None or _SYSTEM_PHRASE.match(text[m.end() :].strip()):
        return False
    return any(fuzz.ratio(m["word"].lower(), p.lower()) >= 80 for p in _PROMPTS)


def _prompt_alone(line: OcrLine) -> bool:
    """The row is the prompt and nothing else: "[Match]", also "[Mateh]" or "Match]"."""
    text = line.text.replace(GLYPH, "").strip()
    return bool(_PROMPT.fullmatch(text)) and _misread_prompt(text)


def is_input_hint(text: str) -> bool:
    """The empty chat field's hint, also misread ("RRESS TAB TO CYCLE CHANNELS", #422)."""
    from rapidfuzz import fuzz

    return len(text) >= len(HINT) // 2 and fuzz.partial_ratio(HINT, text.upper()) >= 85


def _classify(text: str, confidence: float, box: Region) -> ChatLine:
    text = _without_report_answer(text)  # first: a [Report] link may stand before it
    flagged = bool(_REPORT.search(text))
    text = _REPORT.sub("", text)
    line = ChatLine("unknown", "unknown", text, confidence, box, flagged=flagged)
    if _INPUT.match(text) or _misread_prompt(text) or is_input_hint(text):
        return replace(line, kind="input")
    if m := _comms(text):
        # Text can be empty: "Name (Hero) to Other (Hero):" with the message on the next line.
        said = (m["text"] or m["action"] or "").strip()
        if said:  # as the wheel says it (#290); a fragment ("My", "/ Enemy") is no line
            normal = callouts.normalise(said)
            if normal is None:
                return replace(line, kind="cut")
            said = normal
        # Its icon is always there, even when the picture check missed it (#259).
        if said.lower() in ICON_CALLOUTS:
            said = f"{said} {GLYPH}"
        hero = game_lists.hero(m["hero"]) or m["hero"]  # "Zenyata" -> Zenyatta (#276)
        return replace(line, kind="comms", channel="team", speaker=m["name"], hero=hero,
                       target=m["target"], text=said)  # fmt: skip
    typed = _TYPED.match(text) or _TYPED_NO_BRACKET.match(text) or _TYPED_MISREAD.match(text)
    if m := typed:
        said = _STRAY_COLON.sub("", m["text"].strip())
        if _DIGITS.fullmatch(m["name"]) and _DIGITS.fullmatch(said):
            return replace(line, kind="cut")  # the game's clock or a score, behind the chat
        return replace(line, kind="message", speaker=m["name"], text=said)
    if m := _TYPED_UNREAD.match(text):
        if not re.search(r"[:：;]", text[: m.start("text")]) and _SYSTEM_PHRASE.match(m["text"]):
            # "[] started playing Overwatch.": a friend notice about such a player (#686)
            text = _TRAILING_GLYPH.sub("", text)
            return replace(line, kind="system", channel="system", speaker=UNREADABLE, text=text)
        said = _STRAY_COLON.sub("", m["text"].strip())
        return replace(line, kind="message", speaker=UNREADABLE, text=said)
    if m := _SYSTEM_NAMED.match(text):
        if _SYSTEM_PHRASE.match(m["text"]):
            text = _TRAILING_GLYPH.sub("", text)
            return replace(line, kind="system", channel="system", speaker=m["name"], text=text)
        return replace(line, kind="message", speaker=m["name"], text=m["text"].strip())
    if switch := hero_switches.line(text):
        # A hero switch (#262): its own line, not a wrap of the yap above. Overwatch shows it
        # with the team's icon and colour; it's kept as a system line, as nobody said it.
        text = _TRAILING_GLYPH.sub("", text[text.index(switch.name) :])  # "*Name": the icon
        return replace(line, kind="system", channel="system", speaker=switch.name, text=text)
    if _SYSTEM_PLAIN.match(text):
        return replace(line, kind="system", channel="system", text=_TRAILING_GLYPH.sub("", text))
    if _report_answer(text):  # as the game says it, however it was read (#755)
        return replace(line, kind="system", channel="system", text=REPORT_ANSWER)
    return line


# Row distances in row heights, middle to middle, measured on real 1440p frames (#676): a
# wrap row is 1.0-1.2 under its line, a new message 1.3 and more. Up to WRAP_SURE it is a wrap
# when it stands under the row's start; from WRAP_DOUBT on, when it has no icon of its own.
WRAP_FROM, WRAP_DOUBT, WRAP_SURE, WRAP_TO = 0.8, 0.95, 1.2, 1.4
WRAP_ALIGNED = 0.5  # row heights left or right of the row above
TALL_FRAME = 1.25  # the frame's row height against the two rows' own: above it, no sure wrap
# A wrap row starts where its line starts: between 0.18 of the line's width left of it and 0.17
# right of it in 36 real wraps, never more than 3.1 row heights away. A row that starts past
# the line's middle and that far right is something on the screen behind the chat, like a game
# badge under the end of a line (#848). Both: under a short row (the chat field's prompt), a
# player card's name starts past the middle and is still read with it (#755).
WRAP_START, WRAP_ASIDE = 0.5, 5.0
# The open chat's input field is a box of its own under the chat: its prompt row stood 1.9-2.9
# row heights under the row above it in 255 real frames, lines 1.2-1.7 under theirs (#755).
PROMPT_APART = 1.8


def _middle(box: Region) -> float:
    return box.y + box.height / 2


def _cut_name(text: str) -> bool:
    """A top row "[]: ...": more likely a name cut in half than one nobody can read. Not a
    friend notice ("[] started playing Overwatch."): that is often the only row there is."""
    m = _TYPED_UNREAD.match(text)
    return m is not None and not _SYSTEM_PHRASE.match(m["text"])


def _union(a: Region, b: Region) -> Region:
    x0, y0 = min(a.x, b.x), min(a.y, b.y)
    x1, y1 = max(a.x + a.width, b.x + b.width), max(a.y + a.height, b.y + b.height)
    return Region(x0, y0, x1 - x0, y1 - y0)


def parse(
    ocr_lines: list[OcrLine],
    has_icon: Callable[[Region], bool] = lambda box: False,
    clipped: Callable[[Region, list[Region]], bool] = lambda box, below: False,
) -> list[ChatLine]:
    """Every OCR line ends up in exactly one ChatLine; nothing is silently dropped.
    `has_icon(box)`: the row has its own channel icon, so it's never a wrap (#329).
    `clipped(box, below)`: the picture shows the top row cut off, judged against the boxes of
    the rows below it (top_row.clipped, #632)."""
    if not ocr_lines:
        return []
    ocr_lines = [_without_icon_word(line) for line in ocr_lines]
    height = statistics.median(line.box.height for line in ocr_lines)
    first = ocr_lines[0]
    # The top line of a scrolled chat is cut in half: no readable start, low confidence.
    # ...or it reads like a line, weakly, and the picture shows it cut (#632): a reader trained
    # on chat makes something line-shaped of half a row.
    # A name cut in half reads as "[]:" too: a weak top row with it is a cut row, not a line
    # by somebody whose name can't be read (#686).
    top_is_cut = first.confidence < 0.9 and (
        not _starts_line(first.text) or _cut_name(first.text)
        or clipped(first.box, [line.box for line in ocr_lines[1:]])
    )  # fmt: skip
    groups: list[list[OcrLine]] = []
    for i, line in enumerate(ocr_lines):
        previous = ocr_lines[i - 1] if i else None
        # A wrapped line sits closer to the one above than a new message does, and has no start.
        # (Only the lower half of a cut line is visible, so its wrap sits even closer.)
        # From middle to middle (#676): a box starts higher with a "(" in the row and lower
        # without tall letters, so the tops of a wrap row were anything from 0.92 to 1.23
        # heights apart, the tops of two messages sometimes only 1.08.
        gap = _middle(line.box) - _middle(previous.box) if previous else 0
        under_cut = top_is_cut and len(groups) == 1
        low, doubt = (0, 0) if under_cut else (WRAP_FROM * height, WRAP_DOUBT * height)
        # Its own icon makes it a new line (#329), but only where the distance leaves a doubt:
        # text over a background of its own colour looks like an icon in every row (#676:
        # orange match chat over an orange wall), and no message starts this close, right
        # under the start of another. Scenery read as a row is close too, but elsewhere.
        # Not where scenery read as tall rows blew the frame's row height up: there two
        # messages stand "close" (2 of 4,555 measured line starts, both in one such frame).
        sure = (previous and gap < WRAP_SURE * height
                and abs(line.box.x - previous.box.x) <= WRAP_ALIGNED * height
                and height <= TALL_FRAME * min(line.box.height, previous.box.height))  # fmt: skip
        aside = previous and line.box.x - previous.box.x > max(
            WRAP_START * previous.box.width, WRAP_ASIDE * height)  # fmt: skip
        if (previous and not _starts_line(line.text) and low <= gap < WRAP_TO * height
                and not aside
                and (sure or (gap >= doubt and not has_icon(line.box)))
                and not hero_switches.line(previous.text)):  # one row, never wraps  # fmt: skip
            groups[-1].append(line)
        else:
            groups.append([line])

    result: list[ChatLine] = []
    for i, group in enumerate(groups):
        text = " ".join(line.text for line in group)
        confidence = min(line.confidence for line in group)
        box = group[0].box
        for line in group[1:]:
            box = _union(box, line.box)
        parsed = replace(_classify(text, confidence, box), head=group[0].box)
        # What's typed, read as a row of its own beside its prompt (#759): OCR joins the two when
        # they stand level, half a row apart it doesn't. Rows of the chat are never this close.
        beside = [g[0] for g in groups[max(0, i - 1) : i] + groups[i + 1 : i + 2]]
        if any(_prompt_alone(p) and p.box.x < box.x
               and abs(_middle(p.box) - _middle(group[0].box)) < WRAP_FROM * p.box.height
               for p in beside):  # fmt: skip
            result.append(replace(parsed, kind="input", speaker=None, text=text))
            continue
        # The prompt read with a colon (#755): a typed ":3" ("[Match]  :3"), or the border of a
        # player card opened over the field. A player called Match, at a line's distance under
        # the chat or with no chat above to tell (scenery far above), still speaks.
        if (i and parsed.kind == "message" and parsed.speaker in _PROMPTS
                and _middle(group[0].box) - _middle(groups[i - 1][-1].box)
                >= PROMPT_APART * height
                and any(r.kind in ("message", "comms", "system") for r in result)):  # fmt: skip
            parsed = replace(parsed, kind="input")
        # Said nothing yet: "Name (Hero) to Other (Hero):" before its next row shows up, or
        # "[Name]:" with the rest unread. Not a line until a read has its text (#424).
        empty = parsed.kind in ("message", "comms") and not parsed.text.strip()
        result.append(replace(parsed, kind="cut") if (i == 0 and top_is_cut) or empty else parsed)
    return result
