"""The TikTok Lab itself (#1064): all off, off means off, what may never be in a video stays
out for every idea at once, a voice always gets its "AI voice", and nothing is made while
Overwatch runs. The ideas here live only in the tests; all chat is made up."""

import json
import threading
import time
from pathlib import Path

import numpy as np
import pytest
from nicegui import ui
from PIL import Image, ImageChops, ImageDraw

import tiktok_rig
from silly_rig import DUO, ME
from yaptracker import clip, config, days, tiktok_lab, video_sound
from yaptracker.clip import SAFE, Frames
from yaptracker.silly import _ai
from yaptracker.tiktok_lab import (
    SLUG,
    Film,
    Idea,
    Plan,
    Say,
    Voice,
    _make,
    _night,
    _state,
    _voice,
    _words,
    _worker,
)  # fmt: skip
from yaptracker.ui import tiktok_lab as tiktok_ui

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src" / "yaptracker" / "tiktok_lab"
TASK = "Say one dry sentence about the talk."

pytestmark = pytest.mark.usefixtures("midday")


class Plain(Frames):
    """A second of one colour: enough of a video for the lab's own tests."""

    def __init__(self, colour="#101425", frames=30):
        self.frames, self._colour = frames, colour

    def _state(self, frame):
        return (frame // 15,)  # it moves twice a second: cheap to "draw"

    def image(self, frame):
        return Image.new("RGB", (clip.WIDTH, clip.HEIGHT), self._colour)


def demo_plan(night, pick):
    lines = night.lines(own=True)
    if len(lines) < 2:
        return None
    says = (
        Say("my Overwatch chat"),
        *(Say(line.text, tiktok_lab.plain(3)) for line in lines[pick:][:2]),
    )

    def film(takes):
        seconds = sum(take.seconds for take in takes) + 1
        mix, at = video_sound.Mix(seconds), 0.5
        mix.add(0, video_sound.note(220, seconds, "pad"), kind="music")
        for take in takes:
            if take.sound is not None:
                mix.add(at, take.sound, kind="voice")
            at += take.seconds
        return Film(Plain(frames=int(seconds * 30)), mix)

    return Plan("my Overwatch chat", "what even happened", says, film, score=len(lines))


def install(monkeypatch, *made: Idea) -> None:
    for module in (tiktok_lab, _state, tiktok_ui):
        monkeypatch.setattr(module, "ideas", lambda: made)


DEMO = Idea("demo", "Demo", "Two of your lines.", demo_plan)


def make(idea, night, tmp_path, **more):
    more.setdefault("speak", tiktok_rig.speak)
    return _make.make(idea, night, root=tmp_path / "drafts", opener=tiktok_rig.Encoder, **more)


# --- the lab's shape ---------------------------------------------------------------------


def test_every_module_is_found_and_is_a_whole_idea():
    names = [f.stem for f in SRC.glob("*.py") if not f.stem.startswith("_")]
    assert sorted(names) == [n for n in tiktok_lab.modules() if not n.startswith("_")]
    found = tiktok_lab.ideas.__wrapped__()
    assert sorted(idea.id for idea in found) == sorted(names)
    for idea in found:
        assert idea.title and idea.hint and idea.nothing and callable(idea.plan)
        if idea.ai:
            assert "sent" in idea.hint.lower() or "ai" in idea.hint.lower(), idea.id


def test_the_build_takes_the_whole_folder_along():
    spec = (ROOT / "packaging" / "yaptracker.spec").read_text(encoding="utf-8")
    assert '"yaptracker.tiktok_lab"' in spec and '"tiktok_lab").glob("*.py")' in spec


def test_no_idea_writes_to_the_database_opens_the_network_or_reads_lines_itself():
    for file in SRC.glob("*.py"):
        code = file.read_text(encoding="utf-8")
        for banned in ("urllib", "http.client", "socket", "requests", "INSERT ", "UPDATE ",
                       "DELETE ", "sqlite3.connect"):  # fmt: skip
            assert banned not in code, f"{file.name}: {banned}"
        if not file.stem.startswith("_"):
            for own_reading in ("chat_messages", "live_messages", "speaker_raw", "players"):
                assert own_reading not in code, f"{file.name} must take its lines from night"


def test_everything_is_off_at_first():
    assert _state.on() == set() and _state.active() == [] and not _state.evening()
    assert _state.sound() == "all" and not tiktok_ui.shown()


def test_the_slug_has_her_own_voice_for_good():
    """Marv and Void, 2026-12-29: the sample's voice stays. Voices 4 and 2, 60/40, pitch
    1.12, speed 0.92, the same seed; nothing of Read chat aloud's settings is in it."""
    assert Voice("Slug", ((4, 0.6), (2, 0.4)), pitch=1.12, speed=0.92, effect="", seed=0) == SLUG


# --- what the voice says -----------------------------------------------------------------


@pytest.mark.parametrize(("typed", "said"), [
    ("helloooo", "hello"), ("hellloooouuuu", "hello"), ("peopleeeeeee", "people"),
    ("haaaaaavvveeee fuuuun", "have fun"), ("goood", "good"), ("yesss", "yes"),
    ("why meeee", "why me"), ("all good", "all good"), ("wellll", "well"),
])  # fmt: skip
def test_stretched_words_are_said_normally(typed, said):
    assert _words.unstretched(typed) == said


def test_the_voice_gets_read_chat_alouds_words():
    assert _words.spoken("gg helloooo :3") == "good game hello"
    assert _words.spoken("(╯°□°)╯︵ ┻━┻") == ""


class Speaker:
    rate = 22_050

    def __init__(self):
        self.asked = []

    def say(self, text, lang, voice, speed, steps, seed, character=None):
        self.asked.append((text, lang, speed, seed, character))
        return (np.sin(np.arange(self.rate) / 9) * 0.3).astype(np.float32)


def test_a_video_voice_is_made_as_its_numbers_say():
    speaker = Speaker()
    sound = _voice.voiced(speaker, "dear diary.", SLUG)
    text, lang, speed, seed, character = speaker.asked[0]
    assert (text, lang, speed, seed) == ("dear diary.", "en", 1.0, 0)
    assert (character.mix, character.pitch, character.speed) == (SLUG.mix, 1.12, 0.92)
    assert abs(len(sound) - 44_100) < 8000 and np.abs(sound).max() == pytest.approx(_voice.LEVEL)


def test_no_voice_on_this_pc_or_a_failed_one_means_none(tmp_path):
    jobs = [("hello", SLUG, "en")]
    assert _voice.make(jobs, folder=tmp_path / "nothing here") is None
    assert _voice.make([], folder=tmp_path) == []


def test_a_voice_that_fails_or_answers_short_is_no_voice(tmp_path, monkeypatch):
    from yaptracker.voice import model

    monkeypatch.setattr(model, "installed", lambda folder=None: True)

    def broken(folder, jobs, timeout):
        raise OSError("it fell over")

    jobs = [("hello", SLUG, "en"), ("you", SLUG, "en")]
    assert _voice.make(jobs, folder=tmp_path, run=broken) is None
    assert _voice.make(jobs, folder=tmp_path, run=lambda *a: [np.ones(3)]) is None
    assert len(_voice.make(jobs, folder=tmp_path, run=lambda *a: [np.ones(3), None])) == 2


# --- the evening, read-only --------------------------------------------------------------


def test_the_evening_leaves_out_what_may_never_be_in_a_video(rig):
    night = tiktok_rig.evening(rig)
    assert len(night.matches) == 4 and night.matches[0].map == "Ilios"
    said = "\n".join(line.text for line in [*night.lines(), *night.wheel()])
    for bad in tiktok_rig.FORBIDDEN:
        assert bad not in said
    for name in tiktok_rig.NAMES:
        assert name.lower() not in said.lower()
    assert {line.who for line in night.lines()} == {"me", "my duo", "somebody"}
    assert all(line.own for line in night.lines(own=True)) and len(night.lines(own=True)) == 12
    assert [line.text for line in night.wheel()] == ["Group up with me!"] * 4
    assert not hasattr(night.matches[0], "outcome"), "a video never shows a result"


def test_somebody_keeps_one_number_for_the_evening_and_never_a_name(rig):
    night = tiktok_rig.evening(rig, 2)
    others = [line for line in night.lines() if not line.own]
    assert {line.speaker for line in others} == {2}
    assert [line.speaker for line in night.lines(own=True)][:2] == [0, 1]


def test_another_evening_has_its_own_lines_and_the_days_are_listed(rig):
    night = tiktok_rig.evening(rig, 1)
    assert _night.evenings() == [night.day]
    assert _night.Night("2001-01-01").lines() == [] and _night.Night("2001-01-01").matches == []


def test_quiet_means_no_line_at_all_and_no_hole_in_the_recording(rig):
    night = tiktok_rig.evening(rig, 1)
    duck = next(line for line in night.lines() if "duck" in line.text)
    quack = next(line for line in night.lines() if line.text == "quack")
    assert night.quiet(duck.ts, quack.ts)
    shown = night.lines()
    hidden = next(a for a, b in zip(shown, shown[1:], strict=False) if b.ts - a.ts > 25)
    after = shown[shown.index(hidden) + 1]
    assert not night.quiet(hidden.ts, after.ts), "a line the videos never show was typed there"
    rig.store.close_gap(rig.store.open_gap(duck.ts + 10, "paused"), duck.ts + 20)
    assert not night.quiet(duck.ts, quack.ts), "the recording has a hole there"


def test_only_own_and_duo_lines_can_be_handed_to_the_ai(rig):
    night = tiktok_rig.evening(rig, 1)
    sent = night.sendable(night.lines())
    assert [line.who for line in sent] == ["you", "crew", "you"]
    assert all(isinstance(line, _ai.OwnLine) for line in sent)


def test_the_ai_door_knows_a_tiktok_idea_and_checks_it_as_any_other(rig, monkeypatch):
    import sys
    import types

    module = types.ModuleType("yaptracker.tiktok_lab.demo")
    module.TASK = TASK
    monkeypatch.setitem(sys.modules, "yaptracker.tiktok_lab.demo", module)
    assert _ai.check("tiktok.demo", TASK, {"minutes": 9, "map": "Ilios"}, []) == {
        "minutes": 9, "map": "Ilios"}  # fmt: skip
    with pytest.raises(ValueError):
        _ai.check("tiktok.demo", "a task made up while running", {}, [])
    with pytest.raises(ValueError):
        _ai.check("tiktok.demo", TASK, {"name": "somebody"}, [])
    with pytest.raises(ValueError):
        _ai.check("tiktok.demo", TASK, {}, [_ai.OtherLine("other 1", "hi")])


# --- making a draft ----------------------------------------------------------------------


def test_a_draft_has_video_sound_cover_and_caption_and_stays_in_data(rig, tmp_path):
    night = tiktok_rig.evening(rig)
    draft = make(DEMO, night, tmp_path)
    encoder = tiktok_rig.Encoder.made[-1]
    assert draft.video.is_file() and draft.cover.is_file() and draft.voiced and draft.sound
    assert encoder.with_sound and encoder.heard == encoder.frames * 1470 * 4
    assert draft.seconds == pytest.approx(encoder.frames / 30, abs=0.1) and draft.day == night.day
    assert "what even happened" in draft.caption and "#overwatch" in draft.caption
    assert Path(draft.folder).parent == tmp_path / "drafts"
    assert Path(draft.folder).name.endswith("_demo")
    assert _make.drafts(tmp_path / "drafts") == [draft]


def a_logo(colour: str = "#ffb000") -> Image.Image:
    """A made-up mark: nobody's logo."""
    out = Image.new("RGBA", (440, 230), (0, 0, 0, 0))
    ImageDraw.Draw(out).ellipse((120, 15, 320, 215), fill=colour)
    return out


def test_with_a_logo_the_video_opens_on_a_card_with_it_and_the_hook(rig, tmp_path):
    """#1109: the user's own logo, big, from the first frame; then the idea as it is."""
    night = tiktok_rig.evening(rig)
    plain = make(DEMO, night, tmp_path)
    frames, heard = tiktok_rig.Encoder.made[-1].frames, tiktok_rig.Encoder.made[-1].heard
    draft = make(DEMO, night, tmp_path, logos=(a_logo(), None))
    encoder = tiktok_rig.Encoder.made[-1]
    assert encoder.frames == frames + _make.LEAD and draft.seconds > plain.seconds + 1
    assert encoder.heard == heard + _make.LEAD * 1470 * 4, "sound and pictures stay together"
    inner = Plain()
    opened = _make.Opened(inner, "my Overwatch chat as a film", (a_logo(), None))
    first, later = opened.image(0).convert("RGB"), opened.image(_make.LEAD - 1).convert("RGB")
    box = ImageChops.difference(first, opened._ground).getbbox()
    assert SAFE[0] <= box[0] and box[2] <= SAFE[2] and SAFE[1] <= box[1] and box[3] <= SAFE[3] - 60
    orange = sum(1 for _, c in first.crop(opened._box).getcolors(99999) if c == (255, 176, 0))
    assert orange, "the logo is there on the very first frame"
    assert first.tobytes() != later.tobytes(), "it lands and breathes: never frozen"
    assert opened.image(_make.LEAD).tobytes() == inner.image(0).tobytes()
    assert opened._state(_make.LEAD) == inner._state(0) and opened.frames == inner.frames + 36
    assert opened.cover().tobytes() == inner.cover().tobytes()


def test_the_logo_and_its_hook_stand_on_the_middle_of_the_picture():
    """Marv, 2026-12-30: "the logo is never centered. its always off to the left". The safe
    zone's middle is 40 px left of the picture's (room for TikTok's buttons)."""
    opened = _make.Opened(Plain(), "my Overwatch chat as a film, a very long one", (a_logo(), None))
    left, _, right, _ = opened._box
    assert abs((left + right) / 2 - clip.WIDTH / 2) <= 1
    settled = opened.image(_make.LEAD - 1).convert("RGB")
    drawn = ImageChops.difference(settled, opened._ground).getbbox()
    assert abs((drawn[0] + drawn[2]) / 2 - clip.WIDTH / 2) <= 12, "logo and hook, both"
    assert SAFE[0] <= drawn[0] and drawn[2] <= SAFE[2], "and still inside the safe zone"


def test_the_footer_has_the_words_and_never_a_logo(rig, tmp_path):
    """A small logo beside the words was never in the middle: the opening card has it."""
    night = tiktok_rig.evening(rig)
    make(DEMO, night, tmp_path, logos=(a_logo(), None))
    with_logo = tiktok_rig.Encoder.made[-1]
    make(DEMO, night, tmp_path)
    without = tiktok_rig.Encoder.made[-1]
    assert with_logo.frames == without.frames + _make.LEAD
    footed = _make.Footed(Plain(), voiced=True)
    row = footed.image(0).crop((SAFE[0], SAFE[3] - 70, SAFE[2], SAFE[3]))
    assert (255, 176, 0) not in {colour for _, colour in row.getcolors(99999)}
    plain = _make.Footed(Plain(), voiced=False, credit=False)
    assert plain.words == "" and plain.image(0).tobytes() == Plain().image(0).tobytes()
    left, _, right, _ = footed.box()
    assert abs((left + right) / 2 - clip.WIDTH / 2) <= 1, "in the middle of the picture"


def test_the_logo_is_the_users_own_file_and_its_switch_is_yappeds(rig):
    from yaptracker import video_art

    assert _make.own_logos() == (None, None), "no file: no logo, the videos as before"
    a_logo().save(video_art.ensure() / "logo.png")
    logo, dark = _make.own_logos()
    assert logo is not None and dark is None
    config.save_clip_choices({"logo": False})
    assert _make.own_logos() == (None, None)


def test_the_footer_says_ai_voice_whenever_a_voice_sounds():
    plain = Plain()
    assert _make.Footed(plain, voiced=True, credit=True).words == "AI voice · made with YapTracker"
    assert _make.Footed(plain, voiced=True, credit=False).words == "AI voice"
    assert _make.Footed(plain, voiced=False, credit=True).words == "made with YapTracker"
    footed = _make.Footed(plain, voiced=True, credit=False)
    box = footed.box()
    assert SAFE[0] <= box[0] and box[2] <= SAFE[2] and SAFE[1] <= box[1] and box[3] <= SAFE[3]
    assert footed.image(0).crop(box).getcolors() != plain.image(0).crop(box).getcolors()
    light = _make.Footed(Plain("#f6eedb"), voiced=True).image(0).crop(box)
    assert min(c[1] for c in light.getcolors(9999))[0] < 90, "dark letters on a light ground"


def test_with_the_yaptracker_line_off_ai_voice_still_shows(rig, tmp_path, monkeypatch):
    config.save_clip_choices({"wordmark": False})
    asked = []
    real = _make.Footed

    def footed(inner, voiced, credit=True, stop=None, **more):
        asked.append((voiced, credit))
        return real(inner, voiced, credit, stop)

    monkeypatch.setattr(_make, "Footed", footed)
    make(DEMO, tiktok_rig.evening(rig), tmp_path)
    assert asked == [(True, False)]


@pytest.mark.parametrize(("sound", "speak", "voiced", "has_sound"), [
    ("all", tiktok_rig.speak, True, True), ("voice", tiktok_rig.speak, True, True),
    ("none", tiktok_rig.speak, False, False), ("all", tiktok_rig.mute, False, True),
])  # fmt: skip
def test_sound_choices_and_a_pc_without_the_voice(rig, tmp_path, sound, speak, voiced, has_sound):
    draft = make(DEMO, tiktok_rig.evening(rig), tmp_path, sound=sound, speak=speak)
    encoder = tiktok_rig.Encoder.made[-1]
    assert (draft.voiced, draft.sound, encoder.with_sound) == (voiced, has_sound, has_sound)
    assert draft.seconds > 2, "without a voice every line still gets its time"


def test_voice_only_leaves_the_music_out(rig):
    plan = demo_plan(tiktok_rig.evening(rig), 0)
    mix = plan.film(_make.takes(plan, "all", tiktok_rig.mute)).mix
    assert any(mix.pcm()) and not any(mix.pcm(("voice",)))


def test_nothing_tonight_is_no_draft_and_a_failed_video_leaves_nothing(rig, tmp_path):
    assert make(DEMO, _night.Night("2001-01-01"), tmp_path) is None

    def broken(*args, **more):
        raise OSError("disk full")

    with pytest.raises(_make.VideoUnavailable):
        _make.make(DEMO, tiktok_rig.evening(rig), root=tmp_path / "drafts", opener=broken,
                   speak=tiktok_rig.speak)  # fmt: skip
    assert list((tmp_path / "drafts").glob("*")) == []


def test_only_the_last_thirty_drafts_stay(rig, tmp_path):
    """Marv, 2026-12-30 (#1125): "keep at least 30 previews" (10 until then)."""
    night = tiktok_rig.evening(rig)
    for n in range(32):
        make(DEMO, night, tmp_path, now=1_800_000_000 + n * 60)
    kept = _make.drafts(tmp_path / "drafts")
    assert len(kept) == 30 and kept[0].made_at == 1_800_000_000 + 31 * 60
    assert len(list((tmp_path / "drafts").iterdir())) == 30
    assert f"The last {_make.KEEP} stay" in tiktok_ui.EVENING  # the hint says the same


def test_the_same_lines_with_other_names_take_the_old_drafts_place(rig, tmp_path):
    """Trying the Names choices must not fill the kept drafts with look-alikes (#1127)."""
    hidden = tiktok_rig.evening(rig)
    named = _night.Night(hidden.day, names="names")
    first = make(DEMO, hidden, tmp_path, now=1_800_000_000)
    other = make(DEMO, hidden, tmp_path, pick=1, now=1_800_000_060)
    again = make(DEMO, named, tmp_path, now=1_800_000_120)
    assert again.names == "names" and not Path(first.folder).exists()
    assert _make.drafts(tmp_path / "drafts") == [again, other], "other lines stay"


def test_a_card_says_what_its_idea_is_and_what_a_preview_has(rig, tmp_path):
    """A card with no draft says what the video will be (not six times the same sentence),
    and a preview says how long it is and what sounds in it."""
    for idea in tiktok_lab.ideas():
        said = tiktok_ui.what(idea)
        assert said.endswith(".") and 20 < len(said) < 100 and "sent" not in said, idea.id
    night = tiktok_rig.evening(rig)
    assert tiktok_ui.about(make(DEMO, night, tmp_path)).endswith(" s \u00b7 with a voice")
    quiet = make(DEMO, night, tmp_path, pick=1, sound="none")
    assert tiktok_ui.about(quiet).endswith(" s \u00b7 no sound")
    named = make(DEMO, _night.Night(night.day, names="heroes"), tmp_path, pick=2, sound="none")
    assert tiktok_ui.about(named).endswith("no sound \u00b7 with hero names")


def test_posting_copies_into_videos_with_a_folder_name_without_chat(rig, tmp_path):
    draft = make(DEMO, tiktok_rig.evening(rig), tmp_path)
    kit = _make.post(draft, root=tmp_path / "Videos", now=1_800_000_000)
    assert kit.video.read_bytes() == draft.video.read_bytes() and kit.cover.is_file()
    assert kit.caption_file.read_text(encoding="utf-8") == draft.caption == kit.caption
    assert kit.sounds_file.is_file() and draft.video.is_file(), "the draft stays"
    assert kit.folder.name.startswith("2027-") and kit.folder.name.split("_")[1].startswith("demo")


# --- every real idea, checked at once ----------------------------------------------------


@pytest.mark.parametrize("idea", tiktok_lab.ideas.__wrapped__(), ids=lambda idea: idea.id)
def test_no_idea_lets_a_name_or_a_forbidden_line_into_a_video(idea, rig, tmp_path):
    """Picture, sound, caption, folder and file name, for every pick, with made-up names."""
    night = tiktok_rig.evening(rig, 5)
    tiktok_rig.seed(idea, night)
    planned = 0
    for pick in range(4):
        plan = idea.plan(night, pick)
        if plan is None:
            continue
        planned += 1
        said = tiktok_rig.everything_said(plan)
        for bad in tiktok_rig.FORBIDDEN:
            assert bad not in said, (idea.id, pick)
        for name in tiktok_rig.NAMES:
            assert name.lower() not in said.lower(), (idea.id, pick, name)
        assert "overwatch" in plan.hook.lower() and plan.caption.strip()
        for word in ("victory", "defeat", " won", " lost"):
            assert word not in said.lower(), "never a result"
    assert planned, f"{idea.id} had nothing to say about a full evening"
    draft = make(idea, night, tmp_path)
    assert draft is not None and 8 <= draft.seconds <= 26, draft.seconds
    for name in tiktok_rig.NAMES:
        assert name.lower() not in (draft.caption + draft.folder).lower()
    assert make(idea, _night.Night("2001-01-01"), tmp_path) is None, "an empty evening"


@pytest.mark.parametrize("idea", tiktok_lab.ideas.__wrapped__(), ids=lambda idea: idea.id)
def test_every_idea_draws_its_hook_in_the_middle_of_the_picture(idea, rig):
    """Marv, 2026-12-30: "the headlines are still off the center. they should be centered
    like the logo". The hook as the idea draws it, against the same frame without it."""
    from yaptracker.tiktok_lab import _draw

    assert _draw.MIDDLE == clip.WIDTH // 2 and SAFE[2] >= _draw.MIDDLE + _draw.ROOM // 2
    night = tiktok_rig.evening(rig, 5)
    tiktok_rig.seed(idea, night)
    plan = idea.plan(night, 0)
    frames = plan.film(_make.takes(plan, "none", None)).frames
    first = frames.image(0).convert("RGB")
    real_title = _draw.title
    try:
        _draw.title = lambda text, size, colour, room=_draw.ROOM: Image.new("RGBA", (1, 1))
        bare = idea.plan(night, 0)
        without = bare.film(_make.takes(bare, "none", None)).frames.image(0).convert("RGB")
    finally:
        _draw.title = real_title
    drawn = ImageChops.difference(first, without).getbbox()
    assert drawn is not None, "the hook is on the first frame"
    assert abs((drawn[0] + drawn[2]) / 2 - clip.WIDTH / 2) <= 16, (idea.id, drawn)
    assert drawn[2] <= SAFE[2], "and it leaves TikTok's buttons alone"


@pytest.mark.parametrize("idea", tiktok_lab.ideas.__wrapped__(), ids=lambda idea: idea.id)
def test_every_idea_draws_its_hook_on_the_first_frame_inside_the_safe_zone(idea, rig):
    night = tiktok_rig.evening(rig, 5)
    tiktok_rig.seed(idea, night)
    plan = idea.plan(night, 0)
    film = plan.film(_make.takes(plan, "all", tiktok_rig.speak))
    assert film.mix is not None and abs(film.mix.seconds - film.frames.seconds) < 0.5
    frames = film.frames
    first, ground = frames.image(0).convert("RGB"), frames.image(0).convert("RGB").getpixel((5, 5))
    inked = [xy for xy in ((x, y) for x in range(60, 1000, 20) for y in range(200, 800, 10))
             if first.getpixel(xy) != ground]  # fmt: skip
    assert len(inked) > 30, "the first frame already shows the hook"
    for frame in (0, frames.frames // 3, frames.frames // 2, frames.frames - 1):
        picture = frames.image(frame)
        assert picture.size == (clip.WIDTH, clip.HEIGHT)
    assert frames._state(10) != frames._state(11) or frames._state(40) != frames._state(41), (
        "something always moves a little"
    )


# --- the worker --------------------------------------------------------------------------


def INLINE(work, job):  # a job made right inside `step`, for the tests that count steps
    work(job)


def worker_for(tmp_path, runs, clock=time.time):
    def made(idea, night, pick, sound, stop=None):
        return _make.make(idea, night, pick, sound, root=tmp_path / "drafts",
                          speak=tiktok_rig.speak, opener=tiktok_rig.Encoder, stop=stop)  # fmt: skip

    return _worker.Worker(runs=runs, clock=clock, make=made, tick_s=0.01, spawn=INLINE)


def test_all_off_means_no_thread_and_nothing_to_wait_for(rig, monkeypatch, tmp_path):
    install(monkeypatch, DEMO)
    worker = worker_for(tmp_path, lambda: False)
    worker.sync()
    assert worker._thread is None
    _state.switch_evening(True)  # the evening switch alone, with no idea on, starts nothing
    worker.sync()
    assert worker._thread is None
    _state.switch("demo", True)
    worker.sync()
    assert worker._thread is not None and worker._thread.is_alive()
    thread = worker._thread
    _state.all_off()
    worker._wake.set()
    thread.join(5)
    assert not thread.is_alive() and worker._thread is None and not _state.evening()


def test_a_click_during_a_game_waits_and_is_made_after_it(rig, monkeypatch, tmp_path):
    install(monkeypatch, DEMO)
    _state.switch("demo", True)
    night, game = tiktok_rig.evening(rig), {"runs": True}
    worker = worker_for(tmp_path, lambda: game["runs"])
    monkeypatch.setattr(worker, "sync", lambda: None)  # stepped by hand here
    assert worker.ask("demo", night.day, 0, "all") == _worker.AFTER_GAME and worker.busy("demo")
    worker.step()
    assert _make.drafts(tmp_path / "drafts") == [], "nothing is made while Overwatch runs"
    game["runs"] = False
    worker.step()
    assert len(_make.drafts(tmp_path / "drafts")) == 1 and not worker.busy("demo")
    assert worker.done == 1 and worker.unseen == 0, "you asked for it: no count on the tab"
    assert worker.ask("demo", night.day, 1, "none") == _worker.MAKING


def test_an_idea_that_crashes_is_switched_off_and_says_so(rig, monkeypatch, tmp_path):
    def crash(night, pick):
        raise RuntimeError("oops")

    install(monkeypatch, Idea("boom", "Boom", "Crashes.", crash), DEMO)
    _state.switch("boom", True)
    _state.switch("demo", True)
    worker = worker_for(tmp_path, lambda: False)
    monkeypatch.setattr(worker, "sync", lambda: None)
    day = tiktok_rig.evening(rig).day
    worker.ask("boom", day, 0, "all")
    worker.step()
    assert _state.on() == {"demo"} and _state.crashed_ids() == {"boom"}
    assert worker.notes[("boom", day)] == _state.CRASHED
    _state.switch("boom", True)
    assert _state.crashed_ids() == set(), "switching it on again takes the note away"


def test_nothing_tonight_says_the_ideas_own_words(rig, monkeypatch, tmp_path):
    quiet = Idea("quiet", "Quiet", "Never has anything.", lambda night, pick: None,
                 nothing="she has written nothing tonight")  # fmt: skip
    install(monkeypatch, quiet)
    _state.switch("quiet", True)
    worker = worker_for(tmp_path, lambda: False)
    monkeypatch.setattr(worker, "sync", lambda: None)
    day = tiktok_rig.evening(rig).day
    worker.ask("quiet", day, 0, "all")
    worker.step()
    assert worker.notes[("quiet", day)] == "she has written nothing tonight"


def _wait(done, why=""):
    deadline = time.monotonic() + 20
    while not done() and time.monotonic() < deadline:
        time.sleep(0.01)
    assert done(), why


def test_each_day_has_its_own_state_and_two_videos_are_made_at_once(rig, monkeypatch):
    """#1111: a card of another day is free while one day's video is made; the third waits."""
    install(monkeypatch, DEMO)
    _state.switch(DEMO.id, True)
    go, begun, made = threading.Event(), [], []

    def slow(idea, night, pick, sound, stop=None):
        begun.append((night.day, pick))
        assert go.wait(20)
        made.append((night.day, pick))
        return None

    worker = _worker.Worker(runs=lambda: False, make=slow, tick_s=0.01)
    assert worker.ask(DEMO.id, "2001-01-01", 0, "all") == _worker.MAKING
    _wait(lambda: begun == [("2001-01-01", 0)], "the first is being made")
    # The click of the bug report: another day, while the first video is still being made.
    assert worker.ask(DEMO.id, "2001-01-02", 0, "all") == _worker.MAKING
    _wait(lambda: len(begun) == 2, "it begins at once, beside the first")
    assert worker.ask(DEMO.id, "2001-01-03", 0, "all") == _worker.WAITING
    assert worker.ask(DEMO.id, "2001-01-01", 1, "all") == _worker.MAKING, "its card is busy"
    assert worker.busy(DEMO.id, "2001-01-01") and not worker.busy(DEMO.id, "2001-01-09")
    assert (DEMO.id, "2001-01-09") not in worker.notes, "another day's card says nothing"
    time.sleep(0.1)  # many looks of the worker later: still two, and no card twice
    assert sorted(begun) == [("2001-01-01", 0), ("2001-01-02", 0)]
    assert worker.notes[(DEMO.id, "2001-01-03")] == _worker.WAITING
    go.set()
    _wait(lambda: len(made) == 4 and not worker.busy(DEMO.id))
    assert sorted(made) == [("2001-01-01", 0), ("2001-01-01", 1), ("2001-01-02", 0),
                            ("2001-01-03", 0)]  # fmt: skip
    assert worker.done == 4
    worker.stop()


def test_a_video_overwatch_stopped_on_a_helper_is_made_once_the_game_is_closed(rig, monkeypatch):
    install(monkeypatch, DEMO)
    _state.switch(DEMO.id, True)
    game, tries = {"runs": False}, []

    def make(idea, night, pick, sound, stop=None):
        tries.append(night.day)
        if len(tries) == 1:
            game["runs"] = True
            raise _make.Stopped("Overwatch started")
        return None

    worker = _worker.Worker(runs=lambda: game["runs"], make=make, tick_s=0.01)
    worker.ask(DEMO.id, "2001-01-01", 0, "all")
    _wait(lambda: worker.notes.get((DEMO.id, "2001-01-01")) == _worker.AFTER_GAME)
    time.sleep(0.1)
    assert len(tries) == 1 and worker.busy(DEMO.id, "2001-01-01"), "it waits for the game"
    game["runs"] = False
    _wait(lambda: len(tries) == 2 and not worker.busy(DEMO.id), "nobody had to click again")
    worker.stop()


def test_two_ideas_crashing_at_once_are_both_switched_off(rig, monkeypatch):
    names = [f"idea{n}" for n in range(8)]
    install(monkeypatch, *(Idea(name, name, "A hint.", demo_plan) for name in names))
    for name in names:
        _state.switch(name, True)
    start = threading.Barrier(len(names))

    def crash(name):
        start.wait(20)
        _state.switch(name, False, crashed=True)

    threads = [threading.Thread(target=crash, args=(name,)) for name in names]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(20)
    assert _state.on() == set() and _state.crashed_ids() == set(names)


def test_the_evenings_draft_comes_five_minutes_after_overwatch_closed(rig, monkeypatch, tmp_path):
    def less(night, pick):
        plan = demo_plan(night, pick)
        return plan and Plan(plan.hook, plan.caption, plan.says, plan.film, score=1)

    other = Idea("other", "Other", "The same, with less to say.", less)
    install(monkeypatch, DEMO, other)
    for idea in ("demo", "other"):
        _state.switch(idea, True)
    tiktok_rig.evening(rig)
    game, now = {"runs": True}, {"t": time.time()}
    worker = worker_for(tmp_path, lambda: game["runs"], lambda: now["t"])
    root = tmp_path / "drafts"
    worker.step()
    game["runs"] = False
    worker.step()
    assert _make.drafts(root) == [], "the switch is off: no draft by itself"
    _state.switch_evening(True)
    game["runs"] = True
    worker.step()
    game["runs"] = False
    worker.step()
    now["t"] += 299
    worker.step()
    assert _make.drafts(root) == []
    now["t"] += 2
    worker.step()
    made = _make.drafts(root)
    assert [d.idea for d in made] == ["demo"] and worker.unseen == 1, "the best material"
    now["t"] += 4000
    worker.step()
    assert len(_make.drafts(root)) == 1, "one draft an evening, not one every five minutes"
    game["runs"] = True  # the next evening
    worker.step()
    game["runs"] = False
    worker.step()
    now["t"] += 301
    worker.step()
    assert [d.idea for d in _make.drafts(root)][0] == "other", "not the same idea twice in a row"
    worker.seen()
    assert worker.unseen == 0


def test_the_evenings_draft_needs_an_evening(rig, monkeypatch, tmp_path):
    install(monkeypatch, DEMO)
    _state.switch("demo", True)
    _state.switch_evening(True)
    worker = worker_for(tmp_path, lambda: False)
    assert worker.evening_draft() is None
    for _ in range(3):
        worker.step()
    assert _make.drafts(tmp_path / "drafts") == [], "Overwatch was never open: nothing is made"


# --- Settings and the tab ----------------------------------------------------------------


def _found(user, marker: str) -> bool:
    try:
        return bool(user.find(marker=marker).elements)
    except AssertionError:
        return False


async def _until(check, tries=60):
    import asyncio

    for _ in range(tries):
        if check():
            return
        await asyncio.sleep(0.1)
    assert check()


def words(user) -> str:
    return " ".join(e.text for e in user.find(ui.label).elements if e.text)


async def test_the_card_has_a_switch_per_idea_and_the_tab_follows_it(rig, monkeypatch):
    install(monkeypatch, DEMO)
    async with rig.live() as user:
        assert not _found(user, "nav-tiktok")
        user.find(marker="nav-settings").click()
        await user.should_see("TikTok Lab")
        await user.should_see("Two of your lines.")
        await user.should_see("Draft after the evening")
        assert "tiktok-lab" in tiktok_ui.EVENING and "Videos folder" in tiktok_ui.EVENING
        await user.should_see(marker="tiktok-no-voice")
        user.find(marker="tiktok-switch-demo").click()
        await _until(lambda: _found(user, "nav-tiktok"))
        assert _state.on() == {"demo"}
        user.find(marker="tiktok-evening").click()
        await _until(_state.evening)
        user.find(marker="tiktok-all-off").click()
        await _until(lambda: not _found(user, "nav-tiktok"))
        assert _state.on() == set() and not _state.evening()


async def test_the_logo_switch_is_there_only_with_a_logo_file(rig, monkeypatch, tmp_path):
    from yaptracker import video_art

    install(monkeypatch, DEMO)
    _state.switch("demo", True)
    monkeypatch.setattr(_make, "drafts_dir", lambda: tmp_path / "drafts")
    monkeypatch.setattr(tiktok_ui, "_served", [False])
    async with rig.live() as user:
        user.find(marker="nav-tiktok").click()
        await user.should_see("Preview")
        assert not _found(user, "tiktok-logo")
    a_logo().save(video_art.ensure() / "logo.png")
    async with rig.live() as user:
        user.find(marker="nav-tiktok").click()
        await user.should_see("Logo")
        await user.should_see("The same switch as in YAPPED.")
        user.find(marker="tiktok-logo").click()
        await _until(lambda: config.clip_choices().get("logo") is False)


async def test_a_card_says_making_it_only_for_its_own_day(rig, monkeypatch, tmp_path):
    install(monkeypatch, DEMO)
    _state.switch("demo", True)
    rig.start("Ilios", ago=2 * 86400)  # an older evening to switch to
    rig.say(ME, "hello", ago=2 * 86400 - 10)
    rig.end(ago=2 * 86400 - 600)
    older = days.day_of(rig.tracker.match_started_at)
    night = tiktok_rig.evening(rig)
    monkeypatch.setattr(_make, "drafts_dir", lambda: tmp_path / "drafts")
    monkeypatch.setattr(tiktok_ui, "_served", [False])
    monkeypatch.setitem(tiktok_ui.worker.notes, ("demo", night.day), _worker.MAKING)
    async with rig.live() as user:
        user.find(marker="nav-tiktok").click()
        await user.should_see("Making it…")
        user.find(marker=f"tiktok-day-{older}").click()
        await user.should_see(tiktok_ui.what(DEMO))  # no draft: the card says what it is
        await user.should_not_see("Making it…")
        user.find(marker=f"tiktok-day-{night.day}").click()
        await user.should_see("Making it…")


async def test_the_tab_previews_makes_and_reminds_of_the_ai_label(rig, monkeypatch, tmp_path):
    install(monkeypatch, DEMO)
    _state.switch("demo", True)
    night = tiktok_rig.evening(rig)
    monkeypatch.setattr(_make, "drafts_dir", lambda: tmp_path / "drafts")
    monkeypatch.setattr(tiktok_ui, "_served", [False])
    asked = []
    monkeypatch.setattr(tiktok_ui.worker, "ask", lambda *job: asked.append(job) or "Making it…")
    posted, real_post = [], _make.post

    def post(draft):
        posted.append(draft)
        return real_post(draft, root=tmp_path / "Videos")

    monkeypatch.setattr(_make, "post", post)
    async with rig.live() as user:
        user.find(marker="nav-tiktok").click()
        await user.should_see("Preview")
        await user.should_see("Tonight")
        await user.should_see("Voice and music")
        user.find(marker="tiktok-preview-demo").click()
        await user.should_see("Making it…")
        assert asked == [("demo", night.day, 0, "all", "hidden")]
        user.find(marker="tiktok-sound-none").click()
        await _until(lambda: _state.sound() == "none")
        user.find(marker="tiktok-names-names").click()
        await _until(lambda: _state.names() == "names")
        make(DEMO, night, tmp_path)  # the worker's job, done
        tiktok_ui.worker.done += 1
        await user.should_see("Another one", retries=40)
        await user.should_see(marker="tiktok-video-demo")
        await user.should_see("Drafts")
        user.find(marker="tiktok-another-demo").click()
        await _until(lambda: len(asked) == 2)
        assert asked[1] == ("demo", night.day, 1, "none", "names")
        # another Names choice makes the preview in view again, with the lines last asked
        # for: "Another one" (pick 1) may be on its way (#1127)
        user.find(marker="tiktok-names-heroes").click()
        await _until(lambda: len(asked) == 3)
        assert asked[2] == ("demo", night.day, 1, "none", "heroes")
        await user.should_see("Making it…")
        user.find(marker="tiktok-names-names").click()
        await _until(lambda: len(asked) == 4)
        assert asked[3] == ("demo", night.day, 1, "none", "names")
        user.find(marker="tiktok-names-hidden").click()  # as the preview is: nothing to make
        await _until(lambda: _state.names() == "hidden")
        assert len(asked) == 4
        # one on its way was asked for with another choice, maybe: it is asked for again
        monkeypatch.setattr(tiktok_ui.worker, "busy", lambda idea, day=None: True)
        user.find(marker="tiktok-names-heroes").click()
        await _until(lambda: len(asked) == 5)
        user.find(marker="tiktok-names-hidden").click()
        await _until(lambda: len(asked) == 6)
        assert asked[5] == ("demo", night.day, 1, "none", "hidden")
        user.find(marker="tiktok-make-demo").click()
        await user.should_see("Your clip is ready", retries=40)
        await user.should_see(tiktok_ui.AI_LABEL)
        assert len(posted) == 1 and (tmp_path / "Videos").is_dir()


async def test_a_draft_made_by_itself_is_counted_on_the_tab(rig, monkeypatch):
    install(monkeypatch, DEMO)
    _state.switch("demo", True)
    monkeypatch.setattr(tiktok_ui.worker, "unseen", 2)
    async with rig.live() as user:
        await _until(lambda: _found(user, "tiktok-count"))
        await _until(lambda: "2" in words(user))
        user.find(marker="nav-tiktok").click()
        await _until(lambda: tiktok_ui.worker.unseen == 0)


def test_the_hints_are_plain(monkeypatch):
    from test_hint_texts import problems

    for text in (tiktok_ui.INTRO, tiktok_ui.EVENING, tiktok_ui.NO_VOICE, tiktok_ui.NO_KEY,
                 tiktok_ui.LOGO, tiktok_ui.NAMES,
                 *(idea.hint for idea in tiktok_lab.ideas.__wrapped__())):  # fmt: skip
        assert problems(text) == [], text
    assert json.dumps(config.tiktok_lab()) == "{}"
    assert DUO and ME


# --- names and heroes over the lines (#1110) -----------------------------------------------


def named(rig, mode, matches=2):
    night = tiktok_rig.evening(rig, matches)
    return _night.Night(night.day, names=mode)


def test_names_are_hidden_until_picked_and_the_choice_is_never_saved(rig):
    night = named(rig, None)
    assert night.names == "hidden" and night.labels == set()
    assert {line.label for line in night.lines()} == {"me", "my duo", "somebody"}
    assert all(line.over == "" for line in night.lines())
    _state.pick_names("names")
    assert _night.Night(night.day).names == "names"
    assert "names" not in json.dumps(config.tiktok_lab()), "like Hide names of the clips (#789)"
    assert _night.Night(night.day, names="everything").names == "hidden", "not known: no names"
    _state.pick_names("everything")
    assert _state.names() == "hidden"
    _state.pick_names("heroes")
    _state.all_off()
    assert _state.names() == "hidden"


def test_a_video_has_the_names_of_its_click_and_a_draft_by_itself_never_has_any(rig, monkeypatch):
    install(monkeypatch, DEMO)
    _state.switch(DEMO.id, True)
    night = tiktok_rig.evening(rig, 2)
    seen = []
    worker = _worker.Worker(runs=lambda: False, spawn=INLINE,
                            make=lambda idea, night, *a, **k: seen.append(night.names))  # fmt: skip
    worker.ask(DEMO.id, night.day, 0, "all", "names")
    _state.pick_names("heroes")  # changed after the click: the queued video keeps its own
    worker.step()
    assert seen == ["names"]
    worker._day = night.day
    worker.evening_draft()
    assert seen == ["names", "hidden"]
    worker.stop()


def test_player_names_stand_over_the_lines_without_a_battletag_number(rig):
    rig.start("Ilios", ago=5000)
    rig.say("Noodle#12345", "is this the bus", ago=4990)
    rig.say(ME, "it is now", ago=4980)
    rig.end(ago=4000)
    night = named(rig, "names")
    by_text = {line.text: line for line in night.lines()}
    assert (
        by_text["is this the bus"].label == "Noodle"
        and by_text["is this the bus"].who == "somebody"
    )
    assert by_text["it is now"].label == ME and by_text["it is now"].who == "me"
    assert tiktok_rig.STRANGER in night.labels and "Noodle" in night.labels
    shown = " ".join(f"{line.label} {line.text}" for line in [*night.lines(), *night.wheel()])
    assert tiktok_rig.NOPE not in shown, "a Nope player is in no video, names on or off"
    assert not any(text in shown for text in tiktok_rig.FORBIDDEN)
    sent = night.sendable(night.lines(own=True))
    assert sent and all(line.who in ("you", "crew") for line in sent), "an AI gets no name"


def test_hero_names_where_the_app_knows_who_played_whom(rig):
    rig.start("Ilios", ago=5000)
    rig.say(tiktok_rig.STRANGER, "first", ago=4990)
    rig.say(tiktok_rig.STRANGER, "Group up with me!", hero="Lucio", channel="team", ago=4980)
    rig.say(tiktok_rig.STRANGER, "second", ago=4970)
    rig.say("", f"{tiktok_rig.STRANGER} switched to Ana (was Lúcio).", channel="system", ago=4960)
    rig.say(tiktok_rig.STRANGER, "third", ago=4950)
    rig.say(ME, "hello", ago=4940)
    rig.say("PixelPanda", "who am i", ago=4930)
    rig.end(ago=4000)
    night = _night.Night(days.day_of(rig.tracker.match_started_at), names="heroes")
    labels = {line.text: line.label for line in night.lines()}
    assert labels["first"] == "Lúcio", "known only later in the match: still that hero"
    assert labels["second"] == "Lúcio" and labels["third"] == "Ana", "the game's own spelling"
    assert labels["hello"] == "me" and labels["who am i"] == "somebody", "not known: as hidden"
    assert night.labels == {"Lúcio", "Ana"}


def test_before_a_switch_they_were_on_the_hero_the_row_names(rig):
    rig.start("Ilios", ago=5000)
    rig.say(tiktok_rig.STRANGER, "early", ago=4990)
    rig.say("", f"{tiktok_rig.STRANGER} switched to Ana (was Mercy).", channel="system", ago=4960)
    rig.say(tiktok_rig.STRANGER, "late", ago=4950)
    wheel = rig.say("PixelPanda", "Hello!", hero="Genji", channel="team", ago=4940)
    rig.say("PixelPanda", "who am i", ago=4930)
    rig.store.delete_message(
        wheel, time.time()
    )  # a misread the user removed says nothing about a hero
    rig.end(ago=4000)
    night = _night.Night(days.day_of(rig.tracker.match_started_at), names="heroes")
    labels = {line.text: line.label for line in night.lines()}
    assert labels["early"] == "Mercy" and labels["late"] == "Ana"
    assert labels["who am i"] == "somebody"


@pytest.mark.parametrize("mode", ["names", "heroes"])
def test_a_nope_players_line_under_another_reading_of_the_name_is_left_out(rig, mode):
    rig.start("Ilios", ago=5000)
    rig.say(tiktok_rig.NOPE, "first", ago=4990, verdict="avoid")
    misread = tiktok_rig.NOPE.replace("l", "1")
    assert misread != tiktok_rig.NOPE
    rig.say(misread, "typed under a misread name", ago=4980)
    rig.say(misread, "Hello!", hero="Ana", channel="team", ago=4975)
    rig.say(ME, "hello", ago=4970)
    rig.end(ago=4000)
    night = _night.Night(days.day_of(rig.tracker.match_started_at), names=mode)
    assert [line.text for line in night.lines()] == ["hello"]
    assert not any(misread in label or tiktok_rig.NOPE in label for label in night.labels)


def test_a_name_the_fonts_cannot_draw_or_with_a_touchy_word_is_not_shown(rig):
    rig.start("Ilios", ago=5000)
    rig.say("Лапша", "one", ago=4990)
    rig.say("TrollMaster", "two", ago=4980)
    rig.say("AVeryLongNameThatGoesOnAndOnAndOn", "three", ago=4970)
    rig.say("Noodle", "four", ago=4960)
    rig.end(ago=4000)
    night = _night.Night(days.day_of(rig.tracker.match_started_at), names="names")
    labels = {line.text: line.label for line in night.lines()}
    assert labels == {"one": "somebody", "two": "somebody", "three": "somebody", "four": "Noodle"}


@pytest.mark.parametrize("mode", ["names", "heroes"])
@pytest.mark.parametrize("idea", tiktok_lab.ideas.__wrapped__(), ids=lambda idea: idea.id)
def test_every_idea_still_makes_its_video_with_names_on(idea, mode, rig, tmp_path):
    """Through `make` and its last look at the whole plan, as the app does it."""
    hidden = tiktok_rig.evening(rig, 5)
    tiktok_rig.seed(idea, hidden)
    night = _night.Night(hidden.day, names=mode)
    assert night.labels
    draft = make(idea, night, tmp_path)
    assert draft is not None, "what Hidden can make, the other choices can too"
    assert draft.names == (mode if idea.labels else "hidden")
    for name in tiktok_rig.NAMES:
        assert name.lower() not in (draft.caption + draft.folder).lower()
    for pick in range(4):
        plan = idea.plan(night, pick)
        said = "" if plan is None else tiktok_rig.everything_said(plan)
        assert tiktok_rig.NOPE.lower() not in said.lower()
        assert not any(bad in said for bad in tiktok_rig.FORBIDDEN), (idea.id, pick)


def test_every_hero_can_be_a_label():
    from yaptracker import game_lists

    heroes = game_lists.lists()["heroes"]
    assert len(heroes) > 40 and all(_night._fits(hero) for hero in heroes)
    # One hero has the sign in its name that parts a label from its line.
    assert _make._unlabelled("Soldier: 76: hello", {"Soldier: 76", "Ana"}) == "hello"
    assert _make._unlabelled("Soldier: 76:", {"Soldier: 76"}) == ""
    assert _make._unlabelled("hello Ana", {"Ana"}) == "hello Ana", "only in front of a line"


def test_a_name_the_reader_glued_something_to_is_not_shown(rig):
    rig.start("Ilios", ago=5000)
    rig.say("Noodle (Ana)", "one", ago=4990)
    rig.say("Noodle hello", "two", ago=4980)
    rig.say("Noodle", "three", ago=4970)
    rig.end(ago=4000)
    night = _night.Night(days.day_of(rig.tracker.match_started_at), names="names")
    labels = {line.text: line.label for line in night.lines()}
    assert labels == {"one": "somebody", "two": "somebody", "three": "Noodle"}


@pytest.mark.parametrize("mode", ["names", "heroes"])
def test_with_names_on_a_name_stands_only_as_a_label_in_every_idea(rig, monkeypatch, mode):
    monkeypatch.setattr(tiktok_lab, "ideas", tiktok_lab.ideas.__wrapped__)
    for idea in tiktok_lab.ideas():
        _state.switch(idea.id, True)
    rig.start("Ilios", ago=9000)
    rig.say(tiktok_rig.STRANGER, "Group up with me!", hero="Ana", channel="team", ago=8990)
    rig.end(ago=8900)
    night = named(rig, mode, 4)
    assert night.labels, "the made-up evening has names and a hero to show"
    made = 0
    for idea in tiktok_lab.ideas():
        for pick in range(3):
            plan = idea.plan(night, pick)
            if plan is None:
                continue
            made += 1
            for text in _make._texts(plan):
                assert tiktok_rig.NOPE not in text, (idea.id, text)
                assert not any(bad in text for bad in tiktok_rig.FORBIDDEN), (idea.id, text)
            for text in (plan.hook, plan.caption, *(say.shown for say in plan.says)):
                assert text in plan.house or night.names_nobody_here(text), (idea.id, text)
            for text in plan.shown:  # a name only as the label, alone or in front of its line
                rest = _make._unlabelled(text, night.labels)
                assert text in plan.house or night.names_nobody_here(rest), (idea.id, text)
    assert made >= 6


def test_a_label_may_stand_in_a_video_but_a_name_elsewhere_still_stops_it(rig, tmp_path):
    from dataclasses import replace

    night = named(rig, "names", 1)
    plan = DEMO.plan(night, 0)
    labelled = replace(plan, shown=(f"{tiktok_rig.STRANGER}:", tiktok_rig.STRANGER))
    assert make(replace(DEMO, plan=lambda n, p: labelled), night, tmp_path) is not None
    hooked = replace(plan, hook=f"{tiktok_rig.STRANGER} said a thing in Overwatch")
    assert make(replace(DEMO, plan=lambda n, p: hooked), night, tmp_path) is None
    for field in ("hook", "caption"):  # a label is for the picture, never for these
        named_so = replace(plan, **{field: tiktok_rig.STRANGER})
        assert make(replace(DEMO, plan=lambda n, p, x=named_so: x), night, tmp_path) is None
    said = replace(plan, says=(tiktok_lab.Say(f"{tiktok_rig.STRANGER}:", plan.says[0].voice),))
    assert make(replace(DEMO, plan=lambda n, p: said), night, tmp_path) is None
    inside = replace(plan, shown=(f"{tiktok_rig.STRANGER}: thanks {tiktok_rig.STRANGER}",))
    assert make(replace(DEMO, plan=lambda n, p: inside), night, tmp_path) is None
    assert make(replace(DEMO, plan=lambda n, p: labelled), night, tmp_path).names == "names"
    hidden = _night.Night(night.day, names="hidden")
    assert make(replace(DEMO, plan=lambda n, p: labelled), hidden, tmp_path) is None


# --- what the review found (#1067) --------------------------------------------------------


def test_names_that_cannot_be_read_mean_no_line_at_all(rig, monkeypatch):
    import sqlite3

    from yaptracker import yapped

    night = tiktok_rig.evening(rig, 1)

    def locked(conn):
        raise sqlite3.OperationalError("database is locked")

    monkeypatch.setattr(yapped, "names", locked)
    assert night.lines() == [] and not night.nameless("hello")


def test_a_finished_plan_that_may_not_be_shown_falls_back_and_an_unsafe_plan_makes_nothing(
    rig, tmp_path
):
    from dataclasses import replace

    night = tiktok_rig.evening(rig, 1)
    plan = DEMO.plan(night, 0)
    bad = replace(plan, caption=f"thanks {tiktok_rig.STRANGER}")
    assert _make.safe(plan, plan, night) and not _make.safe(bad, plan, night)
    assert not _make.safe(replace(plan, hook="we lost that Overwatch match"), plan, night)
    assert _make.safe(replace(plan, caption="the soup was never found"), plan, night)
    assert make(replace(DEMO, plan=lambda n, p: bad), night, tmp_path) is None
    named = replace(plan, shown=(tiktok_rig.STRANGER,))  # a character of the app, by chance
    assert make(replace(DEMO, plan=lambda n, p: named), night, tmp_path) is None
    own = replace(named, house=(tiktok_rig.STRANGER,))
    assert make(replace(DEMO, plan=lambda n, p: own), night, tmp_path) is not None
    lost = replace(plan, hook="we lost that Overwatch match")
    assert make(replace(DEMO, plan=lambda n, p: lost), night, tmp_path) is None
    falls_back = replace(DEMO, plan=lambda n, p: replace(plan, finish=lambda: bad))
    draft = make(falls_back, night, tmp_path)
    assert draft is not None and tiktok_rig.STRANGER not in draft.caption


def test_a_diary_page_is_checked_against_the_names_of_that_evening_only(rig):
    from yaptracker.silly import _files

    night = tiktok_rig.evening(rig, 1)
    rig.start("Ilios", ago=90000)  # another day: somebody called like an ordinary word
    rig.say("leaf", "hello", ago=89990)
    rig.end(ago=89000)
    texts = ["dear diary. i ate a leaf.", f"dear diary. {tiktok_rig.STRANGER} was loud."]
    _files.save("slug", {"pages": [{"match": night.matches[0].id, "day": night.day,
                                    "at": float(n), "text": text, "asked": True}
                                   for n, text in enumerate(texts)]})  # fmt: skip
    assert not night.nameless(texts[0]), "against every name ever, her prose never passes"
    assert [page["text"] for page in night.slug_pages()] == [texts[0]]


def test_overwatch_starting_stops_a_video_and_it_waits_for_the_game_to_close(
    rig, tmp_path, monkeypatch
):
    night = tiktok_rig.evening(rig, 1)
    asked = []

    def stop():
        asked.append(1)
        return len(asked) > 3

    with pytest.raises(_make.Stopped):
        make(DEMO, night, tmp_path, stop=stop)
    assert not list((tmp_path / "drafts").glob("*/video.mp4")), "nothing half-made stays"

    running = {"on": False}

    def stopped(idea, night, pick, sound, stop=None):
        running["on"] = True
        raise _make.Stopped("Overwatch started")

    install(monkeypatch, DEMO)
    _state.switch(DEMO.id, True)
    worker = _worker.Worker(runs=lambda: running["on"], make=stopped, spawn=INLINE)
    worker._queue.append(_worker.Job(DEMO.id, night.day, 0, "all"))
    worker.step()
    assert worker.notes[(DEMO.id, night.day)] == _worker.AFTER_GAME and worker.busy(DEMO.id), (
        "it is queued again"
    )


def test_a_thread_that_ended_never_leaves_a_job_waiting(rig, monkeypatch):
    install(monkeypatch, DEMO)
    _state.switch(DEMO.id, True)
    made = []
    worker = _worker.Worker(
        runs=lambda: False, make=lambda *a, **k: made.append(a) or None, tick_s=0.01
    )
    for pick in range(5):
        worker.ask(DEMO.id, "2001-01-01", pick, "all")
        deadline = time.monotonic() + 10
        while len(made) <= pick and time.monotonic() < deadline:
            time.sleep(0.01)
        assert len(made) == pick + 1
        deadline = time.monotonic() + 10
        while worker._thread is not None and time.monotonic() < deadline:
            time.sleep(0.01)
        assert worker._thread is None, "it ends by itself, and says so"
    worker.stop()


def test_an_idea_that_no_longer_exists_keeps_no_tab_and_no_thread(rig):
    from yaptracker import config

    config.save_tiktok_lab({"on": ["gone"], "evening": True})
    assert not tiktok_ui.shown()
    worker = _worker.Worker(runs=lambda: False)
    worker.sync()
    assert worker._thread is None


def test_the_evenings_draft_is_for_the_day_that_was_played(rig, monkeypatch):
    night = tiktok_rig.evening(rig, 2)
    clock = {"now": time.time(), "runs": True}
    days_made = []
    worker = _worker.Worker(runs=lambda: clock["runs"], clock=lambda: clock["now"],
                    make=lambda idea, night, *a, **k: days_made.append(night.day),
                    spawn=INLINE)  # fmt: skip
    monkeypatch.setattr(_state, "active", lambda: [DEMO])
    monkeypatch.setattr(_state, "by_id", lambda idea: DEMO)
    monkeypatch.setattr(_state, "on", lambda: [DEMO.id])
    monkeypatch.setattr(_state, "evening", lambda: True)
    worker.step()
    clock["runs"] = False
    worker.step()
    clock["now"] += 20 * 3600  # the PC slept: the five minutes end on another day
    worker.step()
    assert days_made == [night.day]


def test_the_names_of_an_evening_are_more_than_who_typed(rig):
    import sqlite3

    from yaptracker import paths
    from yaptracker.silly import _files
    from yaptracker.tiktok_lab._night import Night

    night = tiktok_rig.evening(rig, 1)
    match = night.matches[0].id
    conn = sqlite3.connect(paths.db_file())
    conn.execute("INSERT INTO chat_messages (match_id, ts, channel, speaker_raw, text) VALUES "
                 "(?, ?, 'system', 'Quillfeather', 'You endorsed Quillfeather!')",
                 (match, night.matches[0].started_at + 5))  # fmt: skip
    conn.execute(
        "INSERT INTO chat_messages (match_id, ts, channel, speaker_raw, text) VALUES "
        "(?, ?, 'match', 'You', 'hello')",
        (match, night.matches[0].started_at + 6),
    )
    conn.execute(
        "INSERT INTO players (display_name, verdict, notes, first_seen, last_seen) "
        "VALUES ('Marmotte', 'fun', '', 1, 1)"
    )
    conn.commit()
    conn.close()
    night = Night(night.day)
    assert not night.names_nobody_here("i do not know a quillfeather.")  # only the game named her
    assert not night.names_nobody_here("marmotte was here once.")  # met before, has a sticker
    assert night.names_nobody_here("thank you, said the leaf.")  # "You" is nobody
    pages = [
        ("dear diary. i ate a leaf.", match),
        ("dear diary. we lost the leaf.", match),
        ("dear diary. a leaf from another match.", match + 999),
    ]
    book = [{"match": m, "day": night.day, "at": float(n), "text": text, "asked": True}
            for n, (text, m) in enumerate(pages)]  # fmt: skip
    _files.save("slug", {"pages": book})
    assert [page["text"] for page in night.slug_pages()] == [pages[0][0]]
    assert not Night("1999-01-01").names_nobody_here("a leaf")  # no match read: can't check
