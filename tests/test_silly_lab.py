"""The Silly Lab itself (#902): all off, off means off, a crash can't hurt Live, and nothing but
allowed data reaches the AI. The crashing and counting features here live only in the tests."""

import json
import re
import threading
import time
from pathlib import Path

import pytest
from nicegui import ui

from silly_rig import DUO, ME
from test_hint_texts import problems
from yaptracker import ai_translate, config, paths, silly
from yaptracker.silly import Feature, _ai, _lab
from yaptracker.ui import silly_lab

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src" / "yaptracker" / "silly"


def install(monkeypatch, *made: Feature) -> None:
    for module in (silly, _lab, silly_lab):
        monkeypatch.setattr(module, "features", lambda: made)


def words(user) -> str:
    return " ".join(e.text for e in user.find(ui.label).elements if e.text)


def test_every_module_is_found_and_is_a_whole_feature():
    files = {p.stem for p in SRC.glob("*.py")} - {"__init__"}
    assert set(silly.modules()) == files
    made = silly.features()
    assert {f.id for f in made} == {n for n in files if not n.startswith("_")}, "id = file name"
    for f in made:
        assert problems(f.hint) == [], f.id
        assert not f.ai or "sends" in f.hint.lower() or "sent" in f.hint.lower(), f.id
        for name in re.findall(r"\.(yt-[\w-]+)", f.css):
            assert name.startswith(f"yt-silly-{f.id.replace('_', '-')}"), f"{f.id}: .{name}"
        for name in re.findall(r"@keyframes\s+([\w-]+)", f.css):
            assert name.startswith(f"yt-silly-{f.id.replace('_', '-')}"), f"{f.id}: {name}"
        if "animation" in f.css or "transition" in f.css:
            assert "prefers-reduced-motion" in f.css, f.id
        assert "infinite" not in f.css, f"{f.id}: nothing moves while nothing happens"


def test_the_build_takes_the_whole_folder_along():
    spec = (ROOT / "packaging" / "yaptracker.spec").read_text(encoding="utf-8")
    assert '(SRC / "yaptracker" / "silly").glob("*.py")' in spec


def test_no_feature_writes_to_the_database_or_opens_the_network():
    for path in SRC.glob("*.py"):
        if path.stem.startswith("_"):
            continue
        code = path.read_text(encoding="utf-8")
        for bad in ("urllib", "requests", "httpx", "socket", "sqlite3", "runtime.store",
                    "ui.timer", "threading", "ui.audio", "sound"):  # fmt: skip
            assert bad not in code, f"{path.name}: {bad}"


def test_everything_is_off_at_first():
    assert config.silly_on() == set() and _lab.active() == []


async def test_switches_work_at_once_and_off_leaves_nothing(rig, monkeypatch):
    built = []

    def build(lab):
        built.append(1)
        said = ui.label()
        return lambda: said.set_text(f"count {len(lab.messages)}")

    install(monkeypatch, Feature("count", "Count", "Counts.", build, css=".yt-silly-count {}"))
    rig.start()
    rig.say("tortillaTank", "hello")
    async with rig.live() as user:
        assert built == []
        await user.should_not_see(marker="silly-count")
        _lab.switch("count", True)
        await user.should_see("count 1", retries=40)
        rig.say("tortillaTank", "hello again")
        await user.should_see("count 2", retries=40)
        _lab.switch("count", False)
        for _ in range(40):
            if not _found(user, "silly-count"):
                break
            await _pause()
        assert not _found(user, "silly-count")


def _found(user, marker: str) -> bool:
    try:
        return bool(user.find(marker=marker).elements)
    except AssertionError:
        return False


async def _pause() -> None:
    import asyncio

    await asyncio.sleep(0.1)


@pytest.mark.parametrize("where", ["build", "tick"])
async def test_a_crash_switches_only_that_feature_off(rig, monkeypatch, where):
    def bad(lab):
        if where == "build":
            raise RuntimeError("boom")

        def tick():
            raise RuntimeError("boom")

        return tick

    def good(lab):
        ui.label("still here")

    install(
        monkeypatch, Feature("bad", "Bad", "Breaks.", bad), Feature("good", "Good", "Ok.", good)
    )
    rig.start()
    rig.say("tortillaTank", "chat goes on")
    _lab.switch("bad", True)
    _lab.switch("good", True)
    from nicegui.testing import user_simulation

    from yaptracker.ui import shell

    async with user_simulation(root=shell.root) as user:
        await user.open("/")
        await user.should_see("chat goes on")
        await user.should_see("still here", retries=40)
        for _ in range(40):
            if "bad" in config.silly_crashed():
                break
            await _pause()
        assert config.silly_on() == {"good"} and config.silly_crashed() == {"bad"}
        user.find(marker="nav-settings").click()
        await user.should_see(_lab.CRASHED)
        user.find(marker="silly-switch-bad").click()  # a second try takes the note away
        assert config.silly_on() == {"bad", "good"} and config.silly_crashed() == set()


def test_a_click_that_crashes_counts_too(rig):
    feature = Feature("oops", "Oops", "Breaks.", lambda lab: None)
    _lab.switch("oops", True)
    _lab.Lab(feature, _lab.Moment()).safe(lambda: 1 / 0)()
    assert config.silly_on() == set() and config.silly_crashed() == {"oops"}


async def test_all_off_and_surprise_me(rig, monkeypatch):
    made = [Feature(f"f{n}", f"F{n}", "A hint.", lambda lab: None) for n in range(5)]
    install(
        monkeypatch, *made, Feature("robot", "Robot", "Sends numbers.", lambda lab: None, ai=True)
    )
    async with rig.live() as user:
        user.find(marker="nav-settings").click()
        await user.should_see(silly_lab.NO_KEY)
        user.find(marker="silly-surprise").click()
        assert len(config.silly_on()) == 3 and "robot" not in config.silly_on()
        user.find(marker="silly-surprise").click()
        assert len(config.silly_on()) == 5
        user.find(marker="silly-all-off").click()
        assert config.silly_on() == set()


# The AI ---------------------------------------------------------------------------------------


def wait_for(job: str) -> str:
    until = time.time() + 20
    while _ai.lab_ai.answer(job) is None and time.time() < until:
        time.sleep(0.02)
    return _ai.lab_ai.answer(job)


@pytest.fixture
def sent(monkeypatch):
    bodies = []

    def send(req, timeout):
        bodies.append(json.loads(req.data))
        return {"choices": [{"message": {"content": " uwu "}}], "usage": {"cost": 0.001}}

    monkeypatch.setattr(ai_translate, "_open", send)
    config.save_openrouter_key("k")
    return bodies


def test_only_allowed_data_can_leave(sent):
    for facts in ({"name": "tortillaTank"}, {"line": "hi"}, {"map": ["x"]}):
        with pytest.raises(ValueError):
            _ai.lab_ai.ask("x:1", "say hi", facts)
    with pytest.raises(ValueError):
        _ai.lab_ai.ask("x:1", "say hi", {}, ["tortillaTank said hi"])
    assert sent == [] and _ai.lab_ai.used() == 0
    assert _ai.lab_ai.ask(
        "x:1", "say hi", {"map": "Ilios", "minutes": 7}, [_ai.OwnLine("you", "omw")]
    )
    assert wait_for("x:1") == "uwu"
    assert sent[0]["provider"] == ai_translate.PROVIDER and sent[0]["model"] == _ai.MODEL
    assert "omw" in sent[0]["messages"][1]["content"]
    assert _ai.lab_ai._spend().used() == pytest.approx(0.001)


def test_own_lines_are_only_yours_and_your_crews_without_names(rig):
    match = rig.start()
    rig.say(ME, "i am the door")
    rig.say(DUO, "the door is open")
    rig.say(ME, "tortillaTank is the best")
    rig.say("tortillaTank", "my own secret words")
    rig.say(ME, "Group up!", hero="Ana")
    lines = _lab.Lab(Feature("x", "", "", lambda lab: None), _lab.Moment()).own_lines(match)
    assert lines == [_ai.OwnLine("you", "i am the door"), _ai.OwnLine("crew", "the door is open")]


def test_a_job_is_asked_once_and_the_evening_has_a_limit(sent, monkeypatch):
    monkeypatch.setattr(_ai, "LIMIT", 2)
    for job in ("a:1", "a:1", "b:1"):
        assert _ai.lab_ai.ask(job, "hi")
        wait_for(job)
    assert len(sent) == 2 and not _ai.lab_ai.ask("c:1", "hi")
    assert _ai.LabAI().used() == 2  # across a restart
    assert _ai.LabAI(clock=lambda: time.time() + 2 * 86400).used() == 0


def test_no_key_a_full_cap_or_a_failure_means_the_house_version(sent, monkeypatch):
    config.save_openrouter_key("")
    assert not _ai.lab_ai.ask("a:1", "hi")
    config.save_openrouter_key("k")
    config.save_ai_cap(0)
    assert not _ai.lab_ai.ask("a:1", "hi") and sent == []
    config.save_ai_cap(1)

    def offline(req, timeout):
        raise OSError("offline")

    monkeypatch.setattr(ai_translate, "_open", offline)
    assert _ai.lab_ai.ask("a:1", "hi") and wait_for("a:1") == ""
    assert not _ai.lab_ai.ask("a:1", "hi")  # not asked again


def test_asking_never_blocks(monkeypatch):
    go = threading.Event()

    def slow(req, timeout):
        go.wait(20)
        return {"choices": [{"message": {"content": "late"}}]}

    monkeypatch.setattr(ai_translate, "_open", slow)
    config.save_openrouter_key("k")
    assert _ai.lab_ai.ask("s:1", "hi") and _ai.lab_ai.answer("s:1") is None
    go.set()
    assert wait_for("s:1") == "late"


def test_broken_state_is_an_empty_start(rig):
    lab = _lab.Lab(Feature("x", "", "", lambda lab: None), _lab.Moment())
    lab.save({"n": 1})
    assert lab.state == {"n": 1}
    (paths.data_dir() / "silly" / "x.json").write_text("{", encoding="utf-8")
    assert lab.state == {}
