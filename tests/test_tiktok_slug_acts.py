"""The slug acts (#1116): which clip plays for which sentence, when, and what the video shows
then. The clips are coloured boxes made for the test, the chat is made up."""

import json
from dataclasses import replace

import numpy as np
import pytest

import tiktok_rig
from tiktok_rig import BOX, entry, listed, webp
from yaptracker import video_art
from yaptracker.tiktok_lab import Take, _acts, _clips, _make, _state, slug
from yaptracker.ui import tiktok_lab as tiktok_ui

pytestmark = pytest.mark.usefixtures("midday")

PLAYS = (0,) * 4 + (100, 250, 400) * 8 + (0,) * 4  # 32 frames: 1.3 s, still for 4 at each end
LIMIT = slug.LONGEST_S - 1.2


@pytest.fixture(scope="module")
def drawn(tmp_path_factory) -> bytes:
    return webp(tmp_path_factory.mktemp("acts") / "box.webp", PLAYS).read_bytes()


@pytest.fixture
def give(drawn):
    """`give(cake=["cake"], ...)`: a clip per name with these words, in this order."""

    def made(**named) -> tuple[_clips.Clip, ...]:
        root = video_art.folder() / "slug"
        root.mkdir(parents=True, exist_ok=True)
        entries = []
        for name, about in named.items():
            (root / f"{name}.webp").write_bytes(drawn)
            about = about if isinstance(about, dict) else {"words": about}
            entries.append(entry(f"{name}.webp", **{"at": 0.6, **about}))
        listed(root, *entries)
        found = _clips.found()
        assert len(found) == len(named)
        return found

    return made


def takes(script, each=1.0) -> list[Take]:
    t = np.arange(round(each * 44_100)) / 44_100
    return [Take(each, (0.8 * np.sin(1256 * t)).astype(np.float32)) for _ in script]


def script_of(*pages) -> list[slug.Part]:
    return [part for n, page in enumerate(pages) for part in slug.parts(page, 12 + n)]


def film(clips, *pages, each=1.0):
    script = script_of(*pages)
    return slug.film(script, takes(script, each), "page 12", clips)


def picks(clips, *pages) -> list[tuple[str, str]]:
    script = script_of(*pages)
    rows, _ = slug._staged(script, takes(script))
    return [(rows[n].part.text, clip.path.stem) for n, clip in _acts.acts(rows, clips)]


def is_box(picture, x, y, colour=BOX) -> bool:
    return max(abs(a - b) for a, b in zip(picture.getpixel((x, y)), colour, strict=True)) < 25


# --- which clip --------------------------------------------------------------------------


def test_a_clip_is_picked_by_whole_words_in_english_and_german(give):
    clips = give(cake=["cake"], sleep=["müde", "late"], think=["weiß"])
    assert picks(clips, "i ate CAKE.") == [("i ate CAKE.", "cake")]
    assert picks(clips, "ich bin MÜDE.") == [("ich bin MÜDE.", "sleep")]
    assert picks(clips, "wer weiß das?") == [("wer weiß das?", "think")]
    assert picks(clips, "my plate was cakes and pancake.") == []


def test_most_words_win_then_the_order_of_the_list_and_always_the_same(give):
    clips = give(one=["leaf"], two=["leaf", "moss"], three=["moss", "leaf"])
    assert picks(clips, "a leaf.") == [("a leaf.", "one")]
    for _ in range(3):
        assert picks(clips, "a leaf and moss.") == [("a leaf and moss.", "two")]


def test_on_a_sheet_the_more_special_clip_wins_and_stays_when_time_is_short(give, monkeypatch):
    clips = give(cake=["ate", "cake", "pie", "sweet"], salt=["salt"], hat=["hat", "cap"])
    assert picks(clips, "i ate a pie. then there was salt.") == [("i ate a pie.", "cake")]
    assert picks(clips, "i ate. then there was salt.") == [("then there was salt.", "salt")]
    assert picks(clips, "i ate salt.") == [("i ate salt.", "salt")], "fewer words of its own"
    monkeypatch.setattr(_acts, "still", lambda clip: (4, 4))
    slow = tuple(replace(clip, fps=8.0) for clip in clips)  # 3.5 s each
    script, left = script_of("i ate.", "there was salt.", "a hat."), set()
    for each in np.arange(3.0, 6.2, 0.05):
        made = _acts.act(*slug._staged(script, takes(script, round(float(each), 2))), slow, LIMIT)
        left.add(tuple(act.clip.path.stem for act in made[2]) if made else ())
    assert left == {("cake", "salt", "hat"), ("salt", "hat"), ("salt",), ()}, left


def test_a_line_she_quotes_is_never_acted_nor_the_words_that_say_who_typed_it(give):
    clips = give(boat=["boat"], loud=["loud"], hide=["hid"])
    page = 'dear diary. a loud one typed "who put a boat here". i hid.'
    assert picks(clips, page) == [("i hid.", "hide")]
    assert picks(clips, "it was loud.") == [("it was loud.", "loud")]


def test_one_on_a_sheet_three_in_a_video_and_none_twice(give):
    clips = give(leaf=["leaf"], moss=["moss"], shoe=["shoe"], soup=["soup"])
    assert picks(clips, "a leaf. and moss.") == [("a leaf.", "leaf")]
    assert picks(clips, "a leaf.", "a leaf.") == [("a leaf.", "leaf")]
    four = picks(clips, "a leaf.", "moss.", "a shoe.", "soup.")
    assert [name for _, name in four] == ["leaf", "moss", "shoe"]


def test_a_clip_never_reaches_the_words_on_its_sheet(give):
    clips = give(high={"words": ["leaf"], "top": 700}, low={"words": ["leaf"], "top": 930})
    assert picks(clips, "a leaf.") == [("a leaf.", "high")]
    assert picks(clips, "one. two. a leaf.") == [("a leaf.", "low")], "three rows end at 756"
    flies = give(flies={"words": ["leaf"], "top": 0, "over_paper": True})
    assert picks(flies, "one. a leaf.") == [("a leaf.", "flies")]
    assert picks(flies, "one. two. a leaf.") == []
    assert picks(flies, 'they typed "hello you". a leaf.') == []


@pytest.mark.parametrize("page", [
    'dear diary. the other big one typed "who put a boat here". i do not own a boat. i ate moss.',
    'dear diary. the big one typed "' + "a very long line about soup " * 6 + '". i left.',
    "dear diary. " + "then i thought about a leaf " * 9 + ".",
    "one. two. three. four. five. six. seven. eight. nine.",
])  # fmt: skip
def test_every_sheet_ends_above_her_eyes_and_inside_the_paper(page):
    script = script_of(page)
    rows, _ = slug._staged(script, takes(script))
    for row in rows:
        assert row.top >= 477 and row.top + row.high <= slug._STAGE_BOTTOM
        assert not row.bubble or 217 + row.bubble.width * 1.04 <= 930
        font = slug._draw.body(row.size)
        assert all(font.getlength(words) <= slug._STAGE_ROOM for words in row.rows)
        words = " ".join(row.rows)
        assert row.part.who or words == " ".join(row.part.text.split()), "every word is there"
    for a, b in zip(rows, rows[1:], strict=False):
        assert b.sheet > a.sheet or b.top >= a.top + a.high


# --- when --------------------------------------------------------------------------------


def test_the_strongest_moment_lands_as_the_sentence_ends_and_the_next_one_waits(give):
    made = film(give(leaf=["leaf"]), "dear diary. i ate a leaf. it was good.").frames
    (act,) = made.acts
    row, after = made.rows[act.row], made.rows[act.row + 1]
    begins, ends = act.first / 30, (act.first + act.frames) / 30
    assert row.part.text == "i ate a leaf." and act.speed == 1.0
    assert (act.start, act.stop) == (2, 30), "two still frames stay at each end"
    assert begins >= row.start - 1e-6 and after.start >= ends + 0.1 - 1e-6
    strongest = begins + act.clip.at - act.start / act.clip.fps
    assert strongest == pytest.approx(row.end + 0.15, abs=0.04)
    assert all(a.end <= b.start for a, b in zip(made.rows, made.rows[1:], strict=False))


def test_a_clip_never_starts_before_a_short_sentence(give):
    late = give(leaf={"words": ["leaf"], "at": 1.2})
    made = film(late, "dear diary. leaf.", each=0.3).frames
    assert made.acts[0].first / 30 >= made.rows[1].start - 1e-6


def test_a_clip_on_the_last_sentence_ends_before_the_last_picture(give):
    made = film(give(leaf=["leaf"]), "dear diary. i ate a leaf.")
    (act,) = made.frames.acts
    assert act.first + act.frames <= made.frames.frames - 0.6 * 30 + 1
    assert made.mix.seconds == pytest.approx(made.frames.seconds)
    last = made.frames.image(made.frames.frames - 1)
    assert last.tobytes() == made.frames.cover().tobytes()
    assert not is_box(last, 60, 960)


def test_a_calm_clip_ends_a_video_no_clip_fits(give):
    clips = give(leaf=["leaf"], calm={"words": [], "mood": "calm"})
    (act,) = film(clips, "dear diary. it was loud.").frames.acts
    made = film(clips, "dear diary. it was loud.").frames
    assert act.clip.path.stem == "calm"
    assert act.first / 30 == pytest.approx(made.rows[-1].end + 0.2, abs=0.04)
    assert made.seconds >= (act.first + act.frames) / 30 + 0.55
    assert [a.clip.path.stem for a in film(clips, "dear diary. a leaf.").frames.acts] == ["leaf"]
    quoted = film(clips, 'dear diary. a loud one typed "who put a boat here"')
    assert type(quoted.frames) is slug.Diary and quoted.ai_credit == "", "never after a quote"


def test_the_video_stays_short_a_clip_gets_faster_and_then_goes(give, monkeypatch):
    monkeypatch.setattr(_acts, "still", lambda clip: (4, 4))
    clips = give(leaf=["leaf"], moss=["moss"], shoe=["shoe"])
    clips = tuple(replace(clip, fps=8.0) for clip in clips)  # 3.5 s each
    script, seen = script_of("a leaf.", "some moss.", "a shoe."), set()
    for each in np.arange(1.0, 6.2, 0.05):
        made = _acts.act(*slug._staged(script, takes(script, round(float(each), 2))), clips, LIMIT)
        if made is None:
            seen.add((0, 0))
            continue
        _, seconds, acts = made
        assert round(seconds * 30) / 30 <= LIMIT + 1e-6
        assert [act.clip for act in acts] == list(clips[: len(acts)]), "of alike ones the last"
        for act in acts:
            assert 1.0 <= act.speed <= 1.3
            lasts = act.frames / 30 * act.speed * 8
            assert lasts == pytest.approx(act.stop - act.start, abs=1), "never cut"
        seen.add((len(acts), acts[0].speed))
    assert {(3, 1.0), (3, 1.15), (3, 1.3), (2, 1.0), (1, 1.0), (0, 0)} <= seen, seen
    full = takes(script, 6.1)
    long, plain = slug.film(script, full, "", clips), slug.film(script, full, "")
    assert type(long.frames) is slug.Diary and long.ai_credit == ""
    assert long.frames.frames == plain.frames.frames, "none plays: not made longer either"


def test_a_clip_that_cannot_be_read_whole_is_not_used_and_each_is_read_once(give, monkeypatch):
    clips, read = give(bad=["leaf"], good=["leaf"], calm={"words": [], "mood": "calm"}), []

    def still(clip):
        read.append(clip.path.stem)
        return None if clip.path.stem == "bad" else (4, 4)

    monkeypatch.setattr(_acts, "still", still)
    made = film(clips, "a leaf.", "a leaf.").frames
    assert [act.clip.path.stem for act in made.acts] == ["good"]
    assert read == ["bad", "good"], "a second for each: never twice, and not the others"
    monkeypatch.setattr(_acts, "still", lambda clip: None)
    assert type(film(clips, "a leaf.").frames) is slug.Diary
    monkeypatch.setattr(_acts, "still", lambda clip: pytest.fail("too long: nothing to read"))
    assert type(film(clips, "a leaf.", each=19.0).frames) is slug.Diary


# --- what it looks like ------------------------------------------------------------------


@pytest.fixture
def acted(give):
    return film(give(leaf=["leaf"]), "dear diary. i ate a leaf. it was good.").frames


def test_inside_a_clip_the_picture_is_the_clips_with_the_hook_and_words_on_it(acted):
    (act,) = acted.acts
    frame = act.first + 6
    index = act.source(frame)
    assert PLAYS[index], "the box has jumped"
    picture = acted.image(frame)
    assert picture.size == (1080, 1920) and picture.mode == "RGB"
    assert is_box(picture, round((PLAYS[index] + 50) * 1.5), 975)
    with _clips.Reader(act.clip) as reader:
        clip = acted._big(reader.frame(index))
    hook, words = (80, 230, 1000, 430), (205, 480, 700, 570)
    for box in (hook, words):
        assert picture.crop(box).tobytes() != clip.crop(box).tobytes()
    below = (0, 1300, 1080, 1920)
    assert picture.crop(below).tobytes() == clip.crop(below).tobytes()


def test_a_clip_comes_and_goes_in_three_frames_of_blend(acted):
    (act,) = acted.acts
    spot = (540, 800)  # the drawn paper is light there, the box clip's ground is dark
    light = acted.image(act.first - 1).getpixel(spot)[0]
    into = [acted.image(act.first + n).getpixel(spot)[0] for n in range(4)]
    out = [acted.image(act.first + act.frames - n).getpixel(spot)[0] for n in range(4)]
    dark = acted.image(act.first + 8).getpixel(spot)[0]
    assert light > 230 and dark < 60 and out[0] == light
    assert light > into[0] > into[1] > into[2] > into[3] and into[3] < 60
    assert light > out[1] > out[2] > out[3] > dark
    faded = [*range(act.first, act.first + 3), *range(act.first + act.frames - 3,
                                                     act.first + act.frames)]  # fmt: skip
    assert all(PLAYS[act.source(frame)] == 0 for frame in faded), "she stands still meanwhile"
    fast = replace(act, speed=1.3, frames=round(act.frames / 1.3))
    ends = range(fast.first + fast.frames - 3, fast.first + fast.frames)
    assert all(PLAYS[fast.source(frame)] == 0 for frame in ends)


def test_frames_asked_in_any_order_are_the_same_and_one_reader_is_open(give, acted):
    (act,) = acted.acts
    asked = [0, act.first - 1, *range(act.first, act.first + act.frames, 5), acted.frames - 1]
    in_order = {frame: acted.image(frame).tobytes() for frame in asked}
    assert acted._reader is None, "closed after the clip"
    for frame in (asked[-1], 0, asked[4], asked[2], asked[-2], asked[1], asked[3], asked[3]):
        assert acted.image(frame).tobytes() == in_order[frame], frame
    assert acted._state(3) == (3,)


def test_no_blink_falls_on_the_seam_after_a_clip(acted):
    (act,) = acted.acts
    blink = 81  # she blinks every 2.7 s, for four frames

    def shut(frame) -> bool:
        return acted._drawn(frame, True).tobytes() != acted._drawn(frame, False).tobytes()

    for last in (blink, blink + 1, blink + 3):  # the clip ends inside the blink
        acted.acts = (replace(act, first=last - act.frames + 1),)
        assert not any(shut(frame) for frame in range(last + 1, blink + 4)), last
    for first in (blink + 1, blink + 2, blink + 3):  # the clip starts inside it
        acted.acts = (replace(act, first=first),)
        assert not any(shut(frame) for frame in range(blink, first)), first
    acted.acts = (replace(act, first=blink - act.frames - 5),)
    assert all(shut(frame) for frame in range(blink, blink + 4)), "after the clip, as always"
    assert not shut(blink + 4) and not shut(blink - 1)


def test_a_clip_that_breaks_later_is_the_stage_and_no_error(acted, monkeypatch):
    (act,) = acted.acts

    def broken(self, index):
        raise OSError("gone")

    monkeypatch.setattr(_clips.Reader, "frame", broken)
    picture = acted.image(act.first + 6)
    assert picture.getpixel((540, 800))[0] > 230 and acted._reader is None
    act.clip.path.unlink()
    assert acted.image(act.first + 7).size == (1080, 1920)


# --- today's video -----------------------------------------------------------------------


def frames_of(film) -> list[bytes]:
    return [film.frames.image(f).tobytes() for f in range(0, film.frames.frames, 60)]


def test_without_a_clip_the_video_is_the_one_she_always_had(rig, give, drawn):
    night = tiktok_rig.evening(rig)
    tiktok_rig.slug_pages(night)

    def film_now():
        plan = slug.plan(night, 0)
        return plan.film(_make.takes(plan, "all", tiktok_rig.speak))

    always = frames_of(film_now())
    give(leaf=["leaf"])
    assert isinstance(film_now().frames, slug.Stage)
    _state.save_choice(slug.ACTS, "off")
    assert frames_of(film_now()) == always, "switched off"
    _state.save_choice(slug.ACTS, "on")
    folder = _clips.folder()
    (folder / "leaf.webp").write_bytes(drawn[: len(drawn) // 2])
    assert frames_of(film_now()) == always, "a file that ends too early"
    (folder / "clips.json").write_text("{", encoding="utf-8")
    assert frames_of(film_now()) == always, "a broken list"
    (folder / "clips.json").unlink()
    assert frames_of(film_now()) == always and film_now().ai_credit == ""


# --- footer, caption, done screen, switch ------------------------------------------------


def draft_of(night, tmp_path, sound="all"):
    words, real = [], _make.Footed

    class Footed(real):
        def __init__(self, *args, **more):
            super().__init__(*args, **more)
            words.append(self.words)

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(_make, "Footed", Footed)
        made = _make.make(slug.IDEA, night, sound=sound, root=tmp_path / "drafts",
                          speak=tiktok_rig.speak, opener=tiktok_rig.Encoder)  # fmt: skip
    return made, words[0]


def test_a_video_with_a_clip_says_so_in_footer_and_caption(rig, give, tmp_path):
    night = tiktok_rig.evening(rig)
    tiktok_rig.slug_pages(night)
    made, words = draft_of(night, tmp_path)
    assert words.startswith("AI voice ") and not made.acted
    assert slug.CLIP_CREDIT not in made.caption and made.caption.endswith(f"{_make.TAGS}\n")
    give(leaf=["leaf"])
    made, words = draft_of(night, tmp_path)
    assert words == "AI video and voice \u00b7 made with YapTracker" and made.acted
    assert made.caption.endswith(f"{_make.TAGS}\n\n{slug.CLIP_CREDIT}\n")
    kit = _make.post(made, root=tmp_path / "Videos")
    assert kit.caption == made.caption == kit.caption_file.read_text(encoding="utf-8")
    made, words = draft_of(night, tmp_path, sound="none")
    assert words.startswith("AI video \u00b7") and made.acted and not made.voiced


def test_a_draft_from_before_the_clips_still_loads(rig, tmp_path):
    night = tiktok_rig.evening(rig)
    tiktok_rig.slug_pages(night)
    made, _ = draft_of(night, tmp_path)
    file = tmp_path / "drafts" / made.video.parent.name / "draft.json"
    old = json.loads(file.read_text(encoding="utf-8"))
    del old["acted"]
    file.write_text(json.dumps(old), encoding="utf-8")
    assert _make.drafts(tmp_path / "drafts") == [made]


@pytest.fixture
def tab(rig, monkeypatch, tmp_path):
    night = tiktok_rig.evening(rig)
    tiktok_rig.slug_pages(night)
    _state.switch("slug", True)
    monkeypatch.setattr(_make, "drafts_dir", lambda: tmp_path / "drafts")
    monkeypatch.setattr(tiktok_ui, "_served", [False])
    return night


async def test_the_switch_is_off_and_greyed_out_without_clips(rig, tab):
    async with rig.live() as user:
        user.find(marker="nav-tiktok").click()
        await user.should_see("She acts")
        await user.should_see(slug.ACTS_HINT)
        (row,) = user.find(marker="tiktok-slug-acts").elements
        assert row.props["aria-checked"] == "false" and row.props.get("disabled")


async def test_the_switch_is_on_with_clips_and_remembered(rig, tab, give):
    give(leaf=["leaf"])
    async with rig.live() as user:
        user.find(marker="nav-tiktok").click()
        await user.should_see("She acts")
        (row,) = user.find(marker="tiktok-slug-acts").elements
        assert row.props["aria-checked"] == "true" and not row.props.get("disabled")
        user.find(marker="tiktok-slug-acts").click()
        await user.should_see("She acts")
        assert not slug.acting() and _state.choice(slug.ACTS) == "off"


async def test_the_done_screen_reminds_of_the_label_for_a_clip_without_a_voice(
    rig, tab, give, monkeypatch, tmp_path
):
    give(leaf=["leaf"])
    made, _ = draft_of(tab, tmp_path, sound="none")
    real = _make.post
    monkeypatch.setattr(_make, "post", lambda draft: real(draft, root=tmp_path / "Videos"))
    async with rig.live() as user:
        user.find(marker="nav-tiktok").click()
        await user.should_see(marker="tiktok-make-slug")
        user.find(marker="tiktok-make-slug").click()
        await user.should_see("Your clip is ready", retries=40)
        await user.should_see(tiktok_ui.AI_VIDEO_LABEL)
        await user.should_not_see(tiktok_ui.AI_LABEL)


def test_the_new_texts_are_plain_and_say_what_was_agreed():
    from test_hint_texts import problems

    assert slug.ACTS_HINT == (
        r"Plays short AI clips of her that you put into data\video-art\slug. Nothing is sent."
    )
    assert slug.CLIP_CREDIT == "AI-generated, slug clips made with mischief 2 (MiniMax H3)"
    for text in (slug.ACTS_HINT, tiktok_ui.AI_VIDEO_LABEL):
        assert problems(text) == [], text
