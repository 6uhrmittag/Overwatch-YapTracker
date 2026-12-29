"""What a video's voice says (#1064): the shown text through Read chat aloud's rules
(`voice/words.py`), with stretched words said normally: "helloooo" is spoken "hello" and
shown as typed."""

import re

from yaptracker.voice import words

_RUN = re.compile(r"([^\W\d_])\1{2,}", re.IGNORECASE)  # three or more of one letter
_VOWELS = "aeiouyäöü"
_DOUBLED = "lstfpmnrgdzbcoe"  # letters English and German words really double inside


def _word(word: str) -> str:
    """One word with its stretches taken back."""
    runs = list(_RUN.finditer(word))
    if not runs:
        return word
    out, at = [], 0
    # Stretches at the very end ("hellooouuu"): the last one, and stretched vowels right
    # before it. Of those only the first letter stays.
    tail = len(runs)
    if runs[-1].end() == len(word):
        tail -= 1
        while (tail and runs[tail - 1].end() == runs[tail].start()
               and runs[tail - 1].group(1).lower() in _VOWELS
               and runs[tail].group(1).lower() in _VOWELS):  # fmt: skip
            tail -= 1
    for n, run in enumerate(runs):
        out.append(word[at : run.start()])
        at = run.end()
        letter = run.group(1)
        if n == tail:
            out.append(letter * 2 if letter.lower() == "l" and run.start() else letter)
        elif n > tail:
            pass
        elif run.start() == 0 or letter.lower() not in _DOUBLED:
            out.append(letter)
        else:
            out.append(letter * 2)
    return "".join(out) + word[at:]


def unstretched(text: str) -> str:
    return " ".join(_word(word) for word in text.split())


def spoken(text: str, lang: str = "en") -> str:
    """The words for the voice; "" when nothing of the text can be said."""
    return words.for_voice(unstretched(text or ""), lang)
