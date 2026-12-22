"""Cutting a long chat into clip parts (#807). Synthetic times only."""

import pytest

from yaptracker import clip
from yaptracker.clip_parts import MAX_LINES, REPLY_S, TARGETS, split, split_day


def _secs(n: int, bpm: int = 120) -> float:
    return clip.plan(n, bpm)[1] / clip.FPS


def _chat(*blocks: tuple[int, float], pause: float = 8.0) -> list[float]:
    """Blocks of (lines, gap between them); `pause` between blocks."""
    out: list[float] = []
    t = 0.0
    for n, gap in blocks:
        for _ in range(n):
            out.append(t)
            t += gap
        t += pause - gap
    return out


SAMPLES = [
    _chat((3, 1.0), (2, 2.0), (4, 0.5), (1, 1.0), (5, 2.5), (3, 1.0), (6, 1.5), (2, 1.0)),
    _chat(*[(2, 1.0)] * 30),
    _chat(*[(1, 1.0)] * 50, pause=4.0),
    _chat((45, 1.0), (4, 1.0), (25, 2.0), (3, 1.0)),
    [float(i) * 2.9 for i in range(70)],
    [float(i) * 3.1 for i in range(40)],
]


def test_no_lines():
    assert split([]) == []


def test_one_line():
    assert split([5.0]) == [range(0, 1)]


def test_all_fit_in_one_part():
    times = [0.0, 1.0, 9.0, 12.0, 30.0]
    assert split(times, 60) == [range(0, 5)]


@pytest.mark.parametrize("times", SAMPLES)
@pytest.mark.parametrize("target", TARGETS)
def test_ranges_cover_every_line_once_in_order(times, target):
    parts = split(times, target)
    assert parts[0].start == 0 and parts[-1].stop == len(times)
    for a, b in zip(parts, parts[1:], strict=False):
        assert a.stop == b.start
    assert all(len(p) > 0 for p in parts)


@pytest.mark.parametrize("times", SAMPLES)
@pytest.mark.parametrize("target", TARGETS)
@pytest.mark.parametrize("bpm", [100, 120, 140])
def test_no_part_over_the_line_limit_or_far_over_the_length(times, target, bpm):
    for p in split(times, target, bpm):
        assert len(p) <= MAX_LINES
        # a line or two can't be cut further, so 3 s clips are the floor for the check
        assert _secs(len(p), bpm) <= max(1.25 * target, _secs(1, bpm))


@pytest.mark.parametrize("times", SAMPLES[:3])
@pytest.mark.parametrize("target", TARGETS)
def test_a_reply_is_never_cut_from_its_line(times, target):
    # these blocks all fit, so no cut for size is needed
    for p in split(times, target)[1:]:
        assert times[p.start] - times[p.start - 1] > REPLY_S


def test_a_block_that_fits_is_never_cut():
    times = _chat((4, 1.0), (4, 1.0), (4, 1.0), (4, 1.0))
    for target in TARGETS:
        for p in split(times, target):
            assert p.start % 4 == 0 and p.stop % 4 == 0


def _slow(body: int, tail: int) -> list[float]:
    """`body` lines 5 s apart, then `tail` lines (2 s apart) after a pause."""
    start = body * 5.0 + 5.0
    return [i * 5.0 for i in range(body)] + [start + i * 2.0 for i in range(tail)]


def test_tiny_last_part_is_merged():
    # 12 lines and the "Part 2" card fill a 15 s part; the 2-line tail would be a part of its own
    assert split(_slow(12, 2), 15) == [range(0, 14)]


def test_a_last_part_of_four_lines_stays():
    assert split(_slow(12, 4), 15) == [range(0, 12), range(12, 16)]


def test_an_overlong_block_is_cut_at_its_largest_gap():
    # one chain of replies, 30 lines; the 2.9 s gap after line 9 is the biggest
    times = [i * 1.0 for i in range(10)] + [9 + 2.9 + i * 1.0 for i in range(20)]
    parts = split(times, 60)
    assert max(len(p) for p in parts) <= MAX_LINES
    assert parts[0] == range(0, 10)


def test_what_fits_one_video_is_one_part_with_no_card_to_make_room_for():
    times = [i * 5.0 for i in range(13)]  # 13 lines: 14.5 s alone, over 15 s with a card more
    assert split(times, 15) == [range(13)]


def _day(*counts: int) -> tuple[list[float], list[int]]:
    """Matches of so many lines, 5 s apart, 10 minutes between two matches."""
    times = [600.0 * m + 5.0 * i for m, n in enumerate(counts) for i in range(n)]
    return times, [m for m, n in enumerate(counts) for _ in range(n)]


@pytest.mark.parametrize("counts,parts", [
    ((18, 18), [(0, 18), (18, 36)]),  # not 20 and 16: the match boundary is near
    ((4, 5, 6, 9), [(0, 15), (15, 24)]),  # small matches share a part
    ((25, 10), [(0, 20), (20, 35)]),  # the end of one and the next one too
])  # fmt: skip
def test_a_days_parts_end_where_a_match_ends(counts, parts):
    assert [(p.start, p.stop) for p in split_day(*_day(*counts))] == parts


@pytest.mark.parametrize("target", [15, 30])
@pytest.mark.parametrize("bpm", [100, 120, 140])
@pytest.mark.parametrize("counts", [(18, 18), (20, 20), (14, 14), (1,) * 30, (45, 3, 22, 1),
                                    (70, 60, 70)])  # fmt: skip
def test_a_days_parts_have_every_line_once_and_hold_their_cards(counts, bpm, target):
    times, matches = _day(*counts)
    parts = split_day(times, matches, target, bpm)
    assert [i for p in parts for i in p] == list(range(len(times)))
    for p in parts:
        cards = len({matches[i] for i in p})
        assert len(p) <= MAX_LINES
        # as it plays: at a part's pace, with its match cards and the "Part 2" card
        frames = clip.plan(len(p) + cards + 1, bpm, fast=False)[1]
        assert frames / clip.FPS <= 1.25 * target


@pytest.mark.parametrize("times", SAMPLES)
@pytest.mark.parametrize("target", [15, 30])
def test_a_match_of_a_day_is_cut_with_its_card_counted(times, target):
    for p in split_day(times, ["a"] * len(times), target):
        assert clip.plan(len(p) + 2, fast=False)[1] / clip.FPS <= 1.25 * target
