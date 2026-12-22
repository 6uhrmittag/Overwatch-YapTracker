"""Yap snaps (#64): picked lines -> a pretty PNG, names shown unless you hide them (#366)."""

import time
from types import SimpleNamespace

import pytest
from nicegui.testing import User, user_simulation
from PIL import Image

from yaptracker import config, paths, runtime, snaps
from yaptracker.glyphs import GLYPH
from yaptracker.snaps import SCALE, WIDTH, SnapLine, Style, render, save, snap_lines
from yaptracker.store.repo import Store
from yaptracker.ui import shell, snap_dialog


def line(channel, who, text, role=None):
    return SimpleNamespace(channel=channel, speaker_raw=who, text=text, role=role)


CHAT = [
    line("system", "gremlin.exe", "[gremlin.exe] started playing Overwatch."),
    line("match", "NoodleBonk", "gl hf wahoo"),
    line("team", "tortillaTank", "ana pls, NoodleBonk is free", role="me"),
    line("team", "MoonPebble", "on it, tortillaTank " + GLYPH, role="crew"),
    line("match", "ana", "bananas"),
]


def test_hidden_names_are_numbered_by_first_appearance_also_in_the_text():
    shown = [(s.who, s.text) for s in snap_lines(CHAT, hide_names=True)]
    assert shown == [
        ("", "[Player 1] started playing Overwatch."),
        ("Player 2", "gl hf wahoo"),
        ("Me", "Player 4 pls, Player 2 is free"),  # "ana" spoke later, still hidden here
        ("Player 3", "on it, Me " + GLYPH),
        ("Player 4", "bananas"),  # whole names only: no "bPlayer 4nas"
    ]


def test_names_shown_or_me_and_crew_kept():
    assert [s.who for s in snap_lines(CHAT)] == [
        "", "NoodleBonk", "tortillaTank", "MoonPebble", "ana",
    ]  # fmt: skip
    kept = snap_lines(CHAT, hide_names=True, keep_crew=True)
    assert [s.who for s in kept] == ["", "Player 2", "tortillaTank", "MoonPebble", "Player 3"]
    assert kept[3].text == "on it, tortillaTank " + GLYPH


def test_render_is_twice_the_size_and_grows_with_long_lines():
    short = render(snap_lines(CHAT[:2]), "Match 2 on Esperança · Wed Sep 30, 2026")
    long = render(snap_lines([line("team", "zappy", "wahoo " * 60), line("match", "x", "Łódź")]))
    assert short.width == long.width == WIDTH * SCALE
    assert long.height > short.height
    assert short.getpixel((5, 5)) == (13, 16, 22)  # the night background


def test_saved_as_png_in_the_folder(tmp_path):
    path = save(render(snap_lines(CHAT)), tmp_path / "YapTracker", now=1_790_000_000)
    assert path.parent == tmp_path / "YapTracker" and path.name.startswith("yapsnap-")
    assert Image.open(path).format == "PNG"


@pytest.fixture
async def user():
    async with user_simulation(root=shell.root) as user:
        yield user


async def test_pick_lines_preview_and_save(user: User, tmp_path, monkeypatch):
    config.save_setup_state("done")
    store = Store.open(tmp_path / "yaptracker.db", tmp_path / "backups")
    try:
        now = time.time()
        session = store.start_session(now - 600)
        match = store.start_match(session, now - 600, "heroselect", "push", "esperanca")
        said = [("NoodleBonk", "gl hf"), ("zappy", "wahoo")]
        ids = [store.add_message(ts=now - 500 + n, channel="match", text=text, speaker_raw=who,
                                 match_id=match) for n, (who, text) in enumerate(said)]  # fmt: skip
        monkeypatch.setattr(runtime, "store", store)
        monkeypatch.setattr(paths, "pictures_dir", lambda: tmp_path / "Pictures" / "YapTracker")
        hidden = []  # Hide names per drawn snap (#366)

        def spy(messages, hide_names=False, *args, **kwargs):
            hidden.append(hide_names)
            return snap_lines(messages, hide_names, *args, **kwargs)

        monkeypatch.setattr(snap_dialog, "snap_lines", spy)
        await user.open("/")
        user.find(marker="nav-sessions").click()
        user.find(marker="day").click()
        user.find(marker=f"match-{match}").click()
        user.find(marker="snap-start").click()
        await user.should_see("0 of 20 picked")
        for message_id in ids:
            user.find(marker=f"line-{message_id}").click()
        await user.should_see("2 of 20 picked")
        user.find(marker=f"line-{ids[1]}").click()  # changed your mind
        await user.should_see("1 of 20 picked")
        user.find(marker=f"line-{ids[1]}").click()
        user.find(marker="snap-make").click()
        await user.should_see(marker="snap-preview")
        await user.should_see("Names become Player 1, 2, 3")
        assert hidden and not any(hidden)  # opens with names shown (#366)
        (crew,) = user.find(marker="snap-crew").elements
        assert "disabled" in crew.props  # only means something with Hide names (#397)
        user.find(marker="snap-hide").click()
        assert hidden[-1] is True  # and Hide names still hides them
        assert "disabled" not in crew.props
        user.find(marker="snap-save").click()
        await user.should_see("Saved to")
        assert list((tmp_path / "Pictures" / "YapTracker").glob("yapsnap-*.png"))
    finally:
        store.close()


async def test_twenty_lines_keep_the_buttons_in_view_and_a_full_png(user, tmp_path, monkeypatch):
    """#499: with ~18 lines Copy and Save were below the window; the dialog now scrolls in the
    middle, the buttons sit in a bar of their own, and only the on-screen preview shrinks."""
    config.save_setup_state("done")
    store = Store.open(tmp_path / "yaptracker.db", tmp_path / "backups")
    try:
        now = time.time()
        session = store.start_session(now - 600)
        match = store.start_match(session, now - 600, "heroselect", "push", "esperanca")
        ids = [store.add_message(ts=now - 500 + n, channel="match", text=f"line {n} wahoo",
                                 speaker_raw="NoodleBonk", match_id=match)
               for n in range(20)]  # fmt: skip
        monkeypatch.setattr(runtime, "store", store)
        monkeypatch.setattr(paths, "pictures_dir", lambda: tmp_path / "Pictures")
        await user.open("/")
        user.find(marker="nav-sessions").click()
        user.find(marker="day").click()
        user.find(marker=f"match-{match}").click()
        user.find(marker="snap-start").click()
        for message_id in ids:
            user.find(marker=f"line-{message_id}").click()
        await user.should_see("20 of 20 picked")
        user.find(marker="snap-make").click()
        await user.should_see(marker="snap-preview")
        (scroll,) = user.find(marker="snap-scroll").elements
        (actions,) = user.find(marker="snap-actions").elements
        (save_button,) = user.find(marker="snap-save").elements
        inside = {id(e) for e in scroll.descendants()}
        assert id(actions) not in inside  # the buttons' bar never scrolls away
        assert id(save_button) in {id(e) for e in actions.descendants()}
        (preview,) = user.find(marker="snap-preview").elements
        user.find(marker="snap-preview").click()  # full size, inside the scrolling middle
        assert "yt-snap-preview--full" in preview.classes
        user.find(marker="snap-save").click()
        await user.should_see("Saved to")
        (saved,) = (tmp_path / "Pictures").glob("yapsnap-*.png")
        messages = [store.message(i) for i in ids]
        expected = render(snap_lines(messages, False, False, now - 600), "", config_style())
        assert Image.open(saved).size == expected.size  # the PNG itself never shrinks
    finally:
        store.close()


def config_style():
    from yaptracker import chat_colours
    from yaptracker.snaps import remembered

    return remembered(config.snap_style(), chat_colours.current())


def test_a_translated_line_shows_its_translation_under_it_names_hidden_too():
    """#530: a stored translation (#470) under its line, unless the style leaves it out."""
    spanish = SimpleNamespace(channel="match", speaker_raw="Chorizo", text="buenas curas ana",
                              role=None, translation="good heals ana", translation_from="ES",
                              translation_to="EN")  # fmt: skip
    chat = [*CHAT, spanish]
    shown = snap_lines(chat)
    assert shown[-1].translation == "“good heals ana” (from Spanish)"
    assert [s.translation for s in shown[:-1]] == [""] * len(CHAT)
    hidden = snap_lines(chat, hide_names=True)[-1]
    assert hidden.translation == "“good heals Player 4” (from Spanish)"
    with_it = render(snap_lines([spanish]))
    without = render(snap_lines([spanish]), style=Style(translations=False))
    plain = render(snap_lines([line("match", "Chorizo", "buenas curas ana")]))
    assert with_it.height > without.height == plain.height


def test_icons_and_common_emoji_are_drawn_as_bundled_pictures():
    """#121 (Marv, 2026-11-24): a known icon's emoji and a few common ones are bundled pictures
    (Noto Emoji), drawn inline at text height; no network, no emoji font needed."""
    lines = [SnapLine("team", "Pip", "Thanks! [icon:thumbs-up]", "", ""),
             SnapLine("match", "Bo", "love it \u2764\ufe0f gg\U0001f602", "", "")]  # fmt: skip
    ops, _ = snaps._layout(lines, 2000, Style())
    assert [op[3] for op in ops if op[0] == "emoji"] == ["1f44d", "2764", "1f602"]
    texts = [op[3] for op in ops if op[0] == "text"]
    assert not any("icon:" in t or "\u2764" in t or "\ufe0f" in t for t in texts)
    plain = Style(timestamps=False, channel_labels=False)
    ((_, x, y, *_),) = [op for op in snaps._layout(lines[:1], 2000, plain)[0] if op[0] == "emoji"]
    image = render(lines[:1], style=plain)
    half = snaps.EMOJI_PX * SCALE // 2
    edge = 48 * SCALE  # margin + padding
    r, g, b = image.getpixel((edge + x + half, edge + y + 3 * SCALE + half))
    assert r > 200 and g > 150 and b < 120  # the thumb's yellow, not the card


def test_a_name_nobody_could_read_stays_a_question_mark_and_no_text_is_touched():
    chat = [line("match", "?", "she looks like a cartoon"), line("match", "NoodleBonk", "wtf ??")]
    shown = [(s.who, s.text) for s in snap_lines(chat, hide_names=True)]  # (#686)
    assert shown == [("?", "she looks like a cartoon"), ("Player 1", "wtf ??")]


def test_names_of_messages_not_shown_are_hidden_but_heroes_and_icons_stay():
    """#817: the rest of a day's chat is `known`: its names go, its other words don't."""
    chat = [line("match", "NoodleBonk", "nice ashe gremlin.exe, gg [icon:heart] ana MoonPebble")]
    switch = line("system", "gremlin.exe", "gremlin.exe switched to Ashe (was Sierra).")
    icon = line("system", None, "[icon:heart] You have joined a group!")
    wheel = line("team", "zappy", "Thanks! to MoonPebble (Ana): hi [icon:heart] to you (Ana) "
                 "zappy switched to Ashe (was Mercy).")  # fmt: skip
    wheel.hero = "Mercy"
    (said,) = snap_lines(chat, True, known=[*chat, switch, icon, wheel])
    assert said.text == "nice ashe Player 3, gg [icon:heart] ana Player 4"
    assert snap_lines(chat, True)[0].text == chat[0].text  # without it: as ever
    assert snap_lines(chat, known=[switch, wheel])[0].text == chat[0].text  # names shown


@pytest.mark.parametrize("channel,who,row", [
    ("system", "LeaderGuy", "[LeaderGuy] started playing Overwatch."),
    ("system", None, "[LeaderGuy] stopped playing Overwatch."),
    ("system", None, "[LeaderGuy] started spectating."),
    ("system", None, "[LeaderGuy] joined the game."),
    ("system", None, "[LeaderGuy] has joined the group."),
    ("system", None, "[LeaderGuy] eft the game."),
    ("system", None, "[LeaderGuy] is now the group leader."),
    ("system", None, "[LeaderGuy] invited you to a group."),
    ("system", None, "[LeaderGuy] was invited to the group."),
    ("system", None, "[LeaderGuy] accepted your invite."),
    ("system", None, "You endorsed LeaderGuy!"),
    ("system", None, "You endorsed LeaderGuy"),
    ("system", None, "LeaderGuy's group wants to stay as a team"),
    ("system", None, "LeaderGuy\u2019s group wants to stay as a team."),
    ("system", None, "LeaderGuy switched to Ashe (was Sierra)."),
    ("match", "zappy", "gg wp LeaderGuy switched to Ashe (was Sierra)."),  # glued, as once stored
    ("team", "LeaderGuy", "wants to stop the robot!"),
])  # fmt: skip
def test_every_kind_of_row_gives_its_name_away_to_hide_names(channel, who, row):
    chat = [line("match", "NoodleBonk", "hi LeaderGuy, nice ashe")]
    (said,) = snap_lines(chat, True, known=[*chat, line(channel, who, row)])
    assert "LeaderGuy" not in said.text and said.text.endswith("nice ashe")


@pytest.mark.parametrize("text", ["You have joined a group!", "You left the group.",
                                  "1 friend playing Overwatch.", "Endorsement Received",
                                  "Your report was successfully received.",
                                  "[] started playing Overwatch."])  # fmt: skip
def test_a_row_without_a_name_hides_nothing(text):
    assert snaps.row_names(line("system", None, text)) == []


def test_my_crew_keeps_its_name_when_only_the_games_rows_have_it():
    config.save_identity(["Marvling"], ["Voidling", "Pudding"])
    chat = [line("match", "NoodleBonk", "gg voidling, OldPal, pudding, marvling and MoonPebble")]
    rows = [
        line("system", "Voidling", "Voidling switched to Ana (was Mercy).", role="crew"),
        line("system", "OldPal", "[OldPal] started playing Overwatch.", role="crew"),  # then
        line("system", None, "You endorsed Pudding!"),
        line("system", None, "[Marvling] joined the group."),
        line("system", None, "You endorsed MoonPebble!"),
    ]
    (kept,) = snap_lines(chat, True, True, known=[*chat, *rows])
    assert kept.text == "gg voidling, OldPal, pudding, marvling and Player 2"
    (hidden,) = snap_lines(chat, True, False, known=[*chat, *rows])
    names = ("voidling", "oldpal", "pudding", "marvling", "moonpebble")
    assert not any(name in hidden.text.casefold() for name in names)
    assert ", Me and Player" in hidden.text


def test_a_line_knows_whether_it_is_mine_or_my_crews():
    """For the videos' bubbles (#876): the crew's lines get their own colour. Also with the
    names hidden: the colour says "crew", never who."""
    for hide in (False, True):
        roles = [made.role for made in snap_lines(CHAT, hide_names=hide)]
        assert roles == [m.role or "" for m in CHAT] and "crew" in roles and "me" in roles
    joined = line("system", "MoonPebble", "[MoonPebble] started playing Overwatch.", role="crew")
    assert snap_lines([joined])[0].role == ""
