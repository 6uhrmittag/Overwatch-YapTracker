"""YAPPED's slides (#705): a year's numbers in the words of docs/yapped.md. Which line a slide
says depends on the numbers; no line is said without its number."""

from dataclasses import replace

import pytest
from nicegui.testing import User, user_simulation

from yaptracker import yapped
from yaptracker.ui import yapped_demo, yapped_show, yapped_slides

YEAR = yapped_demo.year()


def slide(key: str, **numbers) -> yapped_show.Slide:
    built = {s.key: s for s in yapped_slides.build(replace(YEAR, **numbers))}
    return built[key]


def test_the_demo_year_has_every_slide_and_a_card():
    assert len(yapped.slides(YEAR)) == 16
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


async def test_the_slides_draw_with_dial_and_runner_up_stickers():
    def page():
        yapped_show.show(yapped_slides.build(YEAR), yapped_slides.title(YEAR))

    async with user_simulation(root=page) as user:
        user: User
        await user.open("/")
        await user.should_see("All ")
        await user.should_see("67")  # the opener's number counts in its line
        await user.should_see("nice")
        await user.should_see("×380")
        (dial,) = user.find(marker="yapped-dial").elements
        bars = [c for c in dial.default_slot.children if c.tag == "i"]
        assert len(bars) == 24
        assert [n for n, b in enumerate(bars) if "is-peak" in b.classes] == [21]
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
    assert "the other 54 heroes" in one.line  # the game lists' heroes, without yours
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
    built = yapped_slides.build(replace(YEAR, **numbers), crew)
    return next(s for s in built if s.key == "crew_chemistry").line


def test_who_says_gg():
    assert crew_line() == "Biscuit said gg 384 times. You: 6. Manners: outsourced. \U0001f91d"
    assert (
        crew_line(my_gg=300, crew_gg=20) == "You said gg 300 times. Biscuit: 20. Somebody has to."
    )
    assert crew_line(my_gg=90, crew_gg=100).startswith("You both say gg.")
    assert crew_line(my_gg=0, crew_gg=0).startswith("You said gg 0 times.")  # nobody: no praise
    assert crew_line("your crew").startswith("Your crew said gg 384 times.")


async def test_the_habit_slides_draw():
    def page():
        yapped_show.show(yapped_slides.build(YEAR, "Biscuit"), yapped_slides.title(YEAR))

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
