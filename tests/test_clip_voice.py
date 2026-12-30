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
