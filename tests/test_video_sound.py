"""A video's sound track (#1064): our own notes and noises, mixed."""

import numpy as np
import pytest

from yaptracker import video_sound as vs


def voice(seconds: float = 1.0) -> np.ndarray:
    t = np.arange(int(seconds * vs.RATE)) / vs.RATE
    return 0.8 * np.sin(2 * np.pi * 220 * t)


@pytest.mark.parametrize("make", [vs.pop, vs.boom, vs.crash, lambda: vs.note(440),
                                  lambda: vs.note(440, 0.6, "pluck"),
                                  lambda: vs.note(220, 2.0, "pad")])  # fmt: skip
def test_every_sound_is_there_and_never_too_loud(make):
    sound = make()
    assert len(sound) > 0 and 0.05 < np.abs(sound).max() <= 1.3
    assert np.array_equal(sound, make()), "the same sound every time"


def test_an_unknown_note_is_refused():
    with pytest.raises(ValueError):
        vs.note(440, 1, "kazoo")


def test_the_track_is_stereo_pcm_of_the_asked_length():
    pcm = vs.Mix(2.0).add(0.5, vs.note(vs.midi(69)), kind="music").pcm()
    assert len(pcm) == 2 * vs.RATE * 4
    both = np.frombuffer(pcm, "<i2").reshape(-1, 2)
    assert np.array_equal(both[:, 0], both[:, 1]) and both.any()


def test_nothing_clips_however_much_is_piled_up():
    mix = vs.Mix(1.5)
    for _ in range(12):
        mix.add(0.1, voice(), kind="voice").add(0.1, vs.boom()).add(
            0, vs.note(220, 1.5, "pad"), kind="music"
        )
    assert np.abs(mix.mixed()).max() <= vs.PEAK + 1e-9


def test_the_music_ducks_under_the_voice_and_comes_back():
    pad = vs.note(330, 4.0, "pad")
    alone = vs.Mix(4.0).add(0, pad, kind="music").mixed()
    mix = vs.Mix(4.0).add(0, pad, kind="music")
    spoken = mix.add(1.0, voice(1.0) * 1e-3, kind="voice").mixed()  # too quiet to be heard itself

    def level(track, start, end):
        return np.abs(track[int(start * vs.RATE) : int(end * vs.RATE)]).mean()

    assert level(spoken, 1.3, 1.7) < 0.6 * level(alone, 1.3, 1.7)
    assert level(spoken, 2.6, 3.2) == pytest.approx(level(alone, 2.6, 3.2), rel=0.02)


def test_the_end_fades_out_and_a_late_sound_is_cut():
    track = vs.Mix(1.0).add(0, voice(1.0), kind="voice").add(0.9, vs.boom()).mixed()
    assert len(track) == vs.RATE and abs(track[-1]) < 1e-3
    assert np.abs(track[-200:]).max() < 0.02 < np.abs(track[: vs.RATE // 2]).max()


def test_a_sound_before_the_start_or_after_the_end_does_no_harm():
    mix = vs.Mix(0.5).add(-1, vs.pop()).add(3, vs.pop())
    assert len(mix.pcm()) == vs.RATE // 2 * 4
    assert vs.Mix(0).pcm() == b"" and vs.Mix(0).loudness() == []


def test_the_mouth_hears_only_the_voice():
    mix = (
        vs.Mix(2.0)
        .add(0, vs.note(220, 2.0, "pad"), kind="music")
        .add(1.0, voice(0.5), kind="voice")
    )
    heard = mix.loudness(30)
    assert len(heard) == 60 and max(heard[:29]) == 0 and min(heard[31:44]) > 0.5
    assert max(heard[46:]) == 0 and max(heard) <= 1


def test_a_voice_made_at_another_rate_keeps_its_length():
    one_second = np.ones(24_000)
    assert len(vs.at_rate(one_second, 24_000)) == vs.RATE
    assert (
        vs.at_rate(one_second, vs.RATE) is not None and len(vs.at_rate(one_second[:0], 24_000)) == 0
    )


@pytest.mark.parametrize("seconds", [0.01, 0.05, 0.1, 0.17, 0.2])
def test_a_very_short_track_with_a_voice_is_mixed_too(seconds):
    mix = vs.Mix(seconds).add(0, voice(seconds), kind="voice").add(0, vs.pop(), kind="music")
    assert len(mix.pcm()) == round(seconds * vs.RATE) * 4


@pytest.mark.parametrize("frames", [123, 245, 246, 247, 490, 600])
def test_the_track_and_the_mouth_are_as_long_as_the_pictures(frames):
    mix = vs.Mix(frames / 30)
    assert len(mix.loudness(30)) == frames and len(mix.pcm()) == frames * 1470 * 4


def test_a_sound_that_starts_before_the_video_is_cut_at_its_start():
    ramp = np.linspace(0.1, 0.5, vs.RATE)  # one second, getting louder
    track = vs.Mix(2.0).add(-0.5, ramp).mixed()
    half = vs.RATE // 2
    assert track[0] == pytest.approx(np.tanh(ramp[half] * 1.1), abs=1e-3), "its second half first"
    assert np.abs(track[half + 10 : half + 2000]).max() == 0, "and nothing after it"
