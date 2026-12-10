"""YAPPED's encore slide (#705): the house version, the AI's after a click with what is sent
in words, its line on the share picture, and nothing asked without a key."""

from dataclasses import replace

from nicegui.testing import user_simulation

from yaptracker import config, yapped_ai, yapped_share
from yaptracker.ui import yapped_demo, yapped_entry, yapped_show, yapped_slides
from yaptracker.yapped_ai import Cache, Encore, Finale

YEAR = yapped_demo.year()
AI = Encore("You typed a lot.", (("A", "a"), ("B", "b"), ("C", "c")), ("one", "two", "three"),
            "Loud and proud", True)  # fmt: skip


def page(finale):
    x = replace(yapped_demo.extras(), finale=finale)
    return lambda: yapped_show.show(yapped_slides.build(YEAR, x), yapped_slides.title(YEAR))


async def test_without_a_key_it_is_the_house_version_and_nothing_to_ask():
    async with user_simulation(root=page(Finale(yapped_ai.template(YEAR)))) as user:
        await user.open("/")
        await user.should_see("The house version")
        await user.should_see("Lifetime Achievement in Yapping")
        await user.should_see("With an OpenRouter key in Settings, an AI writes this part.")
        await user.should_not_see(marker="yapped-encore-ask")


async def test_a_click_asks_says_what_is_sent_and_shows_the_answer(monkeypatch):
    asked, drawn = [], []
    real = yapped_share.render
    monkeypatch.setattr(yapped_share, "render", lambda y, crew=None, tagline=None: (
        drawn.append(tagline) or real(y)))  # fmt: skip
    finale = Finale(yapped_ai.template(YEAR), lambda with_lines: asked.append(with_lines) or AI)
    async with user_simulation(root=page(finale)) as user:
        await user.open("/")
        await user.should_see(yapped_ai.SENT_NUMBERS)  # in words, before anything is sent
        await user.should_see(yapped_ai.SENT_LINES)
        assert asked == [] and drawn == [yapped_ai.template(YEAR).tagline]
        user.find(marker="yapped-encore-lines").click()  # numbers only
        user.find(marker="yapped-encore-ask").click()
        await user.should_see("By an AI", retries=100)
        await user.should_see("You typed a lot.")
        await user.should_see("Roll again")
        assert asked == [False] and drawn[-1] == "Loud and proud"  # the picture has its line


async def test_a_failed_request_says_why_and_keeps_the_house_version():
    finale = Finale(yapped_ai.template(YEAR), lambda with_lines: yapped_ai.FAILED)
    async with user_simulation(root=page(finale)) as user:
        await user.open("/")
        user.find(marker="yapped-encore-ask").click()
        await user.should_see(yapped_ai.FAILED, retries=100)
        await user.should_see("The house version")
        await user.should_see("Ask the AI")


def test_the_real_finale_asks_only_with_a_key_and_shows_the_kept_answer(tmp_path):
    assert yapped_entry.finale(YEAR).ask is None
    assert not yapped_entry.finale(YEAR).encore.by_ai
    config.save_openrouter_key("sk-test")
    assert yapped_entry.finale(YEAR).ask is not None
    from yaptracker import paths

    Cache(paths.data_dir() / yapped_entry.AI_KEPT).put(YEAR.year, AI)
    assert yapped_entry.finale(YEAR).encore == AI
    assert yapped_entry.finale(replace(YEAR, year=2027)).encore.by_ai is False


def test_the_tagline_is_on_the_share_picture():
    plain, with_line = yapped_share.render(YEAR), yapped_share.render(YEAR, None, "Loud and proud")
    assert plain.size == with_line.size and plain.tobytes() != with_line.tobytes()


async def test_a_request_that_breaks_says_so_and_the_button_works_again():
    def broken(with_lines):
        raise RuntimeError("database is locked")

    kept = Finale(AI, broken)
    async with user_simulation(root=page(kept)) as user:
        await user.open("/")
        await user.should_see("Roll again")
        user.find(marker="yapped-encore-ask").click()
        await user.should_see("The last one stays.", retries=100)  # no house version announced
        await user.should_see("By an AI")
        (again,) = user.find(marker="yapped-encore-ask").elements
        assert "disabled" not in again.props


async def test_a_kept_answer_without_a_key_offers_to_roll_again():
    async with user_simulation(root=page(Finale(AI))) as user:
        await user.open("/")
        await user.should_see("With an OpenRouter key in Settings you can roll again.")


def test_nothing_is_read_or_sent_during_a_match(monkeypatch):
    class Running:
        running = True

    config.save_openrouter_key("sk-test")
    monkeypatch.setattr("yaptracker.runtime.matches", Running())
    assert yapped_entry.finale(YEAR).ask(True) == yapped_ai.IN_MATCH
