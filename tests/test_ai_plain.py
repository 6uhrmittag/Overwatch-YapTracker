"""Plain language for slang (#665): the AI's second step. A fake OpenRouter answers both steps:
no network. Made-up lines and names."""

import json
import time
import urllib.error

import pytest
from nicegui import ui
from nicegui.testing import user_simulation

from yaptracker import ai_plain, ai_translate, export, snaps
from yaptracker.ai_translate import OpenRouter, Spend
from yaptracker.auto_translate import AutoTranslate
from yaptracker.store.repo import Store
from yaptracker.translate import Translation
from yaptracker.ui.line_actions import said_as, stored

KEY = "sk-or-v1-0000000000000000"  # made up
NOW = time.time()


class FakeTwoSteps:
    """Step 1 (the translation prompt) calls everything English; step 2 (the plain-language
    prompt) gives a plain version of the lines it knows."""

    def __init__(self, plain_error=None):
        self.sent, self.plain_error = [], plain_error

    def __call__(self, request, timeout):
        body = json.loads(request.data)
        self.sent.append(body)
        asked = body["messages"][1]["content"].split("Lines:\n", 1)[1].split("\n\n")[0]
        lines = [line.split(". ", 1)[1] for line in asked.splitlines()]
        if "plain" not in body["messages"][0]["content"].split(".")[0]:  # step 1
            found = [{"l": "en", "x": "="} for _ in lines]
        else:
            if self.plain_error is not None:
                raise self.plain_error
            found = [{"w": ["mandem = the guys", "styll = for real"], "x": "gg guys, for real"}
                     if "mandem" in t else {"w": [], "x": "="} for t in lines]  # fmt: skip
        return {"choices": [{"message": {"content": json.dumps({"t": found}) + "\nNote: ok"}}],
                "usage": {"cost": 0.001}}  # fmt: skip


def ai(tmp_path, fake):
    return OpenRouter(lambda: KEY, lambda: "EN", lambda: ai_translate.DEFAULT_MODEL,
                      lambda: 1.0, Spend(tmp_path / "ai_spend.json"), send=fake)  # fmt: skip


def test_only_lines_with_slang_get_the_second_step_and_a_word_note(tmp_path):
    fake = FakeTwoSteps()
    found = ai(tmp_path, fake).translate_many(["Gg mandem styll", "can we group up please"])
    assert found[0] == Translation("gg guys, for real", "English", code="EN",
                                   note="mandem = the guys · styll = for real")  # fmt: skip
    assert found[1].text == "can we group up please" and found[1].note is None
    assert len(fake.sent) == 2
    plain = fake.sent[1]
    assert plain["model"] == ai_plain.DEFAULT_MODEL
    assert plain["provider"] == ai_translate.PROVIDER  # zero retention, no Vertex
    asked = plain["messages"][1]["content"]
    assert "Gg mandem styll" in asked and "group up" not in asked  # only the slang line
    assert "mandem = the guys" in asked  # the glossary's hint


def test_a_failed_second_step_leaves_the_first_steps_answer_and_a_timeout_is_billed(tmp_path):
    for n, error in enumerate((TimeoutError(), urllib.error.URLError("offline"))):
        router = OpenRouter(lambda: KEY, lambda: "EN", lambda: ai_translate.DEFAULT_MODEL,
                            lambda: 1.0, Spend(tmp_path / f"spend{n}.json"),
                            send=FakeTwoSteps(plain_error=error))  # fmt: skip
        found = router.translate("Gg mandem styll")
        assert found.text == "Gg mandem styll" and found.note is None and not found.error
        billed = 0.001 + (ai_translate.PLAIN_UNKNOWN_COST if n == 0 else 0.0)  # step 1 + lost
        assert router.spend.used() == pytest.approx(billed)


def test_only_english_gets_the_second_step(tmp_path):
    fake = FakeTwoSteps()
    german = OpenRouter(lambda: KEY, lambda: "DE", lambda: ai_translate.DEFAULT_MODEL,
                        lambda: 1.0, Spend(tmp_path / "spend.json"), send=fake)  # fmt: skip
    german.translate("bin gleich wieder da, macht schon mal weiter")
    assert len(fake.sent) == 1  # no plain step for German: the word list is English


def test_the_monthly_limit_stops_the_second_step(tmp_path):
    fake = FakeTwoSteps()
    capped = OpenRouter(lambda: KEY, lambda: "EN", lambda: ai_translate.DEFAULT_MODEL,
                        lambda: 0.001, Spend(tmp_path / "spend.json"), send=fake)  # fmt: skip
    assert capped.translate("Gg mandem styll").note is None  # step 1 used up the limit
    assert len(fake.sent) == 1


def test_hints_are_the_glossary_entries_of_the_lines_words():
    assert ai_plain.hints(["allow it fam", "Gg MANDEM styll", "allow it"]) == [
        "allow it = stop it, drop it", "fam = mate, friend", "mandem = the guys",
        "styll = for real (\"still\" as emphasis)"]  # fmt: skip
    assert ai_plain.hints(["famous mandemx"]) == []  # whole words only


def test_an_answer_without_words_or_with_a_note_after_the_json_is_read_right():
    content = '{"t": [{"w": [], "x": "="}, {"w": ["bruv = mate"], "x": "you ok mate"}]} done'
    assert ai_plain.parse(content, ["is it", "u ok bruv"], "EN") == [
        None, Translation("you ok mate", "English", code="EN", note="bruv = mate")]  # fmt: skip
    with pytest.raises(ValueError):
        ai_plain.parse('{"t": []}', ["one"], "EN")


@pytest.fixture
async def user():
    from yaptracker.ui import shell

    async with user_simulation(root=shell.root) as user:
        yield user


@pytest.fixture
def store(tmp_path):
    s = Store.open(tmp_path / "yaptracker.db", tmp_path / "backups")
    yield s
    s.close()


def test_a_plain_version_is_stored_and_shown_as_plain_english(store, tmp_path):
    auto = AutoTranslate(lambda: store, lambda: ai(tmp_path, FakeTwoSteps()), lambda: True,
                         lambda: {"EN", "DE"}, plain=lambda: True)  # fmt: skip
    auto.step()  # just switched on
    session = store.start_session(NOW)
    match = store.start_match(session, NOW, "heroselect")
    line = store.add_message(ts=NOW, channel="match", text="Gg mandem styll",
                             speaker_raw="Kettle", match_id=match)  # fmt: skip
    auto.step()
    kept = store.message(line)
    assert (kept.translation, kept.translation_from, kept.translation_to) == (
        "gg guys, for real", "EN", "EN")  # fmt: skip
    assert said_as(auto.known(line)) == "↳ Plain English: “gg guys, for real”"
    assert said_as(stored(kept)) == "↳ Plain English: “gg guys, for real”"
    assert snaps._translation(kept) == "Plain English: “gg guys, for real”"
    assert said_as(Translation("gg", "Spanish", code="ES")) == "↳ “gg” (from Spanish)"
    store.end_match(match, NOW + 60)
    export.export_all(store, tmp_path / "export", NOW + 600, markdown=True)
    days = "".join(p.read_text(encoding="utf-8") for p in (tmp_path / "export" / "days").iterdir())
    assert (
        "\u21b3 plain English: *gg guys, for real* (mandem = the guys · styll = for real)" in days
    )
    assert kept.translation_note == "mandem = the guys · styll = for real"  # kept (#665)
    assert stored(kept).note == "mandem = the guys · styll = for real"
    data = json.loads(next((tmp_path / "export").glob("*.json")).read_text(encoding="utf-8"))
    said = [m for s in data["sessions"] for g in s["matches"] for m in g["messages"]]
    assert said[0]["translation_note"] == "mandem = the guys · styll = for real"
    store.edit_message(line, "gg mandem still", NOW + 700)  # a new text drops all of it
    edited = store.message(line)
    assert (edited.translation, edited.translation_note) == (None, None)


async def test_the_word_note_shows_on_hover(user, store, monkeypatch):
    from yaptracker import config, runtime
    from yaptracker.matches import MatchTracker
    from yaptracker.pause import Pause

    config.save_setup_state("done")  # Translate chat off: the stored one shows all the same
    tracker = MatchTracker(store, Pause())
    tracker.capture_alive(NOW)
    tracker.new_match()
    monkeypatch.setattr(runtime, "store", store)
    monkeypatch.setattr(runtime, "matches", tracker)
    line = store.add_message(ts=NOW, channel="match", text="Gg mandem styll",
                             speaker_raw="Kettle", match_id=tracker.match_id)  # fmt: skip
    store.set_translation(line, "gg guys, for real", "EN", "EN", "mandem = the guys")
    await user.open("/")
    await user.should_see("\u21b3 Plain English: \u201cgg guys, for real\u201d")
    tips = [e.text for e in user.find(kind=ui.tooltip).elements]
    assert "mandem = the guys" in tips
