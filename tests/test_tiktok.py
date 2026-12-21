"""Captions, hashtags and sounds for yap clips (#795). Made-up chat only."""

import pytest

from yaptracker import tiktok
from yaptracker.snaps import SnapLine


def L(text, translation=""):
    return SnapLine("match", "NoodleBonk", text, translation=translation)


def test_five_moods_with_content():
    assert list(tiktok.moods()) == [
        "chaotic",
        "wholesome",
        "toxic-but-funny",
        "sus",
        "foreign-chaos",
    ]
    assert tiktok.moods()["foreign-chaos"] == "foreign chaos"
    for m in tiktok.moods():
        d = tiktok._data()["moods"][m]
        assert 3 <= len(d["captions"]) <= 4
        assert d["hashtag"].startswith("#")
        assert 2 <= len(d["sounds"]) <= 3
        assert d["keywords"]


@pytest.mark.parametrize("mood", list(tiktok.moods()))
@pytest.mark.parametrize("heroes", [(), ("Soldier: 76", "Lúcio")])
def test_hashtags_3_to_5_unique(mood, heroes):
    tags = tiktok.hashtags(mood, heroes)
    assert 3 <= len(tags) <= 5
    assert len(set(tags)) == len(tags)
    assert tags[:3] == ["#overwatch2", "#overwatch", "#ow2"]


@pytest.mark.parametrize(
    "hero,tag", [("Soldier: 76", "#soldier76"), ("Lúcio", "#lucio"), ("D.Va", "#dva")]
)
def test_hero_tag_cleaning(hero, tag):
    tags = tiktok.hashtags("chaotic", [hero, "Mercy"])
    assert tags[-1] == tag
    assert "#mercy" not in tags


def test_guess_mood():
    assert tiktok.guess_mood([L("gg thanks for the heals, nice one")]) == "wholesome"
    assert tiktok.guess_mood([L("uninstall you noob"), L("trash")]) == "toxic-but-funny"
    assert tiktok.guess_mood([L("why is gremlin.exe so sus")]) == "sus"
    assert tiktok.guess_mood([L("pero que", "but what")]) == "foreign-chaos"
    assert tiktok.guess_mood([L("hmm ok")]) == "chaotic"
    assert tiktok.guess_mood([]) == "chaotic"


def test_caption_pick_is_deterministic_and_wraps():
    n = len(tiktok._data()["moods"]["sus"]["captions"])
    assert tiktok.caption("sus", 0) == tiktok.caption("sus", n)
    assert tiktok.caption("sus", 1) != tiktok.caption("sus", 0)


def test_caption_text_shape():
    text = tiktok.caption_text("chaotic", ["D.Va"])
    head, tags = text.strip().split("\n\n")
    assert head == tiktok.caption("chaotic")
    assert tags.split() == tiktok.hashtags("chaotic", ["D.Va"])
    assert "(Part 2/3)" in tiktok.caption_text("chaotic", part=(2, 3)).split("\n")[0]


def test_sounds_text_shape():
    text = tiktok.sounds_text("chaotic")
    assert "Search in TikTok's Add sound:" in text
    assert "- vine boom" in text and "- metal pipe" in text and "- phonk" in text
    assert "https://ads.tiktok.com/business/creativecenter/inspiration/popular/music/pc/en" in text
    assert "Original sound 0 %, added sound 100 %" in text


def test_unknown_mood_falls_back_to_chaotic():
    assert tiktok.caption("nope") == tiktok.caption("chaotic")
    assert tiktok.hashtags("nope") == tiktok.hashtags("chaotic")
    assert tiktok.sounds_text("nope") == tiktok.sounds_text("chaotic")


def test_lines_without_a_hero_are_skipped():
    assert tiktok.hashtags("chaotic", [None, "", "Mercy"])[-1] == "#mercy"
    assert len(tiktok.hashtags("chaotic", [None])) == 4


def test_plain_version_of_slang_is_not_foreign():
    plain = SnapLine(
        "match",
        "NoodleBonk",
        "ong fr fr",
        translation="Plain English: \u201chonestly, really\u201d",
    )
    foreign = SnapLine(
        "match", "NoodleBonk", "vamos", translation="\u201clet's go\u201d (from Spanish)"
    )
    assert tiktok.guess_mood([plain]) == "chaotic"
    assert tiktok.guess_mood([foreign]) == "foreign-chaos"


def test_no_generic_tag_and_3_to_5_in_every_caption():
    for mood in [*tiktok.moods(), tiktok.YAPPED]:
        tag = tiktok._mood(mood)["hashtag"]
        assert any(word in tag for word in ("overwatch", "gam", "lobby")), tag
        for heroes in ((), ("Lúcio",)):
            text = tiktok.caption_text(mood, heroes)
            assert 3 <= len(text.strip().split("\n\n")[-1].split()) <= 5


def test_every_mood_and_yapped_have_hooks_that_name_the_game():
    for key in (*tiktok.moods(), tiktok.YAPPED):
        hooks = tiktok._mood(key)["hooks"]
        assert 3 <= len(hooks) <= 4, key
        for h in hooks:
            assert "Overwatch" in h and "#" not in h, h
            assert len(h.replace("{year}", "2026")) <= 48, h


def test_hook_wraps_fills_the_year_and_never_returns_a_raw_one():
    first = tiktok.hook("chaotic")
    assert tiktok.hook("chaotic", 3 * 100) in tiktok._mood("chaotic")["hooks"]
    assert tiktok.hook("chaotic", len(tiktok._mood("chaotic")["hooks"])) == first
    for key in (*tiktok.moods(), tiktok.YAPPED):
        for pick in range(8):
            assert "{" not in tiktok.hook(key, pick)
            assert "{" not in tiktok.hook(key, pick, 2026)
    years = {tiktok.hook(tiktok.YAPPED, p, 2026) for p in range(4)}
    assert "my Overwatch chat, 2026 edition" in years


def test_hook_unknown_mood_falls_back_to_chaotic():
    assert tiktok.hook("nonsense", 1) == tiktok.hook("chaotic", 1)


def test_yapped_captions_say_what_this_is():
    assert all("Overwatch" in c for c in tiktok._mood(tiktok.YAPPED)["captions"])
