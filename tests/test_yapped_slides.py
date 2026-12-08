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
        assert len(user.find(marker="yapped-count").elements) == 4  # one number a slide


def test_no_latest_yap_no_bedtime_line():
    assert slide("yap_clock", latest_clock=None).line == "24% of your yaps happen then."
