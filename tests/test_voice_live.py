"""Live chat aloud (#984): which lines reach the voice, when, and which never do. The real
store, a fake voice, and clocks the test moves."""

import pytest

from yaptracker import config
from yaptracker.store.repo import Store
from yaptracker.voice import heroes
from yaptracker.voice.cast import Cast, key_of, own_voice
from yaptracker.voice.live import MAX_AGE_S, LiveVoice, language, speakable

FRUITS = ("apples", "bananas", "cherries", "damsons", "elderberries", "figs")


class FakeVoice:
    def __init__(self):
        self.running, self.listeners, self.said, self.hushed = True, [], [], 0
        self.generation = 0
        self.online: list = []  # for each line said: (model, voice) of its online voice, or None
        self.who: list = []  # and the number that stands for who spoke it
        self.paused_online = False

    def say(self, text, lang, voice, before="", online=None, who=0):
        if not self.running:
            return None
        self.said.append((f"{before}: {text}" if before else text, lang, voice))
        self.online.append(online)
        self.who.append(who)
        return len(self.said)

    def online_ok(self):
        return not self.paused_online

    def hush(self):
        self.hushed += 1

    def tick(self):
        pass

    def tell(self, kind, *details):
        for listener in self.listeners:
            listener(kind, *details)

    def finish(self):
        """The line the voice has now sounds and ends."""
        job = len(self.said)
        self.tell("playing", job, 0.0, 0.9, 0.8, 2.0)
        self.tell("done", job, True, 300.0, 1.0)


class FakeSpend:
    """The month's AI spending (ai_translate.Spend), in memory."""

    def __init__(self):
        self.usd = 0.0

    def used(self):
        return self.usd

    def add(self, usd):
        self.usd += usd


class Rig:
    def __init__(self, tmp_path):
        self.store = Store.open(tmp_path / "yaptracker.db", tmp_path / "backups")
        self.voice = FakeVoice()
        self.t = 1_000_000.0  # one clock for both: wall and monotonic move together here
        self.paused = False
        self.spend = FakeSpend()
        self.live = LiveVoice(self.voice, lambda: self.store, lambda: self.paused,
                              now=lambda: self.t, clock=lambda: self.t,
                              spend=lambda: self.spend)  # fmt: skip
        config.save_read_aloud(True)
        self.live.step()  # switched on: from now on
        session = self.store.start_session(self.t)
        self.match = self.store.start_match(session, self.t, "heroselect")
        self.players: dict[str, int] = {}

    def line(self, text, who="Ana", ago=0.0, match="same", **more):
        if who is not None and who not in self.players:
            self.players[who] = self.store.add_player(who, self.t)
        more.setdefault("channel", "match")
        more.setdefault("player_id", self.players.get(who))
        return self.store.add_message(
            ts=self.t - ago, text=text, speaker_raw=who,
            match_id=self.match if match == "same" else match, **more,
        )  # fmt: skip

    def add(self, who):
        if who not in self.players:
            self.players[who] = self.store.add_player(who, self.t)
        return self.players[who]

    def wait(self, seconds):
        """Time goes by, looked at four times a second as the app does."""
        end = self.t + seconds
        while self.t < end:
            self.t = min(end, self.t + 0.25)
            self.live.step()

    def texts(self):
        return [text for text, _, _ in self.voice.said]


@pytest.fixture
def rig(tmp_path):
    rig = Rig(tmp_path)
    yield rig
    rig.store.close()


def test_a_new_typed_line_is_spoken_once_it_stopped_changing(rig):
    rig.line("hello there team")
    rig.wait(0.25)
    assert rig.voice.said == []  # the short wait (SETTLE_S)
    rig.wait(0.5)
    assert rig.texts() == ["hello there team"]
    rig.voice.finish()
    rig.wait(30)
    assert rig.texts() == ["hello there team"]  # never twice


def test_a_line_the_reader_still_completes_waits_for_its_last_reading(rig):
    message = rig.line("hello th")
    rig.wait(0.25)
    rig.store.update_message(message, channel="match", text="hello there", speaker_raw="Ana",
                             player_id=rig.players["Ana"])  # fmt: skip
    rig.wait(0.25)
    assert rig.voice.said == []  # the wait starts again with the change
    rig.wait(0.5)
    assert rig.texts() == ["hello there"]


def test_what_is_never_spoken(rig):
    rig.line("Group up with me!", hero="Ana")  # a callout
    rig.line("Ana joined the game.", channel="system", player_id=None)
    rig.line("my own line", who="Marv", role="me")
    rig.line("reported words", flagged="overwatch")
    flagged_later = rig.line("spicy in a second")
    deleted = rig.line("gone in a second")
    rig.line("from the after-match tidy-up", ago=MAX_AGE_S + 60)  # read late, old time
    rig.wait(0.25)
    rig.store.set_flag(flagged_later, "manual")
    rig.store.delete_message(deleted, rig.t)
    rig.wait(10)
    assert rig.voice.said == []
    rig.line("crew talk", who="Void", role="crew")  # the crew are others: spoken
    rig.wait(3)
    assert rig.texts() == ["crew talk"]


def test_nothing_from_before_the_switch_and_nothing_while_it_is_off(rig):
    config.save_read_aloud(False)
    rig.line("said while off")
    rig.wait(5)
    config.save_read_aloud(True)
    rig.wait(5)
    assert rig.voice.said == []
    rig.line("said while on")
    rig.wait(3)
    assert rig.texts() == ["said while on"]


def test_a_chat_faster_than_the_voice_skips_the_oldest_and_late_lines_are_dropped(rig):
    for fruit in FRUITS:  # six lines that are not readings of each other
        rig.line(f"I like {fruit}")
    rig.wait(2.5)  # all six settle together: only three may wait, the newest three
    assert rig.texts() == ["I like damsons"]
    assert [line.text for line in rig.live._ready] == ["I like elderberries", "I like figs"]
    rig.wait(4)
    rig.voice.finish()
    rig.wait(0.25)
    assert rig.texts()[-1] == "I like elderberries"  # 6.75 s old: still in time
    rig.wait(4)
    rig.voice.finish()
    rig.wait(0.25)
    assert rig.texts() == ["I like damsons", "I like elderberries"]  # 6 is older than 10 s by now
    assert rig.live._counts["too late"] == 1 and rig.live._counts["skipped, chat too fast"] == 3
    assert rig.live._counts["spoken"] == 2
    rig.line("a fresh one")
    rig.wait(2.5)
    assert rig.texts()[-1] == "a fresh one"


def test_mute_and_pause_cut_the_sound_and_forget_what_waited(rig):
    rig.line("first line here")
    rig.line("second line here")
    rig.wait(2.5)
    assert rig.texts() == ["first line here"] and rig.voice.hushed == 0
    assert rig.live.mute() is True
    assert rig.voice.hushed == 1 and not rig.live._ready
    rig.voice.tell("done", 1, False, 300.0, 1.0)  # the cut line's end
    rig.line("typed while muted")
    rig.wait(5)
    assert rig.texts() == ["first line here"]
    assert rig.live.mute() is False
    rig.wait(5)
    assert rig.texts() == ["first line here"]  # nothing is spoken later
    rig.line("after the mute")
    rig.wait(2.5)
    assert rig.texts()[-1] == "after the mute"
    rig.line("waiting when pause is pressed")
    rig.wait(1)
    rig.paused = True
    rig.wait(0.25)
    assert rig.voice.hushed == 2
    rig.paused = False
    rig.wait(5)
    assert rig.texts()[-1] == "after the mute"


def test_a_voice_that_never_answers_or_dies_doesnt_block_the_next_lines(rig):
    rig.line("the voice hangs on this")
    rig.wait(2.5)
    rig.wait(50)  # no word from the voice
    rig.line("the next one")
    rig.wait(2.5)
    assert rig.texts() == ["the voice hangs on this", "the next one"]
    rig.voice.running = False  # its process is gone
    rig.line("said to nobody")
    rig.wait(5)
    rig.voice.running = True
    rig.wait(1)
    rig.line("the voice is back")
    rig.wait(2.5)
    assert rig.texts()[-1] == "the voice is back" and "said to nobody" not in rig.texts()


def test_only_people_i_know_and_my_crew(rig):
    config.save_read_aloud_whose("known")
    rig.line("who are you", who="Stranger")
    rig.line("you again", who="Nope")
    rig.store.set_verdict(rig.players["Nope"], "avoid")
    rig.line("hi friends", who="Bestie")
    rig.store.set_verdict(rig.players["Bestie"], "friend")
    rig.line("noted player", who="Noted")
    rig.store.set_notes(rig.players["Noted"], "the Lucio from Tuesday")
    rig.line("crew line", who="Void", role="crew")
    for _ in range(3):
        rig.wait(2.5)
        rig.voice.finish()
    assert rig.texts() == ["hi friends", "noted player", "crew line"]


def test_the_name_is_said_when_the_speaker_changes_and_the_language_is_kept(rig):
    config.save_read_aloud_names(True)
    for who, text in (("Ana", "hello there my team"), ("Ana", "push now"),
                      ("Lena", "das ist nicht gut"), ("Lena", "lol"), ("Ana", "gg")):  # fmt: skip
        rig.line(text, who=who)
        rig.wait(2.5)
        rig.voice.finish()
    assert [(text, lang) for text, lang, _ in rig.voice.said] == [
        ("Ana says: hello there my team", "en"),
        ("push now", "en"),
        ("Lena sagt: das ist nicht gut", "de"),
        ("lol", "de"),  # unsure: her last line's language
        ("Ana says: good game", "en"),
    ]
    assert rig.voice.said[0][2] == rig.voice.said[1][2] != rig.voice.said[2][2]  # two voices


def test_language_and_text():
    assert language("das ist nicht gut") == "de" and language("why are you like this") == "en"
    assert language("gg") is None and language("") is None
    assert speakable("nice \u25c7 one  \u25c7") == "nice one"


def test_everybody_keeps_a_voice_and_a_match_shares_none_while_one_is_free():
    ticked = (0, 1, 3, 5, 6, 8, 9)
    assert all(own_voice(key, ticked) in ticked for key in range(200))
    assert len({own_voice(key, ticked) for key in range(1, 40)}) == len(ticked)  # all in use
    cast = Cast()
    first = [cast.voice(key, ticked) for key in range(1, 8)]
    assert sorted(first) == sorted(ticked)  # seven people, seven voices
    assert [cast.voice(key, ticked) for key in range(1, 8)] == first  # and they keep them
    assert cast.voice(8, ticked) == own_voice(8, ticked)  # none free: the own one, shared
    alone = Cast()
    assert alone.voice(5, ticked) == own_voice(5, ticked) == Cast().voice(5, ticked)
    assert alone.voice(5, (2,)) == 2  # its voice was unticked: one of those left
    assert key_of(None, "Ana ") == key_of(None, "ana") != key_of(None, "Lena")
    assert key_of(7, "Ana") == 7


def test_the_words_are_made_for_a_voice_and_an_empty_line_is_skipped(rig):
    rig.line("gg wp ty \u25c7 :)")
    rig.line("(\u256f\u00b0\u25a1\u00b0)\u256f")  # only a kaomoji: nothing to say
    rig.wait(2.5)
    assert rig.texts() == ["good game, well played, thank you"]
    assert rig.live._counts["nothing to say"] == 0  # its turn comes after the first line
    rig.voice.finish()
    rig.wait(0.25)
    assert rig.texts() == ["good game, well played, thank you"]
    assert rig.live._counts["nothing to say"] == 1


def test_the_translation_is_read_when_there_is_one_and_never_waited_for_long(rig):
    config.save_read_aloud_translation(True)
    config.save_translate_chat(True)
    config.save_translate_auto(True)
    done = rig.line("hola amigos como estan todos")
    rig.store.set_translation(done, "hello friends how is everybody", "ES", "EN")
    rig.wait(2.5)
    assert rig.voice.said[-1][:2] == ("hello friends how is everybody", "en")
    rig.voice.finish()
    rig.line("vamos equipo por favor todos juntos")  # one is on its way, but never comes
    rig.wait(2.5)
    assert len(rig.voice.said) == 1  # waited for
    rig.wait(0.75)
    assert rig.voice.said[-1][:2] == ("vamos equipo por favor todos juntos", "es")  # 3 s: as typed
    rig.voice.finish()
    rig.line("push the cart now please team")  # a language you read: no wait at all
    rig.wait(2.25)
    assert rig.texts()[-1] == "push the cart now please team"


def test_the_translation_is_ignored_while_the_option_is_off(rig):
    line = rig.line("hola amigos como estan todos")
    rig.store.set_translation(line, "hello friends how is everybody", "ES", "EN")
    rig.wait(2.5)
    assert rig.voice.said[-1][:2] == ("hola amigos como estan todos", "es")


def test_a_voice_picked_on_the_profile_wins(rig):
    rig.line("first line by ana")
    rig.wait(2.5)
    own = rig.voice.said[-1][2]
    rig.voice.finish()
    picked = 2 if own != 2 else 4  # not ticked at first: picked is picked
    rig.store.set_voice(rig.players["Ana"], picked)
    rig.line("second line by ana")
    rig.wait(2.5)
    assert rig.voice.said[-1][2] == picked
    rig.voice.finish()
    rig.store.set_voice(rig.players["Ana"], None)
    rig.line("third line by ana")
    rig.wait(2.5)
    assert rig.voice.said[-1][2] in config.read_aloud_voices()


def test_a_picked_voice_is_kept_in_the_database_and_follows_a_merge(tmp_path):
    store = Store.open(tmp_path / "yaptracker.db", tmp_path / "backups")
    try:
        ana, noodle, lena = (store.add_player(name, 1.0) for name in ("Ana", "Noodle", "Lena"))
        assert store.voice_of(ana) is None and store.voice_of(999) is None
        store.set_voice(noodle, 7)
        store.set_voice(lena, 2)
        store.merge_players(noodle, ana)  # the one that goes had a voice, the one that stays none
        assert store.voice_of(ana) == 7
        store.merge_players(ana, lena)  # both had one: the one that stays keeps its own
        assert store.voice_of(lena) == 2
        store.set_voice(lena, None)
        assert store.voice_of(lena) is None
        quiet = store.add_player("Quiet", 1.0)  # no sticker, no notes, no line: but a voice
        store.set_voice(quiet, 4)
        assert store.drop_player_if_unused(quiet) is False and store.voice_of(quiet) == 4
    finally:
        store.close()


def test_the_next_line_goes_to_the_voice_shortly_before_this_one_ends(rig):
    """#986: it is made meanwhile, but not sooner: until then it can still be flagged, get too
    old or be put right (the review's finding)."""
    rig.line("a long line that sounds for six seconds")
    rig.wait(2.5)
    rig.voice.tell("playing", 1, 0.0, 1.8, 1.8, 6.0)
    flagged = rig.line("I like apples", who="Lena")
    rig.line("I like bananas", who="Lena")
    rig.wait(2.5)
    assert len(rig.voice.said) == 1  # both settled, 3.5 s of sound left: not yet
    rig.store.set_flag(flagged, "manual")
    rig.wait(1.25)  # 2.25 s left
    assert rig.texts() == ["a long line that sounds for six seconds", "I like bananas"]
    rig.wait(5)
    assert len(rig.voice.said) == 2  # one at a time: bananas hasn't begun to sound
    rig.voice.tell("done", 1, True, 300.0, 1.0)


def test_a_line_whose_sound_failed_is_not_counted_as_spoken(rig):
    rig.line("the sound device goes away")
    rig.wait(2.5)
    rig.voice.tell("playing", 1, 0.0, 1.8, 1.8, 1.0)
    rig.line("I like apples", who="Lena")
    rig.wait(2.5)  # the next line is with the voice by now
    rig.voice.tell("skipped", 1, "no sound: OSError: gone")
    assert rig.live._counts["spoken"] == 0 and rig.live._counts["cut"] == 1


def test_the_hidden_steps_setting_takes_only_what_was_measured():
    import json

    from yaptracker import paths

    assert config.read_aloud_steps() == 6  # #1035: about 20 % less CPU than 8
    for saved, steps in ((8, 8), (4, 4), (5, 6), ("8", 6), (True, 6)):
        paths.config_file().parent.mkdir(parents=True, exist_ok=True)
        paths.config_file().write_text(json.dumps({"read_aloud_steps": saved}))
        config.forget()
        assert config.read_aloud_steps() == steps


# Found by the review of #984 ----------------------------------------------------------------


def test_a_restarted_voice_speaks_again_at_once(rig):
    rig.line("the voice dies while this one is made")
    rig.wait(2.5)
    assert len(rig.voice.said) == 1
    rig.voice.generation += 1  # its process died and was started once more: no "done" ever
    rig.line("and this one is heard")
    rig.wait(2.5)
    assert rig.texts()[-1] == "and this one is heard"


def test_a_line_that_got_the_id_of_a_removed_one_is_spoken(rig):
    """SQLite hands the newest ids out again after the tidy-up removed those lines for good."""
    rig.store.set_notes(rig.add("Ana"), "stays, whatever happens to her lines")
    first = rig.line("this is the first line")
    rig.wait(2.5)
    rig.voice.finish()
    rig.store.remove_lines([first])
    rig.wait(1)
    again = rig.line("a new line under the old number")
    assert again == first
    rig.wait(2.5)
    assert rig.texts() == ["this is the first line", "a new line under the old number"]
    rig.voice.finish()
    rig.store.remove_lines([again])
    again = rig.line("and once more without a look between")  # removed and stored in one go
    assert again == first
    rig.wait(2.5)
    assert rig.texts()[-1] == "and once more without a look between"


def test_icon_tags_are_not_read_out(rig):
    assert speakable("Thanks! [icon:thumbs-up] \u25c7") == "Thanks!"
    rig.line("Thanks! [icon:thumbs-up]")
    rig.wait(2.5)
    assert rig.texts() == ["Thanks!"]


def test_a_line_flagged_or_deleted_while_it_waits_for_its_turn_stays_silent(rig):
    rig.line("a long line the voice is busy with")
    rig.wait(2.5)
    flagged, deleted, kept = (rig.line(f"I like {fruit}", who="Lena") for fruit in FRUITS[:3])
    rig.wait(2.5)
    assert len(rig.voice.said) == 1  # the three have settled and wait for the voice
    rig.store.set_flag(flagged, "manual")
    rig.store.delete_message(deleted, rig.t)
    rig.voice.finish()
    rig.wait(0.25)
    assert rig.texts() == ["a long line the voice is busy with", "I like cherries"]
    assert rig.live._counts["gone"] == 2 and kept


def test_a_line_read_late_from_another_match_changes_nothing(rig):
    config.save_read_aloud_voices((0, 1))
    own = {who: own_voice(key_of(rig.add(who), None), (0, 1)) for who in ("Ana", "Bo", "Cy")}
    first, second = next(  # two voices, three people: two of them share one
        (a, b) for a in own for b in own if a < b and own[a] == own[b]
    )
    rig.line("the first one speaks here", who=first)
    rig.wait(2.5)
    rig.voice.finish()
    rig.line("the second takes the other voice", who=second)
    rig.wait(2.5)
    rig.voice.finish()
    before = [said[2] for said in rig.voice.said]
    assert before[0] != before[1]
    rig.line("a kept frame of the match before", who=second, ago=300, match=None)
    rig.line("and speaks again after it", who=second)
    rig.wait(2.5)
    assert rig.voice.said[-1][2] == before[1]  # the same match, the same voices
    assert rig.live._counts["read late"] == 1 and rig.live._counts["spoken"] == 2


def test_a_name_is_not_said_before_nothing(rig):
    config.save_read_aloud_names(True)
    rig.line("\u25c7", who="Lena")
    rig.wait(2.5)
    assert rig.voice.said == [] and rig.live._counts["nothing to say"] == 1


def test_people_i_know_never_means_a_nope_even_with_notes(rig):
    config.save_read_aloud_whose("known")
    for who, verdict, notes in (("Nope", "avoid", "flamed the whole match"),
                                ("Noted", None, "the nice Lucio"), ("Fun", "fun", "")):  # fmt: skip
        player = rig.add(who)
        rig.store.set_verdict(player, verdict)
        rig.store.set_notes(player, notes)
        rig.line(f"a line by {who}", who=who)
    rig.wait(2.5)
    rig.voice.finish()
    rig.wait(0.25)
    assert rig.texts() == ["a line by Noted", "a line by Fun"]
    assert rig.store.sticker(999) is None


def test_a_repeated_reading_and_a_piece_are_said_once(rig):
    """The light reader stores them as lines of their own until the tidy-up removes them."""
    rig.line("can we group up before the next fight")
    rig.wait(2.5)
    rig.voice.finish()
    rig.line("can we group up before the next figh")  # read once more, a letter short
    rig.line("can we group")  # a piece
    rig.line("can we group up before the next fight", who="Lena")  # somebody else may
    rig.wait(2.5)
    assert rig.texts()[-1] == "can we group up before the next fight" and len(rig.voice.said) == 2
    assert rig.live._counts["repeat"] == 2
    rig.voice.finish()
    rig.wait(20)
    rig.line("can we group up before the next fight")  # later: they said it again
    rig.wait(2.5)
    assert len(rig.voice.said) == 3


def test_a_line_the_voice_dropped_as_too_late_is_counted_so(rig):
    rig.line("the PC had no core for this one")
    rig.wait(2.5)
    rig.voice.tell("skipped", 1, "too late")
    rig.line("I like apples", who="Lena")
    rig.wait(2.5)
    assert rig.texts()[-1] == "I like apples"  # the voice goes on
    assert rig.live._counts["too late"] == 1 and rig.live._counts["cut"] == 0


def test_the_log_says_where_the_wait_before_a_line_went(rig, caplog):
    """#1000: stored late by the reader, or still changing? Needed to tune the wait."""
    line = rig.line("can we group", ago=1.5)  # on screen 1.5 s before the reader stored it
    rig.wait(0.25)
    rig.store.update_message(line, text="can we group up", speaker_raw="Ana", channel="match",
                             player_id=rig.players["Ana"])  # fmt: skip
    rig.wait(2.5)
    with caplog.at_level("INFO", logger="yaptracker.voice.live"):
        rig.voice.finish()
    said = next(r.getMessage() for r in caplog.records if "sounds" in r.getMessage())
    assert "stored after 1.8 s, changed 1 times, the last 0.2 s later" in said


def test_the_log_says_why_a_line_was_not_spoken_and_never_its_words(rig, caplog):
    """#1022: "woha" stayed silent in a match and the log couldn't say why."""
    with caplog.at_level("INFO", logger="yaptracker.voice.live"):
        rig.line(":3")  # nothing of it can be said
        rig.line("secret words of a late line", ago=MAX_AGE_S + 5)
        rig.line("my own line", who="Marv", role="me")  # not for the voice at all: no word
        rig.wait(1)
    said = [r.getMessage() for r in caplog.records if "is not spoken" in r.getMessage()]
    assert len(said) == 2
    assert any("(2 characters) is not spoken: nothing to say" in line for line in said)
    assert any("(27 characters) is not spoken: read late, 15." in line for line in said)
    assert "secret" not in caplog.text and "my own" not in caplog.text


def test_my_own_lines_are_read_only_with_their_switch(rig):
    """#1025: Marv typed "woha" and waited for the voice."""
    config.save_read_aloud_names(True)
    rig.line("woha", who="Marv", role="me")
    rig.wait(3)
    assert rig.voice.said == []
    config.save_read_aloud_own(True)
    rig.line("hello", who="Ana")
    rig.wait(1)
    rig.voice.finish()
    rig.line("nice", who="Marv", role="me")
    rig.wait(1)
    rig.voice.finish()
    rig.line("ty", who="Ana")
    rig.wait(1)
    # no name before my own line, and Ana's name again after it
    assert rig.texts() == ["Ana says: hello", "nice", "Ana says: thank you"]


def test_my_own_lines_count_as_known_people(rig):
    config.save_read_aloud_own(True)
    config.save_read_aloud_whose("known")
    rig.line("from a stranger", who="Ana")
    rig.line("my own words", who="Marv", role="me", player_id=None)
    rig.wait(2)
    assert rig.texts() == ["my own words"]


def test_a_name_the_voice_cant_say_is_not_announced(rig):
    """#1028: a name in another script would be a noise of its own before the line."""
    config.save_read_aloud_names(True)
    rig.line("hello", who="김치")
    rig.wait(1)
    rig.voice.finish()
    rig.line("hi all", who="Tl")
    rig.wait(1)
    assert rig.texts() == ["hello", "Tl says: hi all"]


def test_a_name_that_sounds_first_counts_once_and_the_line_sets_the_end(rig):
    """#1035: the name sounds while its line is made; "joined" brings the line's real length,
    and a line that never follows its name is one cut line, not two."""
    rig.line("a line whose name sounds first")
    rig.wait(2.5)
    rig.voice.tell("playing", 1, 0.0, 0.0, 0.0, 1.5, (1, 2, "name first"))
    rig.line("I like apples", who="Lena")
    rig.voice.tell("joined", 1, 0.2, 1.0, 0.8, 9.0)
    rig.wait(5)
    assert len(rig.voice.said) == 1  # 9 s of sound from "joined" on, not the guessed 1.5 s
    rig.voice.tell("skipped", 1, "failed: ValueError: bad text")
    assert rig.live._counts["spoken"] == 0 and rig.live._counts["cut"] == 1


def test_the_log_says_where_the_time_until_a_line_was_stored_went(tmp_path, caplog):
    """#1035: the reader's own times, so "stored after" can be told apart."""
    rig = Rig(tmp_path)
    times = {}
    rig.live._timing = times.get
    number = rig.line("where did the time go", ago=3.0)
    #         a frame waits since, the frame, taken, OCR done, stored
    times[number] = (rig.t - 4.0, rig.t - 3.0, rig.t - 1.5, rig.t - 0.3, rig.t - 0.2)
    rig.wait(2.5)
    with caplog.at_level("INFO"):
        rig.voice.finish()
    said = next(r.getMessage() for r in caplog.records if "its frame waited" in r.getMessage())
    assert "stored after 3.2 s: its frame waited 1.5 s for the reader" in said
    assert "since 1.0 s before it), OCR 1.2 s, storing 0.1 s, the voice saw it 0.4 s later" in said
    rig.store.close()


def test_a_hero_known_before_the_first_line_brings_its_character_for_the_whole_match(rig):
    """Only with the switch on, only when the hero is known before the yapper's first spoken
    line, and a hero switch changes nothing in that match (#1077, changes a box of #1050)."""
    rig.line("Group up with me!", who="Noodle", hero="Reinhardt")  # a callout: never spoken
    rig.line("hello there everybody", who="Noodle")
    rig.wait(2.5)
    normal = rig.voice.said[-1][2]
    assert normal in config.read_aloud_voices()  # the switch is off
    rig.voice.finish()
    config.save_read_aloud_hero(True)
    rig.line("push the cart with me", who="Noodle")
    rig.wait(2.5)
    assert rig.voice.said[-1][2] == normal  # dealt with the first line: it stays
    rig.voice.finish()
    rig.line("Group up with me!", who="Lena", hero="Reinhardt")
    rig.line("the knight says hello", who="Lena")
    rig.wait(2.5)
    assert rig.voice.said[-1][2] == heroes.KNIGHT
    rig.voice.finish()
    rig.line("Lena switched to Bastion (was Reinhardt).", who=None, channel="system",
             player_id=None)  # fmt: skip
    rig.line("beep boop my friends", who="Lena")
    rig.wait(2.5)
    assert rig.voice.said[-1][2] == heroes.KNIGHT  # a hero switch: the same voice
    rig.voice.finish()
    rig.line("who am i playing now", who="Kettle")  # nobody knows the hero: a normal voice
    rig.wait(2.5)
    kettle = rig.voice.said[-1][2]
    assert kettle in config.read_aloud_voices()
    rig.voice.finish()
    rig.line("Group up with me!", who="Kettle", hero="Mercy")  # known after the first line
    rig.line("heals are coming now", who="Kettle")
    rig.wait(2.5)
    assert rig.voice.said[-1][2] == kettle
    rig.voice.finish()
    config.save_read_aloud_hero(False)  # switched off in the middle of the match
    rig.line("no knight any more", who="Lena")
    rig.wait(2.5)
    assert rig.voice.said[-1][2] in config.read_aloud_voices()
    rig.voice.finish()
    config.save_read_aloud_hero(True)
    rig.store.set_voice(rig.players["Lena"], 3)  # picked on the profile: it wins at once
    rig.line("my own voice now", who="Lena")
    rig.wait(2.5)
    assert rig.voice.said[-1][2] == 3
    rig.voice.finish()
    following = rig.store.start_match(rig.store.start_session(rig.t), rig.t, "heroselect")
    rig.line("Group up with me!", who="Noodle", hero="Bastion", match=following)
    rig.line("a new match a new voice", who="Noodle", match=following)
    rig.wait(2.5)
    assert rig.voice.said[-1][2] == heroes.MACHINE  # the next match deals anew


# Online voices (#1032, #1053) --------------------------------------------------------------

INWORLD = "inworld/inworld-tts-2-flash"


def online_on(key="sk-mine"):
    config.save_read_aloud_online(True)
    config.save_openrouter_key(key)


def spoken_online(rig, text, who="Ana", **more):
    """One line through the voice; what its online voice was (None: the PC's voice)."""
    rig.line(text, who=who, **more)
    rig.wait(2.5)
    assert rig.voice.said, "nothing was spoken"
    rig.voice.finish()
    return rig.voice.online[-1]


def test_online_voices_are_off_by_default_and_nothing_changes_without_a_key(rig):
    assert not config.read_aloud_online()
    assert spoken_online(rig, "hello there everybody") is None
    config.save_read_aloud_online(True)  # on, but no key
    assert spoken_online(rig, "still nothing goes out") is None
    config.save_openrouter_key("sk-mine")
    config.save_read_aloud_online(False)  # a key, but off
    assert spoken_online(rig, "and now neither") is None
    assert rig.live._online == {}  # not even counted: online voices aren't in it


def test_a_line_goes_to_an_online_voice_and_a_yapper_keeps_theirs(rig):
    online_on()
    first = spoken_online(rig, "hello there everybody")
    assert first[0] == INWORLD and first[1] in config.read_aloud_online_voices(INWORLD)
    other = spoken_online(rig, "what a round that was", who="Lena")
    assert other[0] == INWORLD and other[1] != first[1]  # two people, two voices
    assert spoken_online(rig, "and one more from me") == first  # the same one again
    config.save_read_aloud_online_voices(INWORLD, ["Pixie"])  # only this one ticked
    assert spoken_online(rig, "everybody sounds alike now", who="Lena") == (INWORLD, "Pixie")
    assert config.read_aloud_online_voices(INWORLD, None) == ("Pixie",)
    config.save_read_aloud_online_voices(INWORLD, ["Nobody"])  # none the app offers: all
    assert len(config.read_aloud_online_voices(INWORLD)) == 8


def voices(rig, since=0):
    """Every (PC voice, online voice) a line was handed to the voice with."""
    return {(said[2], by) for said, by in zip(rig.voice.said[since:], rig.voice.online[since:],
                                              strict=True)}  # fmt: skip


def test_one_person_has_one_voice_for_the_whole_match(rig):
    """#1077: online voices on, "Voice fits the hero" on. A normal line, a line with a known
    name in it, a hero switch, a line whose player is found later, a misread name: one voice,
    and the name goes with the line."""
    online_on()
    config.save_read_aloud_hero(True)
    config.save_read_aloud_names(True)
    rig.add("PixelPanda")
    noodle = rig.add("NoodleBonk")
    config.save_identity(("Marv",), ("Voidling",))
    spoken_online(rig, "hello there everybody", who="NoodleBonk", player_id=None)  # no player yet
    spoken_online(rig, "somebody else in between", who="Lena")
    spoken_online(rig, "thanks pixelpanda you saved us gj marv", who="NoodleBonk")  # found now
    rig.line("Group up with me!", who="NoodleBonk", hero="Reinhardt")
    spoken_online(rig, "the hero is known by now", who="NoodleBonk")
    rig.line("NoodleBonk switched to Bastion (was Reinhardt).", who=None, channel="system",
             player_id=None)  # fmt: skip
    spoken_online(rig, "beep boop my friends", who="NoodleBonk")
    spoken_online(rig, "and Lena once more", who="Lena")
    spoken_online(rig, "a slip of the reading", who="NoodIeBonk", player_id=None)
    spoken_online(rig, "the same slip with its player", who="NoodleBonkl", player_id=noodle)
    spoken_online(rig, "add Zephyr#21834 [Kettle]: hi all", who="NoodleBonk")  # any shape
    mine = [(said, by) for said, by in zip(rig.voice.said, rig.voice.online, strict=True)
            if "Lena" not in said[0]]  # fmt: skip
    assert len(mine) == 7
    assert len({(said[2], by) for said, by in mine}) == 1  # one PC backup, one online voice
    assert mine[0][1][0] == INWORLD  # and it is an online one, for every line
    assert rig.voice.said[2][0].startswith("NoodleBonk says: ")  # the name goes with its line
    assert rig.voice.online[2] is not None
    cast = rig.live._matches[rig.match]
    assert (cast.heard, cast.changed) == (2, 0)
    # the voice is told who speaks, for the pause between two people (#1078): two numbers
    assert len(set(rig.voice.who)) == 2 and len({who for who, said in zip(
        rig.voice.who, rig.voice.said, strict=True) if "Lena" not in said[0]}) == 1  # fmt: skip


def test_two_people_with_similar_names_stay_two(rig):
    online_on()
    one = spoken_online(rig, "hello there everybody", who="MoonPebble")
    two = spoken_online(rig, "what a round that was", who="MoonPebbles")  # another player
    assert one != two
    assert spoken_online(rig, "and one more from me", who="MoonPebble") == one
    assert spoken_online(rig, "me again as well", who="MoonPebbles") == two
    # read without a player, and close to both: nobody can say whose, so it is nobody's
    spoken_online(rig, "who might this be", who="MoonPebbleS1", player_id=None)
    assert rig.live._matches[rig.match].heard == 3


def test_a_line_of_another_match_in_between_deals_nothing_anew(rig):
    """Two people who would have the same voice: the second one got the next free one, and
    keeps it when a line with another match id came in between (#1077)."""
    config.save_read_aloud_voices((0, 1))
    names = ("Ana", "Lena", "Kettle")
    own = {name: own_voice(key_of(rig.add(name), name), (0, 1)) for name in names}
    first, second = next((a, b) for a in names for b in names if a < b and own[a] == own[b])

    def spoken(text, who, **more):
        rig.line(text, who=who, **more)
        rig.wait(2.5)
        rig.voice.finish()
        return rig.voice.said[-1][2]

    assert spoken("hello there everybody", first) == own[first]
    moved = spoken("what a round that was", second)
    assert moved != own[second]
    other = rig.store.start_match(rig.store.start_session(rig.t), rig.t, "heroselect")
    spoken("a line of another match", "Teapot", match=other)
    assert spoken("back in the first match", second) == moved
    assert spoken("and me as well again", first) == own[first]


def test_a_line_whose_online_voice_failed_is_the_pcs_and_the_next_is_online_again(rig, caplog):
    online_on()
    with caplog.at_level("INFO"):
        first = spoken_online(rig, "hello there everybody")
        rig.line("this one will fail", who="Ana")
        rig.wait(2.5)
        job = len(rig.voice.said)
        rig.voice.tell("online", job, "failed", "no sound within 1.5 s", True, 20, *first, 0.0,
                       False)  # fmt: skip
        rig.voice.finish()
        assert spoken_online(rig, "and online again") == first
        assert len(voices(rig)) == 1  # the same backup for every line, the same online voice
        rig.line("the next match begins", who="Somebody", match=rig.store.start_match(
            rig.store.start_session(rig.t), rig.t, "heroselect"))  # fmt: skip
        rig.wait(1.0)
    said = [r.getMessage() for r in caplog.records]
    assert any("the PC's voice speaks name and line: the online voice failed" in m for m in said)
    assert any("the online voice is back" in m for m in said)
    summary = next(m for m in said if "voice: match" in m)
    assert "1 people heard, 1 changed their voice" in summary


def test_a_first_line_whose_online_voice_failed_is_no_change_of_voice(rig):
    online_on()
    rig.line("the network is down", who="Ana")
    rig.wait(2.5)
    job = len(rig.voice.said)
    rig.voice.tell("online", job, "failed", "no sound within 1.5 s", True, 20,
                   *rig.voice.online[-1], 0.0, False)  # fmt: skip
    rig.voice.finish()
    rig.line("never sounded at all", who="Lena")
    rig.wait(2.5)
    rig.voice.tell("skipped", len(rig.voice.said), "hushed")
    cast = rig.live._matches[rig.match]
    assert (cast.heard, cast.changed) == (1, 0)  # only the PC's voice ever sounded


def test_the_cap_and_a_pause_move_a_person_to_their_backup_once(rig, caplog):
    """The backup is the PC's voice dealt to that person for the match: it speaks name and
    line, and the person stays with it."""
    online_on()
    ana = spoken_online(rig, "hello there everybody")
    lena = spoken_online(rig, "what a round that was", who="Lena")
    backups = {"Ana": rig.voice.said[0][2], "Lena": rig.voice.said[1][2]}
    rig.voice.paused_online = True  # three failures in a row (the service says so)
    with caplog.at_level("INFO"):
        assert spoken_online(rig, "paused for five minutes") is None
    assert rig.voice.said[-1][2] == backups["Ana"]
    assert any("online voices paused" in r.getMessage() for r in caplog.records)
    rig.voice.paused_online = False
    assert spoken_online(rig, "online works again") is None  # one change, not two
    assert rig.voice.said[-1][2] == backups["Ana"]
    assert spoken_online(rig, "i never left", who="Lena") == lena
    rig.spend.usd = config.ai_cap()  # the month's cap is reached
    assert spoken_online(rig, "too expensive this month", who="Lena") is None
    assert rig.voice.said[-1][2] == backups["Lena"]
    rig.spend.usd = 0.0
    assert spoken_online(rig, "somebody new comes in", who="Kettle")[0] == INWORLD
    counts = rig.live._online
    assert counts["online voices paused"] == 2 and counts["the month's cap"] == 1
    cast = rig.live._matches[rig.match]
    assert (cast.heard, cast.changed) == (3, 2) and ana != lena
    rig.live._spend = lambda: None  # --dev: nothing is ever sent
    assert spoken_online(rig, "never in dev mode", who="Spoon") is None


def test_with_online_voices_a_hero_brings_no_character_and_a_picked_voice_stays(rig, caplog):
    online_on()
    config.save_read_aloud_hero(True)
    rig.line("Group up with me!", who="Ana", hero="Reinhardt")
    assert spoken_online(rig, "no knight with online voices")[0] == INWORLD
    assert rig.voice.said[-1][2] in config.read_aloud_voices()  # the backup is a ticked one
    rig.store.set_voice(rig.add("Lena"), 4)  # picked on the profile: the PC's voice
    assert spoken_online(rig, "my own voice please", who="Lena") is None
    assert rig.voice.said[-1][2] == 4
    with caplog.at_level("INFO"):
        rig.store.set_voice(rig.players["Ana"], 7)  # picked in the middle of the match
        assert spoken_online(rig, "picked just now") is None
    assert rig.voice.said[-1][2] == 7
    assert any("picked on their profile" in r.getMessage() for r in caplog.records)
    assert rig.live._online["a voice of their own"] == 2


def test_what_a_sent_line_costs_goes_to_the_months_spending_and_the_log_says_it(rig, caplog):
    online_on()
    rig.add("PixelPanda")
    with caplog.at_level("INFO"):
        for text, how, sent, first in (("hello there everybody", "asked", True, 0.25),
                                       ("what a round that was", "asked", True, 0.35),
                                       ("hello there everybody!", "kept", False, 0.0),
                                       ("this one came late", "failed", True, 0.0)):  # fmt: skip
            rig.line(text, who=f"Player {len(rig.voice.said)}")
            rig.wait(2.5)
            job = len(rig.voice.said)
            assert rig.voice.online[-1] is not None
            rig.voice.tell("online", job, how, "", sent, 20, *rig.voice.online[-1], first, False)
            rig.voice.finish()
        rig.store.set_voice(rig.add("Lena"), 4)
        assert spoken_online(rig, "thanks pixelpanda", who="Lena") is None
        rig.voice.tell("online", 99, "asked", "", True, 45, INWORLD, "Chip", 0.5, True)  # Try it
        assert rig.spend.usd == pytest.approx((3 * 20 + 45) * 15 / 1e6)  # sent is billed
        rig.line("the next match begins", who="Somebody", match=rig.store.start_match(
            rig.store.start_session(rig.t), rig.t, "heroselect"))  # fmt: skip
        rig.wait(1.0)
    summary = next(r.message for r in caplog.records if "voice: match" in r.message)
    assert "5 spoken" in summary
    assert "online voices: 4 (1 of them said before, free), first sound typically 0.35 s" in summary
    assert "about $0.0016 ($0.0016 since the app started)" in summary
    assert "the PC's voice instead: 1 a voice of their own, 1 the online voice failed" in summary
    assert "5 people heard, 0 changed their voice" in summary  # a first line that failed
    assert rig.live._online == {} and rig.live._cost == 0.0  # a new match counts anew
    assert rig.live._cost_evening == pytest.approx(105 * 15 / 1e6)  # the evening goes on


def test_what_identifies_an_account_is_not_spoken_or_sent_and_the_store_keeps_it(rig):
    """#1096: the line, the name in front of it and a translation go to the voice (the PC's
    and an online one alike) without a BattleTag's number and without a handle."""
    online_on()
    config.save_read_aloud_names(True)
    config.save_read_aloud_translation(True)
    typed = "add my main Kettle#21834 or @kettle_tv"
    first = rig.line(typed, who="Noodle #1234")
    rig.wait(2.5)
    assert rig.voice.said[-1][0] == "Noodle says: add my main Kettle or a handle"
    assert rig.voice.online[-1] is not None  # online, like every other line of theirs
    assert rig.store.message(first).text == typed  # the stored line keeps everything
    assert rig.store.message(first).speaker_raw == "Noodle #1234"
    rig.voice.finish()
    line = rig.line("agrega a Tetera#98765 por favor", who="Lena")
    rig.store.set_translation(line, "add Teapot#98765 please, or @teapot", "ES", "EN")
    rig.wait(2.5)
    assert rig.voice.said[-1][0] == "Lena says: add Teapot please, or a handle"
    assert not any("#" in said[0] or "@" in said[0] or "21834" in said[0]
                   for said in rig.voice.said)  # fmt: skip
