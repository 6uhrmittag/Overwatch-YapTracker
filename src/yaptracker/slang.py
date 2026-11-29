"""Words a reader may not know (#665): an English line goes out for a plain version when it has a
word that is neither a normal English word (SCOWL, `data/words_en.txt.gz`) nor a gaming or chat
term everybody in Overwatch knows, nor a hero or map name, nor a name from the chat. "Gg mandem
styll" -> ["mandem", "styll"]. Typos count too (cheap: the AI answers "=" and the line is
remembered); stretched letters don't ("sooooo" is "so").
"""

import gzip
import re
import unicodedata
from functools import cache
from importlib import resources

from yaptracker import game_lists, languages
from yaptracker.translate import SHORTHAND

# Gaming and chat terms the reader knows anyway (the prompt says so too, ai_translate).
_GAMING = (
    "gg ggs ggwp ggez wp ez gl hf glhf gj nt ns ff xd lol lul lmao lmfao rofl ty thx tyvm np rip "
    "brb afk omg wtf idk pls plz ok okay kk gn diff peel dive push ult ults ulting nerf nerfed "
    "buff buffed op noob noobs nub tank tanks dps supp supps support healer heals rez res cd "
    "cds nade boop flank flanker poke comp qp ranked smurf toxic tilt tilted carry throw "
    "throwing troll trolling bot bots mvp potg tbh imo idc btw irl dm gz grats uwu owo pog "
    "hehe haha hahaha hihi hmm mhm yea yeah yep yup nah nope u ur r ya im ive id ill youre "
    "dont cant wont didnt isnt doesnt thats whats lets ez pz rq ofc pc ps xbox lobby ping lag "
    "laggy "
    # informal words and swearing every chat has (not in SCOWL's size-35 lists)
    "bro bros dude gotta gonna wanna kinda sorta yall tho cuz cause yo ow aw ay ey eyy oof ugh "
    "umm um uh jk af tf sry sec pic pics ffs smh shit shitty fuck fucking fucked damn dammit "
    "crap hell bitch ass asshole wth lmk ikr nvm atm ty tysm "
    # heroes as players call them
    "rein zen bap brig torb sym widow junk rat hog jq ram doom dva soj kiri lw mauga ilari "
    "junkrat roadhog lucio"
)
GAMING = frozenset(_GAMING.split()) | SHORTHAND | languages.SLANG
_LETTERS = re.compile(r"[^\W\d_]+")
_ICON = re.compile(r"\[icon:[^\]]*\]")
_RUN = re.compile(r"(.)\1{2,}")  # three or more of a letter: stretched
_PAIR = re.compile(r"(.)\1+")
_LAUGH = re.compile(r"(?:[hjx]+[aeiou]+)+[hjx]*|a?ha+h*|he+h*|lo+l+|x+d+")  # "hahah", "jajaja"


@cache
def english() -> frozenset[str]:
    data = resources.files("yaptracker").joinpath("data", "words_en.txt.gz").read_bytes()
    return frozenset(gzip.decompress(data).decode("utf-8").split())


@cache
def _game_words() -> frozenset[str]:
    """Hero and map names, word by word: "Soldier: 76" -> soldier; "King's Row" -> king, row."""
    names = [*game_lists.lists().get("heroes", []), *game_lists.lists().get("maps", [])]
    words = {w for name in names for w in _LETTERS.findall(name.lower())}
    return frozenset(words | {_plain(w) for w in words})  # "lúcio" and "lucio"


def _plain(word: str) -> str:
    return unicodedata.normalize("NFKD", word).encode("ascii", "ignore").decode()


def _known(word: str, names: frozenset[str]) -> bool:
    if len(word) < 2 or word in names or _LAUGH.fullmatch(word):
        return True
    shorter = _RUN.sub(r"\1\1", word)  # "sooooo" -> "soo", "heereee" -> "heeree"
    single = _PAIR.sub(r"\1", word)  # "naah" -> "nah"; for normal words only when stretched
    if {word, shorter, single} & GAMING:  # ("yeet" isn't "yet")
        return True
    forms = {word, shorter, _plain(word)} | ({single} if shorter != word else set())
    return bool(forms & english() or forms & _game_words())  # "naïve" is "naive"


def unknown(text: str, names: set[str] | frozenset[str] = frozenset()) -> list[str]:
    """The words of `text` a reader of plain English may not know, in order, each once."""
    names = frozenset(n.lower() for n in names)
    found = []
    for word in _LETTERS.findall(_ICON.sub(" ", text).lower()):
        if word not in found and not _known(word, names):
            found.append(word)
    return found


def name_words(names: list[str | None]) -> frozenset[str]:
    """Speakers' names as words: "Tw1gs" -> tw, gs; "Pickle Rick" -> pickle, rick."""
    return frozenset(w for n in names if n for w in _LETTERS.findall(n.lower()))
