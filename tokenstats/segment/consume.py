"""llm 모드 소비 — boundaries.json 재검증 (segmentation REQ-016).

생성 시 가드를 통과했어도 소비 시점엔 파일 변조·트랜스크립트 교체·[stage_schema]
드리프트가 있을 수 있다 — 보수적으로 전부 재검증하고 위반은 exit 1로 이어진다.
"""
import json
from pathlib import Path

from tokenstats.segment.canon import Segment
from tokenstats.segment.labeler import verify


class BoundariesError(Exception):
    """boundaries 재검증 실패 — 사유를 담아 exit 1로 이어진다."""


def load_boundaries(path, seq, target_id: str, schema_ids) -> list[Segment]:
    p = Path(path)
    if not p.exists():
        raise BoundariesError(f"boundaries 파일이 없습니다: {p}")
    try:
        doc = json.loads(p.read_text())
    except json.JSONDecodeError as e:
        raise BoundariesError(f"boundaries JSON 파싱 실패: {p} ({e})") from e
    target = doc.get("target") or {}
    if target.get("id") != target_id:
        raise BoundariesError(
            f"boundaries 대상 불일치: target={target.get('id')!r}, 분석 대상={target_id!r}")
    if target.get("n_turns") != len(seq):
        raise BoundariesError(
            f"턴 수 불일치: boundaries n_turns={target.get('n_turns')}, "
            f"현재 트랜스크립트 {len(seq)}턴 — 트랜스크립트가 바뀌었습니다")
    segments = doc.get("segments") or []
    violations = verify(segments, seq, schema_ids)
    if violations:
        raise BoundariesError("; ".join(violations))
    return [Segment(s["stage"], s["start_turn"], s["end_turn"]) for s in segments]


def peek_target_id(path) -> str | None:
    """boundaries.json에서 `target.id`만 확인한다 — `load_boundaries`(seq 필요, 턴
    수·구간·evidence까지 전부 재검증)를 부르기 전에, 이 run/대화가 애초에
    boundaries의 대상인지부터 싸게 걸러내기 위한 얕은 읽기다.

    stage-stats(`stage/parse.py::_parse_run_llm`)와 kiro-stats
    (`kiro/marker_view.py::build`)가 공유한다 — 둘 다 대상이 아닌 run/대화는
    이 함수만으로 판별해 재검증 없이 생략 사유로 넘기고, 대상인 것만
    `load_boundaries`를 정식 호출한다."""
    p = Path(path)
    if not p.exists():
        raise BoundariesError(f"boundaries 파일이 없습니다: {p}")
    try:
        doc = json.loads(p.read_text())
    except json.JSONDecodeError as e:
        raise BoundariesError(f"boundaries JSON 파싱 실패: {p} ({e})") from e
    return (doc.get("target") or {}).get("id")
