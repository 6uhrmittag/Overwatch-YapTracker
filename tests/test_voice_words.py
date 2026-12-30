"""The text the voice gets (#985): a pure function, so every rule has its line here."""

import pytest

from yaptracker.voice.words import for_voice

CASES = [
    ("gg wp ty for heals", "en", "good game, well played, thank you for heals"),
    ("GG WP", "en", "good game, well played"),
    ("sooooo good!!!!!", "en", "soo good!"),
    ("kp, vllt später", "de", "kein Problem, vielleicht später"),
    ("kp", "en", ""),
    ("ff", "en", "F F"),
    ("ez", "en", "E Z"),
    ("nice ◇ [icon:thumbs-up] :) xD <3", "en", "nice"),
    ("(╯°□°)╯︵ ┻━┻", "en", ""),
    ("look https://twitch.tv/abc and youtube.com/x now", "en", "look and now"),
    ("hahahahaha omg", "en", "haha oh my god"),
    ("???", "en", ""),
    ("what?!?!?!", "en", "what?!"),
    ("idk tbh ur dps is op", "en", "I don't know, to be honest your D P S is O P"),
    ("wg? hdl", "de", "wie geht's? hab dich lieb"),
    ("fuck this shit", "en", "fuck this shit"),
    ("ANA NANO ME", "en", "ana nano me"),
    ("i'm at 1hp lol", "en", "i'm at 1hp lol"),
    ("ʕ•ᴥ•ʔ hi", "en", "hi"),
    ("😂😂 nice", "en", "nice"),
    ("u r so good", "en", "you are so good"),
    ("brb 2 min", "en", "be right back 2 min"),
    ("thx :D", "de", "danke"),
    ("^^ :3 xD", "en", ""),
    ("uwu owo ^^", "en", "oo-woo oh-woh"),  # #1018: Marv wants to hear these
    ("UwU", "de", "oo-woo"),
    ("ty u2 <3", "en", "thank you, you too"),
    ("gg u2", "de", "good game, you too"),
    ("smh", "en", "S M H"),
    ("hmm ok", "en", "hmm ok"),
    ("...", "en", ""),
    ("nice!!! gg", "en", "nice! good game"),
    ("o.O what", "en", "what"),
    ("T_T", "en", ""),
    ("jajajaja que pasa", "es", "jaja que pasa"),
    ("gg ez", "de", "good game E Z"),
    ("10000 dmg xp 80 hp", "en", "10000 damage X P 80 H P"),
    ("ok.me too", "en", "ok.me too"),
    ("1v1 me vs you", "en", "1v1 me versus you"),
    ("k", "en", "k"),
    ("W", "en", "W"),
    ("das ist sooo geil digga!!", "de", "das ist soo geil digga!"),
    ("ich hab kb mehr, bb", "de", "ich hab kein Bock mehr, bis bald"),
    ("d(^_^)b nice", "en", "nice"),
    ("no way... really?", "en", "no way. really?"),
    ("gg", "fr", "good game"),
    ("u", "de", "u"),
    ("Schifffahrt", "de", "Schiffahrt"),
    ("hohe Berge", "de", "hohe Berge"),
    ("wait -- what", "en", "wait what"),
    ("", "en", ""),
    ("tsk", "en", ""),
    ("@Ana: ty <3", "en", "a handle: thank you"),
    ("its 0.5 not 0.0", "en", "its 0.5 not 0.0"),
    ("(nice one!)", "en", "(nice one!)"),
    ("(o_o) wow", "en", "wow"),
    ("señor (╥﹏╥)", "es", "señor"),
    ("größe ändern", "de", "größe ändern"),
]


@pytest.mark.parametrize(("typed", "lang", "said"), CASES)
def test_a_chat_line_becomes_what_a_voice_can_say(typed, lang, said):
    assert for_voice(typed, lang) == said


def test_shorthand_is_spelled_out_per_language():
    assert for_voice("kp", "de") == "kein Problem" and for_voice("kp", "en") == ""
    assert for_voice("omg", "de") == "oh mein Gott" and for_voice("omg", "en") == "oh my god"
    assert for_voice("ur rn", "en") == "your right now"
    assert for_voice("ur rn", "fr") == "ur"  # English-only shorthand: "rn" is left out, not guessed
    assert for_voice("ty", "es") == "thank you"  # the ones every chat uses


def test_swearing_is_read_as_typed_and_nothing_is_added():
    for line in ("what the fuck was that", "du hurensohn", "shit team"):
        assert for_voice(line, "en") == line


def test_a_line_with_nothing_left_is_empty():
    for line in (
        "",
        "   ",
        "◇",
        "[icon:heart]",
        "https://example.com/x",
        ":)",
        "<3 <3",
        "!!!",
        "xD",
    ):
        assert for_voice(line, "en") == ""


def test_a_word_left_out_before_a_sentence_sign_is_no_crash():
    """The review of #985: "dc ..." raised an IndexError."""
    for line in ("xq ...", "xq ?", "kp .", "xq !!!"):
        assert for_voice(line, "en") == ""
    assert for_voice("hmm xq ? ok", "en") == "hmm? ok"


def test_shorthand_with_two_meanings_is_not_guessed():
    assert for_voice("im gm", "en") == "im G M"  # Grandmaster here, not "good morning"
    assert for_voice("meine kd ist gut", "de") == "meine K D ist gut"
    assert for_voice("our tank dc", "en") == "our tank D C"


# What identifies an account is never spoken or sent (#1096) -----------------------------------


@pytest.mark.parametrize(
    ("typed", "said"),
    [
        ("add my main Noodle#12345 for comp", "add my main Noodle for comp"),
        ("Noodle #1234 is my tag", "Noodle is my tag"),  # the reader put a space before the #
        ("Noodle# 1234 is my tag", "Noodle is my tag"),  # or after it
        ("Noodle # 21834", "Noodle"),
        ("add Noodle#I2O4", "add Noodle"),  # digits read as letters
        ("Pickle#1234, Noodle#56789!", "Pickle, Noodle!"),
        ("Kettle＃12345", "Kettle"),  # a full-width sign
        ("my tag is #12345", "my tag is"),  # the number alone is still the account's
        ("follow @noodle on twitch", "follow a handle on twitch"),
        ("@Noodle_99 hello", "a handle hello"),
        ("ask (@noodle.tv)", "ask"),  # it looks like a link: left out, as links are
        ("ask (@noodle)", "ask (a handle)"),
        # the review's cases: glued, doubled, split by the reader, behind an icon, misread
        ("add me@noodle_tv", "add me a handle"),
        ("@@noodle hi", "a handle hi"),
        ("_@noodle hi", "a handle hi"),
        ("Noodle#1234#5678", "Noodle"),
        ("Noodle#12345Kettle#1234 hi", "NoodleKettle hi"),
        ("Noodle#1234_x", "Noodle_x"),
        ("Noodle#12 345 hi", "Noodle hi"),
        ("Noodle#123 45 hi", "Noodle hi"),
        ("#l234 is mine", "is mine"),
        ("Noodle\u25c7#I2O4 hi", "Noodle hi"),
        ("Noodle#I234S", "NoodleS"),
        ("follow https://tiktok.com/@noodle", "follow"),
        ("youtube.com/@noodle pls", "please"),
    ],
)
def test_a_battletag_is_said_as_its_name_and_a_handle_as_a_handle(typed, said):
    assert for_voice(typed, "en") == said


@pytest.mark.parametrize(
    ("typed", "said"),
    [
        ("we are #1", "we are #1"),
        ("we are #2 now", "we are #2 now"),
        ("room #12", "room #12"),
        ("top #500 soon", "top #500 soon"),  # a rank: three digits after a space
        ("Noodle#lol", "Noodle#lol"),  # no number in it
        ("#hashtag life", "#hashtag life"),
        ("meet @ point", "meet point"),  # an @ alone was never spoken, and is no handle
        ("see you @8", "see you @8"),  # a time
        ("push @2min", "push @2min"),
        ("gg @all", "good game @all"),  # said to many: nobody's account
        ("@_@", ""),  # a face, silent as ever
        ("x (@_@) x", "x x"),
        ("5 @ 3 is fine", "5 3 is fine"),
    ],
)
def test_other_uses_of_the_signs_stay_as_they_are(typed, said):
    assert for_voice(typed, "en") == said


def test_a_handle_in_a_german_line_and_a_name_in_front():
    from yaptracker.voice.words import no_account

    assert for_voice("folgt @nudel auf twitch", "de") == "folgt ein Handle auf twitch"
    assert no_account("Noodle#12345") == "Noodle" and no_account("Noodle #1234") == "Noodle"
    assert no_account("Noodle") == "Noodle" and no_account("@noodle") == "a handle"
