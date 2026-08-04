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


def test_seg_req001_batch_reassignment_preserves_turn_idx():
    """루프 배치(한 r 엔트리에 마커 2개)로 직전 a 턴이 소급 재귀속돼도, with_indices=True
    의 turn_idx는 원래 캐논 인덱스를 유지해야 한다(parse.py의 *rest 언패킹 회귀 가드)."""
    seq_batch = [
        {"kind": "a", "usage": {"output_tokens": 1}, "model": "sonnet",
         "blocks": []},                                                  # 턴 1 (배치 실행)
        {"kind": "r", "text": 'STAGE_BEGIN plan "A"\nSTAGE_BEGIN build "B"'},  # 턴 2 (마커 2개)
        {"kind": "a", "usage": {"output_tokens": 2}, "model": "sonnet",
         "blocks": []},                                                  # 턴 3
        {"kind": "r", "text": 'STAGE_BEGIN plan "GLOBAL"'},               # 턴 4 (마커 3번째 — 회수 충족)
    ]

    turns = parse_sequence(seq_batch, [], with_indices=True)

    assert turns[0][:2] == ("plan", "(batch)")   # 첫 마커 stage로 소급 재귀속
    assert turns[0][5] == 1                      # turn_idx는 원래 캐논 인덱스(턴 1) 그대로
    assert turns[1][5] == 3                      # 이후 턴은 정상적으로 이어짐
