"""Hero bento (#905)."""

from yaptracker.silly import bento


def box(rig):
    lab = rig.lab("bento")
    return [bento.words(s, lab.now) for s in bento.pack(lab.messages, lab.now)]


def test_the_newest_first_and_never_more_than_three(rig):
    rig.start()
    for n, (who, hero) in enumerate(
        [("Bapricot", "Ana"), ("tortillaTank", "Reinhardt"), ("gremlin.exe", "Genji"),
         ("xX_Sn4ck_Xx", "Lúcio")]
    ):  # fmt: skip
        rig.say(who, "Group up!", hero=hero, ago=50 - 10 * n)
    assert [row[0] for row in box(rig)] == ["Lúcio", "Genji", "Reinhardt"]


def test_the_same_ping_is_counted_and_old_rows_go(rig):
    rig.start()
    rig.say("tortillaTank", "Hello!", hero="Reinhardt", ago=91)
    for ago in (40, 30, 12):
        rig.say("Bapricot", "Group up!", hero="Ana", ago=ago)
    assert box(rig) == [("Ana", "Group up!", "x3 · 10 s")]
    rig.say("Bapricot", "Fall back!", hero="Ana", ago=6)
    assert box(rig) == [("Ana", "Fall back!", "5 s")]


def test_a_swap_shows_old_and_new(rig):
    rig.start()
    rig.say("gremlin.exe", "I need healing!", hero="Genji", ago=60)
    rig.say("gremlin.exe", "Hello!", hero="Sombra", ago=20)
    assert box(rig)[0][:2] == ("Genji → Sombra", "Hello!")
    rig.say("gremlin.exe", "gremlin.exe switched to Mercy (was Sombra).", "system", ago=6)
    assert box(rig) == [("Sombra → Mercy", "swapped!", "5 s")]
    rig.say("gremlin.exe", "Hello!", hero="Mercy", ago=1)
    assert box(rig) == [("Sombra → Mercy", "Hello!", "0 s")]


def test_no_names_no_typed_lines_nothing_flagged(rig):
    rig.start()
    rig.say("Bapricot", "i play Ana today")
    rig.store.set_flag(rig.say("tortillaTank", "Hello!", hero="Reinhardt"), "manual")
    assert box(rig) == []
    rig.say("Bapricot", "to tortillaTank come over here", hero="Ana")
    assert box(rig)[0][1] == "beep!"


def test_rows_fade_step_by_step():
    assert [bento.fade(age) for age in (0, 29, 30, 60, 89)] == [0, 0, 1, 2, 2]


def test_a_hero_is_always_the_same_snack():
    assert bento.snack_of("Ana") == bento.snack_of("Ana") in bento.SNACKS


async def test_the_tile_and_the_same_after_a_victory_and_a_defeat(rig):
    rig.start()
    async with rig.live("bento") as user:
        await user.should_see(bento.EMPTY)
        await user.should_see("heard in chat")
        rig.say("Bapricot", "Group up!", hero="Ana", ago=1)
        await user.should_see(bento.snack_of("Ana"), retries=40)
        for outcome in ("victory", "defeat"):
            rig.end(outcome)
            await user.should_see(bento.CLOSED, retries=40)
            await user.should_see("heard in chat")
            rig.start()
            await user.should_see(bento.EMPTY, retries=40)
