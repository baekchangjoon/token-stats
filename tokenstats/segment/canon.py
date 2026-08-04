"""캐논 구간 — 세 세그먼테이션 모드의 공통 수렴 구조 (segmentation REQ-002).

턴 번호는 캐논 시퀀스(load_sequence/to_sequence 출력)의 1-기준 인덱스이며
kind:"a"/"r" 엔트리를 모두 포함해 센다 (segmentation REQ-001 — 정본은 design
spec "공유 개념" 절).
"""
from dataclasses import dataclass


@dataclass(frozen=True)
class Segment:
    stage: str
    start_turn: int   # 1-기준, 포함
    end_turn: int     # 1-기준, 포함


def rle_segments(labels: list) -> list[Segment]:
    """턴별 stage 라벨 스트림(None=미귀속) → 겹침 없는 단조 구간 목록."""
    segments: list[Segment] = []
    for i, stage in enumerate(labels, start=1):
        if stage is None:
            continue
        if segments and segments[-1].stage == stage and segments[-1].end_turn == i - 1:
            segments[-1] = Segment(stage, segments[-1].start_turn, i)
        else:
            segments.append(Segment(stage, i, i))
    return segments
