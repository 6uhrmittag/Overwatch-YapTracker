"""YAPPED's AI encore (#705): what goes to the AI and what never does, one request with the
shared cap and spend, the answer kept for the year, the template without an AI."""

import io
import json
import time
import urllib.error

import pytest

from yaptracker import ai_translate, yapped, yapped_ai
from yaptracker.store.repo import Store
from yaptracker.ui import yapped_demo
from yaptracker.yapped_ai import Cache, Encore

EVENING = time.mktime((2026, 10, 1, 21, 0, 0, 0, 0, -1))
ANSWER = {
    "roast": "You typed “uwu” 401 times — and lost anyway. \U0001f602",
    "awards": [{"title": "Most UwU per minute", "line": "You. Runner-up: also you."},
               {"title": "**Night Owl**", "line": "Busiest at 21:00, asleep by never."},
               {"title": "Hello Machine", "line": "165 hellos into the void."}],
    "haiku": ["Keys click in the dark", "Nobody is on the point", "You type uwu"],
    "tagline": "Certified loud since October",
}  # fmt: skip


def answered(content=None, cost=0.012):
    return {"choices": [{"message": {"content": content or json.dumps(ANSWER)}}],
            "usage": {"cost": cost}}  # fmt: skip


@pytest.fixture
def spend(tmp_path):
    return ai_translate.Spend(tmp_path / "ai_spend.json")


@pytest.fixture
def db(tmp_path):
    store = Store.open(tmp_path / "yaptracker.db", tmp_path / "backups")
    yield store, tmp_path / "yaptracker.db"
    store.close()


def fill(store):
    """Own and crew lines, some with names in them, and a stranger's line."""
    friend = store.add_player("PixelPanda", 0)
    store.add_alias(friend, "Pandalein")
    n = [0]

    def say(text, role="me", who="Marv", hero=None, player=None):
        n[0] += 1
        store.add_message(ts=EVENING + n[0], channel="team" if hero else "match", text=text,
                          hero=hero, speaker_raw=who, role=role, player_id=player)  # fmt: skip

    say("this lobby is so cute uwu")
    say("pixelpanda is carrying us again")  # a player's name
    say("wow Pandalein, nice shot")  # an alias, with a comma on it
    say("biscuit you coming to point?")  # the crew's name
    say("ok gg")  # too short to say anything
    say("Hello there, need healing", hero="Mercy")  # the wheel: not typed
    say("i am on the point alone", role="crew", who="Biscuit")
    say("marv stop chasing the widow", role="crew", who="Biscuit")  # my own name
    say("tank diff honestly, uninstall", role=None, who="SaltShaker")  # a stranger's line
    say("pixelpanda pixelpanda pixelpanda cute cute")  # a name as a top word


def test_only_own_and_crew_lines_without_any_name_go_along(db):
    store, path = db
    fill(store)
    y = yapped.compute(path, 2026)
    assert yapped_ai.lines(path, y) == [("you", "this lobby is so cute uwu"),
                                        ("crew", "i am on the point alone")]  # fmt: skip


def test_no_name_is_in_the_request_at_either_level(db):
    store, path = db
    fill(store)
    y = yapped.compute(path, 2026)
    assert "pixelpanda" in dict(y.top_words) and "pixelpanda" not in dict(y.nameless_words)
    for level2 in ([], yapped_ai.lines(path, y)):
        req = yapped_ai.request("sk-test", yapped_ai.facts(y), level2)
        sent = req.data.decode("utf-8").casefold()
        for name in ("pixelpanda", "pandalein", "biscuit", "marv", "saltshaker", "uninstall"):
            assert name not in sent, name
        body = json.loads(req.data)
        assert body["provider"] == ai_translate.PROVIDER and body["max_tokens"] == 900
        assert body["model"] == "anthropic/claude-sonnet-5.5"
    assert "this lobby is so cute uwu" in sent and "cute" in sent


def test_the_facts_are_picked_one_by_one_and_have_no_names():
    y = yapped_demo.year()
    sent = json.dumps(yapped_ai.facts(y)).casefold()
    for person in (*y.podium, *y.nopes):
        assert person.name.casefold() not in sent
    assert yapped_demo.CREW.casefold() not in sent
    assert yapped_ai.facts(y)["typed_messages"] == y.my_typed
    assert yapped_ai.facts(y)["personality_card"] == "The UwU Diplomat"


def test_lines_are_spread_over_the_year_not_just_the_first(db):
    store, path = db
    for n in range(200):
        store.add_message(ts=EVENING + n, channel="match", text=f"yap number {n} here",
                          hero=None, speaker_raw="Marv", role="me")  # fmt: skip
    found = yapped_ai.lines(path, yapped.compute(path, 2026))
    assert len(found) == yapped_ai.MY_LINES
    assert found[0][1] == "yap number 0 here" and found[-1][1] == "yap number 199 here"


def test_one_request_gives_the_finale_and_counts_its_cost(spend):
    sent = []

    def send(req, timeout):
        sent.append((req, timeout))
        return answered()

    encore = yapped_ai.ask("sk-test", {"year": 2026}, [], 1.0, spend, send)
    assert isinstance(encore, Encore) and encore.by_ai
    assert encore.roast == 'You typed "uwu" 401 times - and lost anyway.'  # drawable: plain signs
    assert encore.awards[1] == ("Night Owl", "Busiest at 21:00, asleep by never.")
    assert encore.haiku[2] == "You type uwu" and encore.tagline == "Certified loud since October"
    assert len(sent) == 1 and sent[0][1] == yapped_ai.TIMEOUT_S
    assert spend.used() == pytest.approx(0.012)


@pytest.mark.parametrize(("content", "why"), [
    ("Sorry, I can't.", yapped_ai.FAILED),
    (json.dumps({**ANSWER, "awards": ANSWER["awards"][:2]}), yapped_ai.FAILED),
    (json.dumps({**ANSWER, "tagline": "\U0001f602"}), yapped_ai.FAILED),
])  # fmt: skip
def test_an_odd_answer_is_no_finale(spend, content, why):
    assert yapped_ai.ask("sk", {}, [], 1.0, spend, lambda r, t: answered(content)) == why
    assert spend.used() == pytest.approx(0.012)  # paid for anyway


def test_no_key_the_cap_and_errors_say_why_without_a_finale(spend):
    def never(req, timeout):
        raise AssertionError("nothing may be sent")

    assert yapped_ai.ask(" ", {}, [], 1.0, spend, never) == ai_translate.NO_KEY
    spend.add(1.0)
    assert yapped_ai.ask("sk", {}, [], 1.0, spend, never) == ai_translate.capped(1.0)

    def refused(req, timeout):
        raise urllib.error.HTTPError(req.full_url, 401, "no", {}, io.BytesIO(b""))

    def slow(req, timeout):
        raise TimeoutError("timed out")

    assert yapped_ai.ask("sk", {}, [], 5.0, spend, refused) == ai_translate.WRONG_KEY
    assert yapped_ai.ask("sk", {}, [], 5.0, spend, slow) == ai_translate.OFFLINE
    assert spend.used() == pytest.approx(1.0 + yapped_ai.UNKNOWN_COST)  # a timeout is billed


def test_the_answer_is_kept_for_its_year(tmp_path):
    cache = Cache(tmp_path / "data" / "yapped_ai.json")
    assert cache.get(2026) is None
    encore = yapped_ai.parse(json.dumps(ANSWER))
    cache.put(2026, encore)
    assert cache.get(2026) == encore and cache.get(2027) is None
    (tmp_path / "data" / "yapped_ai.json").write_text("{broken", encoding="utf-8")
    assert cache.get(2026) is None


def test_the_template_has_the_same_shape_without_an_ai():
    y = yapped_demo.year()
    house = yapped_ai.template(y)
    assert not house.by_ai and len(house.awards) == 3 and len(house.haiku) == 3
    assert f"{y.my_typed:,}" in house.roast and '"uwu"' in house.awards[1][1]
    for text in (house.roast, house.tagline, *house.haiku, *(w for a in house.awards for w in a)):
        assert text == yapped_ai.clean(text, 400)  # drawable as it is


def test_tests_never_reach_openrouter(spend):
    assert yapped_ai.ask("sk-test", {}, [], 1.0, spend) == ai_translate.OFFLINE
