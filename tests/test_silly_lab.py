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
from yaptracker.silly import Feature, Page, _ai, _lab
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
        if f.page is not None:
            assert problems(f.page.label) == [] and f.page.icon.startswith("<svg"), f.id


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


async def test_clicks_get_their_event_and_an_async_crash_counts(rig, monkeypatch):
    seen = []

    async def boom():
        raise RuntimeError("boom")

    def build(lab):  # no tick: a click still sees the match that runs now
        ui.button("event", on_click=lab.safe(lambda e: seen.append((e.sender, lab.match_id))))
        ui.button("plain", on_click=lab.safe(lambda: seen.append(1)))
        ui.button("async", on_click=lab.safe(boom))

    install(monkeypatch, Feature("clicks", "Clicks", "A hint.", build))
    rig.start()
    _lab.switch("clicks", True)
    from nicegui.testing import user_simulation

    from yaptracker.ui import shell

    async with user_simulation(root=shell.root) as user:
        await user.open("/")
        second = rig.start()
        user.find("event").click()
        user.find("plain").click()
        assert seen[0][1] == second and seen[1] == 1 and not config.silly_crashed()
        user.find("async").click()
        for _ in range(40):
            if config.silly_crashed():
                break
            await _pause()
        assert config.silly_crashed() == {"clicks"}


async def test_no_features_no_lab_in_the_card(rig, monkeypatch):
    install(monkeypatch)
    async with rig.live() as user:
        user.find(marker="nav-settings").click()
        await user.should_see("Hotkeys")
        await user.should_see(marker="own-css-switch")  # not one of the lab's (#981)
        for lab in ("silly-all-off", "silly-surprise", "silly-evening"):
            await user.should_not_see(marker=lab)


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


# Sleepy tiles (#935) --------------------------------------------------------------------------


def _active(user, key: str) -> bool:
    return "is-active" in next(iter(user.find(marker=f"nav-{key}").elements)).classes


def _book(read) -> Feature:
    return Feature(
        "book", "Book", "A book.", lambda lab: None, page=Page("Book", "<svg></svg>", read)
    )


async def test_a_features_own_tab_comes_and_goes_with_its_switch(rig, monkeypatch):
    """#970: no restart, and an open tab whose feature is switched off makes room for Live."""
    install(monkeypatch, _book(lambda lab: ui.label(f"book of {lab.feature.id}")),
            Feature("plain", "Plain", "No tab.", lambda lab: None))  # fmt: skip
    _lab.switch("plain", True)
    async with rig.live() as user:
        assert not _found(user, "nav-lab-book") and not _found(user, "nav-lab-plain")
        _lab.switch("book", True)
        await _until(lambda: _found(user, "nav-lab-book"))
        assert not _found(user, "nav-lab-plain")
        user.find(marker="nav-lab-book").click()
        await user.should_see("book of book")
        assert _active(user, "lab-book") and not _active(user, "live")
        _lab.switch("plain", False)  # another switch: the open tab stays, and stays marked
        await _pause()
        await _pause()
        await user.should_see("book of book")
        assert _active(user, "lab-book")
        _lab.switch("book", False)
        await _until(lambda: not _found(user, "nav-lab-book"))
        await user.should_not_see("book of book")
        assert _active(user, "live")


async def test_a_tab_that_crashes_switches_its_feature_off_and_live_opens(rig, monkeypatch):
    def read(lab):
        ui.label("half a page")
        raise RuntimeError("boom")

    install(monkeypatch, _book(read))
    rig.start()
    rig.say("tortillaTank", "chat goes on")
    _lab.switch("book", True)
    from nicegui.testing import user_simulation

    from yaptracker.ui import shell

    async with user_simulation(root=shell.root) as user:
        await user.open("/")
        user.find(marker="nav-lab-book").click()
        await _until(lambda: not _found(user, "nav-lab-book"))
        assert config.silly_on() == set() and config.silly_crashed() == {"book"}
        await user.should_see("chat goes on")
        await user.should_not_see("half a page")
        assert _active(user, "live")


def _tile(user, feature: str) -> set[str]:
    return set(next(iter(user.find(marker=f"silly-{feature}").elements)).classes)


async def _until(condition) -> None:
    for _ in range(80):
        if condition():
            return
        await _pause()
    raise AssertionError("it never happened")


async def test_a_tile_with_nothing_to_say_lies_down_and_gets_up(rig, monkeypatch):
    nothing = [True]

    def sleepy(lab):
        ui.label("the big thing")
        return lambda: lab.sleep(nothing[0], "zzz nothing here")

    install(
        monkeypatch,
        Feature("sleepy", "Sleepy", "A hint.", sleepy),
        Feature("plain", "Plain", "A hint.", lambda lab: None),
    )
    async with rig.live("sleepy", "plain") as user:
        await user.should_see("zzz nothing here", retries=40)  # just built: at once
        assert "yt-lab-tile--asleep" in _tile(user, "sleepy")
        assert _tile(user, "plain") == {"yt-lab-tile"}
        nothing[0] = False
        await _until(lambda: "yt-lab-tile--asleep" not in _tile(user, "sleepy"))
        await user.should_not_see("zzz nothing here")
        monkeypatch.setattr(silly_lab, "CALM_S", 0.0)
        nothing[0] = True
        await _until(lambda: "yt-lab-tile--asleep" in _tile(user, "sleepy"))
        assert _tile(user, "plain") == {"yt-lab-tile"}


def test_it_lies_down_only_after_a_calm_while(rig, monkeypatch):
    clock = [100.0]
    monkeypatch.setattr(silly_lab.time, "monotonic", lambda: clock[0])
    tile = silly_lab.Tile.__new__(silly_lab.Tile)
    tile.lab, tile.asleep, tile._awake_at = rig.lab("psst"), False, None
    tile.box = tile._nap = tile._words = _Anything()
    states = []
    for at, nothing in ((0, 0), (1, 1), (5, 1), (8, 1), (9, 0), (10, 1), (17, 0), (18, 1), (25, 1)):
        clock[0] = 100.0 + at
        tile.lab.sleep(bool(nothing), "zzz")
        tile.settle()
        states.append(tile.asleep)
    assert states == [False, False, False, True, False, False, False, False, True]


class _Anything:
    def __getattr__(self, name):
        return lambda *args, **kwargs: self


async def test_a_half_tile_alone_takes_the_whole_row(rig, monkeypatch):
    nothing = [False]

    def build(lab):
        return lambda: lab.sleep(nothing[0], "zzz")

    install(monkeypatch, *(
        Feature(f"h{n}", f"H{n}", "A hint.", build if n == 1 else lambda lab: None, wide=False)
        for n in range(3)
    ))  # fmt: skip
    monkeypatch.setattr(silly_lab, "CALM_S", 0.0)
    async with rig.live("h0", "h1", "h2") as user:

        def alone() -> list[int]:
            return [n for n in range(3) if "yt-lab-tile--alone" in _tile(user, f"h{n}")]

        await _until(lambda: alone() == [2])
        nothing[0] = True
        await _until(lambda: alone() == [])


async def test_a_crash_while_asleep_switches_only_that_feature_off(rig, monkeypatch):
    boom = [False]

    def bad(lab):
        def tick():
            lab.sleep(True, "zzz")
            if boom[0]:
                raise RuntimeError("boom")

        return tick

    install(
        monkeypatch,
        Feature("bad", "Bad", "Breaks.", bad),
        Feature("good", "Good", "Ok.", lambda lab: lab.sleep(True, "also asleep")),
    )
    from nicegui.testing import user_simulation

    from yaptracker.ui import shell

    _lab.switch("bad", True)
    _lab.switch("good", True)
    async with user_simulation(root=shell.root) as user:
        await user.open("/")
        await user.should_see("zzz", retries=40)
        boom[0] = True
        await _until(lambda: config.silly_crashed() == {"bad"} and not _found(user, "silly-bad"))
        assert config.silly_on() == {"good"}
        await user.should_see("also asleep", retries=40)


async def test_before_the_first_match_nearly_every_real_tile_sleeps(rig):
    ids = [f.id for f in silly.features()]
    known = {"psst", "goldfish", "bento", "moths", "phrasebook", "snail", "shell", "bouquet",
             "slug", "prophecy", "egg", "sourdough", "iou", "tea",
             "ghost", "stars", "mixtape", "switchboard", "radio", "first"}  # fmt: skip
    async with rig.live(*ids) as user:
        await _until(lambda: all("yt-lab-tile--asleep" in _tile(user, i) for i in known))
        assert "yt-lab-tile--asleep" not in _tile(user, "paw")  # buttons


# Surprise me every evening (#936) -------------------------------------------------------------


def _many(monkeypatch, count: int = 12) -> None:
    made = [Feature(f"f{n}", f"F{n}", "A hint.", lambda lab: None) for n in range(count)]
    install(
        monkeypatch, *made, Feature("robot", "Robot", "Sends numbers.", lambda lab: None, ai=True)
    )


def test_every_evening_swaps_only_its_own_picks(rig, monkeypatch):
    _many(monkeypatch)
    _lab.switch("f0", True)
    _lab.evening_surprise("2026-12-01")
    assert config.silly_on() == {"f0"}  # off by default
    _lab.switch_evening(True)
    _lab.evening_surprise("2026-12-01")
    first = config.silly_on() - {"f0"}
    assert len(first) == 3 and "robot" not in first
    _lab.evening_surprise("2026-12-01")
    assert config.silly_on() == first | {"f0"}  # once per evening
    _lab.evening_surprise("2026-12-02")
    second = config.silly_on() - {"f0"}
    assert len(second) == 3 and not second & first
    kept = min(second)
    _lab.switch(kept, False)
    _lab.switch(kept, True)  # now it is yours
    _lab.evening_surprise("2026-12-03")
    assert {"f0", kept} <= config.silly_on() and len(config.silly_on()) == 5


def test_what_you_switched_off_tonight_or_crashed_is_not_picked(rig, monkeypatch):
    _many(monkeypatch, 5)
    evening = _lab.days.day_of(time.time())
    _lab.switch("f0", True)
    _lab.switch("f0", False)
    _lab.crashed(Feature("f1", "F1", "A hint.", lambda lab: None))
    _lab.switch_evening(True)
    _lab.evening_surprise(evening)
    assert config.silly_on() == {"f2", "f3", "f4"} and config.silly_crashed() == {"f1"}
    _lab.evening_surprise("2099-01-01")  # another evening: only the crash still counts
    assert "f0" in config.silly_on() and "f1" not in config.silly_on()


def test_all_off_is_all_off(rig, monkeypatch):
    _many(monkeypatch)
    _lab.switch_evening(True)
    _lab.evening_surprise("2026-12-01")
    _lab.all_off()
    _lab.evening_surprise("2026-12-02")
    assert config.silly_on() == set() and not config.silly_evening()[0]


async def test_the_first_match_brings_the_surprise(rig, monkeypatch):
    _many(monkeypatch)
    async with rig.live() as user:
        user.find(marker="nav-settings").click()
        await user.should_see(silly_lab.EVENING)
        user.find(marker="silly-evening").click()
        assert config.silly_evening() == (True, "") and config.silly_on() == set()
        user.find(marker="nav-live").click()
        rig.start(ago=5)
        await _until(lambda: len(config.silly_on()) == 3)
        for name in config.silly_on():
            await user.should_see(marker=f"silly-{name}", retries=40)
        tonight = config.silly_on()
        rig.end()
        rig.start(ago=1)
        for _ in range(25):
            await _pause()
        assert config.silly_on() == tonight


async def test_an_old_match_without_an_end_is_no_first_match(rig, monkeypatch):
    _many(monkeypatch)
    _lab.switch_evening(True)
    rig.start(ago=2 * 86400)
    async with rig.live():
        for _ in range(25):
            await _pause()
        assert config.silly_on() == set()
        rig.start(ago=1)
        await _until(lambda: len(config.silly_on()) == 3)


async def test_a_broken_surprise_never_hurts_live(rig, monkeypatch):
    calls = []

    def broken(evening):
        calls.append(evening)
        raise RuntimeError("boom")

    monkeypatch.setattr(_lab, "evening_surprise", broken)
    install(
        monkeypatch, Feature("good", "Good", "Ok.", lambda lab: ui.label("still here") and None)
    )
    _lab.switch_evening(True)
    rig.start()
    async with rig.live("good") as user:
        await user.should_see("still here", retries=40)
        await _until(lambda: calls)
        for _ in range(25):
            await _pause()
        assert len(calls) == 1 and config.silly_on() == {"good"}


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


@pytest.fixture(autouse=True)
def _tasks(monkeypatch):
    """The jobs here belong to no real module: these are their constants."""
    monkeypatch.setattr(_ai, "_constants", lambda feature: ["say hi", "hi"])


def test_only_allowed_data_can_leave(sent, rig):
    for facts in ({"name": "tortillaTank"}, {"tortillaTank": 7}, {"map": ["x"]}, {"yaps": "x"}):
        with pytest.raises(ValueError):
            _ai.lab_ai.ask("x:1", "say hi", facts)
    with pytest.raises(ValueError):
        _ai.lab_ai.ask("x:1", "say hi", {}, ["tortillaTank said hi"])
    with pytest.raises(ValueError):
        _ai.lab_ai.ask("x:1", "write about tortillaTank", {})
    assert sent == [] and _ai.lab_ai.used() == 0
    facts = {"map": "Ilios", "mode": "tortillaTank", "result": "tortillaTank", "minutes": 7,
             "yaps": None}  # fmt: skip
    assert _ai.lab_ai.ask("x:1", "say hi", facts, [_ai.OwnLine("you", "omw")])
    assert wait_for("x:1") == "uwu"
    assert sent[0]["provider"] == ai_translate.PROVIDER and sent[0]["model"] == _ai.MODEL
    said = sent[0]["messages"][1]["content"]
    assert "omw" in said and "Ilios" in said and "tortilla" not in said
    assert _ai.lab_ai._spend().used() == pytest.approx(0.001)


def test_other_players_lines_may_leave_for_the_slug_only(sent, rig):
    """#972: every other feature is refused as before."""
    heard = [_ai.OtherLine("other 1", "who put a boat here")]
    with pytest.raises(ValueError, match="own and crew lines"):
        _ai.lab_ai.ask("prophecy:1", "say hi", {}, heard)
    assert sent == []
    assert {"slug"} == _ai.WHOLE_CHAT
    assert _ai.lab_ai.ask("slug:1", "say hi", {"map": "Ilios"}, heard)
    wait_for("slug:1")
    assert "other 1: who put a boat here" in sent[0]["messages"][1]["content"]


def test_a_name_only_the_chat_knows_stays_here_too(sent, rig):
    """In no player list, only in one of the game's own rows: found right before sending."""
    rig.start()
    rig.say("Mothball", "[Mothball] started playing Overwatch.", channel="system")
    lines = [_ai.OwnLine("you", "mothball is back"), _ai.OwnLine("you", "i am the door")]
    assert _ai.lab_ai.ask("x:1", "hi", {}, lines) and wait_for("x:1") == "uwu"
    assert "door" in str(sent[0]) and "mothball" not in str(sent[0]).lower()
    assert _ai.lab_ai.ask("x:2", "hi", {}, lines[:1]) and wait_for("x:2") == ""
    assert len(sent) == 1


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
