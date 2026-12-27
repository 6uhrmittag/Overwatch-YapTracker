"""My own CSS (#981): the switch, the trial, the file. What only a browser can show (nothing gets
out of the file, nothing from the internet, what counts as hidden): test_own_css_browser.py."""

import asyncio
import json
import time
import zipfile
from pathlib import Path

import pytest
from nicegui.testing import User, user_simulation

from test_hint_texts import problems
from test_themes import BASIC, one, packed, text
from yaptracker import app, config, own_css, themes
from yaptracker.__main__ import build_parser
from yaptracker.ui import own_css as page_side
from yaptracker.ui import shell
from yaptracker.ui.page_policy import POLICY


@pytest.fixture(autouse=True)
def _fresh(monkeypatch):
    for name, value in {"_seen": None, "_css": own_css.Css(), "_trial": None}.items():
        monkeypatch.setattr(own_css, name, value)
    config.save_setup_state("done")


@pytest.fixture
async def user():
    async with user_simulation(root=shell.root) as user:
        yield user


def write(css: str | bytes) -> None:
    own_css.file().parent.mkdir(parents=True, exist_ok=True)
    own_css.file().write_bytes(css if isinstance(css, bytes) else css.encode())


async def until(check) -> None:
    deadline = time.monotonic() + 20
    while not check():
        assert time.monotonic() < deadline, "timed out"
        await asyncio.sleep(0.02)


def said() -> str:
    return own_css.why_off()


def asked(user: User) -> bool:
    (bar,) = user.find(marker="own-css-ask").elements
    return "yt-hidden" not in bar.classes


async def settings(user: User) -> None:
    await user.open("/")
    user.find(marker="nav-settings").click()
    await user.should_see(marker="own-css-switch")


def test_off_by_default_and_no_file_is_made():
    assert not own_css.is_on() and not own_css.asking() and own_css.unchecked() == ""
    assert not own_css.file().exists()


def test_the_starter_never_writes_over_your_file():
    own_css.try_it()
    starter = own_css.file().read_text(encoding="utf-8")
    assert "--yt-accent" in starter and "html:root" in starter
    write("body {}")
    own_css.try_it()
    assert own_css.file().read_text(encoding="utf-8") == "body {}"


def test_a_file_that_cannot_be_used_is_not_loaded_and_says_so(monkeypatch):
    assert own_css.css().problem == own_css.MISSING
    write(b"a" * (own_css.MAX_BYTES + 1))
    assert (own_css.css().problem, own_css.css().version) == (own_css.TOO_BIG, "")
    write(b"body { content: '\xff\xfe' }")
    assert (own_css.css().problem, own_css.css().data) == (own_css.NOT_TEXT, b"")
    write(b"\xef\xbb\xbfbody {}")  # Notepad's UTF-8
    fine = own_css.css()
    assert fine.version and not fine.problem

    def busy(path):
        raise PermissionError("an editor has it")

    with monkeypatch.context() as patch:
        patch.setattr(own_css, "_read", busy)
        write("body { color: red }")
        assert own_css.css() == fine  # the old look stays until it can be read
    assert own_css.css().data == b"body { color: red }"
    own_css.file().unlink()
    assert own_css.css().problem == own_css.MISSING
    for sentence in (own_css.TOO_BIG, own_css.NOT_TEXT, own_css.MISSING):
        assert problems(sentence) == []


def test_only_keep_is_saved_so_a_crash_during_the_question_is_off():
    trial = own_css.try_it()
    assert own_css.is_on() and own_css.asking()
    assert config.own_css()["on"] is False
    own_css.keep(own_css.css().version)
    assert own_css.is_on() and not own_css.asking()
    assert config.own_css() == {
        "on": True, "version": own_css.__version__, "css": own_css.css().version}  # fmt: skip
    assert not own_css.end_trial(trial) and own_css.is_on()  # its clock comes too late


def test_an_older_clock_does_not_end_a_newer_question():
    first = own_css.try_it()
    own_css.off()
    second = own_css.try_it()
    assert not own_css.end_trial(first) and own_css.is_on()
    assert own_css.end_trial(second) and not own_css.is_on()
    assert "15 seconds" in said() and problems(said()) == []


def test_looked_at_again_after_an_update_and_after_a_changed_file(monkeypatch):
    own_css.try_it()
    assert own_css.unchecked() == ""  # the question is the guard
    own_css.keep(own_css.css().version)
    assert own_css.unchecked() == ""
    write("body { color: red }")
    assert own_css.unchecked() == own_css.css().version != ""
    own_css.fine(own_css.css().version)
    assert own_css.unchecked() == ""
    monkeypatch.setattr(own_css, "__version__", "99.0.0")
    assert own_css.unchecked() == own_css.css().version


@pytest.mark.parametrize("saved", ["yes", {"on": "yes"}, {"on": True, "why": 3}, [], None])
def test_a_broken_setting_never_stops_the_window(saved):
    config.save_own_css(saved)
    assert own_css.why_off() == ""
    assert isinstance(own_css.is_on(), bool) and isinstance(own_css.unchecked(), str)


def test_no_css_switches_it_off(monkeypatch):
    assert build_parser().parse_args(["--no-css"]).no_css is True
    assert build_parser().parse_args([]).no_css is False
    own_css.try_it()
    own_css.keep(own_css.css().version)

    class FarEnoughError(Exception):
        pass

    def stop():
        raise FarEnoughError

    monkeypatch.setattr(shell, "register_static_files", stop)
    for no_css in (False, True):
        with pytest.raises(FarEnoughError):
            app.run(no_css=no_css)
        assert own_css.is_on() is not no_css
    assert "--no-css" in said() and problems(said()) == []


def test_an_exported_theme_never_has_it(tmp_path):
    write("body { color: red }")
    own_css.try_it()
    own_css.keep(own_css.css().version)
    theme = themes.add(one(BASIC).theme)
    with zipfile.ZipFile(themes.export(theme, tmp_path / "shared")) as pack:
        assert pack.namelist() == ["theme.json"]
        assert "css" not in pack.read("theme.json").decode().lower()


def test_an_imported_theme_never_brings_any():
    evil = "body { display: none }"
    inside = text({**BASIC, "css": evil, "own_css": {"on": True}, "custom.css": evil})
    files = {"theme.json": inside, "custom.css": evil, "themes/custom.css": evil}
    theme = themes.add(one(packed(files)).theme)
    themes.use(theme.id)
    assert not own_css.file().exists() and not own_css.is_on()
    assert "display" not in (themes.folder() / f"{theme.id}.json").read_text(encoding="utf-8")
    write("body { color: red }")  # yours stays yours
    themes.add(one(packed({**files, "theme.json": text({**BASIC, "name": "B"})})).theme)
    assert own_css.file().read_text(encoding="utf-8") == "body { color: red }"


async def test_switch_question_and_keep(user: User):
    await settings(user)
    assert not asked(user)
    user.find(marker="own-css-switch").click()
    assert asked(user)
    await user.should_see(str(own_css.file()))
    user.find(marker="nav-live").click()  # it stays while you look around
    assert asked(user)
    user.find(marker="own-css-keep").click()
    assert not asked(user)
    assert config.own_css()["on"] is True


async def test_switch_it_off_is_your_own_choice_and_gives_no_reason(user: User):
    await settings(user)
    user.find(marker="own-css-switch").click()
    user.find(marker="own-css-off").click()
    assert not asked(user)
    await user.should_not_see(marker="own-css-said")
    assert not own_css.is_on()


async def test_no_answer_switches_it_off_without_any_page(user: User, monkeypatch):
    monkeypatch.setattr(own_css, "KEEP_S", 0.3)
    await settings(user)
    user.find(marker="own-css-switch").click()
    user.client.delete()  # the window is gone: the clock isn't in it
    await until(lambda: not own_css.is_on())
    assert config.own_css()["on"] is False
    await settings(user)
    await user.should_see(marker="own-css-said")
    user.find(marker="own-css-switch").click()  # on again: the sentence goes
    await user.should_not_see(marker="own-css-said")


async def test_all_off_means_this_one_too(user: User):
    own_css.try_it()
    own_css.keep(own_css.css().version)
    await settings(user)
    user.find(marker="silly-all-off").click()
    assert not own_css.is_on()


def test_what_was_saved_just_before_keep_is_still_looked_at():
    write("body { color: red }")
    own_css.try_it()
    shown = own_css.css().version
    write("body { display: none }")
    own_css.keep(shown)
    assert own_css.is_on() and own_css.unchecked() == own_css.css().version
    own_css.fine(shown)  # an answer about the old one says nothing about the new one
    assert own_css.unchecked()


@pytest.fixture
async def checked(user: User, monkeypatch):
    """Live with own CSS that has to be looked at. The page's timer is out of the way: a test
    ticks itself. Returns the page's side and what was looked for."""
    write("body { color: red }")
    own_css.try_it()
    own_css.keep("an older one")
    monkeypatch.setattr(page_side, "WAITS_S", (0.0,))
    looked: list[dict] = []
    answers: dict = {"next": {"seen": [], "hidden": []}}
    real = page_side.PageCss._look
    ticks = page_side.PageCss.tick
    monkeypatch.setattr(page_side.PageCss, "tick", lambda self: None)
    await user.open("/")
    page = user.client.yt_own_css

    class Client:
        """The page's client, with a browser that answers what the test says."""

        has_socket_connection = True

        def run_javascript(self, code, timeout=None):
            async def answer():
                if answers["next"] is None:
                    raise TimeoutError
                return answers["next"]

            return answer() if timeout else None

    async def look(self, version, places):
        looked.append(places)
        await real(self, version, places)

    monkeypatch.setattr(page_side.PageCss, "_look", look)
    monkeypatch.setattr(page, "_client", Client())

    async def tick(times: int = 1) -> None:
        for _ in range(times):
            with user.client:
                ticks(page)
            await until(lambda: not page._busy)

    page.test = (tick, looked, answers)
    return page


async def test_only_several_missing_answers_in_a_row_switch_it_off(checked):
    tick, looked, answers = checked.test
    answers["next"] = None
    await tick(page_side.MISSES - 1)
    assert own_css.is_on()
    answers["next"] = {"seen": [], "hidden": []}  # one answer: it was only slow
    await tick()
    answers["next"] = None
    await tick(page_side.MISSES - 1)
    assert own_css.is_on()
    await tick()
    assert not own_css.is_on() and "check" in said() and problems(said()) == []
    assert len(looked) == 2 * page_side.MISSES


async def test_a_hidden_page_and_a_match_are_left_alone(checked, monkeypatch):
    tick, looked, answers = checked.test
    answers["next"] = None
    checked._now_shown(False)
    await tick(10)
    checked._now_shown(True)
    monkeypatch.setattr(page_side, "_in_match", lambda: True)
    await tick(10)
    assert looked == [] and own_css.is_on()
    monkeypatch.setattr(page_side, "_in_match", lambda: False)  # after the match
    await tick()
    assert len(looked) == 1
    # one that starts while it waits for the answer
    monkeypatch.setattr(page_side, "_in_match", lambda: bool(looked[1:]))
    await tick(10)
    assert len(looked) == 2 and own_css.is_on() and checked._misses == 0


async def test_it_looks_less_and_less_and_at_once_when_the_view_changes(checked, monkeypatch):
    tick, looked, _ = checked.test
    monkeypatch.setattr(page_side, "WAITS_S", (0.0, 0.0, 1000.0))
    await tick(10)
    assert len(looked) == 3 and list(looked[0]) == ["menu", "status", "chat"]
    monkeypatch.setattr(checked, "_view", lambda: "sessions")
    await tick()
    assert len(looked) == 4 and list(looked[3]) == ["menu"]
    write("body { color: blue }")
    await tick()
    assert len(looked) == 5


async def test_a_part_that_is_not_there_yet_is_looked_for_again(checked):
    tick, looked, answers = checked.test
    answers["next"] = {"seen": ["menu", "status"], "hidden": []}
    await tick(2)
    assert list(looked[1]) == ["chat"] and own_css.unchecked()
    answers["next"] = {"seen": ["chat"], "hidden": []}
    await tick(5)
    assert len(looked) == 3 and own_css.unchecked() == "" and own_css.is_on()


async def test_the_first_setup_in_place_of_live_is_no_live(checked, monkeypatch):
    tick, looked, answers = checked.test
    monkeypatch.setattr(config, "setup_state", lambda: None)
    answers["next"] = {"seen": ["menu"], "hidden": []}
    await tick(10)
    assert [list(places) for places in looked] == [["menu"]]


async def test_a_second_start_with_no_css_switches_it_off_here(user: User):
    own_css.try_it()
    own_css.keep(own_css.css().version)
    await settings(user)
    await asyncio.to_thread(page_side.started_with_no_css)  # as single_instance's thread does
    await until(lambda: not own_css.is_on())
    await user.should_see(own_css.NO_CSS)


@pytest.mark.parametrize("no_css", [True, False])
def test_a_second_start_tells_the_first_one(monkeypatch, no_css):
    from yaptracker import __main__, logs, priority, single_instance

    asked = []
    monkeypatch.setattr(__main__.sys, "platform", "win32")
    monkeypatch.setattr(logs, "setup", lambda: None)
    monkeypatch.setattr(priority, "lower_process", lambda **how: None)
    monkeypatch.setattr(__main__, "reader_has_its_own_process", lambda dev: True)
    monkeypatch.setattr(single_instance, "acquire", lambda: False)
    monkeypatch.setattr(single_instance, "ask_for_window",
                        lambda name=single_instance.SHOW: asked.append(name) or True)  # fmt: skip
    monkeypatch.setattr(single_instance, "bring_running_to_front", lambda: True)
    __main__.main(["--no-css"] if no_css else [])
    assert asked == [single_instance.SHOW] + [single_instance.NO_CSS] * no_css


def test_the_policy_allows_no_other_place():
    rules = dict(rule.split(" ", 1) for rule in POLICY.split("; "))
    allowed = {"'self'", "'none'", "'unsafe-inline'", "'unsafe-eval'", "data:", "blob:"}
    assert {source for sources in rules.values() for source in sources.split()} <= allowed
    assert "default-src" in rules


def test_the_docs_list_every_variable():
    said = (Path(__file__).parents[1] / "docs" / "themes.md").read_text(encoding="utf-8")
    names = [*themes.DEFAULT, *themes.CHANNELS]
    assert [name for name in names if f"`--yt-{name}`" not in said] == []
    keys = [*themes.as_dict(themes.BUILT_IN[themes.DEFAULT_ID]), *themes.PICTURE]
    assert [key for key in keys if f"`{key}`" not in said] == []


def test_the_setting_is_plain_json():
    own_css.off("why")
    assert json.loads(json.dumps(config.own_css())) == {"on": False, "why": "why"}
