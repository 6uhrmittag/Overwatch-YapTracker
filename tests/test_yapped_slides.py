"""YAPPED's slides (#705): a year's numbers in the words of docs/yapped.md. Which line a slide
says depends on the numbers; no line is said without its number."""

from dataclasses import replace
from pathlib import Path

import pytest
from nicegui import ui
from nicegui.testing import User, user_simulation

from yaptracker import game_lists, yapped, yapped_cards, yapped_share
from yaptracker.ui import yapped_demo, yapped_reveal, yapped_show, yapped_slides
from yaptracker.ui.yapped_people import Extras, Line

YEAR = yapped_demo.year()
EXTRAS = yapped_demo.extras()


def slide(key: str, extras: Extras = EXTRAS, **numbers) -> yapped_show.Slide:
    built = {s.key: s for s in yapped_slides.build(replace(YEAR, **numbers), extras)}
    return built[key]


def test_the_demo_year_has_every_slide_and_a_card():
    assert len(yapped.slides(YEAR)) == 17
    assert yapped.card(YEAR) in yapped.CARDS
    built = [s.key for s in yapped_slides.build(YEAR)]
    assert built == [k for k in yapped.slides(YEAR) if k in built]  # in show order
    assert built[:5] == ["opener", "total_yaps", "top_percent", "word_of_year", "yap_clock"]


def test_the_opener_leans_into_the_short_year():
    opener = slide("opener")
    assert (opener.big, opener.line, opener.count) == (
        "YAPPED 2026", "All {n} days of it. \U0001f389", 67)  # fmt: skip
    assert "born on Oct 1." in opener.small
    whole = slide("opener", first_day="2026-01-02", days_tracked=350)
    assert (whole.line, whole.count, whole.small) == ("All 12 months of it. \U0001f389", None, "")


def test_total_yaps_against_a_novel():
    assert slide("total_yaps").count == YEAR.my_typed
    assert "A novel has 80,000. You wrote the blurb." in slide("total_yaps").line
    assert "That's 80,000 words. That's a novel. A bad one." in slide(
        "total_yaps", my_words=80_000).line  # fmt: skip


def test_top_percent_or_the_rank_when_somebody_yapped_more():
    top = slide("top_percent")
    assert top.big.startswith("Top 0.1 % of yappers") and "1,014 people" in top.line
    assert slide("top_percent", speakers=40, my_rank=1).big.startswith("Top 2.5 %")
    assert slide("top_percent", speakers=20, my_rank=1).big.startswith("Top 5 %")
    second = slide("top_percent", my_rank=2)
    assert (second.big, second.count) == ("Rank {n}. \U0001f948", 2)
    assert "Rude." in second.line


def test_word_of_the_year_counts_in_its_line():
    word = slide("word_of_year")
    assert (word.big, word.count, word.extra is not None) == ("uwu", 401, True)
    assert slide("word_of_year", top_words=(("gg", 12),)).extra is None  # no runner-up


@pytest.mark.parametrize(("latest", "says"), [
    ("02:17", "Go to bed."), ("23:40", "Go to bed."), ("00:00", "Go to bed."),
    ("22:59", "Very responsible."), ("05:00", "Very responsible."),
])  # fmt: skip
def test_the_yap_clock_knows_bedtime(latest, says):
    clock = slide("yap_clock", latest_clock=latest)
    assert clock.count == 21 and clock.line.endswith(f"Latest one: {latest}. {says}")
    assert clock.line.startswith("24% of your yaps happen then.")


async def test_the_slides_draw_with_skyline_and_runner_up_stickers():
    def page():
        yapped_show.show(yapped_slides.build(YEAR), yapped_slides.title(YEAR))

    async with user_simulation(root=page) as user:
        user: User
        await user.open("/")
        await user.should_see("All ")
        await user.should_see("67")  # the opener's number counts in its line
        await user.should_see("nice")
        await user.should_see("×380")
        (sky,) = user.find(marker="yapped-skyline").elements  # #727: 24 bars, left to right
        hours = list(sky.default_slot.children)
        assert len(hours) == 24 and all(h.default_slot.children[0].tag == "i" for h in hours)
        assert [n for n, h in enumerate(hours) if "is-peak" in h.classes] == [21]
        assert [n for n, h in enumerate(hours) if "is-night" in h.classes] == [
            0,
            1,
            2,
            3,
            4,
            5,
            22,
            23,
        ]
        (label,) = user.find(marker="yapped-peak-label").elements  # the peak says its hour
        assert label.text == "21:00"
        counted = sum(1 for s in yapped_slides.build(YEAR) if s.count is not None)
        assert len(user.find(marker="yapped-count").elements) == counted >= 4  # one a slide


def test_no_latest_yap_no_bedtime_line():
    assert slide("yap_clock", latest_clock=None).line == "24% of your yaps happen then."


# Slides 6-10: habits ------------------------------------------------------------------------


def test_hello_lonely_or_loved():
    lonely = slide("hello_counter")
    assert (lonely.count, lonely.big) == (165, "You said Hello! {n} times. \U0001f44b")
    assert lonely.line == "124 got no answer. The wheel is a lonely place."
    assert slide("hello_counter", hello_answered=83).line == (
        "83 people said it back. You are loved.")  # fmt: skip
    assert "no answer" in slide("hello_counter", my_hellos=20, hello_answered=0).line


def test_the_one_trick_is_roasted_and_a_wide_pool_praised():
    one = slide("main_hero")
    assert (one.big, one.count) == ("{n} % Lúcio.", 99)
    others = len(game_lists.lists()["heroes"]) - 1  # the game lists' heroes, without yours
    assert f"the other {others} heroes" in one.line
    wide = slide("main_hero", top_hero_lines=400)
    assert (wide.big, wide.kicker, wide.count) == ("Lúcio", "Your top hero", None)
    assert wide.line.startswith("You also see other people. Healthy.")


def test_maps_cursed_first_then_lucky_then_just_the_crown():
    cursed = slide("map_of_yaps")
    assert cursed.big == "\U0001f451 King's Row"
    assert cursed.line.startswith("Cursed map: Hollywood. 28 % wins in 18 tries. Stop going")
    lucky = slide("map_of_yaps", cursed_map=("Hollywood", 9, 18))
    assert lucky.line.startswith("Lucky map: Paraíso. 78 % wins. Move in.")
    plain = slide("map_of_yaps", cursed_map=None, lucky_map=None, top_maps=(("Ilios", 30),))
    assert (plain.line, plain.extra) == ("30 matches. You basically live there.", None)


@pytest.mark.parametrize(("chatty", "quiet", "big", "count"), [
    ((184, 86), (223, 130), "You win {n} % more when you shut up. \U0001f910", 12),
    ((100, 60), (100, 50), "You win {n} % more when you yap. \U0001f4e3", 10),
    ((100, 51), (100, 50), "Yapping changes nothing.", None),
    ((100, 47), (100, 50), "You win {n} % more when you shut up. \U0001f910", 3),
])  # fmt: skip
def test_winning_against_yapping(chatty, quiet, big, count):
    win = slide("win_vs_yap", chatty=chatty, quiet=quiet)
    assert (win.big, win.count) == (big, count)


def test_winning_says_both_rates():
    assert slide("win_vs_yap").line == "Chatty: 47 %. Quiet: 58 %. Science has spoken."
    assert slide("win_vs_yap", chatty=(100, 51), quiet=(100, 50)).line.startswith("51 % vs 50 %.")


def crew_line(crew="Biscuit", **numbers) -> str:
    built = yapped_slides.build(replace(YEAR, **numbers), Extras(crew=crew))
    return next(s for s in built if s.key == "crew_chemistry").line


def test_who_says_gg():
    assert crew_line() == "Biscuit said gg 384 times. You: 6. Manners: outsourced. \U0001f91d"
    assert (
        crew_line(my_gg=300, crew_gg=20) == "You said gg 300 times. Biscuit: 20. Somebody has to."
    )
    assert crew_line(my_gg=90, crew_gg=100).startswith("You both say gg.")
    assert crew_line(my_gg=0, crew_gg=0).startswith("Nobody here says gg. Savages.")
    assert crew_line("your crew").startswith("Your crew said gg 384 times.")


async def test_the_habit_slides_draw():
    def page():
        yapped_show.show(yapped_slides.build(YEAR, EXTRAS), yapped_slides.title(YEAR))

    async with user_simulation(root=page) as user:
        await user.open("/")
        await user.should_see("You vs Biscuit")
        (bubbles,) = user.find(marker="yapped-bubbles").elements
        back = [b for b in bubbles.default_slot.children if "is-back" in b.classes]
        assert len(list(bubbles.default_slot.children)) == 12 and len(back) == 3  # 41 of 165
        (maps,) = user.find(marker="yapped-maps").elements
        order = [next(iter(step.default_slot.children)).text for step in maps.default_slot.children]
        assert order == ["Eichenwalde", "King's Row", "Route 66"]  # second, first, third
        (race,) = user.find(marker="yapped-race").elements
        losers = ["is-loser" in r.classes for r in race.default_slot.children]
        assert losers == [True, False]  # chatty loses in the demo year
        assert len(user.find(marker="yapped-heroes").elements) == 1
        assert len(user.find(marker="yapped-tug").elements) == 1


# Slides 11-14 and the reserves: people -----------------------------------------------------


def test_every_slide_of_the_show_is_built_now():
    built = [s.key for s in yapped_slides.build(YEAR, EXTRAS)]
    assert built == list(yapped.slides(YEAR))
    thin = replace(YEAR, speakers=3, top_words=(), hero_lines=0, matches_with_map=0,
                   crew_typed=0, nopes=(), returners=0, my_hellos=0)  # fmt: skip
    reserves = [s.key for s in yapped_slides.build(thin, EXTRAS)][-7:-3]
    assert reserves == ["endorse_ledger", "switch_aholics", "languages", "first_and_last"]


def person(n: int, verdict: str = "friend", together: int = 3) -> yapped.Person:
    return yapped.Person(n, f"Friend{n}", verdict, together, 5)


def test_the_podium_is_honest_about_short_friendships():
    podium = slide("bestie_podium")
    assert podium.big.startswith("Your Bestie podium") and podium.count == 3
    assert podium.line == "Your longest friendship lasted {n} matches. It was beautiful."
    one = slide("bestie_podium", podium=(person(1, together=1), person(2), person(3)))
    assert one.line == "Your longest friendship lasted {n} match. It was beautiful."
    long = slide("bestie_podium", podium=(person(1, together=12), person(2), person(3, "fun")))
    assert long.line == "{n} matches together. That's commitment."
    assert long.big.startswith("Your podium")  # a Fun player filled up: not all Besties


def test_reunions_and_the_ones_met_once():
    back = slide("look_whos_back")
    assert (back.big, back.count, back.kicker) == (
        "{n} reunions. \U0001f501",
        84,
        "Look who's back!",
    )
    assert back.line == "1,278 people met you exactly once. They're fine. Probably."
    one = slide("look_whos_back", reunions=1, met_once=1)
    assert (one.big, one.line[:31]) == (
        "{n} reunion. \U0001f501",
        "1 person met you exactly once. ",
    )


def test_the_nope_wall_counts_people_and_report_links():
    wall = slide("nope_wall")
    assert wall.line == "4 people. You know what they did."
    assert wall.small == "Overwatch offered a Report link on 55 yaps this year."
    alone = slide("nope_wall", nopes=YEAR.nopes[:1], spicy_lines=0)
    assert (alone.line, alone.small) == ("1 person. You know what they did.", "")


@pytest.mark.parametrize(("outcome", "ending"), [
    ("defeat", "objective. You lost. Obviously."), ("victory", "objective. And you still won."),
    (None, "Nobody touched the objective."), ("draw", "Nobody touched the objective."),
])  # fmt: skip
def test_the_loudest_match_and_how_it_ended(outcome, ending):
    loud = slide("chattiest_match", loudest=replace(YEAR.loudest, outcome=outcome))
    assert (loud.big, loud.count) == ("{n} yaps in 13 minutes. \U0001f525", 94)
    assert loud.line.startswith("9 people typed in it. ") and loud.line.endswith(ending)
    assert loud.kicker == "Your loudest match · King's Row"
    alone = slide("chattiest_match", loudest=replace(YEAR.loudest, yappers=1))
    assert alone.line.startswith("1 person typed in it. ")


def test_one_minute_is_one_minute():
    quick = slide("chattiest_match", loudest=replace(YEAR.loudest, minutes=1.2))
    assert quick.big == "{n} yaps in 1 minute. \U0001f525"


def test_the_loudest_match_without_an_end_a_map_or_lines():
    bare = replace(YEAR.loudest, minutes=None, map=None)
    loud = slide("chattiest_match", Extras(), loudest=bare)
    assert (loud.big, loud.kicker, loud.extra) == (
        "{n} yaps in one match. \U0001f525", "Your loudest match", None)  # fmt: skip


def test_the_reserves_say_their_numbers():
    thin = dict(speakers=3, top_words=(), hero_lines=0, matches_with_map=0, crew_typed=0,
                nopes=(), returners=0, my_hellos=0)  # fmt: skip
    assert slide("endorse_ledger", **thin).line == "You got 362 back. Generous. Or needy."
    assert slide("switch_aholics", **thin).line.startswith("Most abandoned hero: Ana.")
    assert slide("languages", **thin).count == 7
    last = slide("first_and_last", **thin)
    assert (last.big, last.line) == ("It began with this.", "And this is where 2026 left you.")
    keys = [s.key for s in yapped_slides.build(replace(YEAR, **thin), Extras())]
    assert "first_and_last" not in keys and "languages" in keys  # no lines looked up: no slide
    only_first = slide("first_and_last", replace(EXTRAS, last=None), **thin)
    assert (only_first.big, only_first.line) == ("It began with this.", "")


async def test_the_people_slides_draw_names_as_text_and_pictures_when_there_are(tmp_path):
    from PIL import Image

    picture = tmp_path / "1.webp"
    Image.new("RGB", (300, 20), "#223").save(picture)
    lines = (Line("TofuTank", "<b>gg</b>"), Line("x", "y", picture=picture),
             Line("Gone", "its picture was tidied away", picture=tmp_path / "no.webp"))  # fmt: skip
    extras = replace(EXTRAS, loudest=lines)

    def page():
        yapped_show.show(yapped_slides.build(YEAR, extras), yapped_slides.title(YEAR))

    async with user_simulation(root=page) as user:
        await user.open("/")
        (podium,) = user.find(marker="yapped-podium").elements
        names = [next(iter(s.default_slot.children)).text for s in podium.default_slot.children]
        assert names == ["TofuTank", "PixelPanda", "MoiraLisa"]  # second, first, third
        # the first line of your note under the name (#754), only for those you wrote one about
        notes = {n.text for n in user.find(marker="yapped-podium-note").elements}
        assert notes == {"\u201chealed me through a whole\u2026\u201d",
                         "\u201csays uwu back\u201d"}  # fmt: skip
        assert "yp-podium--noted" in podium.classes  # steps a line taller
        await user.should_see("Bestie")
        (wall,) = user.find(marker="yapped-wall").elements
        assert "data-yp-own-click" in wall.props  # a click on a name doesn't turn the slide
        assert sum(1 for c in wall.default_slot.children if c.tag == "label") == 4
        (roll,) = next(iter(user.find(marker="yapped-replay").elements)).default_slot.children
        kinds = [type(c).__name__ for c in roll.default_slot.children]
        assert kinds == ["Element", "Image", "Element"]  # text, picture, text again
        (shown,) = [e for e in user.find(kind=ui.image).elements if "yp-chat-picture" in e.classes]
        # a size of its own: without one a picture has no width in the rolling column
        assert shown.style["width"] == "min(100%, 150px)" and shown.props["ratio"] == "15.0000"
        await user.should_see("<b>gg</b>")
        await user.should_see("its picture was tidied away")


# Slide 15: the personality card -------------------------------------------------------------


def test_every_card_has_its_words_and_a_colour_of_the_stage():
    assert set(yapped_cards.CARDS) == {*yapped.CARDS, yapped.CERTIFIED, yapped.FRESH}
    assert len(yapped_cards.CARDS) == 10
    for card in yapped_cards.CARDS.values():
        assert card.mood in yapped_show.MOODS and card.emoji and card.says(YEAR)
        assert "{" not in card.says(YEAR)
    assert yapped_cards.CARDS["translator"].says(YEAR) == "Has been confused in 7 languages."
    assert yapped_cards.CARDS[yapped.FRESH].says(replace(YEAR, played_matches=3)).startswith(
        "3 matches.")  # fmt: skip


def test_the_reveal_waits_for_the_reel_before_the_confetti():
    reveal = slide("personality")
    assert (reveal.big, reveal.confetti, reveal.shake) == ("You are\u2026", True, True)
    assert reveal.delay_ms == yapped_reveal.SPIN_MS > 2000
    assert reveal.mood == yapped_cards.of(YEAR).mood


async def test_the_card_is_on_the_page_as_text_behind_the_reel():
    night = replace(YEAR, hours=(900,) + (0,) * 22 + (900,), cute_lines=0, my_typed=1800)

    def page():
        yapped_show.show(yapped_slides.build(night, EXTRAS), yapped_slides.title(night))

    async with user_simulation(root=page) as user:
        await user.open("/")
        (name,) = user.find(marker="yapped-card-name").elements
        assert name.text == "The Night Yapper"  # there without the script: calm shows it at once
        await user.should_see("Peak performance after bedtime.")
        (card,) = user.find(marker="yapped-card").elements
        reel = next(iter(card.default_slot.children))
        names = [n.text for n in next(iter(reel.default_slot.children)).default_slot.children]
        assert len(names) == 31 and names[-1] == "The Night Yapper"  # the reel stops on yours
        (shown,) = user.find(marker="yapped-personality").elements
        assert shown.props["data-delay"] == str(yapped_reveal.SPIN_MS)


# Slide 16: the share picture ----------------------------------------------------------------


def test_the_share_picture_has_four_numbers_the_game_strip_and_no_name():
    assert yapped_share.numbers(YEAR) == [
        (f"{YEAR.my_typed:,}", "yaps"),
        (YEAR.share_word[0], f"word of the year \u00d7{YEAR.share_word[1]:,}"),
        (f"{YEAR.yappers_met:,}", "yappers met"),
        (f"{YEAR.peak_hour}:00", "peak yap hour"),
    ]
    quiet = replace(YEAR, my_typed=0, share_word=None)
    assert [label for _, label in yapped_share.numbers(quiet)] == ["yaps", "yappers met"]
    strip = yapped_share.game_strip(YEAR)  # #729: the game's own numbers
    lost = YEAR.decided_matches - YEAR.victories
    assert strip.split("  \u00b7  ") == [
        f"{YEAR.played_matches:,} MATCHES", f"{YEAR.victories:,} W / {lost:,} L",
        f"HOME MAP: {YEAR.top_maps[0][0].upper()}"]  # fmt: skip
    thin = replace(YEAR, played_matches=1, decided_matches=0, top_maps=())
    assert yapped_share.game_strip(thin) == "1 MATCH"  # a part without data is left out
    assert yapped_share.game_strip(replace(thin, played_matches=0)) == ""
    words = " ".join(f"{a} {b}" for a, b in yapped_share.numbers(YEAR)) + strip
    words += yapped_share.subtitle(YEAR, None)
    for person in (*YEAR.podium, *YEAR.nopes):
        assert person.name not in words
        assert not person.note or person.note not in words  # a note can hold a name (#754)
    assert any(person.note for person in YEAR.podium)
    assert yapped_demo.CREW not in words


def _ink_middle(image, box, is_ink):
    """The vertical middle of the pixels in `box` that `is_ink` picks."""
    left, top, right, bottom = box
    rows = [
        y for y in range(top, bottom) for x in range(left, right) if is_ink(image.getpixel((x, y)))
    ]
    assert rows
    return (min(rows) + max(rows) + 1) / 2


def test_text_sits_on_the_middle_line_of_its_tag_and_the_chevron_tips_too():
    """#729, Marv's rule: a shape's middle line = the chevrons' tip line = the middle of the
    text's visible glyphs (not of its line box, which sits lower for capitals). ±1 px."""
    image = yapped_share.render(YEAR, None, "Loud and proud")

    def dark(p):  # the tags' text, on orange
        return max(p) < 110

    def light(p):  # the strip's text
        return min(p) > 200

    def orange(p):  # the chevrons
        return p[0] > 150 and p[0] - p[2] > 90

    for x, y, w, h, skew in (yapped_share.SEASON, yapped_share.PLAY):
        inside = (x + skew + 4, y, x + w - skew - 4, y + h)  # between the slanted ends
        assert abs(_ink_middle(image, inside, dark) - (y + h / 2)) <= 1
    x, y, w, h, skew = yapped_share.STRIP
    middle = y + h / 2
    after = yapped_share.CHEVRONS[-1] + yapped_share.CHEVRON + 6  # right of the chevrons
    assert abs(_ink_middle(image, (after, y, x + w - skew - 4, y + h), light) - middle) <= 1
    first = yapped_share.CHEVRONS[0]
    chevron = (first, y, first + 20, y + h)  # the first one's left part, clear of the next
    assert abs(_ink_middle(image, chevron, orange) - middle) <= 1
    tip = [px for px in range(first, first + yapped_share.CHEVRON)
           if orange(image.getpixel((px, round(middle))))]  # fmt: skip
    above = [px for px in range(first, first + yapped_share.CHEVRON)
             if orange(image.getpixel((px, round(middle) - 12)))]  # fmt: skip
    assert min(tip) > min(above)  # the tip points right, on the middle line


def test_the_share_picture_matches_the_reference_layout():
    """The planning chat's reference (tools/mockups/yapped_share_reference.py) and the real card
    use the same places for tags, strip, card and boxes."""
    import importlib.util

    path = Path(__file__).parent.parent / "tools/mockups/yapped_share_reference.py"
    spec = importlib.util.spec_from_file_location("yapped_share_reference", path)
    ref = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(ref)
    assert (ref.W, ref.H) == (yapped_share.WIDTH, yapped_share.HEIGHT)
    assert (ref.CL, ref.CT, ref.CR, ref.CB) == yapped_share.CARD
    assert yapped_share.STRIP[1:4:2] == (ref.STRIP_Y, ref.STRIP_H)
    real = yapped_share
    assert (ref.BOX_Y, ref.BOX_H, ref.GAP, ref.BOXES) == (
        real.BOX_Y, real.BOX_H, real.BOX_GAP, real.BOXES)  # fmt: skip
    assert yapped_share.REPO in path.read_text(encoding="utf-8")


def test_the_crew_is_only_named_when_asked():
    assert yapped_share.subtitle(YEAR, None) == f"{YEAR.days_tracked} days of Overwatch chat"
    assert yapped_share.subtitle(YEAR, "Biscuit").endswith("\u00b7 with Biscuit")
    full = replace(YEAR, days_tracked=340)
    assert yapped_share.subtitle(full, None) == "12 months of Overwatch chat"
    assert yapped_share.subtitle(replace(YEAR, days_tracked=1), None) == "one day of Overwatch chat"
    hidden, named = yapped_share.render(YEAR), yapped_share.render(YEAR, "Biscuit")
    assert hidden.size == named.size == (1080, 1350)
    assert hidden.tobytes() != named.tobytes()


def test_every_card_draws_with_its_own_picture(tmp_path):
    for card in yapped_cards.CARDS.values():
        assert (yapped_share._EMOJI / f"{ord(card.emoji[0]):x}.png").exists(), card.key
    long = replace(YEAR, share_word=("Stra\u00dfenbahnhaltestellen\u0151", 12))
    path = yapped_share.save(yapped_share.render(long), tmp_path / "pics", 2026, now=0)
    assert path.name.startswith("yapped-2026-") and path.stat().st_size > 20_000


async def test_the_share_slide_hides_names_until_asked(monkeypatch, tmp_path):
    drawn = []
    real = yapped_share.render
    monkeypatch.setattr(
        yapped_share, "render", lambda y, crew=None, tagline=None: drawn.append(crew) or real(y)
    )
    monkeypatch.setattr("yaptracker.paths.pictures_dir", lambda: tmp_path)
    monkeypatch.setattr("yaptracker.logs.folder_opens", lambda: False)

    def page():
        yapped_show.show(yapped_slides.build(YEAR, EXTRAS), yapped_slides.title(YEAR))

    async with user_simulation(root=page) as user:
        await user.open("/")
        assert drawn == [None]  # Hide names is on
        user.find(marker="yapped-share-hide").click()
        assert drawn == [None, yapped_demo.CREW]
        user.find(marker="yapped-share-save").click()
        await user.should_see("Saved to")
        assert len(list(tmp_path.glob("yapped-2026-*.png"))) == 1


def test_without_a_crew_there_is_no_name_to_hide():
    alone = slide("share_card", crew_typed=0)
    assert alone.line.startswith("Or keep it.")
    assert slide("share_card").line == f"Or just {yapped_demo.CREW}. \U0001f4f8"
