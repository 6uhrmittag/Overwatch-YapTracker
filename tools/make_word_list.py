"""Build `src/yaptracker/data/words_en.txt.gz` (#665): the normal English words a line's words are
checked against before it goes out for a plain version. From SCOWL (http://wordlist.aspell.net/,
permissive licence, see `src/yaptracker/data/words_en-LICENSE.txt`): its "final" lists up to size
50 (common words with their inflections, and the names in its "upper" lists), English, American,
British and Canadian spellings; not the Australian lists ("arvo" is in them, and that's slang to
a reader from elsewhere). Lower case, letters only: "don't" adds "dont", "don" and "t".

    curl -L -o scowl.tar.gz https://downloads.sourceforge.net/wordlist/scowl-2020.12.07.tar.gz
    tar xzf scowl.tar.gz
    python tools/make_word_list.py scowl-2020.12.07/final
"""

import gzip
import re
import sys
from pathlib import Path

LEVEL = 50
KINDS = ("english", "american", "british", "canadian")
OUT = Path(__file__).resolve().parents[1] / "src" / "yaptracker" / "data" / "words_en.txt.gz"
_LETTERS = re.compile(r"[^\W\d_]+")


def words(final: Path) -> set[str]:
    found = set()
    for path in final.iterdir():
        kind, _, rest = path.name.partition("-")
        part, _, level = rest.partition(".")
        if (
            kind not in KINDS
            or part not in ("words", "contractions", "upper")
            or int(level) > LEVEL
        ):
            continue
        for line in path.read_text(encoding="latin-1").splitlines():
            low = line.strip().lower()
            found.add(low.replace("'", ""))
            found.update(_LETTERS.findall(low))
    return {w for w in found if w.isalpha()}


def main() -> None:
    found = sorted(words(Path(sys.argv[1])))
    # mtime 0: the same lists give the same bytes
    with gzip.GzipFile(OUT, "wb", mtime=0) as out:
        out.write(("\n".join(found) + "\n").encode("utf-8"))
    print(f"{len(found)} words -> {OUT} ({OUT.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
