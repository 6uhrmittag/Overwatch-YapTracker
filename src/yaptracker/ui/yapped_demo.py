"""YAPPED in --dev (#705): a made-up year, so every slide can be looked at without real data."""

import time

from yaptracker import yapped_ai
from yaptracker.ui.yapped_people import Extras, Line
from yaptracker.yapped import Loudest, Person, Yapped, note_line
from yaptracker.yapped_ai import Encore, Finale

_HOURS = (120, 40, 6, 0, 0, 0, 0, 0, 0, 0, 10, 14) + (
    30,
    22,
    45,
    80,
    90,
    130,
    110,
    260,
    640,
    810,
    600,
    330,
)

CREW = "Biscuit"  # the made-up duo partner


def year() -> Yapped:
    return Yapped(
        year=2026, first_day="2026-10-01", last_day="2026-12-06", days_tracked=67, evenings=46,
        played_matches=441, decided_matches=407, victories=216,
        my_typed=sum(_HOURS), my_words=9876, my_wheel=870, my_typed_matches=420,
        speakers=1014, my_rank=1,
        top_words=(("uwu", 401), ("nice", 380), ("lol", 250), ("hehe", 189), ("sorry", 172)),
        share_word=("uwu", 401),
        nameless_words=(("uwu", 401), ("nice", 380), ("lol", 250), ("hehe", 189), ("sorry", 172)),
        hours=_HOURS, latest_clock="02:17",
        my_hellos=165, hello_answered=41,
        hero_lines=870, top_hero="Lúcio", top_hero_lines=861,
        matches_with_map=337,
        top_maps=(("King's Row", 24), ("Eichenwalde", 22), ("Route 66", 19)),
        cursed_map=("Hollywood", 5, 18), lucky_map=("Paraíso", 7, 9),
        yap_median=7.0, chatty=(184, 86), quiet=(223, 130),
        crew_typed=1793, my_gg=6, crew_gg=384, my_gg_matches=6,
        cute_lines=603, caps_lines=49, first_yap_id=1, last_yap_id=2,
        yappers_met=1350, returners=72, met_once=1278, reunions=84,
        verdicts=(("avoid", 4), ("friend", 9), ("fun", 51), ("neutral", 4)),
        podium=(Person(1, "PixelPanda", "friend", 3, 24,
                       note_line("healed me through a whole Junkrat ult\nand then left")),
                Person(2, "TofuTank", "friend", 3, 18),
                Person(3, "MoiraLisa", "friend", 2, 23, note_line("says uwu back"))),
        nopes=(Person(4, "SaltShaker", "avoid", 1, 9), Person(5, "RageQuitRon", "avoid", 1, 4),
               Person(6, "xX_Toxic_Xx", "avoid", 2, 12), Person(7, "BackseatBob", "avoid", 1, 3)),
        spicy_lines=55,
        loudest=Loudest(1, 94, 9, 13.1, "defeat", "King's Row", ()),
        foreign_lines=12, languages_heard=7, endorsed=780, endorsements_received=362,
        switches=183, most_left_hero="Ana",
    )  # fmt: skip


_CHAT = (
    ("PixelPanda", "who took my healthpack", "match"), ("TofuTank", "it was the hamster", "match"),
    ("Marv", "it was me uwu", "match"), ("Biscuit", "he does this every match", "team"),
    ("MoiraLisa", "LUCIO STOP SPEEDING INTO THEM", "match"), ("Marv", "no :3", "match"),
    ("TofuTank", "our lucio is yapping again", "match"), ("PixelPanda", "let him cook", "match"),
    ("SaltShaker", "tank diff", "match"), ("Marv", "tank is doing his best ok", "match"),
    ("Biscuit", "is anyone on the point", "team"), ("MoiraLisa", "what point", "match"),
    ("PixelPanda", "there is a point??", "match"), ("Marv", "hehe", "match"),
    ("TofuTank", "gg we lost to a chat room", "match"), ("Biscuit", "gg", "match"),
)  # fmt: skip


def extras() -> Extras:
    """The made-up crew and chat: lines as text, since a made-up match has no pictures."""
    chat = tuple(Line(who, text, channel) for who, text, channel in _CHAT)
    return Extras(crew=CREW, loudest=chat * 2, first=Line("Marv", "hello is this thing on"),
                  last=Line("Marv", "ok one more match"), finale=finale())  # fmt: skip


_AI = Encore(
    roast=("You said hello 165 times and got ignored 124 of them. You kept greeting strangers "
           "anyway, like a tiny lighthouse. You apologize more than most supports heal."),
    awards=(("Lighthouse of Unanswered Hellos", "124 greetings into the void, still waving."),
            ("Most Likely to Befriend a Stranger Once", "1,350 met, 1,278 never seen again."),
            ("Sorry Sorry Sorry Lifetime Achievement", "Apologized for a health pack. Twice.")),
    haiku=("hello, is this on", "the point is right there, friends, please", "uwu, we lost"),
    tagline="Nobody answered. You said hello anyway.",
    by_ai=True,
)  # fmt: skip


def finale() -> Finale:
    """The encore in --dev: the house version first; "Ask the AI" gives a canned answer after
    a moment, with no network."""

    def canned(with_lines: bool) -> Encore:
        time.sleep(1.5)
        return _AI

    return Finale(yapped_ai.template(year()), canned)
