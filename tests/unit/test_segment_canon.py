"""segmentation REQ-002 — 캐논 구간 구조와 RLE 어댑터."""
from tokenstats.segment.canon import Segment, rle_segments


def test_seg_req002_rle_merges_consecutive_equal_stages():
    labels = [None, "plan", "plan", "build", "build", "plan"]
    assert rle_segments(labels) == [
        Segment("plan", 2, 3), Segment("build", 4, 5), Segment("plan", 6, 6)]


def test_seg_req002_rle_all_none_is_empty():
    assert rle_segments([None, None]) == []


def test_seg_req002_rle_segments_are_monotonic_non_overlapping():
    segs = rle_segments(["a", None, "a", "b"])
    for prev, cur in zip(segs, segs[1:]):
        assert prev.end_turn < cur.start_turn
