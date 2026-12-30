"""The text the voice gets (#982, step 3): a chat line as somebody would read it out.

A pure function, no state: `for_voice(text, lang)` gives the words to speak, or "" when nothing
of the line can be said (then it is skipped). What it does:

- shorthand is spelled out, per language: "gg wp ty" -> "good game, well played, thank you";
  in a German line "kp" -> "kein Problem". A German line knows the English gaming words too.
- words that are said as letters stay letters: "ff" -> "F F", "dps" -> "D P S".
- a short word without a vowel that isn't known ("kp" in an English line, "smh") is left out:
  better a word missing than a guess.
- kaomoji, emoticons, emoji, icon tags, the icon mark and links are not spoken; "UwU" and
  "OwO" are (#1018).
- "sooooo" -> "soo", "!!!!!" -> "!", "hahahaha" -> "haha".
- swearing is read as typed.
- what identifies an account is left out (#1096, Marv 2026-12-30), for the PC's voice and the
  online ones alike, so no full BattleTag or handle is spoken or leaves the PC:
  "Noodle#12345" -> "Noodle", "@noodle" -> "a handle". Also as the reader spaces a tag
  ("Noodle #1234", "Noodle# 1234", "Noodle#12 345"). "#1", "top #500", "@8", "@all" and
  "meet @ point" are no accounts.
  `no_account` does the same for the name in front of a line. The stored line keeps it all.
"""

import re
import unicodedata

GLYPH = "\u25c7"
_ICON = re.compile(r"\[icon:[a-z0-9-]+\]")
_LINK = re.compile(
    r"(?:https?://|www\.)\S+|\b[\w-]{2,}(?:\.[\w-]+)*\.(?:com|net|org|gg|tv|io)\b(?:/\S*)?",
    re.IGNORECASE,
)
# Emoticons that have letters or digits in them; the ones made of signs only go with every
# other word that has nothing to say.
_EMOTICON = re.compile(
    r"(?<![\w])(?:[:;=][-'^o]?[DPpOo03sSxXcC]|[xX][dD]+|[:;=]-?[()\[\]/\\|*]|<3+|</3|"
    r"[oO][._][oO]|0_0|[tT][._][tT]|\^[._-]?\^|>[._]<|[-;][._][-;]|:'?[()])(?![\w])"
)
_SAME_SIGN = re.compile(r"([!?.,~*_-])\1+")
_MIXED_SIGNS = re.compile(r"(?:[!?]){3,}")
_LONG = re.compile(r"([^\W\d_])\1{2,}")  # "sooooo": three or more of one letter, never digits
_LAUGH = re.compile(
    r"\b((?:ha|he|hi|ja|je|ji|ho|xa|ah|ih){2})(?:ha|he|hi|ja|je|ji|ho|xa|ah|ih|h|a)*\b",
    re.IGNORECASE,
)
_BRACKETS = re.compile(r"\(([^()]*)\)")
# A BattleTag's number (#1096): digits, also read as letters (I, l, O), with at least one real
# digit. Right behind a name from three on, whatever follows it, also with one space the
# reader put inside ("Noodle#12 345"). Anywhere else behind a # from four on: after a space
# ("Noodle #1234"), alone, behind another tag. "top #500" is a rank and "#1" a place.
_N = r"[\dIlOo]"
_TAG = re.compile(
    rf"(?<=\w)#\s*(?=[IlOo ]{{0,6}}\d)"
    rf"(?:{_N}{{3,}}(?:\s{_N}{{1,3}}(?!\w))?|{_N}{{1,2}}\s{_N}{{2,}}(?!\w))"
)
_TAG_NUMBER = re.compile(rf"#\s*(?=[IlOo]*\d){_N}{{4,}}")
# "@noodle", also right behind a word ("me@noodle") or another @. A letter comes first: "@8"
# is a time, "@_@" a face, "meet @ point" a place.
_HANDLE = re.compile(r"@+_*[^\W\d_][\w.-]*")
HANDLE = {"en": "a handle", "de": "ein Handle"}
# said to many, nobody's account
NO_HANDLE = frozenset({"all", "team", "everyone", "here", "alle"})
_WORD = re.compile(r"[^\W_]+(?:['\u2019][^\W_]+)*")
_VOWELS = set("aeiouyäöüáéíóúàèìòùâêîôûãõ")

# Spelled out. One meaning only: a word with two readings stays out (it is left as typed).
EN = {
    "gg": "good game", "ggs": "good games", "ggwp": "good game, well played",
    "wp": "well played", "gl": "good luck", "hf": "have fun", "glhf": "good luck, have fun",
    "ty": "thank you", "tysm": "thank you so much", "thx": "thanks", "tnx": "thanks",
    "np": "no problem", "yw": "you're welcome", "pls": "please", "plz": "please",
    "u": "you", "ur": "your", "r": "are", "bc": "because", "cuz": "because",
    "brb": "be right back", "bbl": "be back later", "omg": "oh my god", "idk": "I don't know",
    "idc": "I don't care", "ikr": "I know, right", "imo": "in my opinion",
    "tbh": "to be honest", "ngl": "not gonna lie", "nvm": "never mind", "ppl": "people",
    "rn": "right now", "btw": "by the way", "gj": "good job", "nt": "nice try",
    "ns": "nice shot", "mb": "my bad", "sry": "sorry", "srry": "sorry", "gn": "good night",
    "wb": "welcome back", "jk": "just kidding", "irl": "in real life",
    "atm": "at the moment", "dw": "don't worry", "fr": "for real", "tho": "though",
    "w8": "wait", "gr8": "great", "m8": "mate", "l8r": "later", "b4": "before",
    "omw": "on my way", "lmk": "let me know", "gtg": "got to go", "g2g": "got to go",
    "wdym": "what do you mean", "ofc": "of course", "obv": "obviously", "prob": "probably",
    "gz": "congrats", "grats": "congrats", "dmg": "damage", "supp": "support",
    "supps": "supports", "kk": "okay", "vs": "versus", "lvl": "level", "rly": "really",
    "thnx": "thanks", "tmr": "tomorrow", "tmrw": "tomorrow", "msg": "message",
    "u2": "you too",
    # Marv wants to hear these (#1018), though they began as faces: said as they are read out
    "uwu": "oo-woo", "owo": "oh-woh",
}  # fmt: skip
# The English ones every chat uses, whatever its language; the rest only in an English line.
_EVERYWHERE = (
    "gg ggs ggwp wp gl hf glhf ty tysm thx np pls plz omg idk brb gj nt ns mb sry gz uwu owo u2"
)
EVERYWHERE = frozenset(_EVERYWHERE.split())
DE = {
    "kp": "kein Problem", "ka": "keine Ahnung", "kb": "kein Bock",
    "wg": "wie geht's", "vllt": "vielleicht", "vlt": "vielleicht", "evtl": "eventuell",
    "hdl": "hab dich lieb", "hdgdl": "hab dich ganz doll lieb", "bb": "bis bald",
    "bd": "bis dann", "lg": "liebe Grüße", "mfg": "mit freundlichen Grüßen",
    "iwie": "irgendwie", "iwas": "irgendwas", "iwann": "irgendwann", "iwo": "irgendwo",
    "eig": "eigentlich", "eigtl": "eigentlich", "jz": "jetzt", "jtz": "jetzt",
    "nix": "nichts",
    "sry": "sorry", "omg": "oh mein Gott", "glw": "Glückwunsch", "gz": "Glückwunsch",
    "dd": "danke dir", "vd": "vielen Dank", "thx": "danke", "ty": "danke", "pls": "bitte",
    "plz": "bitte", "bidde": "bitte", "gn8": "gute Nacht", "n8": "Nacht", "wmd": "was machst du",
    "wd": "wieder da", "zzgl": "zuzüglich", "zb": "zum Beispiel", "bzw": "beziehungsweise",
    "usw": "und so weiter", "ggf": "gegebenenfalls", "mmn": "meiner Meinung nach",
    "idk": "keine Ahnung", "np": "kein Problem", "nr": "Nummer",
}  # fmt: skip
# Said letter by letter, in every language.
_LETTERS = (
    "ff ez dps hp cd op mvp potg afk pc fps ms qp ow dva hps kda xp gpu cpu pvp pve "
    "dc vc lfg sr mmr tv km kd gm "
    "wtf wth stfu gtfo ffs fml smh tf idgaf"
)
LETTERS = frozenset(_LETTERS.split())
# Words without a vowel that are words all the same.
_SOUNDS = "hm hmm mhm mm pff psst shh brr grr"
SOUNDS = frozenset(_SOUNDS.split())


def _letters(word: str) -> str:
    return " ".join(word.upper())


def _word(word: str, lang: str) -> str:
    low = word.lower()
    if lang == "de" and low in DE:
        return DE[low]
    if low in LETTERS:
        return _letters(low)
    if low in EN and (lang == "en" or low in EVERYWHERE):
        return EN[low]
    if low.isalpha() and 2 <= len(low) <= 4 and not (_VOWELS & set(low)) and low not in SOUNDS:
        return ""  # unknown shorthand: left out, not guessed
    if len(word) > 1 and word.isupper():
        return low  # SHOUTING is not spelling
    return word


def _plain(ch: str) -> bool:
    """A letter or digit a voice can say: Latin with its accents and umlauts, no phonetic or
    other alphabets (kaomoji are built from those)."""
    return ch.isalnum() and ord(ch) < 0x250


def sayable(name: str) -> bool:
    """A name has a letter or digit the voice can say; one in another script is only a noise."""
    return any(_plain(ch) for ch in name)


def _face(token: str) -> bool:
    """ "d(^_^)b", "(>_<)": brackets with at least as many signs as letters in them."""
    for inner in _BRACKETS.findall(token):
        signs = sum(1 for ch in inner if not _plain(ch))
        if signs and signs >= len(inner) - signs:
            return True
    return False


def _no_account(text: str, lang: str) -> str:
    while True:  # "Noodle#1234#5678": what is left may be a tag again
        less = _TAG_NUMBER.sub(" ", _TAG.sub("", text))
        if less == text:
            break
        text = less
    word = HANDLE.get(lang, HANDLE["en"])

    def handle(match: re.Match) -> str:
        if match.group(0).lstrip("@_").lower() in NO_HANDLE:
            return match.group(0)
        glued = match.start() > 0 and (text[match.start() - 1].isalnum()
                                       or text[match.start() - 1] == "_")  # fmt: skip
        return (" " if glued else "") + word

    return _HANDLE.sub(handle, text)


def no_account(text: str, lang: str = "en") -> str:
    """Without what identifies an account (#1096): a BattleTag as its name, a handle as "a
    handle". For the name in front of a line; `for_voice` does it for the line itself."""
    text = unicodedata.normalize("NFKC", text or "")  # a full-width sign is the sign
    return " ".join(_no_account(text, (lang or "en").lower()).split())


def for_voice(text: str, lang: str = "en") -> str:
    """The line as the voice says it; "" when there is nothing to say."""
    lang = (lang or "en").lower()
    text = unicodedata.normalize("NFKC", text or "")
    text = _ICON.sub(" ", text).replace(GLYPH, " ")
    text = _LINK.sub(" ", text)
    # After icons and links are out (an icon between name and number, an @ in a link), and
    # before anything else: nothing after it may bring a tag back together.
    text = _no_account(text, lang)
    text = " ".join(token for token in text.split() if not _face(token))
    text = _EMOTICON.sub(" ", text)
    # emoji and other pictures: symbols, private-use and unassigned characters
    text = "".join(" " if unicodedata.category(ch) in ("So", "Sk", "Co", "Cn", "Cs") else ch
                   for ch in text)  # fmt: skip
    text = _LAUGH.sub(lambda m: m.group(1), text)
    text = _LONG.sub(lambda m: m.group(1) * 2, text)
    text = _SAME_SIGN.sub(r"\1", text)
    text = _MIXED_SIGNS.sub(lambda m: "?!" if "?" in m.group(0) and "!" in m.group(0)
                            else m.group(0)[0], text)  # fmt: skip
    said: list[str] = []
    phrase = False  # the word before was spelled out into several: a comma keeps them apart
    for token in text.split():
        if not any(_plain(ch) for ch in token):
            # signs only: a kaomoji or decoration. A sentence's end stays with the word before.
            if said and token in ("!", "?", ".", "?!", "!?") and said[-1][-1].isalnum():
                said[-1] += token
            continue
        if sum(_plain(ch) for ch in token) * 2 < len(token) and len(token) > 3:
            continue  # more signs than letters: a kaomoji with a face made of letters
        spoken = _WORD.sub(lambda m: _word(m.group(0), lang), token)
        grew = " " in spoken and " " not in token and not spoken.isupper()
        if grew and phrase and said and said[-1][-1].isalnum():
            said[-1] += ","
        if not spoken.strip():  # a word that was left out
            continue
        phrase = grew
        said.append(spoken)
    line = " ".join(part for part in said if any(_plain(ch) for ch in part))
    line = re.sub(r"\s+([!?.,])", r"\1", line)
    return line.strip(" ,;:-_~*")
