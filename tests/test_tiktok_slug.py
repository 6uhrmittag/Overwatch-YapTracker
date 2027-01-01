"""Slug diary, read aloud (#1064): which pages she reads, how a page is cut into what she
says, her voice, and the video. All chat is made up."""

import pytest

import tiktok_rig
from yaptracker import tiktok_lab
from yaptracker.silly import _files
from yaptracker.tiktok_lab import SLUG, _make, _state, slug
from yaptracker.tiktok_lab._night import Night

pytestmark = pytest.mark.usefixtures("midday")


def texts(plan) -> list[str]:
    return [say.shown for say in plan.says]


def test_a_page_is_cut_into_her_sentences_and_the_line_she_quotes():
    made = slug.parts('dear diary. the big one typed "who put a boat here". i checked. '
                      "it was me.", 37)  # fmt: skip
    said = ["dear diary.", "the big one typed:", "who put a boat here", "i checked.", "it was me."]
    assert [part.text for part in made] == said
    assert [part.who for part in made] == ["", "", "me", "", ""]
    assert made[2].label == "the big one" and made[0].first and not made[1].first
    assert {part.page for part in made} == {37}


@pytest.mark.parametrize(("lead", "who", "label"), [
    ("the other big one typed", "my duo", "the other big one"),
    ("a loud one typed", "somebody", "a loud one"),
    ("later, the big one typed", "me", "the big one"),
])  # fmt: skip
def test_who_she_quotes(lead, who, label):
    made = slug.parts(f'dear diary. {lead} "beep". i hid.', 1)
    quote = next(part for part in made if part.who)
    assert (quote.who, quote.label, quote.text) == (who, label, "beep")


def test_a_quote_first_or_last_and_a_page_without_one():
    made = slug.parts('"beep", they typed. slugs have a word for that.', 2)
    assert [(p.text, p.who) for p in made] == [
        ("beep", "somebody"), ("they typed.", ""), ("slugs have a word for that.", "")]  # fmt: skip
    plain = slug.parts("dear diary. it was loud. i ate moss.", 3)
    assert [p.text for p in plain] == ["dear diary.", "it was loud.", "i ate moss."]
    assert slug.parts("", 1) == []


def test_she_reads_tonights_pages_that_may_be_shown_quotes_first(rig):
    night = tiktok_rig.evening(rig)
    tiktok_rig.slug_pages(night)
    plan = slug.plan(night, 0)
    said = texts(plan)
    assert said[:3] == ["dear diary.", "the big one typed:", tiktok_rig.OWN[0][0]]
    assert "page 12" in " ".join(plan.shown) and "Overwatch" in plan.hook
    assert all(say.voice == SLUG for say in plan.says)
    everything = [texts(slug.plan(night, pick)) for pick in range(6)]
    for bad in (tiktok_rig.FLAGGED, tiktok_rig.WITH_NAME, tiktok_rig.STRANGER):
        assert not any(bad in " ".join(one) for one in everything)
    assert any(tiktok_rig.OWN[1][1] in one for one in everything), "Another one: the next page"
    assert slug.plan(night, 0).score > 2


def test_two_short_pages_fit_one_video_and_say_both_numbers(rig):
    night = tiktok_rig.evening(rig)
    pages = [{"match": night.matches[0].id, "day": night.day, "at": 5.0 + n, "asked": True,
              "text": f"dear diary. page {word}. i ate moss."} for n, word in
             enumerate(("one", "two"))]  # fmt: skip
    _files.save("slug", {"pages": pages})
    plan = slug.plan(night, 0)
    assert "page 1 and 2" in plan.shown[0] and len(plan.says) == 6
    assert plan.score < 2, "pages without a quote are second choice"


def test_a_long_page_keeps_the_quote_and_what_she_makes_of_it(rig):
    night = tiktok_rig.evening(rig)
    filler = " ".join(f"then i thought about leaf number {n} for a long while." for n in range(9))
    text = f'dear diary. the big one typed "{tiktok_rig.OWN[0][0]}". i checked. {filler}'
    _files.save("slug", {"pages": [{"match": night.matches[0].id, "day": night.day, "at": 5.0,
                                    "text": text, "asked": True}]})  # fmt: skip
    said = texts(slug.plan(night, 0))
    assert said[:4] == ["dear diary.", "the big one typed:", tiktok_rig.OWN[0][0], "i checked."]
    assert len(said) < 9 and slug._seconds(slug._cut(slug.parts(text, 1), 16.5)) <= 16.5


def test_no_page_tonight_and_she_says_so(rig):
    night = tiktok_rig.evening(rig)
    assert slug.plan(night, 0) is None and "nothing tonight" in slug.IDEA.nothing
    tiktok_rig.slug_pages(night)
    assert slug.plan(Night("2001-01-02"), 0) is None, "another evening has its own pages"


def test_an_older_evening_can_be_picked(rig):
    night = tiktok_rig.evening(rig)
    tiktok_rig.slug_pages(night)
    again = Night(night.day)
    assert texts(slug.plan(again, 0)) == texts(slug.plan(night, 0))


def test_her_voice_is_slug_until_another_is_picked_and_that_is_remembered(rig):
    assert slug.voice() == SLUG and list(slug.VOICES)[0] == "Slug"
    _state.save_choice(slug.CHOICE, "Ghost")
    assert slug.voice().name == "Ghost"
    night = tiktok_rig.evening(rig)
    tiktok_rig.slug_pages(night)
    assert all(say.voice.name == "Ghost" for say in slug.plan(night, 0).says)
    _state.save_choice(slug.CHOICE, "no such voice")
    assert slug.voice() == SLUG


def test_the_video_words_appear_as_she_says_them_and_her_mouth_follows(rig):
    night = tiktok_rig.evening(rig)
    tiktok_rig.slug_pages(night)
    plan = slug.plan(night, 0)
    film = plan.film(_make.takes(plan, "all", tiktok_rig.speak))
    frames = film.frames
    assert 8 <= frames.seconds <= 20
    quote = next(row for row in frames.rows if row.part.who)
    assert quote.bubble is not None and frames.rows[0].start == 1.0
    assert all(a.end <= b.start for a, b in zip(frames.rows, frames.rows[1:], strict=False))
    speaking = round((frames.rows[0].start + 0.2) * 30)
    assert frames._mouth[speaking] > 0 and frames._mouth[5] == 0
    before = frames._paper(0, frames.rows[0].start + 0.05)
    after = frames._paper(0, frames.rows[0].end)
    assert before.tobytes() != after.tobytes(), "the words come letter by letter"
    assert slug.slug_picture(0.0).tobytes() != slug.slug_picture(1.0).tobytes()
    assert slug.slug_picture(0, blink=True).tobytes() != slug.slug_picture(0).tobytes()


def test_her_eyes_are_whole():
    her = slug.slug_picture().getchannel("A")
    assert her.crop((0, 0, her.width, 1)).getextrema() == (0, 0), "cut off at the top (#1116)"


def test_without_a_voice_she_still_turns_her_pages(rig):
    night = tiktok_rig.evening(rig)
    tiktok_rig.slug_pages(night)
    plan = slug.plan(night, 0)
    film = plan.film(_make.takes(plan, "all", tiktok_rig.mute))
    assert max(film.frames._mouth) == 0 and film.frames.seconds > 8
    assert any(film.mix.pcm()), "the lullaby plays"


def test_it_is_found_and_says_nothing_is_sent():
    idea = next(i for i in tiktok_lab.ideas.__wrapped__() if i.id == "slug")
    assert not idea.ai and "Nothing is sent" in idea.hint and idea.more is not None


@pytest.mark.parametrize("text", [
    'dear diary. the big one typed "bridge". i hid.',  # a part of a line, not the line
    'dear diary. the big one typed "...". i hid.',
    'dear diary. the big one typed "is the bridge supposed to do th...',  # cut inside the quote
    "dear diary. the big one typed \u201cis the bridge. i hid.",
])  # fmt: skip
def test_a_page_whose_quote_is_not_a_whole_shown_line_is_never_read(rig, text):
    night = tiktok_rig.evening(rig)
    page = {"match": night.matches[0].id, "day": night.day, "at": 5.0, "text": text, "page": 1}
    assert slug.usable(page, night) is None


def test_a_quote_may_differ_in_capitals_and_a_last_dot(rig):
    night = tiktok_rig.evening(rig)
    text = f'dear diary. the big one typed "{tiktok_rig.OWN[0][0].upper()}.". i hid.'
    page = {"match": night.matches[0].id, "day": night.day, "at": 5.0, "text": text, "page": 1}
    assert slug.usable(page, night) is not None


def test_a_page_that_quotes_a_fixed_line_reads_it_as_it_is_now(rig):
    """#1139: a hand fix used to orphan the quote, and the page was left out of her videos."""
    from yaptracker.silly import _files

    night = tiktok_rig.evening(rig, matches=1)
    match, was = night.matches[0].id, tiktok_rig.OWN[0][0]
    ((line,),) = [rig.store._read("SELECT id FROM chat_messages WHERE text = ?", (was,))]
    page = {"match": match, "day": night.day, "at": 1e9, "asked": False,
            "text": f'dear diary. the big one typed "{was}". i checked. i ate a leaf.'}  # fmt: skip
    for kept in ({"quoted": [[line[0], was]]}, {}):  # a new page, and one from before the ids
        _files.save("slug", {"pages": [{**page, **kept}]})
        rig.store.unedit_message(line[0], was, None)
        assert was in texts(slug.plan(Night(night.day), 0))
        rig.store.edit_message(line[0], "is the fridge shy", 9.0)
        said = texts(slug.plan(Night(night.day), 0))
        assert said[:3] == ["dear diary.", "the big one typed:", "is the fridge shy"]
        assert was not in said
    rig.store.edit_message(line[0], tiktok_rig.WITH_NAME, 9.0)  # fixed into a line with a name
    assert slug.plan(Night(night.day), 0) is None
    rig.store.edit_message(line[0], "a fine line", 9.0)
    rig.store.set_flag(line[0], "manual")
    assert slug.plan(Night(night.day), 0) is None
