"""A voice for a yap clip (#1133): who says what, how long a line waits, the sound track."""

import numpy as np

import tiktok_rig
from yaptracker import clip_kit, clip_voice
from yaptracker.clip import FPS, SAFE, Clip, plan
from yaptracker.snaps import SnapLine, Style

CHAT = [
    SnapLine("match", "Player 1", "helloooo there"),
    SnapLine("system", "", "Player 3 joined the game"),
    SnapLine("team", "Me", "wie geht es dir heute"),
    SnapLine("match", "Player 1", "\u25c7"),
    SnapLine("match", "Player 1", "nice hat"),
]


def test_only_the_shown_line_is_said_and_a_person_keeps_their_voice():
    jobs = clip_voice.jobs(CHAT)
    assert [job and job[0] for job in jobs] == ["hello there", None, "wie geht es dir heute",
                                               None, "nice hat"]  # fmt: skip
    assert jobs[0][1] == jobs[4][1] != jobs[2][1]  # one voice a person
    assert (jobs[0][2], jobs[2][2]) == ("en", "de")
    assert not any("Player" in job[0] or job[0] == "Me" for job in jobs if job)


def test_a_line_waits_until_its_voice_is_done():
    assert plan(3, 120)[0] == plan(3, 120, waits=None)[0]
    plain, frames = plan(3, 120)
    pops, longer = plan(3, 120, waits=[90, 0, 45])
    assert pops[0] == plain[0] and pops[1] == pops[0] + 90  # the second waits for the first
    assert pops[2] - pops[1] == plain[2] - plain[1]  # nothing to wait for: the beat's step
    assert longer >= pops[2] + 45 and longer > frames


def test_the_clip_knows_when_each_line_pops_in_also_with_a_match_card():
    sounds = tiktok_rig.speak([job for job in clip_voice.jobs(CHAT) if job])
    waits = clip_voice.waits([sounds[0], None, sounds[1], None, sounds[2]])
    assert waits[1] == waits[3] == 0 and waits[0] > len(sounds[0]) / 44_100 * FPS
    clip = Clip(CHAT, waits=waits, voiced=True, cards={0: "Match 1", 2: "Match 2"})
    assert len(clip.said) == len(CHAT) and list(clip.said) == sorted(clip.said)
    assert clip.said[0] == clip.pops[1] and clip.said[2] == clip.pops[4]  # after their cards
    assert clip.said[1] - clip.said[0] >= waits[0]
    assert clip.frames >= clip.said[-1] + waits[-1]
    quick = Clip(CHAT, cards={0: "Match 1", 2: "Match 2"})
    assert quick.frames < clip.frames and not quick.voiced


def test_a_video_with_a_voice_says_ai_voice_also_without_the_wordmark():
    bare = Style(wordmark=False)
    silent, voiced = Clip(CHAT[:1], bare), Clip(CHAT[:1], bare, voiced=True)
    assert len(voiced.boxes(0)) == len(silent.boxes(0)) + 1
    foot = voiced._foot[1]
    assert SAFE[0] <= foot[0] and foot[2] <= SAFE[2] and foot[3] <= SAFE[3]
    assert voiced.image(0).tobytes() != silent.image(0).tobytes()
    both = Clip(CHAT[:1], voiced=True)._foot[0]
    assert both.width > Clip(CHAT[:1])._foot[0].width  # "AI voice" before "made with"


def test_the_track_is_as_long_as_the_video_and_each_voice_starts_at_its_pop(tmp_path):
    jobs = clip_voice.jobs(CHAT)
    sounds = iter(tiktok_rig.speak([job for job in jobs if job]))
    heard = [next(sounds) if job else None for job in jobs]
    clip = Clip(CHAT, waits=clip_voice.waits(heard), voiced=True)
    lead = 75
    pcm = clip_voice.track(lead + clip.frames, clip.said, heard, lead)
    assert len(pcm) == (lead + clip.frames) * 1470 * 4
    left = np.frombuffer(pcm, "<i2")[::2]
    loud = np.flatnonzero(np.abs(left) > 500)
    start = (lead + clip.said[0] + clip_voice.LEAD) * 1470
    assert abs(int(loud[0]) - start) < 1470  # silent through the hook, then the first line
    second = (lead + clip.said[2] + clip_voice.LEAD) * 1470
    gap = left[start + len(heard[0]) + 441 : second - 441]
    assert len(gap) and np.abs(gap).max() < 500  # nobody talks over anybody
    kit = clip_kit.export(clip, "chaotic", root=tmp_path, opener=tiktok_rig.Encoder,
                          sound=clip_voice.track(clip.frames, clip.said, heard))  # fmt: skip
    assert kit.voiced and tiktok_rig.Encoder.made[-1].with_sound
    # the usual tip (original sound 0 %) would mute the voice
    assert "it is the voice" in kit.sounds_file.read_text(encoding="utf-8")
    silent = clip_kit.export(Clip(CHAT[:1]), "chaotic", root=tmp_path,
                             opener=tiktok_rig.Encoder)  # fmt: skip
    assert not silent.voiced and "0 %" in silent.sounds_file.read_text(encoding="utf-8")


def test_a_short_line_is_read_in_its_speakers_language():
    german = [
        SnapLine("team", "Me", "wie geht es dir heute"),
        SnapLine("team", "Me", "ok"),
        SnapLine("team", "Player 2", "ok"),
        SnapLine("match", "Player 3", "that was a really good game for all of us"),
    ]
    # my own short line is German too; somebody else's stays a guess of its own
    assert [job[2] for job in clip_voice.jobs(german)] == ["de", "de", "en", "en"]
    assert clip_voice.jobs([SnapLine("team", "Me", "ok")])[0][2] == "en"
    assert clip_voice.jobs([SnapLine("match", "Me", "\u25c7"), SnapLine("system", "", "x")]) == [
        None,
        None,
    ]


class Spend:
    def __init__(self, usd=0.0):
        self.usd = usd

    def used(self):
        return self.usd

    def add(self, usd):
        self.usd += usd


class Message:
    def __init__(self, speaker, player=None, flagged=None, hero=None):
        self.speaker_raw, self.player_id, self.flagged, self.hero = speaker, player, flagged, hero


TALK = [SnapLine("team", "Player 1", "hello there"), SnapLine("match", "Player 2", "nice hat"),
        SnapLine("team", "Player 1", "good game all")]  # fmt: skip
WHO = [Message("NoodleBonk", 7), Message("gremlin", 9), Message("NoodleBonk", 7)]


def test_the_voices_are_the_ones_of_read_chat_aloud(tmp_path, monkeypatch):
    """The ticked voices, the same voice for a person as Read chat aloud deals it, and a voice
    picked on the profile wins."""
    from yaptracker import config
    from yaptracker.tiktok_lab import character
    from yaptracker.voice.cast import key_of, own_voice

    config.save_read_aloud_voices([3, 8])
    said = clip_voice.cast(TALK, WHO)
    assert said[0].pc == said[2].pc == character(own_voice(key_of(7, "NoodleBonk"), (3, 8)))
    assert {said[0].pc, said[1].pc} == {character(3), character(8)}  # never one voice for two
    assert all(line.online is None for line in said)
    picked = clip_voice.cast(TALK, WHO, picked={9: 12}.get)
    assert picked[1].pc == character(12) and picked[0].pc == said[0].pc


def test_online_voices_are_asked_only_when_settings_says_so_and_never_for_a_flagged_line():
    from yaptracker import config
    from yaptracker.voice import online

    who = [WHO[0], Message("gremlin", 9, flagged="manual"), WHO[2]]
    said = clip_voice.cast(TALK, who, picked={7: 4}.get, online_on=True)
    model = config.read_aloud_online_model()
    assert said[1].online is None and said[1].words == "nice hat"  # flagged: this PC's voice
    assert said[0].online is None  # a voice of their own, picked on the profile: a PC voice
    nobody = clip_voice.cast(TALK, who, picked={7: 4}.get, online_on=True, pc_ok=False)
    assert nobody[1] is None  # flagged and no PC voice: nobody reads it
    assert nobody[0].online == nobody[2].online and nobody[0].online[0] == model
    assert online.MODELS[model].voice(nobody[0].online[1]) is not None


def test_an_online_line_sends_its_text_and_nothing_else_and_is_counted():
    from test_voice_online import Link, Reply, speech
    from yaptracker.voice import online

    said = clip_voice.cast(TALK, WHO, online_on=True)
    piece = (np.sin(np.arange(2400) / 8) * 8000).astype("<i2").tobytes()
    link = Link([Reply(pieces=(piece,)), Reply(status=500, pieces=()), Reply(pieces=(piece,))])
    spend = Spend()
    heard = clip_voice.ask_online(said, "k", spend, 5.0, speech=speech(link, link, link))
    assert heard[1] is None  # no answer: the PC's voice's line
    # 0.1 s at 24 kHz is 0.1 s at the video's 44.1 kHz
    assert len(heard[0]) == len(heard[2]) == 4410 and float(np.abs(heard[0]).max()) <= 1.0
    bodies = [body for _, path, body, _ in link.sent if path == online.PATH]
    assert [body["input"] for body in bodies] == ["hello there", "nice hat", "good game all"]
    assert all(set(body) <= {"model", "input", "voice", "response_format", "provider"}
               and body["provider"] == online.PROVIDER for body in bodies)  # fmt: skip
    assert not any("Noodle" in str(body) or "gremlin" in str(body) for body in bodies)
    cost = sum(online.cost(said[0].online[0], line.words) for line in said)
    assert abs(spend.usd - cost) < 1e-9  # the refused line was sent too: it is counted


def test_nothing_goes_out_past_the_months_cap_or_once_nobody_waits():
    import pytest

    from test_voice_online import speech

    said = clip_voice.cast(TALK, WHO, online_on=True)
    spend = Spend(5.0)
    assert clip_voice.ask_online(said, "k", spend, 5.0, speech=speech()) == [None] * 3
    assert spend.usd == 5.0
    with pytest.raises(clip_voice.Stopped):
        clip_voice.ask_online(said, "k", Spend(), 5.0, stop=lambda: True, speech=speech())


def test_a_callout_never_goes_online_and_a_line_flagged_meanwhile_neither():
    who = [WHO[0], Message("gremlin", 9, hero="Ana"), WHO[2]]
    said = clip_voice.cast(TALK, who, online_on=True)
    assert said[1].online is None and said[0].online is not None
    later = clip_voice.cast(TALK, WHO, online_on=True, flagged=lambda m: m is WHO[1])
    assert later[1].online is None and later[0].online is not None
    # nobody can tell without the stored lines: nothing goes online
    assert all(line.online is None for line in clip_voice.cast(TALK, online_on=True))


def test_a_line_stored_without_its_player_has_that_players_voice():
    who = [Message("NoodleBonk"), WHO[1], WHO[2]]  # the first one was stored without a player
    said = clip_voice.cast(TALK, who, picked={7: 12}.get, online_on=True, pc_ok=False)
    assert said[0].pc == said[2].pc and said[0].online == said[2].online


def test_after_two_lines_without_an_answer_nothing_more_is_asked_and_an_answer_is_kept():
    from test_voice_online import Link, Reply, speech

    talk = [*TALK, SnapLine("match", "Player 2", "what a day"), TALK[0]]
    said = clip_voice.cast(talk, [*WHO, WHO[1], WHO[0]], online_on=True)
    piece = (np.sin(np.arange(2400) / 8) * 8000).astype("<i2").tobytes()
    link = Link([Reply(pieces=(piece,)), Reply(status=500, pieces=()),
                 Reply(status=500, pieces=())])  # fmt: skip
    spend, kept = Spend(), {}
    heard = clip_voice.ask_online(said, "k", spend, 5.0, speech=speech(link, link, link),
                                  kept=kept)  # fmt: skip
    # the fourth is never asked; the fifth is the first one again: its answer is there
    assert [sound is not None for sound in heard] == [True, False, False, False, True]
    assert len(link.sent) == 3 and len(kept) == 1
    paid = spend.usd
    again = Link([Reply(pieces=(piece,)) for _ in range(3)])
    heard = clip_voice.ask_online(said, "k", spend, 5.0, speech=speech(again, again, again),
                                  kept=kept)  # fmt: skip
    assert all(sound is not None for sound in heard) and len(again.sent) == 3
    assert "hello there" not in [body["input"] for _, _, body, _ in again.sent]  # not twice
    assert spend.usd > paid
