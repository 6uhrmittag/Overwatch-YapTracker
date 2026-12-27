"""Pocket phrasebook (#908): somebody writes in a language you don't read, and here are three
small phrases to type back, each with what it means. Built in, no network. The language comes
from the line's translation when it has one, else from two sure words."""

from nicegui import ui

from yaptracker import config, languages, reading_mode, runtime
from yaptracker.silly import Feature
from yaptracker.ui import backlog

OPEN_S = 120.0
WAITING = "the parrot is napping. new languages wake it up."
LATER = "the parrot is napping. i read this chat after the match."
PAUSED = "the parrot is napping. i'm on a break."
PHRASES = {  # easy to type, no special keys needed: hello, thanks, good game
    "ES": ("Spanish", ("hola, que tal?", "hi, how are you?"), ("muchas gracias", "many thanks"),
           ("buena partida", "good game")),
    "FR": ("French", ("salut tout le monde", "hi everyone"), ("merci beaucoup", "many thanks"),
           ("bonne partie", "good game")),
    "PT": ("Portuguese", ("oi, tudo bem?", "hi, all good?"), ("valeu", "thanks"),
           ("bom jogo", "good game")),
    "IT": ("Italian", ("ciao a tutti", "hi everyone"), ("grazie mille", "many thanks"),
           ("bella partita", "good game")),
    "PL": ("Polish", ("siema", "hey"), ("dzieki", "thanks"), ("dobra gra", "good game")),
    "NL": ("Dutch", ("hoi allemaal", "hi everyone"), ("dank je wel", "thank you"),
           ("goed gespeeld", "well played")),
    "DE": ("German", ("na, alles klar?", "hey, all good?"), ("danke dir", "thank you"),
           ("gutes Spiel", "good game")),
    "TR": ("Turkish", ("selam", "hi"), ("tesekkurler", "thanks"),
           ("iyi oyunlar", "have a good game")),
}  # fmt: skip
_TURKISH = (  # languages.py has none; words that are English or a name too stay out
    "merhaba selam nasılsın nasilsin nasılsınız teşekkürler tesekkurler teşekkür tesekkur evet "
    "hayır hayir tamam yok çok cok kanka lütfen lutfen iyi oyun oyunlar neden şifa arkadaşlar "
    "arkadaslar bir değil degil"
)
WORDS = {**languages.WORDS, "TR": frozenset(_TURKISH.split())}


def spoken(text: str) -> str | None:
    """The language with the most sure words in a line: two different ones at least, and more
    than any other language has ("que vamos" is Spanish or Portuguese: no guess)."""
    said = set(languages._tokens(text))
    found = sorted(((len(said & known), code) for code, known in WORDS.items()), reverse=True)
    (best, code), (second, _) = found[:2]
    return code if best >= languages.EVIDENCE and best > second else None


def language(message) -> str | None:
    """A translation knows better than a word list. From = to is no translation (#665)."""
    if message.translation_from:
        return message.translation_from[:2].upper()
    return spoken(message.text)


def newest(messages, read: set[str]) -> tuple[str, str] | None:
    """(language, who) of the newest of these lines in a language you don't read."""
    for m in reversed(messages):
        code = language(m)
        if code in PHRASES and code not in read:
            return code, m.speaker_raw or ""
    return None


def shut_words(match_id: int | None) -> str:
    """Why it's quiet: a new language wakes it up only while chat is read live."""
    if runtime.pause.paused:
        return PAUSED
    after = runtime.reading is not None and runtime.reading.chosen() == reading_mode.AFTER
    waiting = backlog.now()  # its chat is still being read
    return LATER if after or (waiting and waiting.state(match_id)) else WAITING


PARROT = """<svg viewBox="0 0 64 84" width="64" height="84" aria-hidden="true">
<path d="M4 70 H60" stroke="#8a6a3f" stroke-width="5" stroke-linecap="round"/>
<path d="M24 60 L18 83 L28 80 L34 62 Z" fill="#00a7dd"/>
<path d="M18 26 Q18 6 36 6 Q52 7 52 24 Q54 68 30 70 Q14 64 18 26 Z" fill="#5fcf6f"/>
<path d="M18 34 Q10 56 26 66 Q38 50 30 34 Z" fill="#ff5c66"/>
<path d="M19 42 Q15 56 26 66 Q34 54 33 46 Z" fill="#ffcf4a"/>
<circle cx="41" cy="20" r="7" fill="#fff"/><circle cx="43" cy="20" r="3" fill="#12151c"/>
<path d="M50 15 Q64 18 57 34 Q53 27 48 27 Z" fill="#ffb347"/>
<path d="M31 66 V73 M38 66 V73" stroke="#ffb347" stroke-width="3" stroke-linecap="round"/></svg>"""
CSS = """
.yt-silly-phrasebook { display: flex; align-items: center; gap: 10px; }
.yt-silly-phrasebook-words { flex: 1; min-width: 0; }
.yt-silly-phrasebook-parrot { flex: none; height: 84px; }
.yt-silly-phrasebook-row:nth-child(2) .yt-silly-phrasebook-say { font-size: 27px;
  line-height: 1.2; }
.yt-silly-phrasebook-top { display: flex; align-items: baseline; gap: 8px; margin-bottom: 4px; }
.yt-silly-phrasebook-name { font: var(--yt-display-style) 800 24px/1.1 var(--yt-display);
  text-transform: var(--yt-display-case);
  color: var(--yt-accent-text); }
.yt-silly-phrasebook-who { min-width: 0; font-weight: 700; color: var(--yt-muted);
  white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.yt-silly-phrasebook-row { display: flex; flex-wrap: wrap; align-items: baseline; gap: 0 10px;
  line-height: 1.3; }
.yt-silly-phrasebook-say { font-size: 18px; font-weight: 800; }
.yt-silly-phrasebook-means { color: var(--yt-text-soft); }
.yt-silly-phrasebook-waiting { font-weight: 700; color: var(--yt-muted); }
"""


def build(lab):
    box = ui.element("div").classes("yt-silly-phrasebook")
    seen, shown = [()], [()]

    def tick():
        lines = [m for m in lab.typed if lab.now - m.ts < OPEN_S and not m.role and not m.flagged
                 ] if lab.in_match else []  # fmt: skip
        shut = shut_words(lab.match_id)
        key = shut, [(m.id, m.text, m.translation_from) for m in lines]
        if key == seen[0]:
            return
        seen[0] = key
        found = newest(lines, config.read_languages()) if lines else None
        lab.sleep(found is None, shut)
        if (found, shut) != shown[0]:
            shown[0] = found, shut
            draw(found, shut)

    def draw(found, shut):
        box.clear()
        with box:
            if found is None:
                ui.label(shut).classes("yt-silly-phrasebook-waiting")
                return
            name, *phrases = PHRASES[found[0]]
            words = ui.element("div").classes("yt-silly-phrasebook-words")
            ui.html(PARROT, sanitize=False).classes("yt-silly-phrasebook-parrot")
        with words:
            with ui.element("div").classes("yt-silly-phrasebook-top"):
                ui.label(name).classes("yt-silly-phrasebook-name")
                ui.label(f"for {found[1]}" if found[1] else "").classes("yt-silly-phrasebook-who")
            for say, means in phrases:
                with ui.element("div").classes("yt-silly-phrasebook-row"):
                    ui.label(say).classes("yt-silly-phrasebook-say")
                    ui.label(means).classes("yt-silly-phrasebook-means")

    tick()
    return tick


FEATURE = Feature(
    "phrasebook",
    "Pocket phrasebook",
    "Somebody writes in a language you don't read? Here are 3 phrases to type back. "
    "They stay for 2 minutes.",
    build,
    order=20,
    css=CSS,
)
