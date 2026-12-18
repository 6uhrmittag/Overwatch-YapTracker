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

ME, CREW = ("Marv#2718",), ("Biscuit",)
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
    say("pixelpanda's ult is ready go")  # the name with an 's
    say("nice shot pixelpandaaa wow")  # stretched
    say("add me @pandalein99 on discord")  # decorated
    say("hey Pixel Panda, come back")  # in two words
    say("thanks zed for the heals")  # a name only an endorsement holds
    say("i only heal the cute ones", role="crew", who="Biscuits")  # a stranger the role took
    store.add_message(ts=EVENING + 500, channel="system", text="You endorsed Zed!", hero=None,
                      speaker_raw=None, role=None)  # fmt: skip


def test_only_own_and_crew_lines_without_any_name_go_along(db):
    store, path = db
    fill(store)
    y = yapped.compute(path, 2026)
    assert yapped_ai.lines(path, y, ME, CREW) == [("you", "this lobby is so cute uwu"),
                                        ("crew", "i am on the point alone")]  # fmt: skip


def test_no_name_is_in_the_request_at_either_level(db):
    store, path = db
    fill(store)
    y = yapped.compute(path, 2026)
    assert "pixelpanda" in dict(y.top_words) and "pixelpanda" not in dict(y.nameless_words)
    for level2 in ([], yapped_ai.lines(path, y, ME, CREW)):
        req = yapped_ai.request("sk-test", yapped_ai.facts(y), level2)
        sent = req.data.decode("utf-8").casefold()
        for name in (
            "pixelpanda",
            "pandalein",
            "biscuit",
            "marv",
            "saltshaker",
            "uninstall",
            "panda",
            "zed",
            "cute ones",
        ):
            assert name not in sent, name
        body = json.loads(req.data)
        assert body["provider"] == ai_translate.PROVIDER and body["max_tokens"] == 2500
        assert body["model"] == "anthropic/claude-sonnet-5.5"
        assert body["reasoning"] == ai_translate.LITTLE_THINKING
    assert "this lobby is so cute uwu" in sent and "cute" in sent


def test_the_facts_are_picked_one_by_one_and_have_no_names():
    y = yapped_demo.year()
    sent = json.dumps(yapped_ai.facts(y)).casefold()
    for person in (*y.podium, *y.nopes):
        assert person.name.casefold() not in sent
    assert yapped_demo.CREW.casefold() not in sent
    assert yapped_ai.facts(y)["typed_messages"] == y.my_typed
    assert yapped_ai.facts(y)["personality_card"] == "The UwU Diplomat"


def test_a_note_on_the_podium_never_goes_to_the_ai(db):
    """#754: the podium shows the first line of your note. It can hold a name: never sent."""
    store, path = db
    fill(store)
    tofu = store.add_player("TofuTank", 0)
    store.set_verdict(tofu, "friend")
    store.set_notes(tofu, "zebracornflakes carried us\nsecond line")
    store.add_message(ts=EVENING + 900, channel="match", text="hi there all", hero=None,
                      speaker_raw="TofuTank", role=None, player_id=tofu)  # fmt: skip
    y = yapped.compute(path, 2026)
    assert [p.note for p in y.podium] == ["zebracornflakes carried us"]
    for level2 in ([], yapped_ai.lines(path, y, ME, CREW)):
        sent = yapped_ai.request("sk-test", yapped_ai.facts(y), level2).data.decode("utf-8")
        assert "zebracornflakes" not in sent.casefold()
    demo = json.dumps(yapped_ai.facts(yapped_demo.year()))
    assert all(p.note not in demo for p in yapped_demo.year().podium if p.note)


def test_lines_are_spread_over_the_year_not_just_the_first(db):
    store, path = db
    for n in range(200):
        store.add_message(ts=EVENING + n, channel="match", text=f"yap number {n} here",
                          hero=None, speaker_raw="Marv", role="me")  # fmt: skip
    found = yapped_ai.lines(path, yapped.compute(path, 2026), ME, CREW)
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


def test_a_name_is_found_however_it_is_written():
    keys = {yapped.name_key(n) for n in ("PixelPanda", "Zed", "Bo")}
    for line in ("pixelpanda's ult", "PIXELPANDAAA wow", "hey pixel panda", "xXPixelPandaXx",
                 "ty zed", "zeds dead", "@zed99 hi"):  # fmt: skip
        assert not yapped_ai.names_nobody(line, keys), line
    for line in ("the robot is moving", "about time we won", "zebra crossing"):
        assert yapped_ai.names_nobody(line, keys), line  # "bo" only as a word of its own


def test_the_answer_is_made_drawable_without_losing_signs():
    assert yapped_ai.clean("You typed a lot.\nAnd lost anyway.\tReally.", 99) == (
        "You typed a lot. And lost anyway. Really.")  # fmt: skip
    assert yapped_ai.clean("The #1 Yapper, **bold** `code`", 99) == "The #1 Yapper, bold code"
    assert yapped_ai.clean("5\u22123 \u201euwu\u201c", 99) == '5-3 "uwu"'
    assert yapped_ai.clean("foo - barbazqux", 9) == "foo..."


@pytest.mark.parametrize(("content", "why"), [
    ("Sorry, I can't.", yapped_ai.FAILED),
    (json.dumps({**ANSWER, "awards": ANSWER["awards"][:2]}), yapped_ai.FAILED),
    (json.dumps({**ANSWER, "tagline": "\U0001f602"}), yapped_ai.FAILED),
    (json.dumps({**ANSWER, "haiku": "one\ntwo\nthree"}), yapped_ai.FAILED),
    (json.dumps({**ANSWER, "roast": {"text": "hi"}}), yapped_ai.FAILED),
    (json.dumps({**ANSWER, "tagline": ["one", "two"]}), yapped_ai.FAILED),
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
    no_price = {"choices": answered()["choices"], "usage": None}
    assert isinstance(yapped_ai.ask("sk", {}, [], 5.0, spend, lambda r, t: no_price), Encore)
    assert spend.used() == pytest.approx(1.0 + yapped_ai.UNKNOWN_COST)  # not for free
    spend.add(-yapped_ai.UNKNOWN_COST)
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


def test_a_year_without_a_typed_yap_gets_no_busiest_hour():
    quiet = yapped.Yapped(year=2026)
    assert yapped_ai.facts(quiet)["busiest_hour"] is None
    assert yapped_ai.template(quiet).awards[0][0] == "The Silent Treatment Trophy"
    y = yapped_demo.year()
    assert yapped_ai.facts(y)["when_chatty"] == {"matches": y.chatty[0], "wins": y.chatty[1]}
    assert yapped_ai.facts(y)["most_typed_words"][0] == ["uwu", 401]


def test_tests_never_reach_openrouter(spend):
    assert yapped_ai.ask("sk-test", {}, [], 1.0, spend) == ai_translate.OFFLINE


# The whole click ----------------------------------------------------------------------------


def test_the_click_sends_lines_only_when_wanted_and_keeps_the_answer(db, spend, tmp_path):
    store, path = db
    fill(store)
    y = yapped.compute(path, 2026)
    cache, sent = Cache(tmp_path / "yapped_ai.json"), []

    def send(req, timeout):
        sent.append(req.data.decode("utf-8"))
        return answered()

    args = (path, y, "sk-test", ME, CREW, 1.0, spend, cache)
    assert isinstance(yapped_ai.write(*args, False, send), Encore)
    assert isinstance(yapped_ai.write(*args, True, send), Encore)
    assert "this lobby is so cute uwu" not in sent[0] and "this lobby is so cute uwu" in sent[1]
    assert cache.get(2026).tagline == "Certified loud since October"


def test_a_tagline_with_your_or_your_crews_name_is_swapped_the_rest_stays(db, spend, tmp_path):
    store, path = db
    fill(store)
    y = yapped.compute(path, 2026)
    cache = Cache(tmp_path / "yapped_ai.json")
    named = json.dumps({**ANSWER, "tagline": "Biscuit's favourite yapper",
                        "roast": "124 hellos into the void, with a biscuit."})  # fmt: skip
    got = yapped_ai.write(path, y, "sk", ME, CREW, 1.0, spend, cache, False,
                          lambda r, t: answered(named))  # fmt: skip
    assert got.tagline == yapped_ai.template(y).tagline  # the picture's line: no name
    assert got.roast.startswith("124 hellos") and cache.get(2026) == got  # paid for: kept


def test_a_year_without_yaps_gets_the_quiet_house_version():
    quiet = yapped_ai.template(yapped.Yapped(year=2026, played_matches=4))
    assert "found none" in quiet.roast and quiet.tagline == "Says nothing. Still made the show."


def test_a_second_click_gets_the_first_ones_answer_not_a_second_request(db, spend, tmp_path):
    import threading

    store, path = db
    y = yapped.compute(path, 2026)
    cache, calls, second = Cache(tmp_path / "yapped_ai.json"), [], []
    started, go = threading.Event(), threading.Event()

    def send(req, timeout):
        calls.append(1)
        started.set()
        assert go.wait(10)
        return answered()

    args = (path, y, "sk", ME, CREW, 1.0, spend, cache, False, send)
    first = threading.Thread(target=lambda: yapped_ai.write(*args))
    first.start()
    assert started.wait(10)
    other = threading.Thread(target=lambda: second.append(yapped_ai.write(*args)))
    other.start()
    go.set()
    first.join(10)
    other.join(10)
    assert (
        len(calls) == 1 and isinstance(second[0], Encore) and spend.used() == pytest.approx(0.012)
    )
