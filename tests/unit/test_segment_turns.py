"""segmentation REQ-001 — 턴 번호 정본(캐논 시퀀스 1-기준, a/r 포함)."""
from tokenstats.stage.parse import parse_sequence

MARKER = 'STAGE_BEGIN plan "GLOBAL"'
SEQ = [
    {"kind": "a", "usage": {"output_tokens": 1}, "model": "sonnet",
     "blocks": [{"type": "tool_use", "name": "Bash",
                 "input": {"command": f"echo {MARKER}"}}]},          # 턴 1
    {"kind": "r", "text": MARKER},                                    # 턴 2
    {"kind": "a", "usage": {"output_tokens": 2}, "model": "sonnet",
     "blocks": []},                                                   # 턴 3
    {"kind": "r", "text": MARKER},                                    # 턴 4
    {"kind": "a", "usage": {"output_tokens": 3}, "model": "sonnet",
     "blocks": []},                                                   # 턴 5
]


def test_seg_req001_with_indices_counts_a_and_r_entries():
    turns = parse_sequence(SEQ, [], with_indices=True)
    assert [t[5] for t in turns] == [1, 3, 5]   # a 엔트리의 캐논 인덱스


def test_seg_req001_default_shape_unchanged():
    turns = parse_sequence(SEQ, [])
    assert all(len(t) == 5 for t in turns)      # 기존 호출부 무파괴
