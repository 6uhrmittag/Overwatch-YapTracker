"""Hints read in one go (#649): Settings' hint texts follow docs/ui.md → Self-explaining →
Writing. Marv and Void read them in a queue, in their second language."""

import ast
import re
from pathlib import Path

import pytest
from nicegui.testing import User, user_simulation

from yaptracker import config
from yaptracker.ui import shell

MAX_WORDS = 14  # ~12, with a little room
MAX_SENTENCES = 3
TECH = re.compile(r"\b(OCR|crop|string)s?\b", re.IGNORECASE)
_SENTENCE = re.compile(r"(?<=[.!?])\s+(?=[A-Z\"“$0-9])")
# The rare real exception, each with its reason.
ALLOWED = {
    # Marv's own wording for the row (#649), five short sentences.
    "AI fixes lines I might have misread.": "Marv's wording (#649)",
}


def problems(text: str) -> list[str]:
    """What breaks the writing rules in one hint: [] when it reads in one go."""
    if any(text.startswith(start) for start in ALLOWED):
        return []
    found = []
    if ";" in text:
        found.append("a semicolon")
    if TECH.search(text):
        found.append(f"a tech word: {TECH.search(text).group(0)}")
    sentences = [s for s in _SENTENCE.split(text.strip()) if s]
    if len(sentences) > MAX_SENTENCES:
        found.append(f"{len(sentences)} sentences")
    for sentence in sentences:
        if len(sentence.split()) > MAX_WORDS:
            found.append(f"{len(sentence.split())} words: {sentence}")
    return found


def test_the_rules_catch_what_they_should():
    assert problems("Saves screens. They never leave this PC.") == []
    assert problems("Every 1.5 s or 3 s. It costs $0.02 a month.") == []  # numbers aren't ends
    assert problems("This; that.") == ["a semicolon"]
    assert problems("What OCR read.") == ["a tech word: OCR"]
    assert problems("One. Two. Three. Four.") == ["4 sentences"]
    long = "one two three four five six seven eight nine ten eleven twelve thirteen fourteen x."
    assert problems(long) == [f"15 words: {long}"]


@pytest.fixture
async def user():
    async with user_simulation(root=shell.root) as user:
        yield user


@pytest.mark.parametrize("engine", ["deepl", "ai"])
async def test_every_settings_hint_reads_in_one_go(user: User, engine):
    config.save_setup_state("done")
    config.save_translate_chat(True)  # its hints show only when it's on
    config.save_translate_engine(engine)
    await user.open("/")
    user.find(marker="nav-settings").click()
    await user.should_see("Settings")
    hints = []

    def walk(element) -> None:
        if "yt-hint" in getattr(element, "classes", []) and getattr(element, "text", ""):
            hints.append(element.text)
        for child in element.default_slot.children:
            walk(child)

    walk(user.client.layout)
    assert len(hints) > 30  # the whole page, not an empty one
    assert engine != "ai" or any(h.startswith("AI understands") for h in hints)
    broken = {hint: problems(hint) for hint in hints if problems(hint)}
    assert broken == {}, "\n".join(f"{h} -> {p}" for h, p in broken.items())


def _texts(path: Path) -> list[tuple[int, str]]:
    """Every text in a UI module that could be shown: string literals of 5+ words, f-strings
    with their parts as "X"; not docstrings, HTML, JavaScript or multi-line code strings."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    docs = {id(node.body[0].value) for node in ast.walk(tree)
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Module))
            and node.body and isinstance(node.body[0], ast.Expr)
            and isinstance(node.body[0].value, ast.Constant)}  # fmt: skip
    found = []
    for node in ast.walk(tree):
        if id(node) in docs:
            continue
        if isinstance(node, ast.JoinedStr):
            text = "".join(v.value if isinstance(v, ast.Constant) else "X" for v in node.values)
        elif isinstance(node, ast.Constant) and isinstance(node.value, str):
            text = node.value
        else:
            continue
        code = text.lstrip().startswith(("<", "(", "yt-", "[", "{", '"')) or "=>" in text
        if len(text.split()) >= 5 and not code and "\n" not in text:
            found.append((node.lineno, text))
    return found


def test_every_ui_text_in_the_code_reads_in_one_go():
    """The texts the rendered test can't reach: Windows-only rows, banners, the wizard, states
    (#649: a Windows 10 capture hint was 29 words)."""
    ui_dir = Path(__file__).parents[1] / "src" / "yaptracker" / "ui"
    broken = [f"{path.name}:{line}: {text} -> {problems(text)}"
              for path in sorted(ui_dir.glob("*.py")) for line, text in _texts(path)
              if problems(text)]  # fmt: skip
    assert broken == [], "\n".join(broken)
